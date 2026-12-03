"""Приложение FastAPI: прогноз дефолта, проверки состояния, метрики Prometheus, A/B-тест, кеш и теневая модель."""

import logging
import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import pandas as pd
import redis
from fastapi import BackgroundTasks, FastAPI, Header, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from credit_default.api.ab import assignment_key, choose_variant
from credit_default.api.cache import PredictionCache, cache_key
from credit_default.api.logs import configure_logging
from credit_default.api.metrics import (
    AB_ASSIGNMENTS,
    HTTP_DURATION,
    HTTP_REQUESTS,
    INFERENCE_DURATION,
    MODEL_INFO,
    PREDICTIONS,
    PROBABILITY,
    SHADOW_DIFFERENCE,
    SHADOW_PREDICTIONS,
)
from credit_default.api.predictor import Predictor, load_predictor
from credit_default.api.schemas import ClientFeatures, Prediction
from credit_default.api.settings import Settings
from credit_default.config import THRESHOLD

REDIS_TIMEOUT_SECONDS = 0.2
QUIET_PATHS = frozenset({"/health", "/ready", "/metrics"})

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Загружает модели и подключает кеш один раз при старте по настройкам из окружения.

    Без файла модели сервис не стартует, а не отвечает ошибкой на каждый запрос.
    Короткий таймаут Redis ограничивает задержку ответа при недоступном кеше.
    """
    configure_logging()
    settings = Settings.from_env()
    app.state.settings = settings
    app.state.model = load_predictor(settings.model_path, settings.preprocessor_path)
    app.state.shadow = None
    app.state.ab_model = None
    MODEL_INFO.labels(settings.model_version, "primary").set(1)
    if settings.ab_model_path is not None and settings.ab_share > 0:
        app.state.ab_model = load_predictor(settings.ab_model_path, settings.preprocessor_path)
        MODEL_INFO.labels(settings.ab_model_version, "ab").set(1)
    if settings.shadow_model_path is not None:
        app.state.shadow = load_predictor(settings.shadow_model_path, settings.preprocessor_path)
        MODEL_INFO.labels(settings.shadow_model_version, "shadow").set(1)
    client = None
    if settings.redis_url is not None:
        client = redis.Redis.from_url(
            settings.redis_url, socket_timeout=REDIS_TIMEOUT_SECONDS, socket_connect_timeout=REDIS_TIMEOUT_SECONDS
        )
    app.state.cache = PredictionCache(client, settings.cache_ttl_seconds)
    logger.info(
        "сервис запущен",
        extra={
            "model_version": settings.model_version,
            "ab_model_version": settings.ab_model_version if app.state.ab_model is not None else None,
            "ab_share": settings.ab_share,
            "shadow_model_version": settings.shadow_model_version or None,
            "cache": client is not None,
        },
    )
    yield
    if client is not None:
        client.close()


app = FastAPI(title="Credit Default API", lifespan=lifespan)


@app.middleware("http")
async def observe_request(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Считает метрики и пишет запись журнала для каждого запроса, присваивает идентификатор X-Request-ID.

    В метку path попадает шаблон маршрута, а не адрес запроса, чтобы число рядов метрик не росло от чужих адресов.
    Запросы проверок состояния и сбора метрик в журнал не пишутся.
    """
    request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    start = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request.state.request_id
        return response
    finally:
        duration = time.perf_counter() - start
        route = request.scope.get("route")
        path = route.path if route is not None else "unmatched"
        HTTP_REQUESTS.labels(request.method, path, str(status)).inc()
        HTTP_DURATION.labels(request.method, path).observe(duration)
        if path not in QUIET_PATHS:
            logger.info(
                "запрос обработан",
                extra={
                    "request_id": request.state.request_id,
                    "method": request.method,
                    "path": path,
                    "status": status,
                    "duration_ms": round(duration * 1000, 3),
                },
            )


@app.get("/health")
def health() -> dict[str, str]:
    """Сообщает, что процесс сервиса жив."""
    return {"status": "ok"}


@app.get("/ready")
def ready(request: Request) -> dict[str, str]:
    """Сообщает, что модель загружена и сервис принимает запросы, и называет версию модели."""
    return {"status": "ready", "model_version": request.app.state.settings.model_version}


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Отдаёт метрики в текстовом формате Prometheus."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def run_shadow(shadow: Predictor, version: str, features: dict[str, Any], probability: float, request_id: str) -> None:
    """Считает прогноз теневой модели после отправки ответа и сравнивает его с основным.

    Ошибка теневой модели записывается в журнал и на ответ клиенту не влияет.
    """
    try:
        shadow_probability = float(shadow.predict_proba(pd.DataFrame([features]))[0])
    except Exception:
        logger.exception("ошибка теневой модели", extra={"request_id": request_id, "shadow_model_version": version})
        SHADOW_PREDICTIONS.labels(version, "error").inc()
        return
    agreement = (shadow_probability >= THRESHOLD) == (probability >= THRESHOLD)
    SHADOW_PREDICTIONS.labels(version, "same" if agreement else "different").inc()
    SHADOW_DIFFERENCE.labels(version).observe(abs(shadow_probability - probability))
    logger.info(
        "теневой прогноз",
        extra={
            "request_id": request_id,
            "shadow_model_version": version,
            "probability": probability,
            "shadow_probability": shadow_probability,
            "agreement": agreement,
        },
    )


@app.post("/predict")
def predict(
    client: ClientFeatures,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    x_client_id: str | None = Header(default=None),
) -> Prediction:
    """Возвращает вероятность дефолта клиента и класс при пороге THRESHOLD; версия модели — в заголовке X-Model-Version.

    При включённом A/B-тесте вариант выбирается по X-Client-ID (без него по признакам), поэтому клиент всегда
    получает прогноз одной модели. Повторный запрос с теми же признаками отдаётся из кеша.
    Теневая модель считается в фоне после ответа и сравнивается только с основной моделью (вариант a).
    """
    state = request.app.state
    settings: Settings = state.settings
    features = client.model_dump()
    model, version, variant = state.model, settings.model_version, "a"
    if state.ab_model is not None:
        variant = choose_variant(assignment_key(x_client_id, features), settings.ab_share)
        if variant == "b":
            model, version = state.ab_model, settings.ab_model_version
        AB_ASSIGNMENTS.labels(variant, version).inc()
    key = cache_key(version, features)
    probability = state.cache.get(key)
    cached = probability is not None
    if probability is None:
        start = time.perf_counter()
        probability = float(model.predict_proba(pd.DataFrame([features]))[0])
        INFERENCE_DURATION.labels(version).observe(time.perf_counter() - start)
        state.cache.set(key, probability)
    prediction = 1 if probability >= THRESHOLD else 0
    PREDICTIONS.labels(version, str(prediction)).inc()
    PROBABILITY.labels(version).observe(probability)
    logger.info(
        "прогноз",
        extra={
            "request_id": request.state.request_id,
            "model_version": version,
            "variant": variant,
            "prediction": prediction,
            "probability": probability,
            "cached": cached,
        },
    )
    if state.shadow is not None and variant == "a":
        background.add_task(
            run_shadow, state.shadow, settings.shadow_model_version, features, probability, request.state.request_id
        )
    response.headers["X-Model-Version"] = version
    return Prediction(prediction=1 if prediction else 0, probability=probability)
