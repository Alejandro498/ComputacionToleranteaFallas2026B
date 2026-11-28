# Proyecto Final — E-commerce de Microservicios Tolerante a Fallas

Aplicación de **tienda / pedidos** diseñada como un sistema distribuido de microservicios. El objetivo no es solo “vender productos”, sino demostrar en la práctica los pilares de la **computación tolerante a fallas** y de la arquitectura cloud-native: independencia de servicios, contenedores, orquestación, comunicación síncrona y asíncrona, observabilidad, CI/CD, escalado, recuperación ante fallos y seguridad básica.

**Curso:** Computación Tolerante a Fallas.

**Stack principal**

| Capa | Tecnología |
|------|------------|
| Servicios | Python 3 + FastAPI + Uvicorn |
| Datos | PostgreSQL (catálogo, órdenes, pagos) + Redis (inventario) |
| Mensajería | RabbitMQ (eventos `order.*` / `payment.*`) |
| Contenedores | Docker (una imagen por microservicio) |
| Orquestación | Kubernetes vía **kind** (local) + overlay opcional **AKS** |
| Mesh / UI de tráfico | Istio + Kiali |
| Observabilidad | OpenTelemetry, Prometheus, Grafana, Jaeger |
| Auth | JWT en el API Gateway + Secrets K8s + TLS en Ingress |
| CI/CD | GitHub Actions (test, build, push GHCR, smoke kind, deploy AKS opcional) |
| Chaos | Scripts `kubectl` + `CHAOS_FAIL_RATE` en payments (+ YAML Chaos Mesh opcionales) |

---

## 1. Qué problema resuelve y qué hace

Se modela una tienda mínima pero realista: un cliente autentica, consulta o crea productos, hay stock, se crea una orden y el pago ocurre **en segundo plano**. Eso fuerza a usar:

- llamadas **REST** cuando se necesita respuesta inmediata (precio, reserva de stock);
- **mensajería** cuando el pago puede tardar o fallar sin bloquear al cliente;
- varias réplicas detrás de un balanceador (Service de Kubernetes);
- telemetría para ver qué pasó cuando algo falla.

### Flujo feliz (demo)

1. El cliente hace `POST /auth/login` en el **api-gateway** y obtiene un JWT.
2. Con el token, crea un producto en **catalog** (o reutiliza uno existente).
3. Carga stock en **inventory**.
4. Crea una orden en **orders**:
   - consulta el precio en catalog (REST);
   - reserva unidades en inventory (REST, idempotente);
   - persiste la orden en Postgres con estado `reserved`;
   - publica el evento `order.created` en RabbitMQ.
5. **payments** consume el evento, registra el cobro (idempotente por `order_id`) y publica `payment.completed` o `payment.failed`.
6. **orders** consume el resultado y deja la orden en `paid` o `failed` (si falla, intenta liberar stock).

```mermaid
flowchart LR
  Client --> Gateway
  Gateway --> Catalog
  Gateway --> Inventory
  Gateway --> Orders
  Gateway --> Payments
  Orders -->|REST| Inventory
  Orders -->|REST| Catalog
  Orders -->|order.created| RabbitMQ
  RabbitMQ --> Payments
  Payments -->|payment.completed_or_failed| RabbitMQ
  RabbitMQ --> Orders
  Catalog --> Postgres
  Orders --> Postgres
  Payments --> Postgres
  Inventory --> Redis
```

### Microservicios

| Servicio | Puerto interno | Responsabilidad | Estado / dependencias |
|----------|----------------|-----------------|------------------------|
| `api-gateway` | 8000 | Único punto de entrada público: JWT, rate-limit, proxy a los demás | Sin base propia |
| `catalog-service` | 8001 | Alta y consulta de productos por SKU | PostgreSQL |
| `inventory-service` | 8002 | Stock, `reserve` / `release` con clave de idempotencia | Redis |
| `orders-service` | 8003 | Ciclo de vida de la orden; orquesta catalog + inventory; publica/consume eventos | PostgreSQL + RabbitMQ |
| `payments-service` | 8004 | Cobro asíncrono; endpoint `/chaos` para fallos inyectados | PostgreSQL + RabbitMQ |

**Login demo:** cualquier `username` no vacío + password `demo`.

Evidencia del flujo de punta a punta:

![Demo flow: orden reserved luego paid](docs/capturas/04-demo-flow-paid.png)

