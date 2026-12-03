#!/usr/bin/env bash
set -euo pipefail

scenario="${1:-good}"
namespace="credit-scoring-production"
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "${root}"

case "${scenario}" in
    good | bad) ;;
    *) echo "сценарий: good или bad" >&2; exit 2 ;;
esac

LOAD_HOST_HEADER=production.localhost poetry run locust -f src/credit_default/benchmark/load_test.py --headless \
    --host http://127.0.0.1:8080 -u 1 -r 1 -t 20m --only-summary > /tmp/canary-locust.log 2>&1 &
load_pid=$!
trap 'kill "${load_pid}" 2>/dev/null || true' EXIT
sleep 30

if [ "${scenario}" = "good" ]; then
    kubectl -n "${namespace}" set env deployment/backend "MODEL_VERSION=mlp-onnx-fp32-$(date +%m%d%H%M)"
else
    kubectl -n "${namespace}" set env deployment/backend \
        MODEL_VERSION=broken-preprocessor PREPROCESSOR_PATH=/app/models/model.joblib
fi

previous=""
started=false
deadline=$(( $(date +%s) + 900 ))
while [ "$(date +%s)" -lt "${deadline}" ]; do
    sleep 5
    state="$(kubectl -n "${namespace}" get rollout backend \
        -o jsonpath='{.status.phase} шаг={.status.currentStepIndex} {.status.message}')"
    if [ "${state}" != "${previous}" ]; then
        echo "$(date +%H:%M:%S) ${state}"
        previous="${state}"
    fi
    case "${state}" in Healthy*) ;; *) started=true ;; esac
    if [ "${started}" = true ]; then
        case "${state}" in Healthy* | Degraded*) break ;; esac
    fi
done

kubectl -n "${namespace}" get analysisrun --sort-by=.metadata.creationTimestamp
if [ "${scenario}" = "bad" ]; then
    kubectl -n "${namespace}" rollout undo deployment/backend 2>/dev/null
    echo "Шаблон Deployment возвращён к предыдущей ревизии."
fi
