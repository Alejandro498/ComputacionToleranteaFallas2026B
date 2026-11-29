$ErrorActionPreference = "Stop"
kubectl --context docker-desktop delete namespace nodejs-demo --ignore-not-found
Write-Host "Namespace nodejs-demo eliminado del cluster de Docker Desktop."
Write-Host "El cluster sigue activo. Para apagarlo: Docker Desktop, Kubernetes, Stop."
