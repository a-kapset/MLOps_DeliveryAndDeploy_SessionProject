"""Тесты экспорта в ONNX и проверки конвертации."""

from pathlib import Path

import numpy as np
import pytest
import torch

from credit_default.nn.export import export_onnx, validate_conversion
from credit_default.nn.network import CreditMLP

TOLERANCE = 1e-5


@pytest.fixture(scope="module")
def exported(tmp_path_factory: pytest.TempPathFactory) -> tuple[CreditMLP, Path]:
    """Экспортирует необученную сеть один раз на модуль: экспорт занимает секунды."""
    torch.manual_seed(0)
    network = CreditMLP(5, [8, 4], dropout=0.2)
    path = tmp_path_factory.mktemp("onnx") / "model.onnx"
    export_onnx(network, path)
    return network, path


def make_features(rows: int) -> np.ndarray[tuple[int, int], np.dtype[np.float32]]:
    """Возвращает воспроизводимую матрицу из пяти признаков."""
    return np.random.default_rng(0).normal(size=(rows, 5)).astype(np.float32)


@pytest.mark.parametrize("rows", [1, 2, 64])
def test_exported_model_matches_torch_for_any_batch(exported: tuple[CreditMLP, Path], rows: int) -> None:
    """Ловит экспорт с фиксированным размером батча и расхождение графа ONNX с сетью PyTorch.

    Граничные значения размера батча: одна строка, размер примера при экспорте, больше примера.
    """
    network, path = exported

    report = validate_conversion(network, path, make_features(rows), TOLERANCE)

    assert report["passed"], report


def test_validation_rejects_model_with_other_weights(exported: tuple[CreditMLP, Path]) -> None:
    """Ловит проверку, которая пропускает любую модель: файл ONNX от сети с другими весами должен быть отклонён.

    Таблица решений: веса совпадают → passed, веса различаются → не passed.
    """
    _, path = exported
    torch.manual_seed(1)
    other = CreditMLP(5, [8, 4], dropout=0.2)

    report = validate_conversion(other, path, make_features(64), TOLERANCE)

    assert not report["passed"]
