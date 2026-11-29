# ¿Qué es Kubernetes?

Kubernetes es un **orquestador de contenedores**. Tú describes el estado que quieres (cuántas copias de la app, en qué puerto, con qué configuración) en archivos YAML, y el cluster se encarga de llegar a ese estado y de mantenerlo.

Eso cambia el estilo de despliegue:

| Estilo | Qué haces tú | Qué pasa si un proceso muere |
|--------|----------------|------------------------------|
| Imperativo | Entras al servidor y ejecutas los pasos (`docker run`, reinicias a mano) | Hay que volver a entrar y repararlo |
| Declarativo | Entregas el estado deseado (`kubectl apply`) | El Deployment crea otro Pod para reemplazarlo |

Un cluster tiene dos tipos de máquinas:

- **Control plane** (a veces llamado master): API server, `etcd`, scheduler y controllers. Decide qué corre y dónde. En EKS, AKS o DigitalOcean Kubernetes el proveedor administra este plano.
- **Nodos de trabajo (workers):** ahí corren los contenedores. En cada nodo hay un `kubelet`, un runtime (containerd) y `kube-proxy`.

La unidad mínima no es el contenedor suelto, sino el **Pod**: uno o más contenedores que comparten red y se programan juntos. Un **Deployment** mantiene un **ReplicaSet**, y ese ReplicaSet mantiene el número de Pods que pediste.

## Para qué sirve en tolerancia a fallas

La aplicación sigue atendiendo aunque se caiga un proceso, un nodo o una zona.

### Escalabilidad

Escalar en horizontal es agregar Pods, no agrandar una sola máquina. Este lab arranca con **3 réplicas**. El **HorizontalPodAutoscaler** puede subir hasta 6 si la CPU media pasa de 70 % (hace falta metrics-server; sin él las 3 réplicas fijas siguen activas).

### Alta disponibilidad

- Si un contenedor muere, el Deployment crea otro (self-healing).
- El **Service** solo manda tráfico a Pods que pasan el **readiness probe**.
- El **liveness probe** reinicia el contenedor si el proceso deja de responder.
- El **PodDisruptionBudget** exige al menos 2 Pods disponibles durante un drenado voluntario de nodo (actualizaciones, mantenimiento).
- La anti-afinidad prefiere no juntar todas las réplicas en el mismo nodo cuando hay más de uno.

### Recuperación ante desastres

Esta app es **sin estado**: el saludo y el hostname viven en memoria del proceso. Perder un Pod no pierde datos de negocio. El estado deseado está en Git (`k8s/`), así que el cluster se puede volver a crear con `kubectl apply -k`.

Una base de datos no se escala así. Cada réplica tendría su propio disco y datos distintos. En producción el estado va a un volumen, a un servicio administrado (RDS, por ejemplo) y a copias de seguridad. En AWS/EKS la tolerancia a la caída de un datacenter se consigue con nodos en varias **zonas de disponibilidad** y con `topologySpreadConstraints` para no concentrar los Pods en una sola zona.

### Taints y tolerations

- Un **taint** se pone en el nodo y repele Pods. El efecto `NoSchedule` impide que lleguen Pods nuevos sin permiso.
- Una **toleration** se pone en el Pod y le permite (no lo obliga) programarse en nodos con ese taint.
- Sirve para reservar nodos: bases de datos, GPU, o un pool de máquinas grandes en EKS.

El Deployment de este lab tolera `dedicated=web:NoSchedule`. En un cluster de un solo nodo **no** apliques ese taint: el resto de Pods del sistema no podrían reprogramarse.

```powershell
# Solo si hay al menos dos workers. Sustituye el nombre del nodo.
kubectl taint nodes <nodo-web> dedicated=web:NoSchedule

# Quitar el taint
kubectl taint nodes <nodo-web> dedicated=web:NoSchedule-
```

Para *atraer* los Pods a ese nodo (la toleration solo abre la puerta) se usa afinidad de nodo, por ejemplo una etiqueta `workload=web`.

## El ejemplo

1. Una app Express que responde `Hola desde <hostname>`.
2. Un `Dockerfile` sobre `node:20-alpine`.
3. Un Deployment de 3 réplicas.
4. Un Service `LoadBalancer` que reparte las peticiones. Docker Desktop lo publica en el puerto 30080.
5. Borrar un Pod y ver que aparece otro.

Los manifiestos incluyen ConfigMap, probes, HPA, PDB, anti-afinidad, spread por zona y tolerations. La configuración del saludo (`APP_MESSAGE`) no va horneada en la imagen: vive en un ConfigMap. Las credenciales, si las hubiera, irían en un Secret y tampoco dentro de la imagen.

```mermaid
flowchart LR
  Cliente["Navegador :30080"] --> Svc["Service node-app"]
  Svc --> P1["Pod"]
  Svc --> P2["Pod"]
  Svc --> P3["Pod"]
  CM["ConfigMap APP_MESSAGE"] -.-> P1
  CM -.-> P2
  CM -.-> P3
```

## Requisitos

Docker Desktop en ejecución, con el cluster de la vista **Kubernetes** (el botón **Create cluster**). `kubectl` entra por el contexto `docker-desktop`.

En esa ventana:

1. Kubernetes, en la barra izquierda.
2. **Create cluster**. Un nodo basta.
3. Espera a que el cluster quede en marcha. `docker desktop kubernetes status` debe decir `State: running`.

```powershell
winget install Docker.DockerDesktop
winget install Kubernetes.kubectl
```

## Cómo levantarlo

Desde esta carpeta (`Kubernetes`):

```powershell
.\scripts\up.ps1
```

El script construye la imagen, cambia `kubectl` al contexto `docker-desktop` y aplica los manifiestos. No usa el cluster `kind-ecommerce-ft` del proyecto final.

