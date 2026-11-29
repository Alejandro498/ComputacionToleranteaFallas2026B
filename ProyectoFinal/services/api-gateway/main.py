"""API Gateway — JWT auth, routing, and basic rate limiting."""

from __future__ import annotations

import logging
import os
import sys
import time
from collections import defaultdict
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
from shared.auth import create_access_token, require_auth  # noqa: E402
from shared.otel import setup_otel  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("api-gateway")

CATALOG_URL = os.getenv("CATALOG_URL", "http://localhost:8001")
INVENTORY_URL = os.getenv("INVENTORY_URL", "http://localhost:8002")
ORDERS_URL = os.getenv("ORDERS_URL", "http://localhost:8003")
PAYMENTS_URL = os.getenv("PAYMENTS_URL", "http://localhost:8004")
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173,http://127.0.0.1:8080",
    ).split(",")
    if o.strip()
]

_rate_buckets: dict[str, list[float]] = defaultdict(list)
REQUEST_COUNT = Counter(
    "gateway_requests_total",
    "Total requests handled by the API gateway",
    ["method", "path_prefix"],
)


class LoginRequest(BaseModel):
    username: str
    password: str = "demo"


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield


app = FastAPI(title="API Gateway", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS if CORS_ORIGINS != ["*"] else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
setup_otel("api-gateway", app)


def check_rate_limit(request: Request) -> None:
    client = request.client.host if request.client else "unknown"
    now = time.time()
    window = _rate_buckets[client]
    _rate_buckets[client] = [t for t in window if now - t < 60]
    if len(_rate_buckets[client]) >= RATE_LIMIT_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    _rate_buckets[client].append(now)


async def proxy(
    method: str,
    base: str,
    path: str,
    request: Request,
    path_prefix: str = "proxy",
) -> Response:
    check_rate_limit(request)
    REQUEST_COUNT.labels(method=method, path_prefix=path_prefix).inc()
    url = f"{base}{path}"
    body = await request.body()
    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length"}
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            upstream = await client.request(
                method,
                url,
                content=body if body else None,
                headers=headers,
                params=dict(request.query_params),
            )
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail=f"Upstream error: {exc}") from exc
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type"),
    )


@app.get("/health")
def health():
    return {"status": "ok", "service": "api-gateway"}


@app.get("/ready")
def ready():
    return {"status": "ready"}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest):
    # Demo auth: any non-empty username works with password "demo"
    if not payload.username or payload.password != "demo":
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token(payload.username, roles=["user"])
    return LoginResponse(access_token=token)


@app.get("/auth/me")
def me(user=Depends(require_auth)):
    return {"username": user.get("sub"), "roles": user.get("roles", [])}


# Catalog: lectura pública (tienda), escritura autenticada
@app.api_route("/catalog/{path:path}", methods=["GET"])
async def catalog_read(path: str, request: Request):
    return await proxy(request.method, CATALOG_URL, f"/{path}", request, "catalog")


@app.api_route("/catalog/{path:path}", methods=["POST", "PUT", "DELETE"])
async def catalog_write(path: str, request: Request, _user=Depends(require_auth)):
    return await proxy(request.method, CATALOG_URL, f"/{path}", request, "catalog")


# Inventory: consulta de stock pública; mutaciones autenticadas
@app.api_route("/inventory/{path:path}", methods=["GET"])
async def inventory_read(path: str, request: Request):
    return await proxy(request.method, INVENTORY_URL, f"/{path}", request, "inventory")


@app.api_route("/inventory/{path:path}", methods=["POST", "PUT", "DELETE"])
async def inventory_write(path: str, request: Request, _user=Depends(require_auth)):
    return await proxy(request.method, INVENTORY_URL, f"/{path}", request, "inventory")


# Orders routes
@app.api_route("/orders", methods=["GET", "POST"])
async def orders_root(request: Request, _user=Depends(require_auth)):
    return await proxy(request.method, ORDERS_URL, "/orders", request, "orders")


@app.api_route("/orders/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def orders_proxy(path: str, request: Request, _user=Depends(require_auth)):
    return await proxy(request.method, ORDERS_URL, f"/orders/{path}", request, "orders")


# Payments routes
@app.api_route("/payments/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
async def payments_proxy(path: str, request: Request, _user=Depends(require_auth)):
    return await proxy(request.method, PAYMENTS_URL, f"/{path}", request, "payments")


@app.exception_handler(Exception)
async def unhandled(_request: Request, exc: Exception):
    logger.exception("Unhandled gateway error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal gateway error"})
