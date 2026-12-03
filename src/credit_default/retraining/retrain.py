"""Переобучение нейросети с учётом нового размеченного батча.

Батч делится на две части: первая добавляется к обучающей выборке, вторая (recent) откладывается
для проверки новой версии. Архитектура берётся из последнего полного обучения (reports/nn_metrics.json),
перебор архитектур не повторяется. Результат: каталог с model.onnx, preprocessor.joblib, recent.csv
и metrics.json, который регистрируется в реестре моделей как новая версия.
"""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import joblib
import mlflow
import numpy as np
import numpy.typing as npt
import pandas as pd
import torch
from dotenv import load_dotenv
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from credit_default.config import PROJECT_ROOT, TARGET, TEST_PATH, TRAIN_PATH, load_params
from credit_default.models.evaluate import compute_metrics
from credit_default.models.pipeline import build_preprocessor
from credit_default.nn.export import export_onnx, validate_conversion
from credit_default.nn.network import CreditMLP
from credit_default.nn.paths import NN_METRICS_PATH
from credit_default.nn.runtime import OnnxModel
from credit_default.nn.train import train_network

EXPERIMENT_NAME = "credit-default-retraining"
MODEL_FILE = "model.onnx"
PREPROCESSOR_FILE = "preprocessor.joblib"
RECENT_FILE = "recent.csv"
METRICS_FILE = "metrics.json"

Features = npt.NDArray[np.float32]


def split_batch(batch: pd.DataFrame, fit_share: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Делит батч со стратификацией по метке на часть для обучения и отложенную часть recent."""
    fit, recent = train_test_split(batch, train_size=fit_share, stratify=batch[TARGET], random_state=seed)
    return fit.reset_index(drop=True), recent.reset_index(drop=True)


def build_training_set(train: pd.DataFrame, batch_fit: pd.DataFrame, recent_weight: int) -> pd.DataFrame:
    """Добавляет к обучающей выборке строки нового батча, повторённые recent_weight раз.

    Повтор поднимает вес свежих данных: тысяча новых строк иначе теряется среди 24 тысяч старых.
    """
    return pd.concat([train, *[batch_fit] * recent_weight], ignore_index=True)


def encode(preprocessor: Pipeline, frame: pd.DataFrame) -> tuple[Features, npt.NDArray[np.float32]]:
    """Превращает таблицу в матрицу признаков и вектор целевой переменной типа float32."""
    features = np.asarray(preprocessor.transform(frame.drop(columns=TARGET)), dtype=np.float32)
    return features, frame[TARGET].to_numpy(dtype=np.float32)


def retrain(train: pd.DataFrame, test: pd.DataFrame, batch: pd.DataFrame, output: Path) -> dict[str, Any]:
    """Обучает сеть заново, экспортирует её в ONNX и возвращает метрики на тесте и на отложенной части батча."""
    nn_params = load_params("train_nn")
    params = load_params("retraining")
    hidden = json.loads(NN_METRICS_PATH.read_text(encoding="utf-8"))["hidden"]
    batch_fit, recent = split_batch(batch, params["fit_share"], params["random_state"])
    data = build_training_set(train, batch_fit, params["recent_weight"])
    fit_frame, val_frame = train_test_split(
        data, test_size=nn_params["val_size"], stratify=data[TARGET], random_state=nn_params["random_state"]
    )
    preprocessor = build_preprocessor().fit(fit_frame.drop(columns=TARGET))
    fit, val = encode(preprocessor, fit_frame), encode(preprocessor, val_frame)
    torch.manual_seed(nn_params["random_state"])
    network = CreditMLP(fit[0].shape[1], hidden, nn_params["dropout"])
    with mlflow.start_run(run_name="mlp-retrain"):
        mlflow.log_params({"hidden": hidden, "rows": len(data), "batch_rows": len(batch), **params})
        val_roc_auc, epochs = train_network(
            network, fit, val, nn_params, lambda metrics, epoch: mlflow.log_metrics(metrics, step=epoch)
        )
        output.mkdir(parents=True, exist_ok=True)
        export_onnx(network, output / MODEL_FILE)
        joblib.dump(preprocessor, output / PREPROCESSOR_FILE)
        recent.to_csv(output / RECENT_FILE, index=False, lineterminator="\n")
        model = OnnxModel(output / MODEL_FILE)
        recent_features, _ = encode(preprocessor, recent)
        test_features, _ = encode(preprocessor, test)
        report = {
            "hidden": hidden,
            "epochs": epochs,
            "val_roc_auc": val_roc_auc,
            "rows": {"train": len(train), "batch_fit": len(batch_fit), "recent": len(recent)},
            "conversion": validate_conversion(network, output / MODEL_FILE, recent_features, 1e-5),
            "test": compute_metrics(test[TARGET], model.predict_proba(test_features)),
            "recent": compute_metrics(recent[TARGET], model.predict_proba(recent_features)),
        }
        mlflow.log_metrics(
            {
                "val_roc_auc": val_roc_auc,
                **{f"test_{name}": value for name, value in report["test"].items()},
                **{f"recent_{name}": value for name, value in report["recent"].items()},
            }
        )
    (output / METRICS_FILE).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Разбирает путь к размеченному батчу и каталог результата."""
    parser = argparse.ArgumentParser(description="Переобучение нейросети с новым размеченным батчем")
    parser.add_argument("--batch", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Переобучает модель и печатает последней строкой JSON с метриками: его забирает оркестратор."""
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args(argv)
    torch.use_deterministic_algorithms(True)
    mlflow.set_experiment(EXPERIMENT_NAME)
    report = retrain(pd.read_csv(TRAIN_PATH), pd.read_csv(TEST_PATH), pd.read_csv(args.batch), args.output)
    summary = {"test_roc_auc": report["test"]["roc_auc"], "recent_roc_auc": report["recent"]["roc_auc"]}
    print(json.dumps({**summary, "conversion_passed": report["conversion"]["passed"]}))


if __name__ == "__main__":
    main()
