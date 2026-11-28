# End-to-end happy path through the API gateway (safe to re-run)
$ErrorActionPreference = "Stop"
$Base = $env:GATEWAY_URL
if (-not $Base) { $Base = "http://localhost:8000" }

Write-Host "Login..."
$login = Invoke-RestMethod -Method Post -Uri "$Base/auth/login" `
  -ContentType "application/json" `
  -Body (@{ username = "demo"; password = "demo" } | ConvertTo-Json)
$token = $login.access_token
$headers = @{ Authorization = "Bearer $token" }

Write-Host "Ensure product exists..."
try {
  Invoke-RestMethod -Method Post -Uri "$Base/catalog/products" `
    -Headers $headers -ContentType "application/json" `
    -Body (@{ sku = "SKU-DEMO-1"; name = "Demo Widget"; price = 19.99; description = "demo" } | ConvertTo-Json) | Out-Null
  Write-Host "Product created."
} catch {
  $resp = $_.Exception.Response
  if ($resp -and [int]$resp.StatusCode -eq 409) {
    Write-Host "Product already exists (ok)."
  } else {
    throw
  }
}

Write-Host "Set stock..."
Invoke-RestMethod -Method Put -Uri "$Base/inventory/stock" `
  -Headers $headers -ContentType "application/json" `
  -Body (@{ sku = "SKU-DEMO-1"; quantity = 100 } | ConvertTo-Json) | Out-Null

Write-Host "Create order..."
$order = Invoke-RestMethod -Method Post -Uri "$Base/orders" `
  -Headers $headers -ContentType "application/json" `
  -Body (@{ sku = "SKU-DEMO-1"; quantity = 2; customer_id = "demo-user" } | ConvertTo-Json)

Write-Host "Order created: $($order.id) status=$($order.status)"
Start-Sleep -Seconds 3

$paid = Invoke-RestMethod -Method Get -Uri "$Base/orders/$($order.id)" -Headers $headers
Write-Host "Order after payment async: id=$($paid.id) status=$($paid.status) total=$($paid.total)"