Contrato HTTP del gateway (OpenAPI / Swagger):

![Swagger del API Gateway](docs/capturas/01-swagger-gateway.png)

Endpoints útiles del gateway (todos los de negocio van autenticados salvo login/health):

| Método | Ruta | Descripción |
|--------|------|-------------|
| `POST` | `/auth/login` | Emite JWT |
| `GET` | `/auth/me` | Datos del token |
| `*` | `/catalog/...` | Proxy a catalog-service |
| `*` | `/inventory/...` | Proxy a inventory-service |
| `GET/POST` | `/orders` | Listar / crear órdenes |
| `GET` | `/orders/{id}` | Detalle de orden |
| `*` | `/payments/...` | Proxy a payments (incl. `/chaos`) |
| `GET` | `/health`, `/ready`, `/metrics` | Salud y métricas Prometheus |

Detalle de eventos RabbitMQ: [docs/events.md](docs/events.md).

---

## 2. Requisitos previos

| Herramienta | Obligatoria | Para qué |
|-------------|-------------|----------|
| Docker Desktop (engine + Compose) | Sí | Construir imágenes y correr kind |
| kind | Sí (ruta K8s) | Cluster Kubernetes local |
| kubectl | Sí | Operar el cluster |
| OpenSSL | Sí para `kind-up` | Certificado TLS del Ingress |
| Python 3.10–3.12 | Opcional | Tests unitarios locales |
| GitHub | Opcional | Pipeline CI/CD |
| Azure CLI + AKS | Opcional | Demo cloud |

### Instalación típica (Windows)

```powershell
winget install Docker.DockerDesktop
winget install Kubernetes.kubectl
winget install Kubernetes.kind
```

Abre Docker Desktop y espera a que quede en estado *Running*.

Si `openssl` no se reconoce en PowerShell (muy común), añade Git al PATH de la sesión:

```powershell
$env:Path += ";C:\Program Files\Git\usr\bin"
openssl version
```

Memoria recomendada para Docker Desktop con kind + Istio: **al menos 8 GB** asignados a Docker.

---

## 3. Cómo correr el proyecto

La ruta principal del proyecto (la que demuestra orquestación, balanceo, self-healing e Istio) es **Kubernetes con kind**.

### 3.1 Levantar cluster + aplicación

```powershell
cd C:\Users\brizi\Desktop\ComputacionToleranteaFallas2026B\ProyectoFinal
.\scripts\kind-up.ps1
```

Qué hace el script, en orden:

1. Crea el cluster kind `ecommerce-ft` si no existe (configuración en `k8s/overlays/kind/kind-config.yaml`).
2. Instala el Ingress Controller NGINX para kind.
3. Genera un certificado TLS auto-firmado y el Secret `gateway-tls`.
4. Construye las cinco imágenes Docker y las carga en el nodo de kind.
5. Aplica el overlay `k8s/overlays/kind` (Deployments, Services, HPA, PDB, observabilidad base, Ingress).
6. Espera a que Postgres, Redis, RabbitMQ y los microservicios queden listos.

La primera ejecución puede tardar **10–20 minutos** (descargas + build). Las siguientes son más rápidas por caché de Docker.

### 3.2 Instalar Istio + Kiali (recomendado)

```powershell
.\scripts\istio-up.ps1
```

Esto descarga `istioctl` bajo `tools/` (ignorado por git), instala el perfil **demo**, etiqueta el namespace `ecommerce` con `istio-injection=enabled`, reinicia los deployments de negocio para inyectar el sidecar Envoy e instala addons (Kiali, Prometheus/Grafana de Istio, etc.).

Tras esto, los pods de negocio suelen verse como **`2/2 Ready`** (contenedor de la app + `istio-proxy`).

### 3.3 Probar el flujo de negocio

Deja el port-forward abierto en una terminal:

```powershell
kubectl -n ecommerce port-forward svc/api-gateway 8000:8000
```

En otra:

```powershell
.\scripts\demo-flow.ps1
```

El script es **reentrante**: si el producto `SKU-DEMO-1` ya existe, continúa; crea una orden nueva y espera el pago asíncrono.

También puedes explorar la API en http://localhost:8000/docs (botón *Authorize* con el Bearer token del login).

### 3.4 Abrir herramientas de observabilidad

