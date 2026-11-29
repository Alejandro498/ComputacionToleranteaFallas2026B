"""Orders microservice — creates orders, reserves inventory, publishes events."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, DateTime, Float, Integer, String, create_engine, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
from shared.events import EventBus, EventNames  # noqa: E402
from shared.otel import setup_otel  # noqa: E402
from shared.resilience import CircuitBreaker, resilient_request  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("orders-service")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://ecommerce:ecommerce@localhost:5432/ecommerce",
)
CATALOG_URL = os.getenv("CATALOG_URL", "http://localhost:8001")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://localhost:8002")
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()
inventory_breaker = CircuitBreaker(failure_threshold=5, recovery_timeout=20.0)
event_bus = EventBus(RABBITMQ_URL)


class OrderRow(Base):
    __tablename__ = "orders"

    id = Column(String(36), primary_key=True)
    sku = Column(String(64), nullable=False)
    quantity = Column(Integer, nullable=False)
    customer_id = Column(String(128), nullable=False)
    status = Column(String(32), nullable=False, default="pending")
    total = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime(timezone=True), nullable=False)


class OrderCreate(BaseModel):
    sku: str
    quantity: int = Field(gt=0)
    customer_id: str = "anonymous"


class OrderOut(BaseModel):
    id: str
    sku: str
    quantity: int
    customer_id: str
    status: str
    total: float
    created_at: datetime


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


def handle_payment_event(payload: dict) -> None:
    order_id = payload.get("order_id")
    status = payload.get("status")
    db: Session = SessionLocal()
    try:
        row = db.query(OrderRow).filter_by(id=order_id).first()
        if not row:
            logger.warning("Payment event for unknown order %s", order_id)
            return
        if status == "completed":
            row.status = "paid"
        else:
            row.status = "failed"
            # Best-effort release of inventory
            try:
                resilient_request(
                    "POST",
                    f"{INVENTORY_URL}/release",
                    breaker=inventory_breaker,
                    json={
                        "sku": row.sku,
                        "quantity": row.quantity,
                        "order_id": row.id,
                        "idempotency_key": f"release-{row.id}",
                    },
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to release inventory for %s: %s", row.id, exc)
        db.commit()
        logger.info("Order %s -> %s", order_id, row.status)
    finally:
        db.close()


def start_payment_consumer() -> None:
    def _run():
        while True:
            try:
                bus = EventBus(RABBITMQ_URL)
                bus.connect()
                bus.consume(
                    queue="orders.payment.results",
                    routing_key="payment.*",
                    handler=handle_payment_event,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Payment consumer crashed: %s — retrying", exc)
                time.sleep(3)

    thread = threading.Thread(target=_run, daemon=True, name="payment-consumer")
    thread.start()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Do not crash the API if RabbitMQ is still starting; publish/consume reconnect.
    try:
        event_bus.connect()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "RabbitMQ not ready at startup: %s (will retry on publish/consume)",
            exc,
        )
    start_payment_consumer()
    yield
    event_bus.close()


app = FastAPI(title="Orders Service", version="1.0.0", lifespan=lifespan)
setup_otel("orders-service", app)


@app.get("/health")
def health():
    return {"status": "ok", "service": "orders-service"}


@app.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/orders", response_model=OrderOut, status_code=201)
def create_order(payload: OrderCreate):
    # Fetch product price from catalog
    try:
        product_resp = resilient_request(
            "GET", f"{CATALOG_URL}/products/{payload.sku}", timeout=5.0
        )
        product = product_resp.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Catalog unavailable: {exc}") from exc

    order_id = str(uuid.uuid4())
    total = float(product["price"]) * payload.quantity

    # Reserve inventory
    try:
        resilient_request(
            "POST",
            f"{INVENTORY_URL}/reserve",
            breaker=inventory_breaker,
            json={
                "sku": payload.sku,
                "quantity": payload.quantity,
                "order_id": order_id,
                "idempotency_key": f"reserve-{order_id}",
            },
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=409, detail=f"Inventory reservation failed: {exc}"
        ) from exc

    created_at = datetime.now(timezone.utc)
    row = OrderRow(
        id=order_id,
        sku=payload.sku,
        quantity=payload.quantity,
        customer_id=payload.customer_id,
        status="reserved",
        total=total,
        created_at=created_at,
    )
    db: Session = SessionLocal()
    try:
        db.add(row)
        db.commit()
    finally:
        db.close()

    try:
        event_bus.publish(
            EventNames.ORDER_CREATED,
            {
                "order_id": order_id,
                "sku": payload.sku,
                "quantity": payload.quantity,
                "customer_id": payload.customer_id,
                "total": total,
            },
        )
    except Exception as exc:  # noqa: BLE001
        # Order already persisted; surface a clear error so the client can retry/check Pedidos.
        logger.exception("Order %s saved but event publish failed: %s", order_id, exc)
        raise HTTPException(
            status_code=503,
            detail=(
                f"Order {order_id} was created (reserved) but the payment event "
                f"could not be published. Check Pedidos / retry later."
            ),
        ) from exc

    return OrderOut(
        id=order_id,
        sku=payload.sku,
        quantity=payload.quantity,
        customer_id=payload.customer_id,
        status="reserved",
        total=total,
        created_at=created_at,
    )


@app.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: str):
    db: Session = SessionLocal()
    try:
        row = db.query(OrderRow).filter_by(id=order_id).first()
        if not row:
            raise HTTPException(status_code=404, detail="Order not found")
        return OrderOut(
            id=row.id,
            sku=row.sku,
            quantity=row.quantity,
            customer_id=row.customer_id,
            status=row.status,
            total=row.total,
            created_at=row.created_at,
        )
    finally:
        db.close()


@app.get("/orders", response_model=list[OrderOut])
def list_orders():
    db: Session = SessionLocal()
    try:
        rows = db.query(OrderRow).order_by(OrderRow.created_at.desc()).limit(100).all()
        return [
            OrderOut(
                id=r.id,
                sku=r.sku,
                quantity=r.quantity,
                customer_id=r.customer_id,
                status=r.status,
                total=r.total,
                created_at=r.created_at,
            )
            for r in rows
        ]
    finally:
        db.close()
