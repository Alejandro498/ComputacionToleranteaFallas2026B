FROM python:3.12-slim AS builder
WORKDIR /build
COPY shared/requirements.txt /build/shared/requirements.txt
RUN pip install --no-cache-dir --prefix=/install -r /build/shared/requirements.txt

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app
COPY --from=builder /install /usr/local
COPY shared /app/shared
COPY services/inventory-service /app/services/inventory-service
WORKDIR /app/services/inventory-service
EXPOSE 8002
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8002/health')"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
