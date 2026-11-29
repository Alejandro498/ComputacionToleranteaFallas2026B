$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Get-DockerK8sState {
    $text = docker desktop kubernetes status 2>&1 | Out-String
    if ($text -match "State:\s+(\S+)") { return $Matches[1].ToLowerInvariant() }
    return "unknown"
}

$state = Get-DockerK8sState
if ($state -ne "running") {
    Write-Host "El Kubernetes de Docker Desktop esta en '$state'."
    Write-Host "En Docker Desktop abre Kubernetes y pulsa Create cluster."
    Write-Host "Con un nodo basta. Cuando el pie de la ventana deje de decir que Kubernetes esta detenido, ejecuta de nuevo este script."
    exit 1
}

Write-Host "Usando el cluster de Docker Desktop (contexto docker-desktop)"
kubectl config use-context docker-desktop | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "No existe el contexto docker-desktop. Espera a que Create cluster termine y reintenta."
    exit 1
}

Write-Host "Construyendo imagen nodejs-k8s-demo:1.0"
docker build -t nodejs-k8s-demo:1.0 ./app
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Create cluster en modo kind no comparte el almacen viejo de imagenes de Docker.
# El cluster que crea Docker Desktop se llama "desktop".
$clusters = @(kind get clusters 2>$null)
if ($clusters -contains "desktop") {
    Write-Host "Cargando la imagen en el cluster de Docker Desktop"
    kind load docker-image nodejs-k8s-demo:1.0 --name desktop
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

kubectl apply -k ./k8s
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

kubectl -n nodejs-demo rollout status deployment/node-app --timeout=180s
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

kubectl -n nodejs-demo get pods,svc
Write-Host ""
Write-Host "Listo. Abre http://127.0.0.1:30080"
Write-Host "El EXTERNAL-IP del Service es interno de Docker. Desde Windows se entra por 127.0.0.1:30080."
Write-Host "En Docker Desktop, vista Kubernetes, elige el namespace nodejs-demo."
Write-Host "Prueba de balanceo y self-healing: .\scripts\demo.ps1"
