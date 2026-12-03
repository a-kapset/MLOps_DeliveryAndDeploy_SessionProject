ARG PYTHON_IMAGE=python:3.12-slim
ARG ARTIFACTS=dvc

FROM ${PYTHON_IMAGE} AS poetry
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_CACHE_DIR=/tmp/poetry-cache
RUN python -m venv /opt/poetry && /opt/poetry/bin/pip install "poetry==2.4.1"
WORKDIR /app
COPY pyproject.toml poetry.lock README.md ./

FROM poetry AS builder
RUN /opt/poetry/bin/poetry install --only main --no-root && rm -rf $POETRY_CACHE_DIR
COPY src ./src
RUN /opt/poetry/bin/poetry install --only main && rm -rf $POETRY_CACHE_DIR

FROM poetry AS artifacts-dvc
RUN /opt/poetry/bin/poetry install --only dvc --no-root && rm -rf $POETRY_CACHE_DIR
COPY .dvc/config .dvc/config
COPY .dvcignore dvc.yaml dvc.lock ./
RUN --mount=type=secret,id=dvc_user,required=true \
    --mount=type=secret,id=dvc_password,required=true \
    .venv/bin/dvc config --local core.no_scm true \
    && .venv/bin/dvc remote modify --local origin auth basic \
    && .venv/bin/dvc remote modify --local origin user "$(cat /run/secrets/dvc_user)" \
    && .venv/bin/dvc remote modify --local origin password "$(cat /run/secrets/dvc_password)" \
    && .venv/bin/dvc pull models/model.onnx models/model.int8.onnx models/preprocessor.joblib models/model.joblib \
    && rm -f .dvc/config.local

FROM scratch AS artifacts-local
COPY models/model.onnx models/model.int8.onnx models/preprocessor.joblib models/model.joblib /app/models/

FROM artifacts-${ARTIFACTS} AS artifacts

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" \
    ORT_DISABLE_TELEMETRY=1
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 1000 app
WORKDIR /app
COPY --from=builder /app/.venv ./.venv
COPY --from=builder /app/src ./src
COPY --from=builder /app/pyproject.toml ./pyproject.toml
COPY --from=artifacts /app/models ./models
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["python", "-m", "credit_default.api.serve"]
