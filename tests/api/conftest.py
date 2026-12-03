"""Общие данные и фикстуры тестов сервиса."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from credit_default.api.app import app
from credit_default.models.pipeline import build_pipeline

CLIENT: dict[str, Any] = {
    "LIMIT_BAL": 50000.0,
    "SEX": 2,
    "EDUCATION": 3,
    "MARRIAGE": 1,
    "AGE": 43,
    **{f"PAY_{i}": 0 for i in range(1, 7)},
    **{f"BILL_AMT{i}": 20000.0 for i in range(1, 7)},
    **{f"PAY_AMT{i}": 1000.0 for i in range(1, 7)},
}

ENVIRONMENT = (
    "MODEL_PATH",
    "PREPROCESSOR_PATH",
    "MODEL_VERSION",
    "AB_MODEL_PATH",
    "AB_MODEL_VERSION",
    "AB_SHARE",
    "SHADOW_MODEL_PATH",
    "SHADOW_MODEL_VERSION",
    "REDIS_URL",
    "CACHE_TTL_SECONDS",
)


def make_clients(rows: int = 40) -> tuple[pd.DataFrame, pd.Series]:
    """Возвращает синтетических клиентов с колонками обучающего CSV; дефолт определяется просрочкой PAY_1."""
    rng = np.random.default_rng(0)
    clients = pd.DataFrame([CLIENT] * rows)
    clients["PAY_1"] = rng.integers(-2, 4, size=rows)
    clients["BILL_AMT1"] = rng.uniform(0, 50000, size=rows)
    return clients, (clients["PAY_1"] > 0).astype(int)


@pytest.fixture
def payload() -> dict[str, Any]:
    """Корректное тело запроса /predict."""
    return dict(CLIENT)


@pytest.fixture
def training_data() -> tuple[pd.DataFrame, pd.Series]:
    """Синтетические клиенты и целевая переменная для обучения моделей в тестах."""
    return make_clients()


@pytest.fixture
def model(training_data: tuple[pd.DataFrame, pd.Series]) -> Pipeline:
    """Pipeline, обученный на синтетических клиентах."""
    return build_pipeline(LogisticRegression()).fit(*training_data)


@pytest.fixture
def model_path(model: Pipeline, tmp_path: Path) -> Path:
    """Файл joblib с обученным Pipeline."""
    path = tmp_path / "model.joblib"
    joblib.dump(model, path)
    return path


@pytest.fixture
def start_app(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., TestClient]]:
    """Запускает приложение с заданным окружением; переменные сервиса из окружения машины не учитываются."""
    for name in ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    clients: list[TestClient] = []

    def start(**environment: str) -> TestClient:
        """Задаёт переменные окружения и возвращает клиента запущенного приложения."""
        for name, value in environment.items():
            monkeypatch.setenv(name, value)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(start_app: Callable[..., TestClient], model_path: Path) -> TestClient:
    """Клиент приложения с Pipeline sklearn, без кеша и теневой модели."""
    return start_app(MODEL_PATH=str(model_path))
