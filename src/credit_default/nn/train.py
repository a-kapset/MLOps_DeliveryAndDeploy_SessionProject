"""Стадия train_nn: обучение MLP с ранней остановкой, выбор архитектуры и трекинг в MLflow."""

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import joblib
import mlflow
import numpy as np
import numpy.typing as npt
import pandas as pd
import torch
from dotenv import load_dotenv
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split
from torch import nn

from credit_default.config import PROJECT_ROOT, TARGET, TEST_PATH, TRAIN_PATH, load_params
from credit_default.models.evaluate import compute_metrics, plot_roc_curve
from credit_default.models.pipeline import build_preprocessor
from credit_default.nn.network import CreditMLP, predict_proba, save_network
from credit_default.nn.paths import MODELS_DIR, NN_METRICS_PATH, NN_ROC_CURVE_PATH, PREPROCESSOR_PATH, WEIGHTS_PATH

EXPERIMENT_NAME = "credit-default-nn"

Features = npt.NDArray[np.float32]
EpochLogger = Callable[[dict[str, float], int], object]


@dataclass
class TrainResult:
    """Итог обучения одной архитектуры: сеть с лучшими весами, ROC-AUC на валидации и число эпох до остановки."""

    name: str
    network: CreditMLP
    val_roc_auc: float
    epochs: int


def train_network(
    network: CreditMLP,
    fit: tuple[Features, npt.NDArray[np.float32]],
    val: tuple[Features, npt.NDArray[np.float32]],
    params: dict[str, Any],
    log_epoch: EpochLogger,
) -> tuple[float, int]:
    """Обучает сеть Adam по BCE на логитах и возвращает лучший ROC-AUC на валидации и число пройденных эпох.

    Обучение останавливается, когда ROC-AUC на валидации не растёт patience эпох подряд;
    в сети остаются веса лучшей эпохи. Метрики каждой эпохи передаются в log_epoch вместе с номером эпохи.
    """
    generator = torch.Generator().manual_seed(params["random_state"])
    x_fit, y_fit = torch.from_numpy(fit[0]), torch.from_numpy(fit[1])
    optimizer = torch.optim.Adam(network.parameters(), lr=params["lr"], weight_decay=params["weight_decay"])
    loss_fn = nn.BCEWithLogitsLoss()
    best_auc, best_state, stale, epoch = 0.0, copy.deepcopy(network.state_dict()), 0, 0
    for epoch in range(1, params["max_epochs"] + 1):
        network.train()
        order = torch.randperm(len(x_fit), generator=generator)
        total = 0.0
        for start in range(0, len(order), params["batch_size"]):
            batch = order[start : start + params["batch_size"]]
            optimizer.zero_grad()
            loss = loss_fn(network(x_fit[batch]), y_fit[batch])
            loss.backward()
            optimizer.step()
            total += loss.item() * len(batch)
        auc = float(roc_auc_score(val[1], predict_proba(network, val[0])))
        log_epoch({"train_loss": total / len(order), "val_roc_auc": auc}, epoch)
        if auc > best_auc:
            best_auc, best_state, stale = auc, copy.deepcopy(network.state_dict()), 0
        else:
            stale += 1
            if stale >= params["patience"]:
                break
    network.load_state_dict(best_state)
    network.eval()
    return best_auc, epoch


def search_architecture(
    fit: tuple[Features, npt.NDArray[np.float32]],
    val: tuple[Features, npt.NDArray[np.float32]],
    params: dict[str, Any],
) -> list[TrainResult]:
    """Обучает каждую архитектуру из params.yaml во вложенном run MLflow с одним и тем же начальным seed."""
    results = []
    for name, hidden in params["architectures"].items():
        torch.manual_seed(params["random_state"])
        network = CreditMLP(fit[0].shape[1], hidden, params["dropout"])
        with mlflow.start_run(run_name=f"mlp-{name}", nested=True):
            mlflow.log_params({"hidden": hidden, "parameters": sum(p.numel() for p in network.parameters())})
            val_roc_auc, epochs = train_network(
                network, fit, val, params, lambda metrics, epoch: mlflow.log_metrics(metrics, step=epoch)
            )
            mlflow.log_metrics({"best_val_roc_auc": val_roc_auc, "epochs": epochs})
        results.append(TrainResult(name, network, val_roc_auc, epochs))
    return results


def main() -> None:
    """Выполняет стадию train_nn: предобработка, перебор архитектур, оценка лучшей на тесте, сохранение артефактов."""
    load_dotenv(PROJECT_ROOT / ".env")
    params = load_params("train_nn")
    torch.use_deterministic_algorithms(True)
    train, test = pd.read_csv(TRAIN_PATH), pd.read_csv(TEST_PATH)
    fit_frame, val_frame = train_test_split(
        train, test_size=params["val_size"], stratify=train[TARGET], random_state=params["random_state"]
    )
    preprocessor = build_preprocessor().fit(fit_frame.drop(columns=TARGET))

    def encode(frame: pd.DataFrame) -> tuple[Features, npt.NDArray[np.float32]]:
        """Превращает таблицу в матрицу признаков и вектор целевой переменной типа float32."""
        features = np.asarray(preprocessor.transform(frame.drop(columns=TARGET)), dtype=np.float32)
        return features, frame[TARGET].to_numpy(dtype=np.float32)

    fit, val, held_out = encode(fit_frame), encode(val_frame), encode(test)
    mlflow.set_experiment(EXPERIMENT_NAME)
    with mlflow.start_run(run_name="mlp"):
        results = search_architecture(fit, val, params)
        best = max(results, key=lambda result: result.val_roc_auc)
        y_proba = predict_proba(best.network, held_out[0])
        test_metrics = compute_metrics(test[TARGET], y_proba)
        figure = plot_roc_curve(test[TARGET], y_proba)
        logged = {key: value for key, value in params.items() if key != "architectures"}
        mlflow.log_params({"model": "mlp", "architecture": best.name, **best.network.config, **logged})
        mlflow.log_metrics({"val_roc_auc": best.val_roc_auc, **{f"test_{k}": v for k, v in test_metrics.items()}})
        mlflow.log_figure(figure, "roc_curve.png")

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(preprocessor, PREPROCESSOR_PATH)
    save_network(best.network, WEIGHTS_PATH)
    report = {
        "model": "mlp",
        "architecture": best.name,
        "hidden": best.network.config["hidden"],
        "parameters": sum(p.numel() for p in best.network.parameters()),
        "candidates": {result.name: {"val_roc_auc": result.val_roc_auc, "epochs": result.epochs} for result in results},
        "val_roc_auc": best.val_roc_auc,
        "test": test_metrics,
    }
    NN_METRICS_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    figure.savefig(NN_ROC_CURVE_PATH)
    print(f"train_nn: best={best.name}, val_roc_auc={best.val_roc_auc:.4f}, test_roc_auc={test_metrics['roc_auc']:.4f}")


if __name__ == "__main__":
    main()