Cada UI necesita su propio `port-forward` (una terminal por servicio, o varias pestañas):

| Herramienta | Comando | URL |
|-------------|---------|-----|
| Kiali | `kubectl -n istio-system port-forward svc/kiali 20001:20001` | http://localhost:20001 |
| Grafana (Istio) | `kubectl -n istio-system port-forward svc/grafana 3001:3000` | http://localhost:3001 |
| Prometheus (app) | `kubectl -n ecommerce port-forward svc/prometheus 9090:9090` | http://localhost:9090/targets |
| Jaeger | `kubectl -n ecommerce port-forward svc/jaeger 16686:16686` | http://localhost:16686 |

Antes de mirar Kiali/Grafana, conviene generar tráfico con `demo-flow.ps1` para que el grafo y las series no salgan vacías.

### 3.5 Comandos útiles de operación

```powershell
kubectl -n ecommerce get pods
kubectl -n ecommerce get svc
kubectl -n ecommerce get hpa
kubectl -n ecommerce get pdb
kubectl -n ecommerce logs -l app=orders-service --tail=50
```

Self-healing (Kubernetes recrea los pods):

```powershell
kubectl -n ecommerce delete pod -l app=orders-service
kubectl -n ecommerce get pods -l app=orders-service
```

### 3.6 Apagar el entorno

```powershell
kind delete cluster --name ecommerce-ft
```

Eso elimina el cluster local y libera recursos de Docker. Las imágenes `ecommerce/*` pueden quedar en Docker Desktop (ocupan disco pero aceleran el próximo build).

---

## 4. Alternativa: Docker Compose (sin Kubernetes)

Sirve para validar el flujo de negocio **sin** orquestador. **No** demuestra HPA, self-healing de pods ni Services de K8s; por eso la demostración completa del enunciado se hace con kind.

```powershell
cd ProyectoFinal
copy .env.example .env
docker compose up --build -d
.\scripts\demo-flow.ps1
```

UIs en Compose (puertos publicados en el host): gateway `8000`, Jaeger `16686`, Prometheus `9090`, Grafana `3000`, RabbitMQ management `15672`.

Apagado:

```powershell
docker compose down
```

**Importante:** no mezclar Compose y kind usando los mismos puertos del host al mismo tiempo. Si vas a usar kind, apaga Compose antes.

---

## 5. Estructura del repositorio

```
ProyectoFinal/
  README.md                 # Este documento
  docker-compose.yml        # Smoke multi-servicio sin K8s
  .env.example              # Variables de ejemplo (sin secretos reales)
  services/
    api-gateway/            # Entrada + auth + proxy
    catalog-service/
    inventory-service/
    orders-service/
    payments-service/
  shared/                   # Librería común: auth, events, otel, resilience, schemas
  k8s/
    base/                   # Manifests comunes (apps, infra, ingress, obs)
    overlays/kind/          # imagePullPolicy Never + config kind
    overlays/aks/           # Imágenes GHCR + App Insights (opcional)
  observability/            # Configs usadas por Compose (OTel, Prometheus, Grafana)
  chaos/                    # Experimentos y runbook
  scripts/                  # kind-up, istio-up, demo-flow, load images
  docs/
    events.md               # Contrato de mensajería
    capturas/               # Evidencias visuales
  tests/                    # Unit tests (auth, schemas, circuit breaker)
```

El workflow de CI/CD vive en la **raíz del repositorio del curso**: [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml).

Código compartido relevante:

- [`shared/auth.py`](shared/auth.py) — JWT  
- [`shared/events.py`](shared/events.py) — bus RabbitMQ  
- [`shared/resilience.py`](shared/resilience.py) — retries + circuit breaker  
- [`shared/otel.py`](shared/otel.py) — instrumentación OpenTelemetry  

---

## 6. Cumplimiento del enunciado (todos los pasos clave)

Checklist alineado al enunciado del curso:

