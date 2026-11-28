#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
CLUSTER_NAME="ecommerce-ft"

if ! kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
  kind create cluster --config k8s/overlays/kind/kind-config.yaml
fi

kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml
kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller \
  --timeout=180s

TLS_DIR="$ROOT/scripts/.tls"
mkdir -p "$TLS_DIR"
if [[ ! -f "$TLS_DIR/tls.crt" ]]; then
  openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
    -keyout "$TLS_DIR/tls.key" -out "$TLS_DIR/tls.crt" \
    -subj "/CN=ecommerce.local/O=ecommerce-ft"
fi
kubectl create namespace ecommerce --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret tls gateway-tls \
  --cert="$TLS_DIR/tls.crt" --key="$TLS_DIR/tls.key" \
  -n ecommerce --dry-run=client -o yaml | kubectl apply -f -

"$ROOT/scripts/kind-load-images.sh"
kubectl apply -k k8s/overlays/kind

kubectl -n ecommerce rollout status deployment/postgres --timeout=180s
kubectl -n ecommerce rollout status deployment/redis --timeout=180s
kubectl -n ecommerce rollout status deployment/rabbitmq --timeout=240s
kubectl -n ecommerce rollout status deployment/catalog-service --timeout=180s
kubectl -n ecommerce rollout status deployment/inventory-service --timeout=180s
kubectl -n ecommerce rollout status deployment/payments-service --timeout=180s
kubectl -n ecommerce rollout status deployment/orders-service --timeout=180s
kubectl -n ecommerce rollout status deployment/api-gateway --timeout=180s

echo "Done. Port-forward: kubectl -n ecommerce port-forward svc/api-gateway 8000:8000"
