"""OpenTelemetry bootstrap for FastAPI services."""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def setup_otel(service_name: str, app=None) -> None:  # noqa: ANN001
    """Configure tracing/metrics exporters. No-ops if OTEL is disabled."""
    if os.getenv("OTEL_ENABLED", "true").lower() not in {"1", "true", "yes"}:
        logger.info("OpenTelemetry disabled for %s", service_name)
        return

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4317")

    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        exporter = OTLPSpanExporter(endpoint=endpoint, insecure=True)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        HTTPXClientInstrumentor().instrument()
        if app is not None:
            FastAPIInstrumentor.instrument_app(app)

        logger.info("OpenTelemetry configured for %s -> %s", service_name, endpoint)
    except Exception as exc:  # noqa: BLE001
        logger.warning("OpenTelemetry setup skipped for %s: %s", service_name, exc)
