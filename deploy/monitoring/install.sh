#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."

kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
if [ -z "$(kubectl -n monitoring get secret grafana-admin --ignore-not-found -o name)" ]; then
    kubectl -n monitoring create secret generic grafana-admin \
        --from-literal=admin-user=admin \
        --from-literal=admin-password="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
fi

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts --force-update
helm repo add grafana https://grafana.github.io/helm-charts --force-update
helm repo add grafana-community https://grafana-community.github.io/helm-charts --force-update
helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack --version 94.4.0 \
    --namespace monitoring -f deploy/monitoring/kube-prometheus-stack-values.yaml --wait --timeout 10m
helm upgrade --install loki grafana-community/loki --version 21.6.4 \
    --namespace monitoring -f deploy/monitoring/loki-values.yaml --wait --timeout 10m
helm upgrade --install alloy grafana/alloy --version 1.16.0 \
    --namespace monitoring -f deploy/monitoring/alloy-values.yaml --wait --timeout 5m
helm upgrade --install pushgateway prometheus-community/prometheus-pushgateway --version 3.11.2 \
    --namespace monitoring -f deploy/monitoring/pushgateway-values.yaml --wait --timeout 5m
kubectl apply -k deploy/monitoring

echo "Grafana: http://grafana.localhost:8080 (логин admin), Prometheus: http://prometheus.localhost:8080, Alertmanager: http://alertmanager.localhost:8080, Pushgateway: http://127.0.0.1:9091"
echo "Пароль Grafana: kubectl -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d"
