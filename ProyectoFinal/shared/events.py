"""RabbitMQ event bus helpers."""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from typing import Any

import pika

logger = logging.getLogger(__name__)


class EventNames:
    ORDER_CREATED = "order.created"
    PAYMENT_COMPLETED = "payment.completed"
    PAYMENT_FAILED = "payment.failed"


class EventBus:
    """Thin wrapper around RabbitMQ publish/consume with reconnect retries."""

    def __init__(self, url: str | None = None, exchange: str = "ecommerce"):
        self.url = url or os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
        self.exchange = exchange
        self._connection: pika.BlockingConnection | None = None
        self._channel: pika.adapters.blocking_connection.BlockingChannel | None = None

    def connect(self, retries: int = 10, delay: float = 2.0) -> None:
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                params = pika.URLParameters(self.url)
                self._connection = pika.BlockingConnection(params)
                self._channel = self._connection.channel()
                self._channel.exchange_declare(
                    exchange=self.exchange, exchange_type="topic", durable=True
                )
                logger.info("Connected to RabbitMQ (attempt %s)", attempt)
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                logger.warning("RabbitMQ connect failed (%s/%s): %s", attempt, retries, exc)
                time.sleep(delay)
        raise RuntimeError(f"Could not connect to RabbitMQ: {last_error}")

    def _reset(self) -> None:
        try:
            if self._connection and self._connection.is_open:
                self._connection.close()
        except Exception:  # noqa: BLE001
            pass
        self._connection = None
        self._channel = None

    def _ensure_channel(
        self, force: bool = False
    ) -> pika.adapters.blocking_connection.BlockingChannel:
        dead = (
            force
            or self._channel is None
            or self._channel.is_closed
            or self._connection is None
            or self._connection.is_closed
        )
        if dead:
            self._reset()
            self.connect()
        assert self._channel is not None
        return self._channel

    def publish(self, routing_key: str, payload: dict[str, Any], retries: int = 3) -> None:
        body = json.dumps(payload).encode("utf-8")
        last_error: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                channel = self._ensure_channel(force=attempt > 1)
                channel.basic_publish(
                    exchange=self.exchange,
                    routing_key=routing_key,
                    body=body,
                    properties=pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=2,
                    ),
                )
                logger.info("Published %s: %s", routing_key, payload)
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                logger.warning(
                    "Publish %s failed (%s/%s): %s — reconnecting",
                    routing_key,
                    attempt,
                    retries,
                    exc,
                )
                self._reset()
                time.sleep(0.5 * attempt)
        raise RuntimeError(f"Could not publish {routing_key}: {last_error}")

    def declare_queue(self, queue: str, routing_key: str) -> None:
        channel = self._ensure_channel()
        channel.queue_declare(queue=queue, durable=True)
        channel.queue_bind(queue=queue, exchange=self.exchange, routing_key=routing_key)

    def consume(
        self,
        queue: str,
        routing_key: str,
        handler: Callable[[dict[str, Any]], None],
    ) -> None:
        self.declare_queue(queue, routing_key)
        channel = self._ensure_channel()

        def _callback(ch, method, _properties, body):  # noqa: ANN001
            try:
                payload = json.loads(body.decode("utf-8"))
                handler(payload)
                ch.basic_ack(delivery_tag=method.delivery_tag)
            except Exception:  # noqa: BLE001
                logger.exception("Failed processing message on %s", queue)
                ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)

        channel.basic_qos(prefetch_count=1)
        channel.basic_consume(queue=queue, on_message_callback=_callback)
        logger.info("Consuming queue=%s routing_key=%s", queue, routing_key)
        channel.start_consuming()

    def close(self) -> None:
        try:
            if self._connection and self._connection.is_open:
                self._connection.close()
        except Exception:  # noqa: BLE001
            logger.exception("Error closing RabbitMQ connection")
