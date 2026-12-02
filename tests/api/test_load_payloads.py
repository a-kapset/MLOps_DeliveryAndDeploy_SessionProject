"""Тесты подготовки запросов для нагрузочного теста."""

import json

import numpy as np
import pandas as pd

from credit_default.api.schemas import ClientFeatures
from credit_default.benchmark.load import client_payloads
from credit_default.config import TARGET


def test_payloads_from_clean_data_pass_request_schema(training_data: tuple[pd.DataFrame, pd.Series]) -> None:
    """Ловит запросы, которые сервис отклонит ответом 422 (целевой столбец в теле) или которые не уходят в JSON.

    Техника: эквивалентное разбиение, класс «строка очищенных данных с целевым столбцом и типами numpy».
    """
    features, target = training_data
    frame = features.assign(**{TARGET: target.to_numpy(dtype=np.int64)})
    payloads = client_payloads(frame)
    json.dumps(payloads)
    for payload in payloads:
        ClientFeatures.model_validate(payload)
