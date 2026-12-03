"""Реестр моделей MLflow: регистрация версии, перенос алиаса champion, загрузка версии по алиасу.

Версия модели получает алиас challenger при регистрации и champion при выкладке в эксплуатацию.
Сервис и пайплайн переобучения берут модель по алиасу, а не по номеру версии.
К версии прикрепляются метрики на тестовой выборке, MD5 файлов и коммит git, из которого она собрана.
"""

import argparse
import hashlib
import io
import json
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import mlflow
from dotenv import load_dotenv
from mlflow import MlflowClient

from credit_default.config import METRICS_PATH, MODEL_PATH, PROJECT_ROOT
from credit_default.nn.paths import NN_METRICS_PATH, ONNX_PATH, PREPROCESSOR_PATH

EXPERIMENT_NAME = "credit-default-registry"
ARTIFACT_PATH = "model"
CHALLENGER = "challenger"
CHAMPION = "champion"


@dataclass(frozen=True)
class ModelSpec:
    """Зарегистрированная модель: имя в реестре, файлы версии и отчёт с метриками на тесте."""

    name: str
    files: tuple[Path, ...]
    metrics_path: Path


MODELS = {
    "mlp": ModelSpec("credit-default-mlp", (ONNX_PATH, PREPROCESSOR_PATH), NN_METRICS_PATH),
    "rf": ModelSpec("credit-default-rf", (MODEL_PATH,), METRICS_PATH),
}


def file_md5(path: Path) -> str:
    """Возвращает MD5 файла: тот же хэш DVC хранит в dvc.lock, по нему версия связывается с данными пайплайна."""
    return hashlib.md5(path.read_bytes()).hexdigest()


def git_commit() -> str:
    """Возвращает коммит рабочей копии или unknown, если git недоступен (например, в образе без .git)."""
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return result.stdout.strip()


def read_test_metrics(path: Path) -> dict[str, float]:
    """Читает метрики на тестовой выборке из отчёта стадии обучения."""
    report = json.loads(path.read_text(encoding="utf-8"))
    return {f"test_{name}": float(value) for name, value in report["test"].items()}


def register(spec: ModelSpec, alias: str = CHALLENGER) -> str:
    """Загружает файлы модели в новый run, создаёт версию в реестре и ставит на неё алиас; возвращает номер версии.

    Алиас в MLflow уникален внутри модели, поэтому прежняя версия с тем же алиасом его теряет.
    """
    tags = {"git_commit": git_commit(), **{f"md5_{path.name}": file_md5(path) for path in spec.files}}
    mlflow.set_experiment(EXPERIMENT_NAME)
    with mlflow.start_run(run_name=spec.name) as run:
        for path in spec.files:
            mlflow.log_artifact(str(path), artifact_path=ARTIFACT_PATH)
        mlflow.log_metrics(read_test_metrics(spec.metrics_path))
        mlflow.set_tags(tags)
    client = MlflowClient()
    if not registered(spec):
        client.create_registered_model(spec.name)
    version = client.create_model_version(
        spec.name, source=f"{run.info.artifact_uri}/{ARTIFACT_PATH}", run_id=run.info.run_id, tags=tags
    )
    client.set_registered_model_alias(spec.name, alias, version.version)
    return str(version.version)


def promote(spec: ModelSpec, version: str) -> str | None:
    """Переносит алиас champion на версию и возвращает номер прежнего champion, если он был.

    Прежний номер нужен для отката: champion возвращается на него той же командой.
    """
    client = MlflowClient()
    aliases = client.get_registered_model(spec.name).aliases
    previous = aliases.get(CHAMPION)
    client.set_registered_model_alias(spec.name, CHAMPION, version)
    return None if previous is None else str(previous)


def ensure_champion(spec: ModelSpec) -> tuple[str, bool]:
    """Возвращает номер версии champion; если его нет, регистрирует текущие файлы и делает их champion.

    Нужен для пустого реестра (например, локального сервера MLflow): переобучению есть с чем сравнивать.
    Второй флаг сообщает, была ли создана новая версия.
    """
    aliases = MlflowClient().get_registered_model(spec.name).aliases if registered(spec) else {}
    if CHAMPION in aliases:
        return str(aliases[CHAMPION]), False
    version = register(spec, CHAMPION)
    return version, True


def registered(spec: ModelSpec) -> bool:
    """Есть ли модель в реестре."""
    return bool(MlflowClient().search_registered_models(filter_string=f"name = '{spec.name}'"))


def from_directory(spec: ModelSpec, directory: Path) -> ModelSpec:
    """Та же модель реестра, но файлы и метрики берутся из каталога, например из результата переобучения."""
    return replace(
        spec, files=tuple(directory / path.name for path in spec.files), metrics_path=directory / "metrics.json"
    )


def fetch(spec: ModelSpec, alias: str, destination: Path) -> list[Path]:
    """Скачивает файлы версии с алиасом в каталог и возвращает их пути."""
    destination.mkdir(parents=True, exist_ok=True)
    local = Path(mlflow.artifacts.download_artifacts(f"models:/{spec.name}@{alias}", dst_path=str(destination)))
    return sorted(local.iterdir())


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Разбирает команды register, promote и fetch."""
    parser = argparse.ArgumentParser(description="Реестр моделей MLflow")
    commands = parser.add_subparsers(dest="command", required=True)
    register_parser = commands.add_parser("register", help="зарегистрировать текущие файлы модели")
    register_parser.add_argument("model", choices=MODELS)
    register_parser.add_argument("--alias", default=CHALLENGER)
    register_parser.add_argument("--from-dir", type=Path, help="каталог с файлами модели и metrics.json")
    register_parser.add_argument("--promote", action="store_true", help="сразу перенести champion на новую версию")
    promote_parser = commands.add_parser("promote", help="перенести алиас champion на версию")
    promote_parser.add_argument("model", choices=MODELS)
    promote_parser.add_argument("version")
    ensure_parser = commands.add_parser("ensure-champion", help="зарегистрировать текущие файлы, если champion нет")
    ensure_parser.add_argument("model", choices=MODELS)
    fetch_parser = commands.add_parser("fetch", help="скачать версию по алиасу")
    fetch_parser.add_argument("model", choices=MODELS)
    fetch_parser.add_argument("--alias", default=CHAMPION)
    fetch_parser.add_argument("--dest", type=Path, default=PROJECT_ROOT / "models" / "registry")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Выполняет команду реестра; адрес сервера MLflow и учётные данные берутся из .env.

    MLflow печатает ссылку на run с эмодзи; консоль Windows с кодировкой cp1252 падает на нём,
    поэтому символы, которых нет в кодировке консоли, заменяются.
    """
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args(argv)
    spec = MODELS[args.model]
    if args.command == "register":
        source = from_directory(spec, args.from_dir) if args.from_dir else spec
        version = register(source, args.alias)
        previous = promote(spec, version) if args.promote else None
        print(f"registry: {spec.name} version={version} alias={args.alias} promoted={args.promote}")
        print(json.dumps({"version": version, "promoted": args.promote, "previous_champion": previous}))
    elif args.command == "promote":
        previous = promote(spec, args.version)
        print(f"registry: {spec.name} champion={args.version} previous={previous}")
        print(json.dumps({"champion": args.version, "previous": previous}))
    elif args.command == "ensure-champion":
        version, created = ensure_champion(spec)
        print(f"registry: {spec.name} champion={version} created={created}")
    else:
        files = fetch(spec, args.alias, args.dest)
        print(f"registry: {spec.name}@{args.alias} -> {', '.join(str(path) for path in files)}")


if __name__ == "__main__":
    main()
