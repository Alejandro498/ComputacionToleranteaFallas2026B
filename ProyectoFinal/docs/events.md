# Eventos asíncronos (RabbitMQ)

Exchange: `ecommerce` (topic)

| Routing key | Publica | Consume | Payload |
|-------------|---------|---------|---------|
| `order.created` | orders-service | payments-service | `{order_id, sku, quantity, customer_id, total}` |
| `payment.completed` | payments-service | orders-service | `{order_id, status: "completed", reason}` |
| `payment.failed` | payments-service | orders-service | `{order_id, status: "failed", reason}` |

## Colas

- `payments.orders` — binding `order.created`
- `orders.payment.results` — binding `payment.*`

## Garantías

- Mensajes persistentes (`delivery_mode=2`)
- ACK manual; NACK + requeue ante error de procesamiento
- Idempotencia en pagos por `order_id` único
