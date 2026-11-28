"""Shared Pydantic models / event payloads."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str
    price: float = Field(gt=0)
    description: str = ""


class Product(ProductCreate):
    id: int


class StockItem(BaseModel):
    sku: str
    quantity: int


class ReserveRequest(BaseModel):
    sku: str
    quantity: int = Field(gt=0)
    order_id: str
    idempotency_key: str


class OrderCreate(BaseModel):
    sku: str
    quantity: int = Field(gt=0)
    customer_id: str = "anonymous"


class Order(BaseModel):
    id: str
    sku: str
    quantity: int
    customer_id: str
    status: Literal["pending", "reserved", "paid", "failed", "cancelled"]
    total: float
    created_at: datetime


class OrderCreatedEvent(BaseModel):
    order_id: str
    sku: str
    quantity: int
    customer_id: str
    total: float


class PaymentResultEvent(BaseModel):
    order_id: str
    status: Literal["completed", "failed"]
    reason: str | None = None
