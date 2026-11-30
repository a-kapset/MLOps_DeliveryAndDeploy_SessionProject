"""Стадия export_onnx: экспорт MLP в ONNX и проверка корректности конвертации."""

import json
import sys
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import numpy.typing as npt
import onnx
import pandas as pd
import torch

from credit_default.config import TARGET, TEST_PATH, THRESHOLD, load_params
from credit_default.nn.network import CreditMLP, ProbabilityModel, load_network, predict_proba
from credit_default.nn.paths import ONNX_PATH, ONNX_VALIDATION_PATH, PREPROCESSOR_PATH, WEIGHTS_PATH
from credit_default.nn.runtime import OnnxModel

INPUT_NAME = "features"
OUTPUT_NAME = "probability"


def export_onnx(network: CreditMLP, path: Path) -> None:
    """Экспортирует сеть с сигмоидой на выходе в один файл ONNX с динамическим размером батча."""
    example = torch.zeros(2, network.config["n_features"])
    torch.onnx.export(
        ProbabilityModel(network).eval(),
        (example,),
        path,
        input_names=[INPUT_NAME],
        output_names=[OUTPUT_NAME],
        dynamic_shapes={"x": {0: torch.export.Dim("batch")}},
        external_data=False,
    )


def validate_conversion(
    network: CreditMLP, path: Path, features: npt.NDArray[np.float32], tolerance: float
) -> dict[str, Any]:
    """Сравнивает вероятности PyTorch и ONNX Runtime на одних данных и возвращает отчёт.

    Конвертация корректна, если граф проходит onnx.checker, расхождение вероятностей не превышает tolerance,
    классы при пороге THRESHOLD совпадают, а модель принимает батч из одной строки и из всех строк.
    """
    onnx.checker.check_model(onnx.load(path), full_check=True)
    model = OnnxModel(path)
    expected = predict_proba(network, features)
    actual = model.predict_proba(features)
    diff = np.abs(expected - actual)
    single = model.predict_proba(features[:1])
    report: dict[str, Any] = {
        "rows": len(features),
        "tolerance": tolerance,
        "max_abs_diff": float(diff.max()),
        "mean_abs_diff": float(diff.mean()),
        "label_mismatches": int(((expected >= THRESHOLD) != (actual >= THRESHOLD)).sum()),
        "single_row_abs_diff": float(abs(single[0] - expected[0])),
    }
    report["passed"] = (
        report["max_abs_diff"] <= tolerance
        and report["label_mismatches"] == 0
        and report["single_row_abs_diff"] <= tolerance
    )
    return report


def main() -> None:
    """Выполняет стадию export_onnx; завершает процесс с кодом 1, если конвертация не прошла проверку."""
    params = load_params("export_onnx")
    network = load_network(WEIGHTS_PATH)
    test = pd.read_csv(TEST_PATH)
    features = np.asarray(joblib.load(PREPROCESSOR_PATH).transform(test.drop(columns=TARGET)), dtype=np.float32)
    export_onnx(network, ONNX_PATH)
    report = validate_conversion(network, ONNX_PATH, features, params["tolerance"])
    ONNX_VALIDATION_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"export_onnx: passed={report['passed']}, max_abs_diff={report['max_abs_diff']:.2e}")
    if not report["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
