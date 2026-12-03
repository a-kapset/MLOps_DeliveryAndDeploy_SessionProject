"""Тесты генерации батчей для мониторинга дрейфа."""

import numpy as np
import pandas as pd
import pytest

from credit_default.config import TARGET
from credit_default.features.build_features import PAY_STATUS
from credit_default.monitoring.simulate import concept_shift_batch, covariate_shift_batch, stable_batch

ROWS = 300
SEED = 7


@pytest.fixture
def source() -> pd.DataFrame:
    """Клиенты трёх классов: должники, платящие с просрочкой и платящие вовремя."""
    rng = np.random.default_rng(0)
    data = pd.DataFrame({column: rng.integers(-2, 3, size=ROWS) for column in PAY_STATUS})
    data["AGE"] = rng.integers(21, 70, size=ROWS)
    data[TARGET] = rng.integers(0, 2, size=ROWS)
    return data


def eligible_mask(batch: pd.DataFrame) -> pd.Series:
    """Строки, которым сценарий кризиса может поменять метку: метка 0 и ни одной просрочки."""
    return (batch[TARGET] == 0) & (batch[PAY_STATUS] <= 0).all(axis=1)


def test_concept_shift_changes_only_labels_of_on_time_payers(source: pd.DataFrame) -> None:
    """Ловит сценарий, который меняет признаки или метки должников и клиентов с просрочкой.

    Разбиение на классы эквивалентности: должники, метка 0 с просрочкой, метка 0 без просрочки.
    Сравнение с тем же случайным порядком строк, что даёт stable_batch с тем же seed.
    """
    original = stable_batch(source, ROWS, SEED)

    shifted = concept_shift_batch(source, ROWS, SEED, flip_share=0.5)

    changed = shifted[TARGET] != original[TARGET]
    assert shifted.drop(columns=TARGET).equals(original.drop(columns=TARGET))
    assert not (changed & ~eligible_mask(original)).any()


@pytest.mark.parametrize("flip_share", [0.0, 0.5, 1.0])
def test_concept_shift_flips_requested_share(source: pd.DataFrame, flip_share: float) -> None:
    """Ловит неверное число перевёрнутых меток, в том числе долю, отсчитанную от всех клиентов без просрочки.

    Граничные значения доли 0 и 1 и внутренняя точка 0.5.
    """
    original = stable_batch(source, ROWS, SEED)

    shifted = concept_shift_batch(source, ROWS, SEED, flip_share)

    assert (shifted[TARGET] != original[TARGET]).sum() == round(flip_share * eligible_mask(original).sum())


def test_covariate_shift_makes_clients_younger(source: pd.DataFrame) -> None:
    """Ловит ошибку знака в весах отбора: батч должен смещаться к молодым клиентам, а не к старшим."""
    batch = covariate_shift_batch(source, ROWS, SEED, age_scale=8)

    assert batch["AGE"].median() < source["AGE"].median() - 10
