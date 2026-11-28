# Chaos demos without Chaos Mesh (works on any cluster with kubectl)
$ErrorActionPreference = "Stop"
$ns = "ecommerce"

Write-Host "=== Chaos Demo 1: Kill an orders-service pod (self-healing) ==="
$pod = kubectl -n $ns get pods -l app=orders-service -o jsonpath="{.items[0].metadata.name}"
Write-Host "Deleting pod $pod ..."
kubectl -n $ns delete pod $pod
Start-Sleep -Seconds 5
kubectl -n $ns get pods -l app=orders-service
Write-Host "Expect a new pod Running shortly (Deployment recreates it)."

Write-Host "`n=== Chaos Demo 2: Inject payment failures via CHAOS API ==="
$Base = $env:GATEWAY_URL
if (-not $Base) { $Base = "http://localhost:8000" }
$login = Invoke-RestMethod -Method Post -Uri "$Base/auth/login" `
  -ContentType "application/json" -Body '{"username":"chaos","password":"demo"}'
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod -Method Post -Uri "$Base/payments/chaos" -Headers $headers `
  -ContentType "application/json" -Body '{"fail_rate":0.5,"delay_ms":500}' | ConvertTo-Json
Write-Host "Payments now fail ~50% with 500ms delay. Create orders and watch status=failed/paid."
Write-Host "Reset with: POST /payments/chaos {`"fail_rate`":0,`"delay_ms`":0}"

Write-Host "`n=== Chaos Demo 3 (optional Chaos Mesh) ==="
Write-Host "kubectl apply -f chaos/pod-kill-orders.yaml"
Write-Host "kubectl apply -f chaos/network-delay-payments.yaml"
Write-Host "kubectl apply -f chaos/cpu-stress-inventory.yaml"
