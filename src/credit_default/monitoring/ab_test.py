"""Оценка A/B-теста: размеченные клиенты отправляются в сервис, качество версий сравнивается по ответам.

Вариант клиента сервис выбирает сам по X-Client-ID, версия модели приходит в заголовке X-Model-Version.
Разность ROC-AUC версий оценивается бутстрэпом: вывод о победителе делается, только если 95-процентный
интервал разности не содержит нуля.
"""

import argparse
import json
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from credit_default.config import REPORTS_DIR, TARGET, TEST_PATH, THRESHOLD

AB_REPORT_PATH = REPORTS_DIR / "ab_test.json"


def query(url: str, clients: pd.DataFrame) -> pd.DataFrame:
    """Отправляет каждого клиента в /predict и возвращает версию модели и вероятность для каждой строки.

    Идентификатор клиента строится из индекса строки, поэтому повторный прогон назначает те же варианты.
    """
    rows = []
    for index, features in clients.drop(columns=TARGET).iterrows():
        request = urllib.request.Request(
            f"{url}/predict",
            data=json.dumps(features.to_dict()).encode(),
            headers={"Content-Type": "application/json", "X-Client-ID": f"client-{index}"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            body = json.loads(response.read())
            rows.append({"version": response.headers["X-Model-Version"], "probability": body["probability"]})
    return pd.DataFrame(rows, index=clients.index).assign(**{TARGET: clients[TARGET]})


def group_metrics(group: pd.DataFrame) -> dict[str, float]:
    """Считает размер группы, долю дефолтов, ROC-AUC и долю одобренных (прогноз «не дефолт»)."""
    return {
        "clients": len(group),
        "default_rate": float(group[TARGET].mean()),
        "roc_auc": float(roc_auc_score(group[TARGET], group["probability"])),
        "approval_rate": float((group["probability"] < THRESHOLD).mean()),
    }


def bootstrap_difference(a: pd.DataFrame, b: pd.DataFrame, rounds: int, seed: int) -> tuple[float, float]:
    """Возвращает 95-процентный бутстрэп-интервал разности ROC-AUC (b минус a).

    Группы пересэмплируются независимо: клиенты разных вариантов не пересекаются.
    """
    rng = np.random.default_rng(seed)
    differences = []
    for _ in range(rounds):
        sample_a = a.iloc[rng.integers(0, len(a), len(a))]
        sample_b = b.iloc[rng.integers(0, len(b), len(b))]
        differences.append(
            roc_auc_score(sample_b[TARGET], sample_b["probability"])
            - roc_auc_score(sample_a[TARGET], sample_a["probability"])
        )
    low, high = np.percentile(differences, [2.5, 97.5])
    return float(low), float(high)


def evaluate(results: pd.DataFrame, control: str, rounds: int = 1000, seed: int = 0) -> dict[str, Any]:
    """Сравнивает контрольную версию control с другой версией и называет победителя при значимой разнице."""
    versions = sorted(results["version"].unique())
    if len(versions) != 2 or control not in versions:
        raise ValueError(f"Нужны ровно две версии, одна из них {control}; получено {versions}")
    treatment = next(version for version in versions if version != control)
    a, b = results[results["version"] == control], results[results["version"] == treatment]
    low, high = bootstrap_difference(a, b, rounds, seed)
    significant = low > 0 or high < 0
    winner = (treatment if low > 0 else control) if significant else None
    return {
        "control": control,
        "treatment": treatment,
        "groups": {control: group_metrics(a), treatment: group_metrics(b)},
        "roc_auc_difference": group_metrics(b)["roc_auc"] - group_metrics(a)["roc_auc"],
        "ci95": [low, high],
        "significant": significant,
        "winner": winner,
    }


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Разбирает адрес сервиса, контрольную версию, число клиентов и путь отчёта."""
    parser = argparse.ArgumentParser(description="Оценка A/B-теста версий модели")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--control", default="mlp-onnx-fp32", help="версия модели варианта a")
    parser.add_argument("--rows", type=int, default=None, help="число клиентов тестовой выборки, по умолчанию все")
    parser.add_argument("--output", type=Path, default=AB_REPORT_PATH)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Прогоняет тестовую выборку через сервис, пишет отчёт сравнения версий и печатает вывод."""
    args = parse_args(argv)
    clients = pd.read_csv(TEST_PATH)
    if args.rows is not None:
        clients = clients.head(args.rows)
    report = evaluate(query(args.url.rstrip("/"), clients), args.control)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    for version, metrics in report["groups"].items():
        print(f"ab_test: {version} clients={metrics['clients']} roc_auc={metrics['roc_auc']:.4f}")
    low, high = report["ci95"]
    print(f"ab_test: difference={report['roc_auc_difference']:+.4f} ci95=[{low:+.4f}, {high:+.4f}]")
    print(f"ab_test: winner={report['winner']}")


if __name__ == "__main__":
    main()
