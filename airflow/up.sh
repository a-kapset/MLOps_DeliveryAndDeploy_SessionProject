#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "${root}"

if [ ! -f airflow/.env ]; then
    echo "Нет airflow/.env: скопируйте airflow/.env.example и впишите логин и токен DagsHub" >&2
    exit 1
fi

docker build -f deploy/docker/trainer.Dockerfile -t credit-scoring-trainer:local .
docker compose -f airflow/compose.yaml up -d --wait

echo "Airflow: http://127.0.0.1:8081 (логин и пароль из airflow/.env), MLflow: http://127.0.0.1:5000"
