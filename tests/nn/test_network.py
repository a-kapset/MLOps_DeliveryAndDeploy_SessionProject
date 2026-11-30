"""Тесты перцептрона: режим инференса и сохранение весов."""

from pathlib import Path

import numpy as np
import torch

from credit_default.nn.network import CreditMLP, load_network, predict_proba, save_network


def make_features(rows: int = 16, columns: int = 5) -> np.ndarray[tuple[int, int], np.dtype[np.float32]]:
    """Возвращает воспроизводимую матрицу признаков float32."""
    return np.random.default_rng(0).normal(size=(rows, columns)).astype(np.float32)


def test_predict_proba_disables_dropout() -> None:
    """Ловит инференс в режиме обучения: с активным Dropout два вызова на одних данных дают разные вероятности.

    Переходы состояний: сеть переведена в train, predict_proba обязан считать в eval.
    """
    torch.manual_seed(0)
    network = CreditMLP(5, [8], dropout=0.5).train()
    features = make_features()

    first, second = predict_proba(network, features), predict_proba(network, features)

    assert np.array_equal(first, second)


def test_saved_network_restores_architecture_and_weights(tmp_path: Path) -> None:
    """Ловит потерю параметров архитектуры или весов при сохранении: восстановленная сеть считает иначе.

    Разбиение на классы эквивалентности: архитектура, отличная от значений по умолчанию в params.yaml.
    """
    torch.manual_seed(0)
    network = CreditMLP(5, [7, 3], dropout=0.1)
    features = make_features()
    path = tmp_path / "mlp.pt"

    save_network(network, path)

    assert np.array_equal(predict_proba(load_network(path), features), predict_proba(network, features))
