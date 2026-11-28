"""Payments microservice — consumes order.created, publishes payment results."""

from __future__ import annotations

import logging
import os
import random
import sys
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, Float, String, create_engine, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from datetime import datetime, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
from shared.events import EventBus, EventNames  # noqa: E402
from shared.otel import setup_otel  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("payments-service")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://ecommerce:ecommerce@localhost:5432/ecommerce",
)
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
CHAOS_FAIL_RATE = float(os.getenv("CHAOS_FAIL_RATE", "0.0"))
PAYMENT_DELAY_MS = int(os.getenv("PAYMENT_DELAY_MS", "0"))

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class PaymentRow(Base):
    __tablename__ = "payments"

    id = Column(String(36), primary_key=True)
    order_id = Column(String(36), unique=True, nullable=False, index=True)
    amount = Column(Float, nullable=False)
    status = Column(String(32), nullable=False)
    reason = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False)


class ChaosConfig(BaseModel):
    fail_rate: float = 0.0
    delay_ms: int = 0


chaos_state = {"fail_rate": CHAOS_FAIL_RATE, "delay_ms": PAYMENT_DELAY_MS}


def init_db() -> None:
    for attempt in range(1, 16):
        try:
            Base.metadata.create_all(bind=engine)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Database ready")
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("DB not ready (%s/15): %s", attempt, exc)
            time.sleep(2)
    raise RuntimeError("Database unavailable")


def process_order(payload: dict) -> None:
    order_id = payload["order_id"]
    amount = float(payload.get("total", 0))

    db: Session = SessionLocal()
    try:
        existing = db.query(PaymentRow).filter_by(order_id=order_id).first()
        if existing:
            logger.info("Idempotent skip for order %s", order_id)
            return

        delay = chaos_state["delay_ms"]
        if delay > 0:
            time.sleep(delay / 1000.0)

        fail = random.random() < chaos_state["fail_rate"]
        status = "failed" if fail else "completed"
        reason = "chaos_injected_failure" if fail else None

        row = PaymentRow(
            id=order_id,
            order_id=order_id,
            amount=amount,
            status=status,
            reason=reason,
            created_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()

        bus = EventBus(RABBITMQ_URL)
        bus.connect()
        routing = (
            EventNames.PAYMENT_FAILED if fail else EventNames.PAYMENT_COMPLETED
        )
        bus.publish(
            routing,
            {"order_id": order_id, "status": status, "reason": reason},
        )
        bus.close()
        logger.info("Payment %s for order %s", status, order_id)
    finally:
        db.close()


def start_consumer() -> None:
    def _run():
        while True:
            try:
                bus = EventBus(RABBITMQ_URL)
                bus.connect()
                bus.consume(
                    queue="payments.orders",
                    routing_key=EventNames.ORDER_CREATED,
                    handler=process_order,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Payments consumer crashed: %s — retrying", exc)
                time.sleep(3)

    thread = threading.Thread(target=_run, daemon=True, name="order-consumer")
    thread.start()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    start_consumer()
    yield


app = FastAPI(title="Payments Service", version="1.0.0", lifespan=lifespan)
setup_otel("payments-service", app)


@app.get("/health")
def health():
    return {"status": "ok", "service": "payments-service"}


@app.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/payments/{order_id}")
def get_payment(order_id: str):
    db: Session = SessionLocal()
    try:
        row = db.query(PaymentRow).filter_by(order_id=order_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Payment not found")
        return {
            "order_id": row.order_id,
            "amount": row.amount,
            "status": row.status,
            "reason": row.reason,
            "created_at": row.created_at.isoformat(),
        }
    finally:
        db.close()


@app.get("/chaos")
def get_chaos():
    return chaos_state


@app.post("/chaos")
def set_chaos(config: ChaosConfig):
    chaos_state["fail_rate"] = max(0.0, min(1.0, config.fail_rate))
    chaos_state["delay_ms"] = max(0, config.delay_ms)
    logger.warning("Chaos config updated: %s", chaos_state)
    return chaos_state
