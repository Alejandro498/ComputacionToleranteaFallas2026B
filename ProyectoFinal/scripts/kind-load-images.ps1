$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$services = @(
  "api-gateway",
  "catalog-service",
  "inventory-service",
  "orders-service",
  "payments-service"
)

foreach ($svc in $services) {
  $image = "ecommerce/${svc}:latest"
  Write-Host "Building $image ..."
  docker build -t $image -f "services/$svc/Dockerfile" .
  Write-Host "Loading $image into kind ..."
  kind load docker-image $image --name ecommerce-ft
}

Write-Host "Building ecommerce/frontend:latest ..."
docker build -t ecommerce/frontend:latest frontend
Write-Host "Loading ecommerce/frontend:latest into kind ..."
kind load docker-image ecommerce/frontend:latest --name ecommerce-ft

Write-Host "All images loaded."