Abre la URL que imprime el script (en Docker Desktop suele ser http://127.0.0.1:30080). Cada recarga puede mostrar un hostname distinto: son Pods distintos detrás del mismo Service. En la vista Kubernetes de Docker Desktop, elige el namespace `nodejs-demo` para ver los Pods y el Service.

Demostración de balanceo y self-healing:

```powershell
.\scripts\demo.ps1
```

Quitar la app y dejar el cluster de Docker Desktop encendido:

```powershell
.\scripts\down.ps1
```

Para apagar el cluster: en la misma vista de Docker Desktop, **Stop**.

## Capturas

Están en `docs/capturas/`. El cluster es el de Docker Desktop: tipo kind, un nodo, Kubernetes 1.36.1, namespace `nodejs-demo`.

El Deployment `node-app` queda Available con 3/3 pods en Running. El nodo `desktop-control-plane` está Ready y el Service escucha en el puerto 30080.

![Kubernetes en Docker Desktop: deployment, pods, nodo y service](docs/capturas/01-docker-desktop-kubernetes.png)

La imagen local es `nodejs-k8s-demo:1.0`. Las capas siguen el Dockerfile: base `node:20-alpine`, `npm ci`, copia de `index.js`, `EXPOSE 3000` y `CMD node index.js`.

![Capas de la imagen nodejs-k8s-demo:1.0](docs/capturas/02-docker-imagen.png)

`kubectl` muestra el mismo estado: ReplicaSet con 3 pods, Service LoadBalancer, HPA de 3 a 6 réplicas y PodDisruptionBudget con mínimo 2.

![kubectl get deploy, rs, pods, svc, hpa y pdb](docs/capturas/03-kubectl-recursos.png)

http://127.0.0.1:30080 responde con el hostname del pod que atendió. `/health` es el probe de vida.

![Respuesta de la app: Hola desde el hostname del pod](docs/capturas/04-navegador-hola.png)

![Probe /health en el navegador](docs/capturas/04-navegador-health.png)

`.\scripts\demo.ps1` pega varias veces y cae en pods distintos. Después borra uno: pasa a Terminating y el Deployment deja otro en Running. La app sigue respondiendo.

![Balanceo entre pods y self-healing](docs/capturas/05-demo-balanceo-selfhealing.png)

## Qué mirar en el cluster

```powershell
kubectl -n nodejs-demo get deploy,rs,pods,svc,hpa,pdb
kubectl -n nodejs-demo describe pod -l app=node-app
```

| Recurso | Papel |
|---------|--------|
| `Deployment/node-app` | Mantiene 3 Pods y hace rolling update |
| `ReplicaSet` | Lo crea el Deployment; es el que posee los Pods |
| `Pod` | Corre el contenedor `nodejs-k8s-demo:1.0` |
| `Service/node-app` | Balanceo hacia los Pods listos. LoadBalancer en el puerto 30080, contenedor en el 3000 |
| `ConfigMap/node-app-config` | Variable `APP_MESSAGE` |
| `HorizontalPodAutoscaler` | Entre 3 y 6 réplicas según CPU |
| `PodDisruptionBudget` | Durante mantenimiento voluntario deja al menos 2 Pods |

### Cambiar el saludo sin reconstruir la imagen

```powershell
kubectl -n nodejs-demo patch configmap node-app-config --type merge -p "{\"data\":{\"app-message\":\"Hola de nuevo\"}}"
kubectl -n nodejs-demo rollout restart deployment/node-app
```

Un ConfigMap montado como variable de entorno no se recarga solo: hay que reiniciar los Pods. Kubernetes los reemplaza de uno en uno (rolling update).

### Escalar a mano

```powershell
kubectl -n nodejs-demo scale deployment/node-app --replicas=5
```

Si el HPA está activo puede volver a ajustar el número según la métrica. Para esta demo bastan las 3 réplicas iniciales.

### HPA con metrics-server

Sin metrics-server, `kubectl get hpa` muestra la CPU como `<unknown>`. El Deployment igual conserva sus réplicas. Para activar el autoscaling en el cluster de Docker Desktop:

```powershell
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json -p "[{\"op\":\"add\",\"path\":\"/spec/template/spec/containers/0/args/-\",\"value\":\"--kubelet-insecure-tls\"}]"
```

Docker Desktop a menudo ya trae metrics-server.

## Secretos

No se suben contraseñas a la imagen ni al registry. Si la app necesitara una clave, se declararía aparte y se inyectaría al arrancar:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: node-app-secret
  namespace: nodejs-demo
type: Opaque
stringData:
  api-key: cambia-esto
```

```yaml
env:
  - name: API_KEY
    valueFrom:
      secretKeyRef:
        name: node-app-secret
        key: api-key
```

`stringData` se guarda en base64 dentro de etcd. Eso **no** es cifrado: evita dejar la clave en el Dockerfile y en Git, y en un cluster real el disco de etcd va cifrado y el acceso al Secret se limita con RBAC.

## Mapa de archivos

```
Kubernetes/
  app/
    index.js          # Express: /, /health, /ready
    Dockerfile
    package.json
  k8s/                # estado deseado
  docs/capturas/      # evidencias (PNG)
  scripts/up.ps1      # build + apply en docker-desktop
  scripts/demo.ps1    # balanceo y self-healing
  scripts/down.ps1
```

La imagen se etiqueta `nodejs-k8s-demo:1.0` y se usa con `imagePullPolicy: IfNotPresent`. Si Docker Desktop creó el cluster en modo kind, `up.ps1` la carga con `kind load` en el cluster `desktop`. En un cluster remoto (EKS, AKS, DOKS) habría que subir la imagen a un registry y cambiar el nombre en el Deployment.
