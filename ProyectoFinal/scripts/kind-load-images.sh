#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
for svc in api-gateway catalog-service inventory-service orders-service payments-service; do
  image="ecommerce/${svc}:latest"
  docker build -t "$image" -f "services/${svc}/Dockerfile" .
  kind load docker-image "$image" --name ecommerce-ft
done
