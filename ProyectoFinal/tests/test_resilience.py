"""Unit tests for circuit breaker."""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from shared.resilience import CircuitBreaker, CircuitOpenError  # noqa: E402


def test_circuit_opens_after_threshold():
    breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=60)
    for _ in range(3):
        breaker.record_failure()
    with pytest.raises(CircuitOpenError):
        breaker.before_call()


def test_circuit_resets_on_success():
    breaker = CircuitBreaker(failure_threshold=2, recovery_timeout=60)
    breaker.record_failure()
    breaker.record_success()
    assert breaker.failures == 0
    assert breaker.opened_at is None
