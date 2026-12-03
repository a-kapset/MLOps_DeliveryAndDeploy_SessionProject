"""Настройки сервиса из переменных окружения."""

import os
from dataclasses import dataclass
from pathlib import Path

from credit_default.nn.paths import ONNX_PATH, PREPROCESSOR_PATH


@dataclass(frozen=True)
class Settings:
    """Параметры запуска: какая модель обслуживает запросы, есть ли A/B-тест, теневая модель и кеш."""

    model_path: Path
    preprocessor_path: Path
    model_version: str
    ab_model_path: Path | None
    ab_model_version: str
    ab_share: float
    shadow_model_path: Path | None
    shadow_model_version: str
    redis_url: str | None
    cache_ttl_seconds: int

    @classmethod
    def from_env(cls) -> "Settings":
        """Читает окружение в момент старта приложения.

        MODEL_VERSION по умолчанию равна имени файла модели; пустые AB_MODEL_PATH, SHADOW_MODEL_PATH и REDIS_URL
        отключают A/B-тест, теневую модель и кеш. AB_SHARE вне [0, 1] — ошибка старта.
        """
        model_path = Path(os.environ.get("MODEL_PATH", ONNX_PATH))
        shadow = os.environ.get("SHADOW_MODEL_PATH")
        ab = os.environ.get("AB_MODEL_PATH")
        ab_share = float(os.environ.get("AB_SHARE", "0"))
        if not 0 <= ab_share <= 1:
            raise ValueError(f"AB_SHARE должна быть от 0 до 1, получено {ab_share}")
        return cls(
            model_path=model_path,
            preprocessor_path=Path(os.environ.get("PREPROCESSOR_PATH", PREPROCESSOR_PATH)),
            model_version=os.environ.get("MODEL_VERSION") or model_path.name,
            ab_model_path=Path(ab) if ab else None,
            ab_model_version=os.environ.get("AB_MODEL_VERSION") or (Path(ab).name if ab else ""),
            ab_share=ab_share,
            shadow_model_path=Path(shadow) if shadow else None,
            shadow_model_version=os.environ.get("SHADOW_MODEL_VERSION") or (Path(shadow).name if shadow else ""),
            redis_url=os.environ.get("REDIS_URL") or None,
            cache_ttl_seconds=int(os.environ.get("CACHE_TTL_SECONDS", "3600")),
        )
