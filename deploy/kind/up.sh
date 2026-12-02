#!/usr/bin/env bash
set -euo pipefail

overlay="${1:-staging}"
cluster="credit-scoring"
namespace="credit-scoring-${overlay}"
root="$(cd "$(dirname "$0")/../.." && pwd)"
overlay_dir="${root}/deploy/k8s/overlays/${overlay}"
images=(credit-scoring-backend:local credit-scoring-frontend:local)

cd "${root}"

if ! kind get clusters | grep -qx "${cluster}"; then
    kind create cluster --config deploy/kind/cluster.yaml
fi
kubectl config use-context "kind-${cluster}"

helm repo add traefik https://traefik.github.io/charts --force-update
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/ --force-update
helm upgrade --install traefik traefik/traefik --version 43.0.0 \
    --namespace traefik --create-namespace -f deploy/kind/traefik-values.yaml --wait
helm upgrade --install metrics-server metrics-server/metrics-server --version 3.14.0 \
    --namespace kube-system -f deploy/kind/metrics-server-values.yaml --wait

docker build -f deploy/docker/backend.Dockerfile --build-arg ARTIFACTS=local -t credit-scoring-backend:local .
docker build -f deploy/docker/frontend.Dockerfile -t credit-scoring-frontend:local .
archive="$(mktemp -d)/credit-scoring-images.tar"
docker save --platform linux/amd64 -o "${archive}" "${images[@]}"
kind load image-archive "${archive}" --name "${cluster}"
rm -f "${archive}"

if [ ! -f "${overlay_dir}/redis.env" ]; then
    printf 'REDIS_PASSWORD=%s' "$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')" > "${overlay_dir}/redis.env"
fi

existed="$(kubectl get namespace "${namespace}" --ignore-not-found -o name)"
kubectl apply -k "deploy/k8s/overlays/${overlay}"
if [ -n "${existed}" ]; then
    kubectl -n "${namespace}" rollout restart deployment/backend deployment/frontend
fi
for deployment in redis backend frontend; do
    kubectl -n "${namespace}" rollout status "deployment/${deployment}" --timeout=300s
done

curl -fsS http://127.0.0.1:8080/ready
echo
echo "Сервис: http://127.0.0.1:8080/predict, документация: http://127.0.0.1:8080/docs, форма: http://127.0.0.1:8080/"
