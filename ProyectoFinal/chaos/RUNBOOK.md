# Chaos Engineering Runbook

## Objetivo

Demostrar que el sistema **detecta, tolera y se recupera** de fallos intencionales.

## Preparación

1. Stack arriba (`docker compose up` o kind).
2. Abrir Jaeger (`:16686`) y Grafana (`:3000`).
3. Ejecutar un flujo feliz (`scripts/demo-flow.ps1`) y anotar latencia / status `paid`.

## Experimento 1 — Pod kill (self-healing K8s)

```powershell
kubectl -n ecommerce get pods -l app=orders-service
kubectl -n ecommerce delete pod -l app=orders-service --field-selector=status.phase=Running
kubectl -n ecommerce get pods -l app=orders-service -w
```

**Esperado:** Deployment recrea el pod en segundos; el Service sigue respondiendo vía la réplica restante (PDB `minAvailable: 1`).

## Experimento 2 — Fallos de pago inyectados

```powershell
# vía gateway autenticado
# POST /payments/chaos  {"fail_rate":0.5,"delay_ms":500}
```

Crear varias órdenes. **Esperado:** ~50% `failed` (inventory liberado) y ~50% `paid`. Trazas en Jaeger muestran el camino order→payment.

Reset:

```json
{"fail_rate": 0, "delay_ms": 0}
```

## Experimento 3 — Network delay (Chaos Mesh)

```bash
kubectl apply -f chaos/network-delay-payments.yaml
```

**Esperado:** Aumenta latencia de pago; retries/backoff en clientes HTTP; órdenes eventualmenten convergentes.

## Experimento 4 — CPU stress en inventory

```bash
kubectl apply -f chaos/cpu-stress-inventory.yaml
```

**Esperado:** HPA de inventory puede subir réplicas si el cluster tiene metrics-server; readiness protege tráfico a pods saturados.

## Cierre

1. Borrar experimentos Chaos Mesh: `kubectl -n ecommerce delete podchaos,networkchaos,stresschaos --all`
2. Reset chaos API en payments
3. Capturar pantallas: pods recreados, Grafana/Jaeger, órdenes recuperadas
