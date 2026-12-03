"""Тесты реестра моделей на локальном MLflow с базой SQLite."""

import json
from pathlib import Path

import pytest

from credit_default.registry import CHALLENGER, CHAMPION, ModelSpec, ensure_champion, fetch, promote, register


@pytest.fixture
def spec(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModelSpec:
    """Модель из одного файла и отчёт с метриками; MLflow пишет базу и артефакты во временный каталог."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'mlflow.db'}")
    model = tmp_path / "model.onnx"
    metrics = tmp_path / "metrics.json"
    metrics.write_text(json.dumps({"test": {"roc_auc": 0.77}}), encoding="utf-8")
    return ModelSpec("credit-default-test", (model,), metrics)


def test_champion_moves_to_promoted_version_and_back(spec: ModelSpec, tmp_path: Path) -> None:
    """Ловит promote, который не переносит алиас или теряет прежнего champion, и fetch, отдающий чужую версию.

    Переходы состояний алиаса: нет champion → версия 1 → версия 2 → откат на версию 1.
    """
    model = spec.files[0]
    model.write_bytes(b"first")
    first = register(spec)
    model.write_bytes(b"second")
    second = register(spec)

    assert promote(spec, first) is None
    previous = promote(spec, second)
    served = fetch(spec, CHAMPION, tmp_path / "served")[0].read_bytes()
    promote(spec, previous or "")
    rolled_back = fetch(spec, CHAMPION, tmp_path / "rolled_back")[0].read_bytes()
    challenger = fetch(spec, CHALLENGER, tmp_path / "challenger")[0].read_bytes()

    assert (previous, served, rolled_back, challenger) == (first, b"second", b"first", b"second")


def test_ensure_champion_registers_only_once(spec: ModelSpec) -> None:
    """Ловит регистрацию новой версии при каждом запуске пайплайна: champion создаётся только в пустом реестре.

    Переходы состояний: реестр без модели → champion создан → повторный вызов ничего не меняет.
    """
    spec.files[0].write_bytes(b"model")

    first = ensure_champion(spec)
    second = ensure_champion(spec)

    assert (first, second) == (("1", True), ("1", False))
