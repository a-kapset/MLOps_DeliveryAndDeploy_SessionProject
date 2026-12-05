"""Стадия drift: проверка батча клиентов на дрейф данных и падение качества модели через Evidently.

Эталон (reference) — обучающая выборка с прогнозами модели. Для каждого батча считаются дрейф каждого признака,
дрейф прогнозов, а для размеченного батча ещё дрейф целевой переменной и метрики качества.
Итог пишется в JSON и HTML-отчёт Evidently, метрики при заданном PUSHGATEWAY_URL уходят в Prometheus Pushgateway.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from evidently import BinaryClassification, DataDefinition, Dataset, Report
from evidently.metrics import F1Score, Precision, Recall, RocAuc, ValueDrift
from evidently.presets import DataDriftPreset
from prometheus_client import CollectorRegistry, Gauge, push_to_gateway

from credit_default.api.predictor import Predictor, load_predictor
from credit_default.config import TARGET, TRAIN_PATH, load_params
from credit_default.monitoring.paths import BATCHES_DIR, DRIFT_HTML_DIR, DRIFT_SUMMARY_PATH
from credit_default.nn.paths import NN_METRICS_PATH, ONNX_PATH, PREPROCESSOR_PATH

PROBABILITY = "probability"
CATEGORICAL = ["SEX", "EDUCATION", "MARRIAGE"]
NUM_METHOD = "wasserstein"
CAT_METHOD = "jensenshannon"
QUALITY_METRICS = {"RocAuc": "roc_auc", "Precision": "precision", "Recall": "recall", "F1Score": "f1"}
PUSH_JOB = "drift_monitor"


@dataclass(frozen=True)
class Thresholds:
    """Пороги решений: доля дрейфующих признаков и допустимое падение ROC-AUC относительно теста."""

    drift_share: float
    max_roc_auc_drop: float
    baseline_roc_auc: float


@dataclass(frozen=True)
class Decision:
    """Вывод по батчу: какие виды дрейфа найдены и нужно ли переобучение."""

    data_drift: bool
    performance_decay: bool
    concept_drift: bool
    retrain: bool


def decide(drift_share: float, roc_auc: float | None, thresholds: Thresholds) -> Decision:
    """Принимает решение по доле дрейфующих признаков и ROC-AUC размеченного батча.

    Дрейф данных — доля не меньше порога. Падение качества — ROC-AUC ниже эталонной больше чем на допуск.
    Падение качества без дрейфа данных означает, что изменилась связь признаков с дефолтом (concept drift).
    Без меток (roc_auc is None) о качестве ничего не известно, и падение не фиксируется.
    """
    data_drift = drift_share >= thresholds.drift_share
    decay = roc_auc is not None and roc_auc < thresholds.baseline_roc_auc - thresholds.max_roc_auc_drop
    return Decision(
        data_drift=data_drift,
        performance_decay=decay,
        concept_drift=decay and not data_drift,
        retrain=data_drift or decay,
    )


def with_probability(model: Predictor, data: pd.DataFrame) -> pd.DataFrame:
    """Добавляет к батчу колонку вероятности дефолта по модели; целевая колонка в модель не передаётся."""
    return data.assign(**{PROBABILITY: model.predict_proba(data.drop(columns=TARGET, errors="ignore"))})


def feature_columns(data: pd.DataFrame) -> list[str]:
    """Возвращает признаки клиента: все колонки, кроме целевой и прогноза."""
    return [column for column in data.columns if column not in (TARGET, PROBABILITY)]


def is_labelled(data: pd.DataFrame) -> bool:
    """Батч размечен, если в нём есть целевая колонка без пропусков."""
    return TARGET in data.columns and bool(data[TARGET].notna().all())


def build_report(features: list[str], labelled: bool, drift_share: float) -> Report:
    """Собирает отчёт Evidently: дрейф признаков и прогноза, для размеченного батча — цель и качество.

    Методы заданы явно: при выборе по умолчанию Evidently меняет тест в зависимости от размера батча,
    и оценки разных батчей становятся несравнимыми. Для обоих методов больше — значит сильнее дрейф.
    Порог доли признаков передаётся в пресет, чтобы вывод в HTML-отчёте совпадал с решением проверки.
    """
    metrics: list[Any] = [
        DataDriftPreset(columns=features, drift_share=drift_share, num_method=NUM_METHOD, cat_method=CAT_METHOD),
        ValueDrift(column=PROBABILITY, method=NUM_METHOD),
    ]
    if labelled:
        metrics += [ValueDrift(column=TARGET, method=CAT_METHOD), RocAuc(), Precision(), Recall(), F1Score()]
    return Report(metrics)


def to_dataset(data: pd.DataFrame, features: list[str], labelled: bool) -> Dataset:
    """Описывает типы колонок для Evidently; целевая колонка и бинарная классификация — только с метками."""
    numerical = [column for column in features if column not in CATEGORICAL] + [PROBABILITY]
    definition = DataDefinition(
        numerical_columns=numerical,
        categorical_columns=CATEGORICAL + ([TARGET] if labelled else []),
        classification=[BinaryClassification(target=TARGET, prediction_probas=PROBABILITY)] if labelled else None,
    )
    columns = numerical + CATEGORICAL + ([TARGET] if labelled else [])
    return Dataset.from_pandas(data[columns], data_definition=definition)


def summarize(metrics: list[dict[str, Any]]) -> dict[str, Any]:
    """Извлекает из результатов Evidently числа для решения и для Prometheus.

    Метрики распознаются по типу и колонке из их конфигурации, а не по порядку в отчёте.
    """
    summary: dict[str, Any] = {"feature_scores": {}, "target_drift": None, "quality": None}
    for metric in metrics:
        kind = metric["config"]["type"].rsplit(":", 1)[-1]
        value = metric["value"]
        if kind == "DriftedColumnsCount":
            summary["drifted_columns"] = int(value["count"])
            summary["drift_share"] = float(value["share"])
        elif kind == "ValueDrift" and metric["config"]["column"] == PROBABILITY:
            summary["prediction_drift"] = float(value)
        elif kind == "ValueDrift" and metric["config"]["column"] == TARGET:
            summary["target_drift"] = float(value)
        elif kind == "ValueDrift":
            summary["feature_scores"][metric["config"]["column"]] = float(value)
        elif kind in QUALITY_METRICS:
            summary["quality"] = (summary["quality"] or {}) | {QUALITY_METRICS[kind]: float(value)}
    return summary


def check_batch(
    reference: pd.DataFrame, batch: pd.DataFrame, thresholds: Thresholds, html_path: Path | None
) -> dict[str, Any]:
    """Сравнивает батч с эталоном и возвращает сводку с решением; HTML-отчёт пишется, если указан путь.

    Оба набора уже содержат прогноз модели в колонке probability.
    """
    features = feature_columns(batch)
    labelled = is_labelled(batch)
    snapshot = build_report(features, labelled, thresholds.drift_share).run(
        to_dataset(batch, features, labelled), to_dataset(reference, features, labelled)
    )
    if html_path is not None:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        snapshot.save_html(str(html_path))
    summary = summarize(snapshot.dict()["metrics"])
    roc_auc = summary["quality"]["roc_auc"] if summary["quality"] else None
    decision = decide(summary["drift_share"], roc_auc, thresholds)
    return {
        "rows": len(batch),
        "labelled": labelled,
        "default_rate": float(batch[TARGET].mean()) if labelled else None,
        **summary,
        "decision": asdict(decision),
    }


def build_registry(summary: dict[str, Any]) -> CollectorRegistry:
    """Переводит сводку батча в метрики Prometheus.

    Для батча без меток метрики качества и падения качества не создаются: нулевой ROC-AUC на дашборде
    читался бы как авария, а значение просто неизвестно.
    """
    registry = CollectorRegistry()
    Gauge("drift_batch_rows", "Число строк в проверенном батче", registry=registry).set(summary["rows"])
    Gauge("drift_share", "Доля признаков с дрейфом", registry=registry).set(summary["drift_share"])
    Gauge("drift_columns", "Число признаков с дрейфом", registry=registry).set(summary["drifted_columns"])
    feature_score = Gauge("drift_feature_score", "Оценка дрейфа признака", ["feature"], registry=registry)
    for feature, score in summary["feature_scores"].items():
        feature_score.labels(feature).set(score)
    Gauge("drift_prediction_score", "Оценка дрейфа прогнозов", registry=registry).set(summary["prediction_drift"])
    detected = Gauge("drift_detected", "Найден ли дрейф: 1 — да, 0 — нет", ["kind"], registry=registry)
    decision = summary["decision"]
    detected.labels("data").set(decision["data_drift"])
    if summary["labelled"]:
        Gauge("drift_target_score", "Оценка дрейфа целевой переменной", registry=registry).set(summary["target_drift"])
        Gauge("drift_default_rate", "Доля дефолтов в размеченном батче", registry=registry).set(summary["default_rate"])
        quality = Gauge("drift_model_quality", "Качество модели на размеченном батче", ["metric"], registry=registry)
        for name, value in summary["quality"].items():
            quality.labels(name).set(value)
        detected.labels("performance").set(decision["performance_decay"])
        detected.labels("concept").set(decision["concept_drift"])
    Gauge("drift_check_timestamp_seconds", "Время проверки", registry=registry).set_to_current_time()
    return registry


def load_thresholds() -> Thresholds:
    """Читает пороги из params.yaml и эталонный ROC-AUC сети на тестовой выборке."""
    params = load_params("monitoring")["drift"]
    baseline = json.loads(NN_METRICS_PATH.read_text(encoding="utf-8"))["test"]["roc_auc"]
    return Thresholds(params["drift_share"], params["max_roc_auc_drop"], baseline)


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Разбирает аргументы: батчи для проверки и куда писать сводку и HTML-отчёты."""
    parser = argparse.ArgumentParser(description="Проверка батчей клиентов на дрейф")
    parser.add_argument("batches", nargs="*", type=Path, help="CSV-файлы батчей; по умолчанию все из data/monitoring")
    parser.add_argument("--summary", type=Path, default=DRIFT_SUMMARY_PATH)
    parser.add_argument("--html-dir", type=Path, default=DRIFT_HTML_DIR)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Проверяет батчи, пишет сводку и отчёты, отправляет метрики в Pushgateway при заданном PUSHGATEWAY_URL.

    Недоступный Pushgateway не останавливает проверку: отчёт и сводка важнее, ошибка печатается в stderr.
    """
    args = parse_args(argv)
    thresholds = load_thresholds()
    model = load_predictor(ONNX_PATH, PREPROCESSOR_PATH)
    reference = with_probability(model, pd.read_csv(TRAIN_PATH))
    paths = args.batches or sorted(BATCHES_DIR.glob("*.csv"))
    gateway = os.environ.get("PUSHGATEWAY_URL")
    results = {}
    for path in paths:
        batch = with_probability(model, pd.read_csv(path))
        summary = check_batch(reference, batch, thresholds, args.html_dir / f"{path.stem}.html")
        results[path.stem] = summary
        print(f"drift: {path.stem} share={summary['drift_share']:.2f} decision={summary['decision']}")
        if gateway:
            try:
                push_to_gateway(
                    gateway, job=PUSH_JOB, registry=build_registry(summary), grouping_key={"batch": path.stem}
                )
            except OSError as error:
                print(f"drift: Pushgateway недоступен ({gateway}): {error}", file=sys.stderr)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    report = {"thresholds": asdict(thresholds), "batches": results}
    args.summary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
