"""Inventory microservice — stock in Redis with idempotent reserve/release."""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
from shared.otel import setup_otel  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("inventory-service")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
redis_client: redis.Redis | None = None


class StockSet(BaseModel):
    sku: str
    quantity: int = Field(ge=0)


class ReserveRequest(BaseModel):
    sku: str
    quantity: int = Field(gt=0)
    order_id: str
    idempotency_key: str


class StockOut(BaseModel):
    sku: str
    quantity: int


def get_redis() -> redis.Redis:
    global redis_client
    if redis_client is None:
        redis_client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    return redis_client


SEED_STOCK = {
    "FARO-LAMP-01": 40,
    "FARO-BAG-02": 55,
    "FARO-MUG-03": 80,
    "FARO-NOTE-04": 120,
    "FARO-BOTTLE-05": 60,
    "FARO-DESK-06": 35,
}


def wait_for_redis() -> None:
    client = get_redis()
    for attempt in range(1, 16):
        try:
            client.ping()
            logger.info("Redis ready")
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("Redis not ready (%s/15): %s", attempt, exc)
            time.sleep(2)
    raise RuntimeError("Redis unavailable")


def seed_stock() -> None:
    client = get_redis()
    created = 0
    for sku, qty in SEED_STOCK.items():
        key = f"stock:{sku}"
        if client.get(key) is None:
            client.set(key, qty)
            created += 1
    if created:
        logger.info("Seeded stock for %s SKUs", created)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    wait_for_redis()
    seed_stock()
    yield


app = FastAPI(title="Inventory Service", version="1.0.0", lifespan=lifespan)
setup_otel("inventory-service", app)


@app.get("/health")
def health():
    return {"status": "ok", "service": "inventory-service"}


@app.get("/ready")
def ready():
    try:
        get_redis().ping()
        return {"status": "ready"}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.put("/stock", response_model=StockOut)
def set_stock(payload: StockSet):
    client = get_redis()
    client.set(f"stock:{payload.sku}", payload.quantity)
    return StockOut(sku=payload.sku, quantity=payload.quantity)


@app.get("/stock/{sku}", response_model=StockOut)
def get_stock(sku: str):
    client = get_redis()
    raw = client.get(f"stock:{sku}")
    if raw is None:
        raise HTTPException(status_code=404, detail="SKU not found in inventory")
    return StockOut(sku=sku, quantity=int(raw))


@app.post("/reserve", response_model=StockOut)
def reserve(payload: ReserveRequest):
    client = get_redis()
    idem_key = f"reserve:{payload.idempotency_key}"
    if client.get(idem_key):
        qty = int(client.get(f"stock:{payload.sku}") or 0)
        return StockOut(sku=payload.sku, quantity=qty)

    stock_key = f"stock:{payload.sku}"
    with client.pipeline() as pipe:
        while True:
            try:
                pipe.watch(stock_key)
                raw = pipe.get(stock_key)
                if raw is None:
                    raise HTTPException(status_code=404, detail="SKU not found")
                current = int(raw)
                if current < payload.quantity:
                    raise HTTPException(status_code=409, detail="Insufficient stock")
                new_qty = current - payload.quantity
                pipe.multi()
                pipe.set(stock_key, new_qty)
                pipe.set(idem_key, payload.order_id, ex=86400)
                pipe.set(
                    f"reservation:{payload.order_id}",
                    f"{payload.sku}:{payload.quantity}",
                    ex=86400,
                )
                pipe.execute()
                logger.info(
                    "Reserved %s x%s for order %s",
                    payload.sku,
                    payload.quantity,
                    payload.order_id,
                )
                return StockOut(sku=payload.sku, quantity=new_qty)
            except redis.WatchError:
                continue


@app.post("/release", response_model=StockOut)
def release(payload: ReserveRequest):
    client = get_redis()
    reservation = client.get(f"reservation:{payload.order_id}")
    if not reservation:
        qty = int(client.get(f"stock:{payload.sku}") or 0)
        return StockOut(sku=payload.sku, quantity=qty)

    sku, qty_s = reservation.split(":")
    qty = int(qty_s)
    new_qty = client.incrby(f"stock:{sku}", qty)
    client.delete(f"reservation:{payload.order_id}")
    logger.info("Released reservation for order %s", payload.order_id)
    return StockOut(sku=sku, quantity=int(new_qty))
