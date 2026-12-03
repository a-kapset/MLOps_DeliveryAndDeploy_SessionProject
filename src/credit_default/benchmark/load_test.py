"""Сценарий Locust: пользователь без пауз отправляет в /predict случайного клиента из тестовой выборки.

Переменная LOAD_HOST_HEADER задаёт заголовок Host: по нему Ingress выбирает окружение
(например, production.localhost в kind), а резолвер Python имена *.localhost не знает.
"""

import os
import random

from locust import FastHttpUser, constant, task

from credit_default.benchmark.load import load_payloads

PAYLOADS = load_payloads()
HEADERS = {"Host": os.environ["LOAD_HOST_HEADER"]} if os.environ.get("LOAD_HOST_HEADER") else {}


class ScoringUser(FastHttpUser):
    """Клиент сервиса скоринга. Нулевая пауза между запросами даёт предельную пропускную способность.

    FastHttpUser отправляет заголовки и тело одним пакетом; HttpUser на requests добавлял около 40 мс
    к каждому запросу из-за задержки подтверждений TCP.
    """

    wait_time = constant(0)

    @task
    def predict(self) -> None:
        """Запрашивает прогноз для случайного клиента; разные тела запросов исключают попадание в кеш."""
        self.client.post("/predict", json=random.choice(PAYLOADS), headers=HEADERS)
