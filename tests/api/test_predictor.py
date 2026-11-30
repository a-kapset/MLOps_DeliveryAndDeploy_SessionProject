"""Тесты загрузки модели сервиса."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import pytest
import torch
from fastapi.testclient import TestClient

from credit_default.models.pipeline import build_preprocessor
from credit_default.nn.export import export_onnx
from credit_default.nn.network import CreditMLP, predict_proba


def test_onnx_model_is_served_with_its_preprocessor(
    start_app: Callable[..., TestClient],
    tmp_path: Path,
    payload: dict[str, Any],
    training_data: tuple[pd.DataFrame, pd.Series],
) -> None:
    """Ловит сервис, который подаёт в сеть признаки без предобработки или в другом порядке колонок.

    Разбиение на классы эквивалентности: модель в формате ONNX; ожидание считается сетью PyTorch напрямую.
    """
    clients, _ = training_data
    preprocessor = build_preprocessor().fit(clients)
    torch.manual_seed(0)
    network = CreditMLP(preprocessor.transform(clients).shape[1], [8], dropout=0.0)
    export_onnx(network, tmp_path / "model.onnx")
    joblib.dump(preprocessor, tmp_path / "preprocessor.joblib")
    features = np.asarray(preprocessor.transform(pd.DataFrame([payload])), dtype=np.float32)
    client = start_app(MODEL_PATH=str(tmp_path / "model.onnx"), PREPROCESSOR_PATH=str(tmp_path / "preprocessor.joblib"))

    response = client.post("/predict", json=payload)

    assert response.json()["probability"] == pytest.approx(float(predict_proba(network, features)[0]), abs=1e-6)


def test_startup_fails_without_preprocessor(start_app: Callable[..., TestClient], tmp_path: Path) -> None:
    """Ловит запуск сервиса с сетью ONNX без предобработки: каждый запрос завершался бы ошибкой 500.

    Таблица решений: файл модели есть, файла предобработки нет.
    """
    torch.manual_seed(0)
    export_onnx(CreditMLP(3, [4], dropout=0.0), tmp_path / "model.onnx")

    with pytest.raises(RuntimeError, match="Предобработка не найдена"):
        start_app(MODEL_PATH=str(tmp_path / "model.onnx"), PREPROCESSOR_PATH=str(tmp_path / "missing.joblib"))
