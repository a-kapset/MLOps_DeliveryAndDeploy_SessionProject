"""Тесты цикла обучения перцептрона."""

from typing import Any

import numpy as np
import pytest
import torch
from sklearn.metrics import roc_auc_score

from credit_default.nn.network import CreditMLP, predict_proba
from credit_default.nn.train import train_network

Split = tuple[np.ndarray[tuple[int, int], np.dtype[np.float32]], np.ndarray[tuple[int], np.dtype[np.float32]]]


def make_split(rows: int = 64) -> Split:
    """Возвращает данные, где класс определяется знаком первого признака."""
    features = np.random.default_rng(0).normal(size=(rows, 3)).astype(np.float32)
    return features, (features[:, 0] > 0).astype(np.float32)


def make_params(**overrides: Any) -> dict[str, Any]:  # noqa: ANN401
    """Возвращает параметры обучения с переопределениями для конкретного теста."""
    params = {"random_state": 0, "lr": 0.01, "weight_decay": 0.0, "batch_size": 16, "max_epochs": 30, "patience": 3}
    return params | overrides


@pytest.mark.parametrize(("patience", "expected_epochs"), [(1, 2), (3, 4)])
def test_training_stops_after_patience_epochs_without_improvement(patience: int, expected_epochs: int) -> None:
    """Ловит раннюю остановку, которая не срабатывает или срабатывает на эпоху раньше или позже.

    Тестирование циклов: при нулевом шаге обучения метрика не растёт, цикл обязан выйти
    через patience эпох после первой, а не дойти до max_epochs.
    """
    torch.manual_seed(0)
    network = CreditMLP(3, [4], dropout=0.0)
    split = make_split()

    _, epochs = train_network(network, split, split, make_params(lr=0.0, patience=patience), lambda *_: None)

    assert epochs == expected_epochs


def test_training_keeps_weights_of_best_epoch() -> None:
    """Ловит возврат весов последней эпохи вместо лучшей: ROC-AUC сети после обучения не равен заявленному лучшему.

    Покрытие ветвей: ветка сохранения лучшего состояния и восстановление после цикла. Метки валидации случайны,
    поэтому метрика колеблется между эпохами и последняя эпоха не совпадает с лучшей.
    """
    torch.manual_seed(0)
    network = CreditMLP(3, [4], dropout=0.0)
    features, _ = make_split()
    val = (features, np.random.default_rng(1).integers(0, 2, size=len(features)).astype(np.float32))
    history: list[float] = []

    best, _ = train_network(
        network,
        make_split(),
        val,
        make_params(lr=0.5, patience=30),
        lambda metrics, _: history.append(metrics["val_roc_auc"]),
    )

    assert history[-1] != best
    assert roc_auc_score(val[1], predict_proba(network, val[0])) == best
