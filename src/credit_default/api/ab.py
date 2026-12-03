"""Назначение варианта A/B-теста: клиент всегда попадает к одной и той же модели."""

import hashlib
import json
from typing import Any, Literal

Variant = Literal["a", "b"]


def assignment_key(client_id: str | None, features: dict[str, Any]) -> str:
    """Возвращает ключ назначения: идентификатор клиента из X-Client-ID, а без него сами признаки.

    Признаки сериализуются с сортировкой ключей, чтобы порядок полей в запросе не менял вариант.
    """
    return client_id if client_id else json.dumps(features, sort_keys=True)


def bucket(key: str) -> float:
    """Отображает ключ в число из [0, 1) по SHA-256: распределение равномерное и одинаковое во всех репликах."""
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) / 2**32


def choose_variant(key: str, share: float) -> Variant:
    """Вариант b получают ключи, чья корзина меньше доли share; при share = 0 тест выключен, при 1 весь трафик у b."""
    return "b" if bucket(key) < share else "a"
