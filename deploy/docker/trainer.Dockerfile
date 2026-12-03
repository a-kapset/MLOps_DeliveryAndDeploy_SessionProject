ARG PYTHON_IMAGE=python:3.12-slim

FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_CACHE_DIR=/tmp/poetry-cache
RUN python -m venv /opt/poetry && /opt/poetry/bin/pip install "poetry==2.4.1"
WORKDIR /app
COPY pyproject.toml poetry.lock README.md ./
RUN /opt/poetry/bin/poetry install --only main,train,nn,dvc,monitoring --no-root && rm -rf $POETRY_CACHE_DIR
COPY src ./src
RUN /opt/poetry/bin/poetry install --only main,train,nn,dvc,monitoring && rm -rf $POETRY_CACHE_DIR

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    MPLBACKEND=Agg \
    DVC_NO_ANALYTICS=1 \
    MLFLOW_DISABLE_AGENT_HINT=1
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/data/raw /app/data/processed /app/models /app/reports/figures /app/.dvc \
    && chown -R app:app /app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv ./.venv
COPY --chown=app:app pyproject.toml params.yaml dvc.yaml dvc.lock .dvcignore ./
COPY --chown=app:app .dvc/config .dvc/config
COPY --chown=app:app src ./src
COPY --chown=app:app data/raw/UCI_Credit_Card.csv.dvc data/raw/UCI_Credit_Card.csv.dvc
COPY --chown=app:app reports/metrics.json reports/nn_metrics.json reports/
COPY --chmod=755 deploy/docker/trainer-entrypoint.sh /usr/local/bin/trainer-entrypoint
USER app
RUN dvc config --local core.no_scm true
ENTRYPOINT ["trainer-entrypoint"]
CMD ["train_nn", "export_onnx", "quantize"]
