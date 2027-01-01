# Deploy Kubernetes (KinD) — Providentia

Os manifestos deste diretório implementam a topologia cloud-native descrita em [docs/02-sdd-arquitetura.md](../../docs/02-sdd-arquitetura.md) e [ADR-003](../../docs/adr/003-docker-compose-k8s-fastapi-streamlit.md).

## 1. Build e carregamento das imagens locais no KinD

```bash
docker compose build api ui etl
kind create cluster --name providentia
kind load docker-image providentia-api:latest providentia-ui:latest providentia-etl:latest --name providentia
```

## 2. Criar Namespace, Secret e ConfigMap das migrations Flyway

```bash
kubectl apply -f deploy/k8s/00-namespace.yaml
cp deploy/k8s/02-secret.example.yaml /tmp/providentia-secret.yaml
# Edite /tmp/providentia-secret.yaml com uma senha forte
kubectl apply -f /tmp/providentia-secret.yaml
kubectl create configmap flyway-migrations \
  --from-file=db/migration \
  -n providentia
```

## 3. Aplicar os manifestos com Kustomize

```bash
kubectl apply -k deploy/k8s/
kubectl -n providentia rollout status statefulset/postgres
kubectl -n providentia wait --for=condition=complete job/providentia-flyway-migrate --timeout=120s
kubectl -n providentia rollout status deployment/providentia-api
kubectl -n providentia rollout status deployment/providentia-ui
```

## 4. Acesso local via port-forward

```bash
kubectl -n providentia port-forward svc/api 8000:8000
kubectl -n providentia port-forward svc/ui 8501:8501
```
