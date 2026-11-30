"""Архитектура многослойного перцептрона (MLP) и расчёт вероятностей дефолта."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import torch
from torch import Tensor, nn


class CreditMLP(nn.Module):
    """Перцептрон из блоков Linear → ReLU → Dropout с одним выходным логитом дефолта."""

    def __init__(self, n_features: int, hidden: Sequence[int], dropout: float) -> None:
        """Строит слои по списку ширин hidden."""
        super().__init__()
        self.config: dict[str, Any] = {"n_features": n_features, "hidden": list(hidden), "dropout": dropout}
        layers: list[nn.Module] = []
        width = n_features
        for size in hidden:
            layers += [nn.Linear(width, size), nn.ReLU(), nn.Dropout(dropout)]
            width = size
        layers.append(nn.Linear(width, 1))
        self.layers = nn.Sequential(*layers)

    def forward(self, x: Tensor) -> Tensor:
        """Возвращает логиты формы (N,)."""
        logits: Tensor = self.layers(x)
        return logits.squeeze(1)


class ProbabilityModel(nn.Module):
    """Обёртка для экспорта и инференса: сигмоида поверх логитов, выход — вероятность дефолта формы (N,)."""

    def __init__(self, network: CreditMLP) -> None:
        """Сохраняет обученную сеть."""
        super().__init__()
        self.network = network

    def forward(self, x: Tensor) -> Tensor:
        """Возвращает вероятности формы (N,)."""
        return torch.sigmoid(self.network(x))


def predict_proba(network: CreditMLP, features: npt.NDArray[np.float32]) -> npt.NDArray[np.float64]:
    """Считает вероятности дефолта в режиме инференса, без Dropout и градиентов."""
    model = ProbabilityModel(network).eval()
    with torch.inference_mode():
        proba = model(torch.from_numpy(features))
    return np.asarray(proba.numpy(), dtype=np.float64)


def save_network(network: CreditMLP, path: Path) -> None:
    """Сохраняет веса вместе с параметрами архитектуры, чтобы сеть восстанавливалась без params.yaml."""
    torch.save({"config": network.config, "state_dict": network.state_dict()}, path)


def load_network(path: Path) -> CreditMLP:
    """Восстанавливает сеть из файла, записанного save_network."""
    checkpoint = torch.load(path, weights_only=True)
    network = CreditMLP(**checkpoint["config"])
    network.load_state_dict(checkpoint["state_dict"])
    return network.eval()
