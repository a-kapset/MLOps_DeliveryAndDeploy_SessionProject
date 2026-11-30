"""Настройки сервиса из переменных окружения."""

import os
from dataclasses import dataclass
from pathlib import Path

from credit_default.nn.paths import ONNX_PATH, PREPROCESSOR_PATH


@dataclass(frozen=True)
class Settings:
    """Параметры запуска: какая модель обслуживает запросы, есть ли теневая модель и кеш."""

    model_path: Path
    preprocessor_path: Path
    model_version: str
    shadow_model_path: Path | None
    shadow_model_version: str
    redis_url: str | None
    cache_ttl_seconds: int

    @classmethod
    def from_env(cls) -> "Settings":
        """Читает окружение в момент старта приложения.

        MODEL_VERSION по умолчанию равна имени файла модели; пустые SHADOW_MODEL_PATH и REDIS_URL
        отключают теневую модель и кеш.
        """
        model_path = Path(os.environ.get("MODEL_PATH", ONNX_PATH))
        shadow = os.environ.get("SHADOW_MODEL_PATH")
        return cls(
            model_path=model_path,
            preprocessor_path=Path(os.environ.get("PREPROCESSOR_PATH", PREPROCESSOR_PATH)),
            model_version=os.environ.get("MODEL_VERSION") or model_path.name,
            shadow_model_path=Path(shadow) if shadow else None,
            shadow_model_version=os.environ.get("SHADOW_MODEL_VERSION") or (Path(shadow).name if shadow else ""),
            redis_url=os.environ.get("REDIS_URL") or None,
            cache_ttl_seconds=int(os.environ.get("CACHE_TTL_SECONDS", "3600")),
        )
