# Kubernetes Orchestration (`t-apit-evalbench` — `$0` Local via `kind` / `k3d`)

```bash
docker build -t ghcr.io/geedie/t-apit-evalbench:latest --target runtime .
docker build -t ghcr.io/geedie/t-apit-evalbench-sut:latest --target sut-server .

kind load docker-image \
  ghcr.io/geedie/t-apit-evalbench:latest \
  ghcr.io/geedie/t-apit-evalbench-sut:latest

kubectl apply -k ./k8s
kubectl -n qa-governance rollout status deployment/evalbench-sut
kubectl -n qa-governance wait --for=condition=complete job/evalbench-replay-gate --timeout=300s
```
