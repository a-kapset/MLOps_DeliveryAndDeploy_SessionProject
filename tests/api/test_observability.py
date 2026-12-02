"""Тесты метрик, журнала и теневой модели."""

import json
import logging
import logging.config
from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY
from sklearn.dummy import DummyClassifier

from credit_default.api.logs import LOGGERS, LOGGING_CONFIG, JsonFormatter
from credit_default.models.pipeline import build_pipeline


def sample(name: str, labels: dict[str, str]) -> float:
    """Возвращает текущее значение метрики или 0, если ряд ещё не создан."""
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_prediction_is_counted_with_model_version(
    start_app: Callable[..., TestClient], model_path: Path, payload: dict[str, Any]
) -> None:
    """Ловит прогноз, не попавший в метрики, и метку версии, не совпадающую с MODEL_VERSION.

    Покрытие операторов: счётчик прогнозов в обработчике /predict; ожидаемый класс берётся из ответа.
    """
    client = start_app(MODEL_PATH=str(model_path), MODEL_VERSION="counted")
    labels = {"model_version": "counted", "prediction": "0"}
    before = sample("predictions_total", labels)

    prediction = client.post("/predict", json=payload).json()["prediction"]

    assert (prediction, sample("predictions_total", labels) - before) == (0, 1.0)


def test_metrics_endpoint_uses_route_template_for_unknown_paths(client: TestClient) -> None:
    """Ловит метку path с адресом запроса: сканирование случайных адресов создавало бы новые ряды метрик.

    Разбиение на классы эквивалентности: адрес без маршрута.
    """
    client.get("/no-such-page-123")

    exposition = client.get("/metrics").text

    assert 'path="unmatched"' in exposition and "no-such-page-123" not in exposition


def test_shadow_model_disagreement_is_counted_and_hidden_from_client(
    start_app: Callable[..., TestClient],
    model_path: Path,
    tmp_path: Path,
    payload: dict[str, Any],
    training_data: tuple[pd.DataFrame, pd.Series],
) -> None:
    """Ловит теневую модель, которая меняет ответ клиенту или не попадает в метрики сравнения.

    Таблица решений: основная модель относит клиента к классу 0, теневая всегда предсказывает класс 1.
    """
    clients, _ = training_data
    shadow_path = tmp_path / "shadow.joblib"
    joblib.dump(build_pipeline(DummyClassifier(strategy="constant", constant=1)).fit(clients, [0, 1] * 20), shadow_path)
    client = start_app(MODEL_PATH=str(model_path), SHADOW_MODEL_PATH=str(shadow_path), SHADOW_MODEL_VERSION="shadow")
    labels = {"model_version": "shadow", "agreement": "different"}
    before = sample("shadow_predictions_total", labels)

    prediction = client.post("/predict", json=payload).json()["prediction"]

    assert (prediction, sample("shadow_predictions_total", labels) - before) == (0, 1.0)


def test_json_formatter_keeps_extra_fields() -> None:
    """Ловит журнал, который теряет поля extra или пишет не JSON: Loki не смог бы фильтровать по request_id.

    Покрытие операторов: форматирование записи с дополнительным полем и кириллицей в сообщении.
    """
    record = logging.LogRecord("credit_default.api", logging.INFO, __file__, 1, "прогноз", None, None)
    record.request_id = "abc"

    entry = json.loads(JsonFormatter().format(record))

    assert (entry["message"], entry["level"], entry["request_id"]) == ("прогноз", "INFO", "abc")


@pytest.mark.parametrize("path", ["/health", "/ready"])
def test_probe_endpoints_respond(client: TestClient, path: str) -> None:
    """Ловит отсутствие адресов проверок состояния, на которые опираются пробы Kubernetes.

    Разбиение на классы эквивалентности: проба живости и проба готовности.
    """
    assert client.get(path).status_code == 200


def test_uvicorn_startup_lines_are_json(capsys: pytest.CaptureFixture[str]) -> None:
    """Ловит текстовые строки uvicorn до старта приложения: в Loki они приходили без уровня и ломали разбор JSON.

    Разбиение на классы эквивалентности: служебная запись uvicorn, выпущенная сразу после применения конфигурации.
    """
    saved = {name: logging.getLogger(name).__dict__.copy() for name in LOGGERS}
    try:
        logging.config.dictConfig(LOGGING_CONFIG)
        logging.getLogger("uvicorn.error").info("Started server process [1]")
        entry = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    finally:
        for name, state in saved.items():
            logging.getLogger(name).__dict__.update(state)

    assert (entry["level"], entry["logger"]) == ("INFO", "uvicorn.error")
