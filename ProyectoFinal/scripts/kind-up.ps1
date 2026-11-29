# Create kind cluster, install ingress, TLS secret, build/load images, deploy
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$ClusterName = "ecommerce-ft"

# Prefer Git's OpenSSL on Windows if not already on PATH
$gitOpenSsl = "C:\Program Files\Git\usr\bin"
if ((Test-Path "$gitOpenSsl\openssl.exe") -and ($env:Path -notlike "*$gitOpenSsl*")) {
  $env:Path = "$gitOpenSsl;$env:Path"
}

Write-Host "==> Creating kind cluster ($ClusterName) if missing..."
$existing = @()
try {
  # kind prints "No kind clusters found." to stderr when empty; don't abort
  $prev = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  $raw = & kind get clusters 2>&1
  $ErrorActionPreference = $prev
  if ($LASTEXITCODE -eq 0 -and $raw) {
    $existing = @($raw | Where-Object { $_ -and "$_" -notmatch "No kind clusters" } | ForEach-Object { "$_".Trim() })
  }
} catch {
  $existing = @()
}

if ($existing -notcontains $ClusterName) {
  kind create cluster --config k8s/overlays/kind/kind-config.yaml
} else {
  Write-Host "Cluster already exists"
}

Write-Host "==> Installing nginx ingress controller..."
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml
kubectl wait --namespace ingress-nginx `
  --for=condition=ready pod `
  --selector=app.kubernetes.io/component=controller `
  --timeout=180s

Write-Host "==> Generating self-signed TLS secret..."
$tlsDir = Join-Path $Root "scripts/.tls"
New-Item -ItemType Directory -Force -Path $tlsDir | Out-Null
$cert = Join-Path $tlsDir "tls.crt"
$key = Join-Path $tlsDir "tls.key"
if (-not (Test-Path $cert)) {
  openssl req -x509 -nodes -days 365 -newkey rsa:2048 `
    -keyout $key -out $cert `
    -subj "/CN=ecommerce.local/O=ecommerce-ft"
}
kubectl create namespace ecommerce --dry-run=client -o yaml | kubectl apply -f -
kubectl create secret tls gateway-tls `
  --cert=$cert --key=$key `
  -n ecommerce --dry-run=client -o yaml | kubectl apply -f -

Write-Host "==> Building and loading images..."
& "$PSScriptRoot\kind-load-images.ps1"

Write-Host "==> Applying kustomize overlay (kind)..."
$ErrorActionPreference = "Continue"
kubectl apply -k k8s/overlays/kind
$ErrorActionPreference = "Stop"

Write-Host "==> Waiting for core dependencies..."
kubectl -n ecommerce rollout status deployment/postgres --timeout=180s
kubectl -n ecommerce rollout status deployment/redis --timeout=180s
kubectl -n ecommerce rollout status deployment/rabbitmq --timeout=240s

Write-Host "==> Waiting for app services..."
kubectl -n ecommerce rollout status deployment/catalog-service --timeout=180s
kubectl -n ecommerce rollout status deployment/inventory-service --timeout=180s
kubectl -n ecommerce rollout status deployment/payments-service --timeout=180s
kubectl -n ecommerce rollout status deployment/orders-service --timeout=180s
kubectl -n ecommerce rollout status deployment/api-gateway --timeout=180s
kubectl -n ecommerce rollout status deployment/frontend --timeout=180s

# Ingress webhook may not be ready on first apply; retry once.
Write-Host "==> Ensuring Ingress is applied..."
Start-Sleep -Seconds 5
kubectl apply -k k8s/overlays/kind | Out-Null

Write-Host @"

Done.
Add to hosts file: 127.0.0.1 ecommerce.local
Storefront (Ingress): https://ecommerce.local:8443  (hosts: 127.0.0.1 ecommerce.local)
API via Ingress: https://ecommerce.local:8443/api/...
# Nota: host 8080 ya lo usa el Ingress de kind — no hagas port-forward a 8080
Port-forward UI: kubectl -n ecommerce port-forward svc/frontend 3000:80
Port-forward API: kubectl -n ecommerce port-forward svc/api-gateway 8000:8000
Then open http://127.0.0.1:3000 or run: .\scripts\demo-flow.ps1
"@
