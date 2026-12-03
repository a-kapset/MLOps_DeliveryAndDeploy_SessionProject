"""Решения пайплайна переобучения: что запустило DAG, нужно ли переобучение, прошла ли новая версия проверку.

Модуль использует только стандартную библиотеку: его импортирует DAG в контейнере Airflow,
где зависимостей проекта нет.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

Reason = Literal["data", "schedule", "manual"]


@dataclass(frozen=True)
class Trigger:
    """Причина запуска: батч для проверки, источник запуска и принудительное переобучение."""

    batch: str
    reason: Reason
    force: bool


def resolve_trigger(asset_extras: list[dict[str, Any]], conf: dict[str, Any], default_batch: str) -> Trigger:
    """Определяет причину запуска DAG.

    Событие Asset о новом размеченном батче (data) важнее ручных параметров (manual), а запуск без того
    и другого считается плановым (schedule). Из нескольких событий берётся последнее.
    """
    if asset_extras:
        return Trigger(str(asset_extras[-1].get("batch", default_batch)), "data", False)
    if conf:
        return Trigger(str(conf.get("batch", default_batch)), "manual", bool(conf.get("force", False)))
    return Trigger(default_batch, "schedule", False)


def should_retrain(trigger: Trigger, drift_decision: dict[str, bool]) -> bool:
    """Переобучение нужно при новом размеченном батче, по принудительному запросу или по решению проверки дрейфа."""
    return trigger.reason == "data" or trigger.force or drift_decision["retrain"]


def read_drift_decision(summary_path: Path, batch: str) -> dict[str, bool]:
    """Читает решение проверки дрейфа для батча из сводки стадии drift."""
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    decision: dict[str, bool] = summary["batches"][batch]["decision"]
    return decision


def validation_passed(report_path: Path) -> bool:
    """Читает итог автоматической проверки новой версии."""
    return bool(json.loads(report_path.read_text(encoding="utf-8"))["passed"])
