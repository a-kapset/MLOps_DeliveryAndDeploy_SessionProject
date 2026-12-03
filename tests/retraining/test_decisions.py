"""Тесты решений пайплайна переобучения."""

from typing import Any

import pytest

from credit_default.retraining.decisions import Trigger, resolve_trigger, should_retrain


@pytest.mark.parametrize(
    ("asset_extras", "conf", "expected"),
    [
        ([{"batch": "old"}, {"batch": "new"}], {"batch": "manual", "force": True}, Trigger("new", "data", False)),
        ([{}], {}, Trigger("stable", "data", False)),
        ([], {"batch": "concept_shift", "force": True}, Trigger("concept_shift", "manual", True)),
        ([], {"batch": "concept_shift"}, Trigger("concept_shift", "manual", False)),
        ([], {}, Trigger("stable", "schedule", False)),
    ],
)
def test_resolve_trigger_follows_priority(
    asset_extras: list[dict[str, Any]], conf: dict[str, Any], expected: Trigger
) -> None:
    """Ловит неверный приоритет источников запуска и потерю батча из последнего события Asset.

    Таблица решений: событие Asset (с батчем и без), ручной запуск (с force и без), плановый запуск.
    """
    assert resolve_trigger(asset_extras, conf, default_batch="stable") == expected


@pytest.mark.parametrize(
    ("trigger", "retrain_by_drift", "expected"),
    [
        (Trigger("b", "schedule", False), False, False),
        (Trigger("b", "schedule", False), True, True),
        (Trigger("b", "data", False), False, True),
        (Trigger("b", "manual", True), False, True),
        (Trigger("b", "manual", False), False, False),
    ],
)
def test_should_retrain_decision_table(trigger: Trigger, retrain_by_drift: bool, expected: bool) -> None:
    """Ловит переобучение по расписанию без дрейфа и пропуск переобучения при новых данных или force.

    Таблица решений по трём условиям: источник запуска, force, решение проверки дрейфа.
    """
    assert should_retrain(trigger, {"retrain": retrain_by_drift}) is expected
