"""Стадия quantize: динамическое квантование ONNX-модели в INT8 и сравнение с исходной."""

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import numpy.typing as npt
import pandas as pd
from onnxruntime.quantization import QuantType, quantize_dynamic

from credit_default.config import TARGET, TEST_PATH, THRESHOLD
from credit_default.models.evaluate import compute_metrics
from credit_default.nn.paths import ONNX_INT8_PATH, ONNX_PATH, PREPROCESSOR_PATH, QUANTIZATION_PATH
from credit_default.nn.runtime import OnnxModel


def quantize(source: Path, target: Path) -> None:
    """Переводит веса линейных слоёв из float32 в int8; активации квантуются во время инференса."""
    quantize_dynamic(source, target, weight_type=QuantType.QInt8)


def compare(source: Path, target: Path, features: npt.NDArray[np.float32], y_true: pd.Series) -> dict[str, Any]:
    """Сравнивает исходную и квантованную модели: размер файла, метрики на тесте, расхождение вероятностей."""
    original = OnnxModel(source).predict_proba(features)
    quantized = OnnxModel(target).predict_proba(features)
    diff = np.abs(original - quantized)
    return {
        "fp32": {"size_bytes": source.stat().st_size, **compute_metrics(y_true, original)},
        "int8": {"size_bytes": target.stat().st_size, **compute_metrics(y_true, quantized)},
        "size_ratio": target.stat().st_size / source.stat().st_size,
        "max_abs_diff": float(diff.max()),
        "mean_abs_diff": float(diff.mean()),
        "changed_labels": int(((original >= THRESHOLD) != (quantized >= THRESHOLD)).sum()),
        "rows": len(features),
    }


def main() -> None:
    """Выполняет стадию quantize и записывает отчёт сравнения."""
    test = pd.read_csv(TEST_PATH)
    features = np.asarray(joblib.load(PREPROCESSOR_PATH).transform(test.drop(columns=TARGET)), dtype=np.float32)
    quantize(ONNX_PATH, ONNX_INT8_PATH)
    report = compare(ONNX_PATH, ONNX_INT8_PATH, features, test[TARGET])
    QUANTIZATION_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(
        f"quantize: size_ratio={report['size_ratio']:.2f}, "
        f"roc_auc {report['fp32']['roc_auc']:.4f} -> {report['int8']['roc_auc']:.4f}"
    )


if __name__ == "__main__":
    main()