| # | Paso del enunciado | ¿Cubierto? | Evidencia principal |
|---|--------------------|------------|---------------------|
| 1 | División en servicios independientes | Sí | `services/*`, Swagger, Deployments |
| 2 | Contenerización con Docker | Sí | Dockerfiles + imágenes `ecommerce/*` |
| 3 | Orquestación con Kubernetes | Sí | kind, Services, HPA, self-healing |
| 4 | Comunicación entre microservicios | Sí | REST + RabbitMQ + grafo Kiali |
| 5 | Monitorización y observabilidad | Sí | Istio/Kiali, Prometheus, Grafana, Jaeger (+ overlay Azure) |
| 6 | Automatización CI/CD | Sí | GitHub Actions run #3 Success |
| 7 | Diseño escalable y resiliente | Sí | Réplicas, HPA, probes, retries, PDB |
| 8 | AuthN / AuthZ / cifrado | Sí | JWT gateway, Secrets, TLS Ingress (+ sidecars Istio) |
| 9 | Chaos Engineering | Sí | `CHAOS_FAIL_RATE`, script chaos, kill pod / self-healing |

### 6.1 División en servicios independientes

La aplicación **no** es un monolito: cada microservicio:

- tiene su propio código y proceso HTTP;
- se empaqueta en su propia imagen;
- se despliega como su propio Deployment;
- puede fallar o reiniciarse sin tumbar necesariamente a todos los demás (desacoplamiento + mensajería).

Las interfaces están definidas de dos formas:

1. **HTTP/REST** documentado automáticamente por FastAPI (Swagger).  
2. **Eventos** documentados en [docs/events.md](docs/events.md) (`order.created`, `payment.completed`, `payment.failed`).

![Deployments y pods en el namespace ecommerce](docs/capturas/01-k8s-deploy-pods.png)

### 6.2 Contenerización con Docker

Cada servicio incluye un `Dockerfile` multi-stage: etapa de instalación de dependencias y etapa final mínima con el código. El contexto de build es la raíz de `ProyectoFinal` para poder copiar `shared/` dentro de la imagen. Así el contenedor es **autónomo**: runtime Python, librerías y aplicación.

Las imágenes se etiquetan como `ecommerce/<servicio>:latest`, se listan en Docker Desktop y se cargan al nodo de kind para no depender de un registry externo en la demo local.

![Imágenes Docker de los cinco microservicios](docs/capturas/02-docker-images-desktop.png)

Cada microservicio tiene su propio `Dockerfile` multi-stage (código + dependencias + healthcheck + comando de arranque). Ejemplo real de [`services/api-gateway/Dockerfile`](services/api-gateway/Dockerfile):

