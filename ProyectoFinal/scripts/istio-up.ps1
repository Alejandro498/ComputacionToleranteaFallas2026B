# Install Istio (demo profile) + Kiali from the terminal (Windows/PowerShell)
# Prerequisite: kind cluster with namespace ecommerce already up (.\scripts\kind-up.ps1)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$IstioVersion = if ($env:ISTIO_VERSION) { $env:ISTIO_VERSION } else { "1.24.2" }
$ToolsDir = Join-Path $Root "tools"
$IstioHome = Join-Path $ToolsDir "istio-$IstioVersion"
$Istioctl = Join-Path $IstioHome "bin\istioctl.exe"
$ZipPath = Join-Path $ToolsDir "istio-$IstioVersion-win.zip"
$DownloadUrl = "https://github.com/istio/istio/releases/download/$IstioVersion/istio-$IstioVersion-win.zip"
$AddonBase = "https://raw.githubusercontent.com/istio/istio/release-1.24/samples/addons"

Write-Host "==> Checking cluster..."
$ctx = kubectl config current-context 2>$null
if (-not $ctx) { throw "No kubectl context. Run .\scripts\kind-up.ps1 first." }
$ns = kubectl get ns ecommerce -o name 2>$null
if (-not $ns) { throw "Namespace ecommerce missing. Run .\scripts\kind-up.ps1 first." }

Write-Host "==> Ensuring istioctl $IstioVersion..."
New-Item -ItemType Directory -Force -Path $ToolsDir | Out-Null
if (-not (Test-Path $Istioctl)) {
  Write-Host "Downloading $DownloadUrl"
  Invoke-WebRequest -Uri $DownloadUrl -OutFile $ZipPath -UseBasicParsing
  if (Test-Path $IstioHome) { Remove-Item -Recurse -Force $IstioHome }
  Expand-Archive -Path $ZipPath -DestinationPath $ToolsDir -Force
  Remove-Item $ZipPath -Force -ErrorAction SilentlyContinue
}
if (-not (Test-Path $Istioctl)) { throw "istioctl not found at $Istioctl" }

& $Istioctl version --remote=false
$env:Path = "$(Join-Path $IstioHome 'bin');$env:Path"

Write-Host "==> Installing Istio profile=demo..."
& $Istioctl install --set profile=demo -y
if ($LASTEXITCODE -ne 0) { throw "istioctl install failed" }

Write-Host "==> Enabling sidecar injection on ecommerce..."
kubectl label namespace ecommerce istio-injection=enabled --overwrite

Write-Host "==> Restarting app deployments to inject sidecars..."
$deploys = @(
  "api-gateway",
  "catalog-service",
  "inventory-service",
  "orders-service",
  "payments-service"
)
foreach ($d in $deploys) {
  kubectl -n ecommerce rollout restart "deployment/$d" 2>$null
}
foreach ($d in $deploys) {
  kubectl -n ecommerce rollout status "deployment/$d" --timeout=240s
}

Write-Host "==> Installing Kiali + Prometheus addons..."
kubectl apply -f "$AddonBase/prometheus.yaml"
kubectl apply -f "$AddonBase/kiali.yaml"
kubectl apply -f "$AddonBase/grafana.yaml"
kubectl apply -f "$AddonBase/jaeger.yaml"

Write-Host "==> Waiting for Kiali..."
kubectl -n istio-system rollout status deployment/kiali --timeout=180s

Write-Host @"

Done. Istio + Kiali ready.

Generate traffic (another terminal):
  kubectl -n ecommerce port-forward svc/api-gateway 8000:8000
  .\scripts\demo-flow.ps1

Open Kiali graph:
  & '$Istioctl' dashboard kiali

Or port-forward:
  kubectl -n istio-system port-forward svc/kiali 20001:20001
  Then open http://localhost:20001  (namespace: ecommerce -> Graph)
"@
