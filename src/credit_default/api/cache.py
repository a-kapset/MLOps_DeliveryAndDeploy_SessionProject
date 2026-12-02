"""Кеш прогнозов в Redis: одинаковый запрос к одной версии модели не пересчитывается."""

import hashlib
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import redis

from credit_default.api.metrics import CACHE_REQUESTS

logger = logging.getLogger(__name__)

COOLDOWN_SECONDS = 30.0


def cache_key(model_version: str, features: dict[str, Any]) -> str:
    """Строит ключ из версии модели и признаков клиента.

    Версия входит в ключ, чтобы после обновления модели не отдавались прогнозы предыдущей;
    признаки сортируются по имени, поэтому порядок полей запроса на ключ не влияет.
    """
    payload = json.dumps(features, sort_keys=True)
    return f"prediction:{model_version}:{hashlib.sha256(payload.encode()).hexdigest()}"


class PredictionCache:
    """Кеш вероятностей с временем жизни записи; без клиента Redis ничего не хранит.

    После ошибки Redis кеш пропускается на cooldown_seconds: иначе каждый запрос ждал бы таймаут
    подключения при чтении и при записи. По истечении паузы следующий запрос снова обращается к Redis.
    """

    def __init__(
        self,
        client: "redis.Redis | None",
        ttl_seconds: int,
        cooldown_seconds: float = COOLDOWN_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Сохраняет клиента Redis, время жизни записей, длительность паузы после ошибки и источник времени."""
        self.client = client
        self.ttl_seconds = ttl_seconds
        self.cooldown_seconds = cooldown_seconds
        self.clock = clock
        self.unavailable_until = float("-inf")

    def _active_client(self) -> "redis.Redis | None":
        """Возвращает клиента Redis или None, если кеш выключен или идёт пауза после ошибки (считается как bypass)."""
        if self.client is None:
            return None
        if self.clock() < self.unavailable_until:
            CACHE_REQUESTS.labels("bypass").inc()
            return None
        return self.client

    def _fail(self, message: str) -> None:
        """Пишет предупреждение, считает ошибку и начинает паузу, в которую Redis не опрашивается."""
        logger.warning(message, exc_info=True)
        CACHE_REQUESTS.labels("error").inc()
        self.unavailable_until = self.clock() + self.cooldown_seconds

    def get(self, key: str) -> float | None:
        """Возвращает вероятность из кеша или None; недоступный Redis считается промахом, а не ошибкой запроса."""
        client = self._active_client()
        if client is None:
            return None
        try:
            value = client.get(key)
        except redis.RedisError:
            self._fail("кеш недоступен при чтении")
            return None
        CACHE_REQUESTS.labels("miss" if value is None else "hit").inc()
        return None if value is None else float(value)

    def set(self, key: str, probability: float) -> None:
        """Записывает вероятность; ошибка Redis не прерывает ответ клиенту."""
        client = self._active_client()
        if client is None:
            return
        try:
            client.set(key, repr(probability), ex=self.ttl_seconds)
        except redis.RedisError:
            self._fail("кеш недоступен при записи")
