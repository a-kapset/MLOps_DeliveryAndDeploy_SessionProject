"""Тесты проверки дрейфа: решение по порогам, разбор результатов Evidently, метрики для Pushgateway."""

from typing import Any

import numpy as np
import pandas as pd
import pytest
from prometheus_client import generate_latest

from credit_default.config import TARGET
from credit_default.monitoring.drift import (
    PROBABILITY,
    Decision,
    Thresholds,
    build_registry,
    build_report,
    check_batch,
    decide,
    feature_columns,
    to_dataset,
)

THRESHOLDS = Thresholds(drift_share=0.3, max_roc_auc_drop=0.25, baseline_roc_auc=0.75)
DECAYED = 0.49


@pytest.mark.parametrize(
    ("drift_share", "roc_auc", "expected"),
    [
        (0.29, 0.75, Decision(data_drift=False, performance_decay=False, concept_drift=False, retrain=False)),
        (0.3, 0.75, Decision(data_drift=True, performance_decay=False, concept_drift=False, retrain=True)),
        (0.0, 0.5, Decision(data_drift=False, performance_decay=False, concept_drift=False, retrain=False)),
        (0.0, DECAYED, Decision(data_drift=False, performance_decay=True, concept_drift=True, retrain=True)),
        (0.5, DECAYED, Decision(data_drift=True, performance_decay=True, concept_drift=False, retrain=True)),
        (0.0, None, Decision(data_drift=False, performance_decay=False, concept_drift=False, retrain=False)),
    ],
)
def test_decide_follows_decision_table(drift_share: float, roc_auc: float | None, expected: Decision) -> None:
    """Ловит неверную комбинацию флагов: concept drift при дрейфе данных, решение по батчу без меток.

    Таблица решений по двум условиям (дрейф данных, падение качества) плюс батч без меток;
    граничные значения: доля ровно на пороге (дрейф есть), ROC-AUC ровно на допуске (падения нет).
    """
    assert decide(drift_share, roc_auc, THRESHOLDS) == expected


def make_clients(rows: int, seed: int) -> pd.DataFrame:
    """Синтетические клиенты с прогнозом модели и меткой; категориальные колонки как в данных."""
    rng = np.random.default_rng(seed)
    return pd.DataFrame(
        {
            "LIMIT_BAL": rng.normal(150000, 50000, rows),
            "SEX": rng.integers(1, 3, rows),
            "EDUCATION": rng.integers(1, 5, rows),
            "MARRIAGE": rng.integers(1, 4, rows),
            "AGE": rng.normal(35, 8, rows),
            PROBABILITY: rng.uniform(0, 1, rows),
            TARGET: rng.integers(0, 2, rows),
        }
    )


def test_check_batch_attributes_drift_to_shifted_feature() -> None:
    """Ловит ошибку разбора результатов Evidently: оценки дрейфа, приписанные не тем признакам.

    Сдвинут только возраст; признаком с дрейфом должен оказаться ровно AGE.
    """
    reference = make_clients(600, seed=1)
    current = make_clients(400, seed=2).assign(AGE=lambda data: data["AGE"] + 20)

    summary = check_batch(reference, current, THRESHOLDS, html_path=None)

    assert {feature for feature, score in summary["feature_scores"].items() if score >= 0.1} == {"AGE"}


def test_report_uses_decision_threshold_for_dataset_drift() -> None:
    """Ловит расхождение HTML-отчёта с решением: без порога пресет Evidently судит о дрейфе набора по своим 0,5.

    Покрытие операторов: порог из параметров проверки должен дойти до метрики доли признаков с дрейфом.
    """
    reference = make_clients(200, seed=1)
    current = make_clients(200, seed=2)
    features = feature_columns(current)

    snapshot = build_report(features, labelled=False, drift_share=THRESHOLDS.drift_share).run(
        to_dataset(current, features, False), to_dataset(reference, features, False)
    )

    configs = [metric["config"] for metric in snapshot.dict()["metrics"]]
    assert [config["drift_share"] for config in configs if config["type"].endswith("DriftedColumnsCount")] == [0.3]


def test_registry_of_unlabelled_batch_has_no_quality_metrics() -> None:
    """Ловит отправку качества и падения качества для батча без меток: ноль на дашборде читался бы как авария."""
    summary: dict[str, Any] = {
        "rows": 100,
        "labelled": False,
        "drift_share": 0.0,
        "drifted_columns": 0,
        "feature_scores": {"AGE": 0.01},
        "prediction_drift": 0.02,
        "target_drift": None,
        "quality": None,
        "decision": {"data_drift": False, "performance_decay": False, "concept_drift": False, "retrain": False},
    }

    exposition = generate_latest(build_registry(summary)).decode()

    assert "drift_model_quality" not in exposition and 'kind="performance"' not in exposition
