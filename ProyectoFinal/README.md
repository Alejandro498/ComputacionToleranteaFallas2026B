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

## 6. Cumplimiento del enunciado (desarrollado)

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

Referencia: [`services/api-gateway/Dockerfile`](services/api-gateway/Dockerfile) (el patrón se repite en los demás servicios).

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

#### Balanceador de carga y bases de datos (punto que suele preguntar el profesor)

- Los microservicios de negocio son **stateless** a nivel de pod: se pueden poner varias réplicas detrás del Service sin que “la sesión” viva en un solo contenedor. Ahí el balanceo es natural.
- **PostgreSQL, Redis y RabbitMQ guardan estado.** Si se colocaran varias instancias “iguales” detrás de un balanceador ingenuo, una escritura podría ir al nodo A y la lectura al B → inconsistencias.
- Por eso en este proyecto el balanceo se aplica a **gateway / catalog / inventory / orders / payments**, y las bases/colas quedan como **instancia compartida** (un Deployment de 1 réplica cada uno, alcanzado por un Service estable). Es una decisión de diseño consciente, no un olvido.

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
2. **Construcción:** build de cada imagen Docker.  
3. **Publicación:** push a GitHub Container Registry (GHCR) en pushes a la rama principal (el nombre de imagen se fuerza a **minúsculas**, requisito de GHCR).  
4. **Entrega / verificación:** job de smoke con kind en CI; deploy a AKS manual (`workflow_dispatch`) cuando hay secretos Azure configurados.

Archivo: [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml).

Runs: pestaña **Actions** del repo → workflow **CI/CD**.

Así se evita el ciclo manual “probar en mi máquina → construir a mano → subir imágenes → aplicar YAML” en cada cambio.

### 6.7 Diseño escalable y resiliente

**Escalado**

- Horizontal: más pods (réplicas / HPA según CPU).  
- Vertical: `resources.requests` y `limits` por contenedor en los manifests.

![Horizontal Pod Autoscaler](docs/capturas/07-k8s-hpa.png)

> Si el HPA muestra `cpu: <unknown>`, suele faltar metrics-server en el cluster. Aun así el HPA está definido (min/max réplicas) y las réplicas fijas ya demuestran capacidad de escala horizontal.

**Resiliencia**

- Varias réplicas + PodDisruptionBudget.  
- Probes `liveness` / `readiness`.  
- Retries con backoff y circuit breaker en llamadas HTTP internas.  
- Idempotencia en reserve/payment para no duplicar efectos ante reintentos.  
- Self-healing del Deployment al eliminar pods.  
- Chaos controlado: fallos/delay en payments y experimentos documentados.

![Self-healing: pods de orders recreados](docs/capturas/07-self-healing-orders.png)

Chaos (inyección de fallos en pagos):

```powershell
# Con gateway expuesto en :8000 y token JWT
# POST /payments/chaos  body: {"fail_rate":0.5,"delay_ms":500}
.\chaos\run-chaos-demo.ps1
```

Runbook: [chaos/RUNBOOK.md](chaos/RUNBOOK.md). Manifests opcionales Chaos Mesh: carpeta [`chaos/`](chaos/).

---

## 7. Seguridad

| Mecanismo | Detalle |
|-----------|---------|
| Autenticación | JWT HS256 emitido por el gateway |
| Autorización de borde | Rutas de negocio requieren `Authorization: Bearer …` |
| Secretos | Secret `ecommerce-secrets` (JWT, URL de DB, RabbitMQ, etc.) |
| Cifrado en tránsito (borde) | Ingress TLS con certificado generado en `kind-up` |
| Configuración local | `.env.example` sin secretos reales; `.env` no se versiona |

En un entorno de producción se rotarían secretos, se usaría un emisor de certificados (p. ej. cert-manager) y se reforzaría mTLS entre servicios (Istio lo habilita en perfiles más estrictos). Para el alcance del curso, el borde JWT + TLS + Secrets cubre el requisito de autenticación, autorización y cifrado de comunicaciones con el cliente.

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

## 9. Despliegue opcional en Azure (AKS)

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

Todas las imágenes incrustadas en este README están en [`docs/capturas/`](docs/capturas/). Catálogo breve: [`docs/capturas/README.md`](docs/capturas/README.md).

No usar en material oficial la captura `05-grafana-vacio.png` (es la pantalla “New dashboard” sin paneles; se archivó solo como referencia de un error común).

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

Este proyecto implementa un e-commerce mínimo como **sistema de microservicios tolerante a fallas**: servicios independientes en Docker, orquestados por Kubernetes, comunicados por REST y RabbitMQ, observados con Istio/Prometheus/Grafana/Jaeger, desplegables por CI/CD, con balanceo en la capa de aplicación, estado centralizado en bases/colas, y mecanismos explícitos de recuperación y chaos para validar el diseño.
