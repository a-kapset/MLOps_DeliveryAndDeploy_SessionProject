"""Кеш прогнозов в Redis: одинаковый запрос к одной версии модели не пересчитывается."""

import hashlib
import json
import logging
from typing import Any

import redis

from credit_default.api.metrics import CACHE_REQUESTS

logger = logging.getLogger(__name__)


def cache_key(model_version: str, features: dict[str, Any]) -> str:
    """Строит ключ из версии модели и признаков клиента.

    Версия входит в ключ, чтобы после обновления модели не отдавались прогнозы предыдущей;
    признаки сортируются по имени, поэтому порядок полей запроса на ключ не влияет.
    """
    payload = json.dumps(features, sort_keys=True)
    return f"prediction:{model_version}:{hashlib.sha256(payload.encode()).hexdigest()}"


class PredictionCache:
    """Кеш вероятностей с временем жизни записи; без клиента Redis ничего не хранит."""

    def __init__(self, client: "redis.Redis | None", ttl_seconds: int) -> None:
        """Сохраняет клиента Redis и время жизни записей."""
        self.client = client
        self.ttl_seconds = ttl_seconds

    def get(self, key: str) -> float | None:
        """Возвращает вероятность из кеша или None; недоступный Redis считается промахом, а не ошибкой запроса."""
        if self.client is None:
            return None
        try:
            value = self.client.get(key)
        except redis.RedisError:
            logger.warning("кеш недоступен при чтении", exc_info=True)
            CACHE_REQUESTS.labels("error").inc()
            return None
        CACHE_REQUESTS.labels("miss" if value is None else "hit").inc()
        return None if value is None else float(value)

    def set(self, key: str, probability: float) -> None:
        """Записывает вероятность; ошибка Redis не прерывает ответ клиенту."""
        if self.client is None:
            return
        try:
            self.client.set(key, repr(probability), ex=self.ttl_seconds)
        except redis.RedisError:
            logger.warning("кеш недоступен при записи", exc_info=True)
            CACHE_REQUESTS.labels("error").inc()
