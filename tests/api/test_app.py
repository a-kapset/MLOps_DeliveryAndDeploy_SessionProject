"""Тесты REST API модели."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.pipeline import Pipeline


@pytest.mark.parametrize("pay_status", [0, 3])
def test_predict_returns_model_probability_and_class(
    client: TestClient, model: Pipeline, payload: dict[str, Any], pay_status: int
) -> None:
    """Ловит вероятность не того класса, класс, не согласованный с вероятностью, имена признаков не как при обучении.

    Разбиение на классы эквивалентности: клиент без просрочки и с просрочкой, вероятность ниже и выше порога;
    ожидание считается той же моделью напрямую.
    """
    request = payload | {"PAY_1": pay_status}
    expected = float(model.predict_proba(pd.DataFrame([request]))[0, 1])

    response = client.post("/predict", json=request)

    assert response.json() == {"prediction": int(expected >= 0.5), "probability": pytest.approx(expected)}


@pytest.mark.parametrize(
    "change",
    [
        {"LIMIT_BAL": 0},
        {"AGE": 17},
        {"EDUCATION": 5},
        {"MARRIAGE": 0},
        {"PAY_1": 9},
        {"PAY_AMT1": -1},
        {"ID": 1},
    ],
)
def test_predict_rejects_out_of_contract_input(
    client: TestClient, payload: dict[str, Any], change: dict[str, float]
) -> None:
    """Ловит ослабленную схему: деление на нулевой лимит, коды категорий, которых модель не видела, лишние поля.

    Анализ граничных значений: каждое значение на шаг за границей допустимого диапазона.
    """
    response = client.post("/predict", json=payload | change)

    assert response.status_code == 422


def test_startup_fails_without_model(start_app: Callable[..., TestClient], tmp_path: Path) -> None:
    """Ловит запуск сервиса без модели, который отвечал бы ошибкой 500 на каждый запрос.

    Переход состояний: старт приложения при отсутствующем файле модели.
    """
    with pytest.raises(RuntimeError, match="Модель не найдена"):
        start_app(MODEL_PATH=str(tmp_path / "missing.joblib"))
