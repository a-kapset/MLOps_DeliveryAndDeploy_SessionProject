"""Тесты оценки A/B-теста."""

import numpy as np
import pandas as pd
import pytest

from credit_default.config import TARGET
from credit_default.monitoring.ab_test import evaluate


def make_group(version: str, noise: float, rows: int, seed: int) -> pd.DataFrame:
    """Группа клиентов одной версии; чем больше шум вероятности, тем хуже модель различает классы."""
    rng = np.random.default_rng(seed)
    labels = rng.integers(0, 2, rows)
    probability = np.clip(labels * 0.3 + 0.35 + rng.normal(0, noise, rows), 0, 1)
    return pd.DataFrame({"version": version, "probability": probability, TARGET: labels})


def test_better_treatment_wins() -> None:
    """Ловит перепутанные группы и неверный знак разности: побеждать должна версия с лучшим ROC-AUC.

    Класс эквивалентности «разница значима»: версия b заметно точнее контрольной.
    """
    results = pd.concat([make_group("a", noise=0.6, rows=800, seed=1), make_group("b", noise=0.1, rows=800, seed=2)])

    report = evaluate(results, control="a", rounds=200)

    assert (report["winner"], report["ci95"][0] > 0) == ("b", True)


def test_equal_models_have_no_winner() -> None:
    """Ловит вывод о победителе, когда интервал разности содержит ноль.

    Класс эквивалентности «разницы нет»: обе версии одного качества, отличается только выборка клиентов.
    """
    results = pd.concat([make_group("a", noise=0.3, rows=800, seed=3), make_group("b", noise=0.3, rows=800, seed=4)])

    report = evaluate(results, control="a", rounds=200)

    assert report["winner"] is None


def test_single_version_is_rejected() -> None:
    """Ловит отчёт по одной версии: если сервис не включил A/B, сравнивать нечего."""
    with pytest.raises(ValueError, match="ровно две версии"):
        evaluate(make_group("a", noise=0.3, rows=50, seed=5), control="a", rounds=10)
