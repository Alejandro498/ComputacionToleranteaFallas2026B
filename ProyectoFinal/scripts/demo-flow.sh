#!/usr/bin/env bash
set -euo pipefail
BASE="${GATEWAY_URL:-http://localhost:8000}"

TOKEN=$(curl -s -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
  -d '{"username":"demo","password":"demo"}' | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

AUTH="Authorization: Bearer $TOKEN"

curl -s -X POST "$BASE/catalog/products" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"sku":"SKU-DEMO-1","name":"Demo Widget","price":19.99,"description":"demo"}' || true

curl -s -X PUT "$BASE/inventory/stock" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"sku":"SKU-DEMO-1","quantity":100}'

ORDER=$(curl -s -X POST "$BASE/orders" -H "$AUTH" -H 'Content-Type: application/json' \
  -d '{"sku":"SKU-DEMO-1","quantity":2,"customer_id":"demo-user"}')
echo "Order: $ORDER"
OID=$(echo "$ORDER" | python -c "import sys,json; print(json.load(sys.stdin)['id'])")
sleep 3
curl -s "$BASE/orders/$OID" -H "$AUTH"
echo
