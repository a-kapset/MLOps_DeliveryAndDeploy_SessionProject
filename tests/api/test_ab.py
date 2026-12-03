"""Тесты A/B-теста: назначение варианта и выбор модели сервисом."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyClassifier

from credit_default.api.ab import choose_variant
from credit_default.models.pipeline import build_pipeline

KEYS = [f"client-{i}" for i in range(10_000)]


@pytest.mark.parametrize(("share", "expected"), [(0.0, {"a"}), (1.0, {"b"})])
def test_extreme_shares_send_all_traffic_to_one_variant(share: float, expected: set[str]) -> None:
    """Ловит сравнение корзины с долей не тем знаком: при доле 0 часть клиентов попала бы в b.

    Граничные значения доли: 0 (тест выключен) и 1 (весь трафик у варианта b).
    """
    assert {choose_variant(key, share) for key in KEYS} == expected


def test_variant_b_share_matches_configured_share() -> None:
    """Ловит неравномерное отображение ключа в корзину, при котором доля варианта b не совпадает с заданной.

    Внутренняя точка диапазона долей 0,3 на 10 000 клиентов, допуск ±0,02 (больше четырёх стандартных отклонений).
    """
    share_b = sum(choose_variant(key, 0.3) == "b" for key in KEYS) / len(KEYS)

    assert share_b == pytest.approx(0.3, abs=0.02)


def test_client_keeps_model_when_features_change(
    start_app: Callable[..., TestClient], model_path: Path, payload: dict[str, Any]
) -> None:
    """Ловит назначение варианта по признакам при заданном X-Client-ID: клиент прыгал бы между моделями.

    Таблица решений по заголовку X-Client-ID: при его наличии вариант зависит только от идентификатора;
    20 разных наборов признаков одного клиента обслуживает одна и та же версия модели.
    """
    client = start_app(
        MODEL_PATH=str(model_path), MODEL_VERSION="a-model", AB_MODEL_PATH=str(model_path), AB_SHARE="0.5"
    )

    versions = {
        client.post("/predict", json=payload | {"AGE": 20 + i}, headers={"X-Client-ID": "client-42"}).headers[
            "X-Model-Version"
        ]
        for i in range(20)
    }

    assert len(versions) == 1


def test_variant_b_is_served_by_ab_model(
    start_app: Callable[..., TestClient],
    model_path: Path,
    payload: dict[str, Any],
    training_data: tuple[pd.DataFrame, pd.Series],
    tmp_path: Path,
) -> None:
    """Ловит A/B-тест, который назначает вариант b, но считает прогноз основной моделью или под её версией.

    Модель варианта b всегда отвечает долей дефолтов обучающих данных, основная модель отвечает иначе.
    """
    ab_model = build_pipeline(DummyClassifier(strategy="prior")).fit(*training_data)
    ab_path = tmp_path / "ab.joblib"
    joblib.dump(ab_model, ab_path)
    expected = float(ab_model.predict_proba(pd.DataFrame([payload]))[0, 1])
    client = start_app(MODEL_PATH=str(model_path), AB_MODEL_PATH=str(ab_path), AB_MODEL_VERSION="b-model", AB_SHARE="1")

    response = client.post("/predict", json=payload)

    assert (response.headers["X-Model-Version"], response.json()["probability"]) == ("b-model", pytest.approx(expected))