```dockerfile
FROM python:3.12-slim AS builder
WORKDIR /build
COPY shared/requirements.txt /build/shared/requirements.txt
RUN pip install --no-cache-dir --prefix=/install -r /build/shared/requirements.txt

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app
COPY --from=builder /install /usr/local
COPY shared /app/shared
COPY services/api-gateway /app/services/api-gateway
WORKDIR /app/services/api-gateway
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

El mismo patrón se repite en `catalog-service`, `inventory-service`, `orders-service` y `payments-service` (solo cambian carpeta y puerto).

### 6.3 Orquestación con Kubernetes

Se usa **kind** (Kubernetes IN Docker): un cluster real de Kubernetes que corre sobre Docker Desktop. Eso permite demostrar los mismos conceptos que en un cluster de nube, sin costo de AKS.

| Capacidad del enunciado | Cómo se implementa aquí |
|-------------------------|-------------------------|
| Despliegue | `kubectl apply -k k8s/overlays/kind` → Deployments |
| Escalado | Réplicas fijas ≥ 2 + **HPA** en orders e inventory |
| Balanceo de carga | **Service** ClusterIP: Kubernetes reparte el tráfico entre pods listos |
| Recuperación ante fallos | Contenedor/pod caído → el controlador del Deployment crea otro; probes evitan enviar tráfico a instancias no listas |

![Pods de negocio con sidecar Istio (Ready 2/2)](docs/capturas/03-k8s-pods-istio-2of2.png)

![Services: punto de balanceo interno](docs/capturas/03-k8s-services.png)

#### Balanceador de carga y bases de datos (importante para la defensa oral)

El enunciado pide balanceo de carga en la orquestación. En este diseño:

| Capa | ¿Se balancea con varias réplicas? | Motivo |
|------|-----------------------------------|--------|
| `api-gateway`, `catalog`, `inventory`, `orders`, `payments` | **Sí** (Service K8s + 2+ pods) | Son **stateless**: cualquier réplica puede atender la request |
| `postgres`, `redis`, `rabbitmq` | **No** como si fueran APIs clonadas | Tienen **estado**: si un LB reparte escrituras/lecturas entre nodos “iguales” sin replicación coordinada, aparecen inconsistencias |

En resumen para el profesor: *“Balanceamos los microservicios; las bases y la cola quedan centralizadas (una instancia estable detrás de su Service) precisamente para no romper consistencia.”*

Evidencia: varias réplicas en [`03-k8s-pods-istio-2of2.png`](docs/capturas/03-k8s-pods-istio-2of2.png) y Services en [`03-k8s-services.png`](docs/capturas/03-k8s-services.png); infra en 1 réplica en los manifests de [`k8s/base/infra.yaml`](k8s/base/infra.yaml).

### 6.4 Comunicación entre microservicios

**Síncrona (REST / HTTP):**

- Cliente → api-gateway → microservicio.  
- orders → catalog (precio) e inventory (reserva/liberación), con timeouts, retries y circuit breaker.

**Asíncrona (RabbitMQ, exchange topic `ecommerce`):**

- Desacopla el cobro del alta de la orden.  
- Permite reintentos y procesamiento idempotente en payments.  
- orders reacciona a `payment.*` para cerrar el ciclo.

![Grafo de llamadas en Kiali (Istio)](docs/capturas/04-kiali-graph.png)

### 6.5 Monitorización y observabilidad

El enunciado menciona herramientas como **Istio** o **Azure Monitor**. Aquí se cubre de forma práctica:

| Capacidad | Herramienta | Qué se observa |
|-----------|-------------|----------------|
| Topología y salud del mesh | **Istio + Kiali** | Quién llama a quién, éxito/error |
| Métricas | **Prometheus** (+ dashboards Grafana) | Scrapes, series temporales, dashboards Istio |
| Trazas | **OpenTelemetry → Jaeger** | Spans por request en gateway/orders/… |
| Cloud (opcional) | Overlay AKS + Application Insights | Misma idea fuera de kind |

Los microservicios instrumentan FastAPI/httpx cuando `OTEL_ENABLED=true` y exportan al collector OTLP.

![Targets de Prometheus en estado UP](docs/capturas/05-prometheus-targets.png)

![Dashboard Istio Mesh en Grafana](docs/capturas/05-grafana-istio-mesh.png)

![Dashboard Istio Workload (api-gateway)](docs/capturas/05-grafana-istio-workload-gateway.png)

![Dashboard Istio Control Plane](docs/capturas/05-grafana-istio-control-plane.png)

![Trazas Jaeger — api-gateway](docs/capturas/05-jaeger-api-gateway.png)

![Trazas Jaeger — orders-service](docs/capturas/05-jaeger-orders.png)

![Aplicaciones en Kiali](docs/capturas/05-kiali-applications.png)

Sobre el aviso **Missing Sidecar** en postgres, redis, rabbitmq o componentes de monitoreo: es esperado. La inyección de sidecar se aplicó a los microservicios de negocio. Las bases no requieren Envoy para que el mesh aporte valor en la demo; forzar sidecar en todo aumenta ruido y consumo de recursos.

### 6.6 Automatización CI/CD

El pipeline en GitHub Actions automatiza:

1. **Integración continua:** instalar dependencias y correr `pytest`.  
2. **Construcción:** build de cada imagen Docker (Buildx + caché).  
3. **Publicación:** push a GitHub Container Registry (GHCR); el owner se normaliza a **minúsculas** (requisito de GHCR).  
4. **Entrega / verificación:** job `deploy-kind-smoke` levanta kind, carga imágenes y comprueba el rollout del gateway; deploy a AKS opcional con `workflow_dispatch`.

Archivo: [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml).  
Runs en: pestaña **Actions** → workflow **CI/CD**.

![Lista de runs CI/CD — run #3 Success](docs/capturas/06-cicd-success-list.png)

![Detalle run #3: test, build-and-push (5 servicios) y kind-smoke en verde](docs/capturas/06-cicd-run3-all-green.png)

### 6.7 Diseño escalable y resiliente

**Escalado**

- Horizontal: más pods (réplicas / HPA según CPU).  
- Vertical: `resources.requests` y `limits` por contenedor en los manifests.

![Horizontal Pod Autoscaler](docs/capturas/07-k8s-hpa.png)

> Si el HPA muestra `cpu: <unknown>`, suele faltar metrics-server en el cluster. Aun así el HPA está definido (min/max réplicas) y las réplicas fijas ya demuestran capacidad de escala horizontal.

**Resiliencia (disponibilidad ante fallos)**

- Varias réplicas + PodDisruptionBudget.  
- Probes `liveness` / `readiness`.  
- Retries con backoff y circuit breaker en llamadas HTTP internas (`shared/resilience.py`).  
- Idempotencia en reserve/payment para no duplicar efectos ante reintentos.  
- Self-healing del Deployment al eliminar pods.

![Self-healing: pods de orders recreados](docs/capturas/07-self-healing-orders.png)

### 6.8 Autenticación, autorización y cifrado

Requisito del enunciado: proteger comunicaciones con clientes y entre componentes.

| Mecanismo | Implementación |
|-----------|----------------|
| Autenticación (cliente) | `POST /auth/login` emite **JWT** (HS256) |
| Autorización (borde) | Rutas de negocio del gateway exigen `Authorization: Bearer …` |
| Secretos | Secret K8s `ecommerce-secrets` (JWT, DB, RabbitMQ) |
| Cifrado cliente ↔ cluster | **TLS** en Ingress (`gateway-tls`, generado por `kind-up`) |
| Tráfico en el mesh | Sidecars **Istio/Envoy** en los microservicios de negocio (base para mTLS del mesh) |
| Config local | `.env.example` sin secretos; `.env` no versionado |

Evidencia práctica: Swagger con candados en rutas protegidas ([`01-swagger-gateway.png`](docs/capturas/01-swagger-gateway.png)) y pods `2/2` con proxy Istio.

> Alcance del curso: auth fuerte en el **borde** (JWT + TLS). Los servicios internos confían en la red del cluster/mesh. En producción se activaría mTLS estricto Istio y rotación de secretos (cert-manager, etc.).

### 6.9 Chaos Engineering

Se inyectan fallos **a propósito** para comprobar resistencia y recuperación (ingeniería del caos):

| Experimento | Cómo | Qué se espera | Evidencia |
|-------------|------|---------------|-----------|
| Kill de pods | `kubectl -n ecommerce delete pod -l app=orders-service` | Kubernetes crea pods nuevos (self-healing) | [`07-self-healing-orders.png`](docs/capturas/07-self-healing-orders.png) |
| Fallo de pagos | `POST /payments/chaos` con `fail_rate` / `delay_ms` | Parte de órdenes en `failed`, resto `paid`; stock liberable | Script + API (ver abajo) |
| Script guiado | [`chaos/run-chaos-demo.ps1`](chaos/run-chaos-demo.ps1) | Misma demo en un solo flujo | Código en repo |
| Chaos Mesh (opcional) | YAML en [`chaos/`](chaos/) | Latencia de red, CPU stress, pod-kill programado | [`chaos/RUNBOOK.md`](chaos/RUNBOOK.md) |

#### Cómo reproducir el chaos de pagos (y sacar captura)

Con el gateway expuesto (`port-forward` a `:8000`):

```powershell
# 1) Login
$login = Invoke-RestMethod http://localhost:8000/auth/login -Method Post `
  -ContentType application/json -Body '{"username":"chaos","password":"demo"}'
