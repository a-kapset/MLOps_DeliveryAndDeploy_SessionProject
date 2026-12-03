"""Тесты разбора метрик и итога canary-выкладки в проверках CI/CD."""

from typing import Any

import pytest

from credit_default.deploy_check import count_requests, rollout_outcome

METRICS = """# HELP http_requests_total Число HTTP-запросов
# TYPE http_requests_total counter
http_requests_total{method="POST",path="/predict",status="200"} 120.0
http_requests_total{method="POST",path="/predict",status="503"} 2.0
http_requests_total{method="POST",path="/predict",status="422"} 3.0
http_requests_total{method="GET",path="/ready",status="500"} 7.0
http_requests_total_created{method="POST",path="/predict",status="200"} 1.7963e+09
"""


def test_count_requests_counts_only_predict_and_server_errors() -> None:
    """Ловит учёт чужих маршрутов, ответов 4xx как ошибок сервера и служебного ряда _created.

    Классы эквивалентности строк: /predict 2xx, /predict 5xx, /predict 4xx, другой маршрут 5xx, ряд _created.
    """
    assert count_requests(METRICS) == (125.0, 2.0)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ({"phase": "Healthy"}, "healthy"),
        ({"phase": "Degraded", "message": "RolloutAborted"}, "aborted"),
        ({"phase": "Progressing", "abort": True}, "aborted"),
        ({"phase": "Paused"}, None),
        ({"phase": "Progressing"}, None),
    ],
)
def test_rollout_outcome_by_phase(status: dict[str, Any], expected: str | None) -> None:
    """Ловит преждевременный выход из ожидания на паузе canary и пропуск отката, пока фаза ещё Progressing.

    Переходы состояний Rollout: Progressing, Paused, Healthy, Degraded и прерывание до смены фазы.
    """
    assert rollout_outcome(status) == expected
