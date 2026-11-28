"""Retry + circuit breaker helpers for inter-service HTTP calls."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)


class CircuitOpenError(RuntimeError):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 30.0):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.failures = 0
        self.opened_at: float | None = None

    def before_call(self) -> None:
        if self.opened_at is None:
            return
        if time.time() - self.opened_at >= self.recovery_timeout:
            logger.info("Circuit half-open, allowing probe")
            return
        raise CircuitOpenError("Circuit breaker is open")

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = time.time()
            logger.warning("Circuit opened after %s failures", self.failures)


@retry(
    retry=retry_if_exception_type((httpx.TransportError, httpx.TimeoutException)),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _request_with_retry(
    method: str,
    url: str,
    *,
    timeout: float = 5.0,
    headers: dict[str, str] | None = None,
    json: dict[str, Any] | None = None,
) -> httpx.Response:
    with httpx.Client(timeout=timeout) as client:
        response = client.request(method, url, headers=headers, json=json)
        response.raise_for_status()
        return response


def resilient_request(
    method: str,
    url: str,
    *,
    breaker: CircuitBreaker | None = None,
    timeout: float = 5.0,
    headers: dict[str, str] | None = None,
    json: dict[str, Any] | None = None,
) -> httpx.Response:
    breaker = breaker or CircuitBreaker()
    breaker.before_call()
    try:
        response = _request_with_retry(
            method, url, timeout=timeout, headers=headers, json=json
        )
        breaker.record_success()
        return response
    except Exception:
        breaker.record_failure()
        raise