$h = @{ Authorization = "Bearer $($login.access_token)" }

# 2) Activar ~50% de fallos + delay
Invoke-RestMethod http://localhost:8000/payments/chaos -Method Post -Headers $h `
  -ContentType application/json -Body '{"fail_rate":0.5,"delay_ms":500}'

# 3) Crear varias órdenes (o .\scripts\demo-flow.ps1 varias veces)
# 4) Consultar GET /orders/{id} — ver status paid vs failed

# 5) Reset
Invoke-RestMethod http://localhost:8000/payments/chaos -Method Post -Headers $h `
  -ContentType application/json -Body '{"fail_rate":0,"delay_ms":0}'
```

También: `.\chaos\run-chaos-demo.ps1`.

---

## 7. ¿Falta implementar o capturar algo?

**Para el enunciado: no.** Los nueve pasos están implementados y documentados (sección 6 + capturas).

| Tema | Estado |
|------|--------|
| Servicios, Docker, K8s, comunicación, observabilidad, CI/CD, escala/resiliencia, auth, chaos | Cubierto |
| Capturas CI/CD (run #3 Success) | En `docs/capturas/06-*` |
| Dockerfile (texto + imágenes Docker) | En §6.2 |
| Balanceo vs bases de datos | Explicado en §6.3 |
| Chaos (kill pod + API `/payments/chaos`) | En §6.9 + self-healing |

**Plus opcionales** (no bloquean la entrega): captura de pantalla del chaos de pagos (`fail_rate` + orden `failed`); demo AKS/Azure Monitor en vivo; PeerAuthentication mTLS estricto en Istio.

**Frase útil en la defensa:** ver §6.3 (*balanceamos microservicios; no clonamos la base detrás de un LB ingenuo*).

---


## 8. Tests

Pruebas unitarias ligeras sobre piezas críticas compartidas (token JWT, validación de schemas, apertura del circuit breaker):

```powershell
cd ProyectoFinal
py -3.10 -m venv .venv
.\.venv\Scripts\pip install -r shared/requirements.txt
.\.venv\Scripts\pytest
```

Los mismos tests se ejecutan en el job `test` del workflow de CI.

---

## 9. Despliegue opcional en Azure (AKS / Azure Monitor)

El overlay [`k8s/overlays/aks`](k8s/overlays/aks) adapta imágenes a GHCR y deja placeholders para Application Insights / Azure Monitor.

Pasos conceptuales:

1. Crear grupo de recursos y cluster AKS.  
2. Publicar imágenes (CI o `docker push`).  
3. Sustituir `OWNER` / tags en el kustomization del overlay.  
4. Cargar connection string de App Insights en el Secret/ConfigMap del overlay.  
5. `kubectl apply -k k8s/overlays/aks`.

**Teardown** (importante para no generar costos):

```powershell
az aks delete -g <resource-group> -n <cluster-name> --yes
az group delete -n <resource-group> --yes --no-wait
```

---

## 10. Capturas y evidencias

Todas las imágenes del README están en [`docs/capturas/`](docs/capturas/). Índice: [`docs/capturas/README.md`](docs/capturas/README.md).

| Prefijo | Punto del enunciado |
|---------|---------------------|
| `01-*` | Servicios / API |
| `02-*` | Docker |
| `03-*` | Kubernetes |
| `04-*` | Comunicación / flujo |
| `05-*` | Observabilidad (Istio, Prometheus, Grafana, Jaeger) |
| `06-*` | CI/CD |
| `07-*` | Escalado / resiliencia / self-healing |

No usar en material oficial: `05-grafana-vacio.png`, `06-cicd-run2-partial.png` (fallos intermedios ya superados).

---

## 11. Solución de problemas frecuentes

| Síntoma | Causa habitual | Qué hacer |
|---------|----------------|-----------|
| `kind` / `kubectl` / `openssl` no se reconoce | PATH o terminal vieja | Cerrar/abrir PowerShell; añadir Git `usr\bin` |
| `kind get clusters` rompía el script antiguo | stderr con “No kind clusters found” | Usar el `kind-up.ps1` actual; o crear el cluster a mano una vez |
| Orden falla con “All connection attempts failed” | orders/RabbitMQ aún no Ready | `kubectl get pods`; esperar; reiniciar orders si hace falta |
| RabbitMQ en `0/1` con app ya arriba | Probe antiguo | Manifest actual usa TCP `:5672`; reaplicar overlay |
| Grafana “vacío” | Estás en New dashboard o en el Grafana de `ecommerce` sin paneles | Usar Grafana de **istio-system** en puerto **3001** |
| Kiali sin líneas | Sin tráfico reciente | Ejecutar `demo-flow.ps1` y filtrar namespace `ecommerce` |
| HPA `cpu: <unknown>` | Sin metrics-server | Opcional instalar metrics-server; las réplicas fijas siguen demostrando HA |
| Istio consume mucha RAM | Perfil demo + muchos sidecars | Subir memoria a Docker Desktop; apagar cluster cuando no se use |

---

## Resumen

El proyecto cubre **todos** los pasos clave del enunciado: microservicios independientes en Docker, orquestados con Kubernetes (despliegue, escala, balanceo, recuperación), comunicación REST + mensajería, observabilidad con Istio/Prometheus/Grafana/Jaeger, CI/CD en GitHub Actions, diseño escalable/resiliente, autenticación JWT + TLS, e ingeniería del caos para probar la recuperación. Es un e-commerce mínimo pensado para demostrar computación tolerante a fallas de forma mantenible y evolutiva.
