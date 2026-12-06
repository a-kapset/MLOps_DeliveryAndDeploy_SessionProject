#!/usr/bin/env bash
: <<'DOC'
Готовит кластер GKE к выкладке: Traefik за балансировщиком L4, Argo Rollouts, мониторинг.

Использование: deploy/gke/bootstrap.sh <CIDR, которому открыт балансировщик> [кластер] [зона или регион] [проект]
По умолчанию кластер credit-scoring-staging в europe-west1-b и проект из gcloud config.
Балансировщик принимает запросы только из указанной сети. Интерфейсы мониторинга и Argo Rollouts открываются
через kubectl port-forward к Traefik по тем же адресам, что и в kind: http://grafana.localhost:8080 и т. д.
DOC
set -euo pipefail

allowed="${1:?CIDR, которому открыт балансировщик, например 203.0.113.10/32}"
cluster="${2:-credit-scoring-staging}"
location="${3:-europe-west1-b}"
project="${4:-$(gcloud config get-value project 2>/dev/null)}"

cd "$(dirname "$0")/../.."

gcloud container clusters get-credentials "${cluster}" --location "${location}" --project "${project}"

helm repo add traefik https://traefik.github.io/charts --force-update
helm repo add argo https://argoproj.github.io/argo-helm --force-update
helm upgrade --install traefik traefik/traefik --version 43.0.0 \
    --namespace traefik --create-namespace -f deploy/gke/traefik-values.yaml \
    --set "service.spec.loadBalancerSourceRanges={${allowed}}" --wait --timeout 10m
helm upgrade --install argo-rollouts argo/argo-rollouts --version 2.43.12 \
    --namespace argo-rollouts --create-namespace -f deploy/kind/argo-rollouts-values.yaml --wait --timeout 10m

deploy/monitoring/install.sh

address="$(kubectl -n traefik get service traefik -o jsonpath='{.status.loadBalancer.ingress[0].ip}')"
echo "Балансировщик: http://${address}/ (открыт для ${allowed})"
echo "Интерфейсы: kubectl -n traefik port-forward service/traefik 8080:80, затем http://grafana.localhost:8080, http://prometheus.localhost:8080, http://alertmanager.localhost:8080, http://rollouts.localhost:8080"
