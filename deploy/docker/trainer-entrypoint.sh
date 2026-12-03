#!/bin/sh
set -eu

if [ -n "${DVC_USER:-}" ] && [ -n "${DVC_PASSWORD:-}" ]; then
    dvc remote modify --local origin auth basic
    dvc remote modify --local origin user "$DVC_USER"
    dvc remote modify --local origin password "$DVC_PASSWORD"
fi

if [ "${1:-}" = "exec" ]; then
    shift
    exec "$@"
fi

if [ ! -f data/raw/UCI_Credit_Card.csv ]; then
    dvc pull data/raw/UCI_Credit_Card.csv
fi

dvc repro "$@"

if [ "${DVC_PUSH:-false}" = "true" ]; then
    dvc push
fi
