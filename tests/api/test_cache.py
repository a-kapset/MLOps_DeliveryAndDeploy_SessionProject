"""Тесты кеша прогнозов."""

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import fakeredis
import pandas as pd
import pytest
import redis
from fastapi.testclient import TestClient

from credit_default.api.cache import PredictionCache, cache_key


@pytest.fixture
def cached_app(
    start_app: Callable[..., TestClient], model_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[..., tuple[TestClient, list[int]]]:
    """Запускает приложение с Redis в памяти и счётчиком обращений к модели."""

    def start(server: fakeredis.FakeServer, version: str = "v1") -> tuple[TestClient, list[int]]:
        """Возвращает клиента и список, длина которого равна числу расчётов модели."""
        monkeypatch.setattr(redis.Redis, "from_url", lambda *_, **__: fakeredis.FakeRedis(server=server))
        client = start_app(MODEL_PATH=str(model_path), MODEL_VERSION=version, REDIS_URL="redis://cache:6379/0")
        calls: list[int] = []
        model = client.app.state.model  # type: ignore[attr-defined]
        original = model.predict_proba

        def counted(clients: pd.DataFrame) -> object:
            """Считает обращение и передаёт его настоящей модели."""
            calls.append(1)
            return original(clients)

        monkeypatch.setattr(model, "predict_proba", counted)
        return client, calls

    return start


def test_repeated_request_is_served_from_cache(
    cached_app: Callable[..., tuple[TestClient, list[int]]], payload: dict[str, Any]
) -> None:
    """Ловит кеш, который не читается или не записывается: модель считает один и тот же запрос дважды.

    Переходы состояний: пустой кеш → запись после первого запроса → чтение при втором.
    """
    client, calls = cached_app(fakeredis.FakeServer())

    first, second = client.post("/predict", json=payload), client.post("/predict", json=payload)

    assert (len(calls), second.json()) == (1, first.json())


def test_new_model_version_does_not_reuse_cached_predictions(
    cached_app: Callable[..., tuple[TestClient, list[int]]], payload: dict[str, Any]
) -> None:
    """Ловит ключ кеша без версии модели: после выкладки новой модели сервис отдавал бы прогнозы старой.

    Таблица решений: те же признаки и та же версия → кеш, те же признаки и другая версия → расчёт.
    """
    server = fakeredis.FakeServer()
    old_client, _ = cached_app(server, version="v1")
    old_client.post("/predict", json=payload)
    new_client, calls = cached_app(server, version="v2")

    new_client.post("/predict", json=payload)

    assert len(calls) == 1


def test_unavailable_cache_does_not_fail_request(
    cached_app: Callable[..., tuple[TestClient, list[int]]], payload: dict[str, Any]
) -> None:
    """Ловит зависимость ответа от Redis: при недоступном кеше сервис обязан посчитать прогноз, а не вернуть 500.

    Разбиение на классы эквивалентности: кеш доступен и кеш недоступен.
    """
    server = fakeredis.FakeServer()
    server.connected = False
    client, calls = cached_app(server)

    response = client.post("/predict", json=payload)

    assert (response.status_code, len(calls)) == (200, 1)


def test_cache_key_ignores_field_order() -> None:
    """Ловит ключ, зависящий от порядка полей JSON: одинаковые клиенты попадали бы в разные записи кеша.

    Разбиение на классы эквивалентности: один набор признаков в двух порядках.
    """
    assert cache_key("v1", {"AGE": 30, "SEX": 1}) == cache_key("v1", {"SEX": 1, "AGE": 30})


class BrokenRedis:
    """Клиент Redis, который всегда падает с ошибкой соединения и считает обращения."""

    def __init__(self) -> None:
        """Начинает счёт обращений с нуля."""
        self.calls = 0

    def get(self, key: str) -> bytes | None:
        """Считает обращение и имитирует недоступный сервер."""
        self.calls += 1
        raise redis.ConnectionError("нет соединения")


def broken_cache(now: list[float]) -> tuple[PredictionCache, BrokenRedis]:
    """Возвращает кеш с недоступным Redis, паузой 30 секунд и часами, которые тест двигает вручную."""
    client = BrokenRedis()
    cache = PredictionCache(cast("redis.Redis", client), ttl_seconds=60, cooldown_seconds=30, clock=lambda: now[0])
    return cache, client


def test_cache_skips_redis_during_cooldown_after_error() -> None:
    """Ловит отсутствие паузы после ошибки: каждый запрос ждал бы таймаут недоступного Redis.

    Переходы состояний: доступен → ошибка → пауза; обращение внутри паузы не доходит до Redis.
    """
    now = [0.0]
    cache, client = broken_cache(now)
    cache.get("k")
    now[0] = 29.9

    cache.get("k")

    assert client.calls == 1


def test_cache_retries_redis_after_cooldown() -> None:
    """Ловит паузу, которая не заканчивается: после восстановления Redis кеш оставался бы выключенным.

    Переходы состояний: пауза → истечение паузы → новое обращение к Redis; граничное значение 30 секунд.
    """
    now = [0.0]
    cache, client = broken_cache(now)
    cache.get("k")
    now[0] = 30.0

    cache.get("k")

    assert client.calls == 2
