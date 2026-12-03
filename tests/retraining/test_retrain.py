"""Тесты подготовки данных для переобучения."""

import numpy as np
import pandas as pd

from credit_default.config import TARGET
from credit_default.retraining.retrain import build_training_set, split_batch


def make_batch(rows: int) -> pd.DataFrame:
    """Батч с уникальным идентификатором строки и сбалансированной меткой."""
    return pd.DataFrame({"row": np.arange(rows), TARGET: np.arange(rows) % 2})


def test_recent_part_never_reaches_training_set() -> None:
    """Ловит утечку: строки отложенной части батча попали бы в обучение, и проверка новой версии была бы завышена."""
    train = make_batch(10).assign(row=lambda frame: frame["row"] + 1000)
    batch_fit, recent = split_batch(make_batch(200), fit_share=0.5, seed=0)

    training = build_training_set(train, batch_fit, recent_weight=3)

    assert set(training["row"]).isdisjoint(recent["row"])


def test_new_rows_are_repeated_recent_weight_times() -> None:
    """Ловит неверный вес свежих данных: каждая строка батча должна попасть в обучение ровно recent_weight раз."""
    train = make_batch(10).assign(row=lambda frame: frame["row"] + 1000)
    batch_fit = make_batch(4)

    training = build_training_set(train, batch_fit, recent_weight=3)

    assert training["row"].value_counts().loc[[0, 1, 2, 3, 1000]].tolist() == [3, 3, 3, 3, 1]
