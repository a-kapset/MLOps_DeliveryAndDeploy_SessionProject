"""Автоматическая проверка новой версии модели (challenger) перед переводом её в champion.

Проверки: качество на свежих размеченных данных не хуже текущей модели, качество на старой тестовой выборке
не ниже порога (модель не забыла прежних клиентов), доля прогнозов «дефолт» в разумных пределах,
просрочка платежа повышает вероятность дефолта, время прогноза одной строки в пределах бюджета.
"""

import argparse
import json
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from credit_default.api.predictor import Predictor, load_predictor
from credit_default.config import TARGET, TEST_PATH, THRESHOLD, load_params
from credit_default.retraining.retrain import MODEL_FILE, PREPROCESSOR_FILE, RECENT_FILE


@dataclass(frozen=True)
class Check:
    """Результат одной проверки: имя, прошла ли, измеренное значение и условие."""

    name: str
    passed: bool
    value: float
    condition: str


def roc_auc(model: Predictor, clients: pd.DataFrame) -> float:
    """Считает ROC-AUC модели на размеченных клиентах."""
    return float(roc_auc_score(clients[TARGET], model.predict_proba(clients.drop(columns=TARGET))))


def check_not_worse(challenger_auc: float, champion_auc: float, max_drop: float) -> Check:
    """Новая версия на свежих данных не хуже текущей больше чем на max_drop (проверка не меньшей эффективности)."""
    difference = challenger_auc - champion_auc
    return Check("recent_roc_auc_vs_champion", difference >= -max_drop, difference, f">= -{max_drop}")


def check_floor(test_auc: float, minimum: float) -> Check:
    """ROC-AUC на старой тестовой выборке не ниже минимума: модель не потеряла прежних клиентов."""
    return Check("test_roc_auc", test_auc >= minimum, test_auc, f">= {minimum}")


def check_default_share(probabilities: np.ndarray[Any, np.dtype[np.float64]], low: float, high: float) -> Check:
    """Доля прогнозов «дефолт» в пределах [low, high]: вырожденная модель отвечает всем одно и то же."""
    share = float((probabilities >= THRESHOLD).mean())
    return Check("default_share", low <= share <= high, share, f"[{low}, {high}]")


def check_delay_raises_risk(model: Predictor, clients: pd.DataFrame, months: int) -> Check:
    """Просрочка последнего платежа на months месяцев в среднем повышает вероятность дефолта.

    Поведенческий тест: у тех же клиентов PAY_1 заменяется с 0 на months, остальные признаки не меняются.
    """
    features = clients.drop(columns=TARGET)
    on_time = model.predict_proba(features.assign(PAY_1=0))
    delayed = model.predict_proba(features.assign(PAY_1=months))
    increase = float((delayed - on_time).mean())
    return Check("delay_raises_risk", increase > 0, increase, "> 0")


def check_latency(model: Predictor, client: pd.DataFrame, limit_ms: float, repeats: int = 200) -> Check:
    """p95 времени прогноза одной строки (предобработка и модель) не превышает limit_ms."""
    timings = []
    for _ in range(repeats):
        start = time.perf_counter()
        model.predict_proba(client)
        timings.append((time.perf_counter() - start) * 1000)
    p95 = float(np.percentile(timings, 95))
    return Check("latency_p95_ms", p95 <= limit_ms, p95, f"<= {limit_ms}")


def run_checks(
    challenger: Predictor, champion: Predictor, recent: pd.DataFrame, test: pd.DataFrame, params: dict[str, Any]
) -> list[Check]:
    """Выполняет все проверки новой версии с порогами из params.yaml."""
    recent_features = recent.drop(columns=TARGET)
    return [
        check_not_worse(roc_auc(challenger, recent), roc_auc(champion, recent), params["max_roc_auc_drop"]),
        check_floor(roc_auc(challenger, test), params["min_test_roc_auc"]),
        check_default_share(
            challenger.predict_proba(recent_features), params["min_default_share"], params["max_default_share"]
        ),
        check_delay_raises_risk(challenger, recent, params["delay_months"]),
        check_latency(challenger, recent_features.head(1), params["max_latency_ms"]),
    ]


def load_model_dir(path: Path) -> Predictor:
    """Загружает модель из каталога с model.onnx и preprocessor.joblib."""
    return load_predictor(path / MODEL_FILE, path / PREPROCESSOR_FILE)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Разбирает каталоги новой и текущей версий и путь отчёта."""
    parser = argparse.ArgumentParser(description="Автоматическая проверка новой версии модели")
    parser.add_argument("--challenger", type=Path, required=True)
    parser.add_argument("--champion", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Проверяет новую версию, пишет отчёт и печатает последней строкой JSON с итогом.

    Код возврата 0 и при провале: решение принимает оркестратор по полю passed, а не по падению задачи.
    """
    args = parse_args(argv)
    checks = run_checks(
        load_model_dir(args.challenger),
        load_model_dir(args.champion),
        pd.read_csv(args.challenger / RECENT_FILE),
        pd.read_csv(TEST_PATH),
        load_params("retraining")["checks"],
    )
    passed = all(check.passed for check in checks)
    report = {"passed": passed, "checks": [asdict(check) for check in checks]}
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    for check in checks:
        print(f"validate: {check.name}={check.value:.4f} {check.condition} {'ok' if check.passed else 'FAILED'}")
    print(json.dumps({"passed": passed, "failed": [check.name for check in checks if not check.passed]}))


if __name__ == "__main__":
    main()
