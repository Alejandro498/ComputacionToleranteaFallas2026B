"""Catalog microservice — product CRUD backed by PostgreSQL."""

from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Column, Float, Integer, String, create_engine, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
from shared.otel import setup_otel  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("catalog-service")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://ecommerce:ecommerce@localhost:5432/ecommerce",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


class ProductRow(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    sku = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False)
    price = Column(Float, nullable=False)
    description = Column(String(1024), default="")


class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str
    price: float = Field(gt=0)
    description: str = ""


class ProductOut(ProductCreate):
    id: int


SEED_PRODUCTS = [
    {
        "sku": "FARO-LAMP-01",
        "name": "Lámpara Arco",
        "price": 89.0,
        "description": "Luz direccional de escritorio con brazo articulado y base de acero.",
    },
    {
        "sku": "FARO-BAG-02",
        "name": "Bolsa Norte",
        "price": 48.0,
        "description": "Lona encerada, correas reforzadas y bolsillo interno con cierre.",
    },
    {
        "sku": "FARO-MUG-03",
        "name": "Taza Stone",
        "price": 22.0,
        "description": "Cerámica esmaltada mate, 350 ml. Apta para microondas.",
    },
    {
        "sku": "FARO-NOTE-04",
        "name": "Cuaderno Grid",
        "price": 18.0,
        "description": "120 páginas en cuadrícula, tapa rígida y elástico de cierre.",
    },
    {
        "sku": "FARO-BOTTLE-05",
        "name": "Botella Termo",
        "price": 36.0,
        "description": "Acero inoxidable de doble pared. Mantiene frío 24 h / calor 12 h.",
    },
    {
        "sku": "FARO-DESK-06",
        "name": "Organizador Desk",
        "price": 54.0,
        "description": "Bandeja modular de aluminio anodizado para herramientas diarias.",
    },
]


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
            import time

            time.sleep(2)
    raise RuntimeError("Database unavailable")


def seed_products() -> None:
    db: Session = SessionLocal()
    try:
        created = 0
        for item in SEED_PRODUCTS:
            if db.query(ProductRow).filter_by(sku=item["sku"]).first():
                continue
            db.add(ProductRow(**item))
            created += 1
        if created:
            db.commit()
            logger.info("Seeded %s catalog products", created)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_products()
    yield


app = FastAPI(title="Catalog Service", version="1.0.0", lifespan=lifespan)
setup_otel("catalog-service", app)


@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog-service"}


@app.get("/ready")
def ready():
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/products", response_model=ProductOut, status_code=201)
def create_product(payload: ProductCreate):
    db: Session = SessionLocal()
    try:
        existing = db.query(ProductRow).filter_by(sku=payload.sku).first()
        if existing:
            raise HTTPException(status_code=409, detail="SKU already exists")
        row = ProductRow(**payload.model_dump())
        db.add(row)
        db.commit()
        db.refresh(row)
        return ProductOut(
            id=row.id,
            sku=row.sku,
            name=row.name,
            price=row.price,
            description=row.description or "",
        )
    finally:
        db.close()


@app.get("/products", response_model=list[ProductOut])
def list_products():
    db: Session = SessionLocal()
    try:
        rows = db.query(ProductRow).order_by(ProductRow.id).all()
        return [
            ProductOut(
                id=r.id,
                sku=r.sku,
                name=r.name,
                price=r.price,
                description=r.description or "",
            )
            for r in rows
        ]
    finally:
        db.close()


@app.get("/products/{sku}", response_model=ProductOut)
def get_product(sku: str):
    db: Session = SessionLocal()
    try:
        row = db.query(ProductRow).filter_by(sku=sku).first()
        if not row:
            raise HTTPException(status_code=404, detail="Product not found")
        return ProductOut(
            id=row.id,
            sku=row.sku,
            name=row.name,
            price=row.price,
            description=row.description or "",
        )
    finally:
        db.close()
