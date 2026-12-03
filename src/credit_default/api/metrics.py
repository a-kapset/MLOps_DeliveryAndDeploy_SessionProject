"""Метрики Prometheus сервиса: HTTP-запросы, прогнозы, A/B-тест, кеш и теневая модель."""

from prometheus_client import Counter, Gauge, Histogram

LATENCY_BUCKETS = (0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)
PROBABILITY_BUCKETS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)

HTTP_REQUESTS = Counter("http_requests_total", "Число HTTP-запросов", ["method", "path", "status"])
HTTP_DURATION = Histogram(
    "http_request_duration_seconds", "Время обработки HTTP-запроса", ["method", "path"], buckets=LATENCY_BUCKETS
)
PREDICTIONS = Counter("predictions_total", "Число прогнозов по классам", ["model_version", "prediction"])
PROBABILITY = Histogram(
    "prediction_probability", "Распределение вероятности дефолта", ["model_version"], buckets=PROBABILITY_BUCKETS
)
INFERENCE_DURATION = Histogram(
    "model_inference_duration_seconds", "Время расчёта модели", ["model_version"], buckets=LATENCY_BUCKETS
)
AB_ASSIGNMENTS = Counter("ab_assignments_total", "Запросы по вариантам A/B-теста", ["variant", "model_version"])
CACHE_REQUESTS = Counter("prediction_cache_requests_total", "Обращения к кешу прогнозов", ["result"])
SHADOW_PREDICTIONS = Counter(
    "shadow_predictions_total", "Прогнозы теневой модели и совпадение класса с основной", ["model_version", "agreement"]
)
SHADOW_DIFFERENCE = Histogram(
    "shadow_probability_difference",
    "Модуль разности вероятностей основной и теневой модели",
    ["model_version"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.2, 0.5, 1.0),
)
MODEL_INFO = Gauge("model_info", "Версия модели, обслуживающей запросы", ["model_version", "role"])
