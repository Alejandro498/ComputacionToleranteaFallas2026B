$ErrorActionPreference = "Stop"

kubectl config use-context docker-desktop | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "No hay contexto docker-desktop. Crea el cluster en Docker Desktop (Kubernetes -> Create cluster) y ejecuta .\scripts\up.ps1"
}

$base = "http://127.0.0.1:30080"

Write-Host "Esperando $base/ready"
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        Invoke-WebRequest "$base/ready" -UseBasicParsing -TimeoutSec 3 | Out-Null
        $ready = $true
        break
    } catch {
        Start-Sleep -Seconds 2
    }
}
if (-not $ready) {
    throw "El Service no respondio en $base. Revisa: kubectl -n nodejs-demo get pods,svc"
}

Write-Host ""
Write-Host "Balanceo: el Service reparte cada request entre los pods"
1..8 | ForEach-Object {
    curl.exe -s -H "Connection: close" "$base/"
}

Write-Host ""
Write-Host "Self-healing: se elimina un pod y el Deployment crea otro"
$pod = kubectl -n nodejs-demo get pod -l app=node-app -o jsonpath="{.items[0].metadata.name}"
if (-not $pod) { throw "No hay pods de node-app" }
Write-Host "Borrando $pod"
kubectl -n nodejs-demo delete pod $pod --wait=false | Out-Null
kubectl -n nodejs-demo rollout status deployment/node-app --timeout=120s
kubectl -n nodejs-demo get pods -l app=node-app

Write-Host ""
Write-Host "La app sigue respondiendo:"
curl.exe -s -H "Connection: close" "$base/"
