"""Нагрузочный тест сервиса в Docker при разных ограничениях CPU.

Для каждого сочетания лимита CPU и числа пользователей скрипт запускает образ сервиса без кеша
и теневой модели, ждёт готовности, гоняет Locust без пауз между запросами и в середине прогона
снимает загрузку CPU и память контейнера. Сводка пишется в reports/benchmark/load_test.json.
"""

import argparse
import csv
import json
import platform
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pandas as pd

from credit_default.config import TARGET, TEST_PATH
from credit_default.nn.paths import BENCHMARK_DIR

DEFAULT_IMAGE = "credit-scoring-backend:local"
CONTAINER = "credit-scoring-load-test"
HOST_PORT = 18000
MEMORY_LIMIT = "1g"
LOCUSTFILE = Path(__file__).with_name("load_test.py")
RESULT_PATH = BENCHMARK_DIR / "load_test.json"
READY_TIMEOUT_SECONDS = 60


def client_payloads(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Превращает строки очищенных данных в тела запросов к /predict.

    Целевой столбец отбрасывается: схема запроса запрещает лишние поля. Перевод через JSON
    даёт встроенные типы Python вместо скаляров numpy, которые не сериализуются.
    """
    features = frame.drop(columns=TARGET, errors="ignore")
    records: list[dict[str, Any]] = json.loads(features.to_json(orient="records"))
    return records


def load_payloads(path: Path = TEST_PATH) -> list[dict[str, Any]]:
    """Читает тестовую выборку и возвращает тела запросов для всех её клиентов."""
    return client_payloads(pd.read_csv(path))


def docker(*args: str) -> str:
    """Выполняет команду docker и возвращает её стандартный вывод."""
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True).stdout.strip()


def start_backend(image: str, cpus: float) -> None:
    """Запускает контейнер сервиса с лимитами CPU и памяти, без Redis и теневой модели."""
    subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True, check=False)
    docker(
        "run",
        "-d",
        "--rm",
        "--name",
        CONTAINER,
        "--cpus",
        str(cpus),
        "--memory",
        MEMORY_LIMIT,
        "-p",
        f"{HOST_PORT}:8000",
        "-e",
        "MODEL_VERSION=mlp-onnx-fp32",
        image,
    )


def wait_ready(url: str) -> None:
    """Ждёт ответа 200 от /ready; по истечении READY_TIMEOUT_SECONDS бросает TimeoutError."""
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/ready", timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, ConnectionError):
            pass
        time.sleep(1)
    raise TimeoutError(f"сервис не стал готов за {READY_TIMEOUT_SECONDS} с")


def container_usage() -> dict[str, float]:
    """Возвращает загрузку CPU в процентах одного ядра и занятую контейнером память в МиБ."""
    cpu, memory = docker("stats", "--no-stream", "--format", "{{.CPUPerc}};{{.MemUsage}}", CONTAINER).split(";")
    used = memory.split("/")[0].strip()
    units = {"KiB": 1 / 1024, "MiB": 1.0, "GiB": 1024.0}
    unit = used[-3:]
    return {"cpu_percent": float(cpu.rstrip("%")), "memory_mib": round(float(used[:-3]) * units[unit], 1)}


def summarize(stats_csv: Path) -> dict[str, float]:
    """Берёт из CSV-статистики Locust итоговую строку Aggregated: число запросов, ошибки, RPS и перцентили в мс."""
    with stats_csv.open(encoding="utf-8") as file:
        row = next(line for line in csv.DictReader(file) if line["Name"] == "Aggregated")
    return {
        "requests": int(row["Request Count"]),
        "failures": int(row["Failure Count"]),
        "rps": round(float(row["Requests/s"]), 1),
        "p50_ms": float(row["50%"]),
        "p95_ms": float(row["95%"]),
        "p99_ms": float(row["99%"]),
    }


def run_case(image: str, cpus: float, users: int, duration: int, work_dir: Path) -> dict[str, Any]:
    """Проводит один прогон: сервис с лимитом cpus, users пользователей Locust в течение duration секунд."""
    url = f"http://127.0.0.1:{HOST_PORT}"
    start_backend(image, cpus)
    try:
        wait_ready(url)
        prefix = work_dir / f"cpus{cpus}_users{users}"
        locust = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "locust",
                "-f",
                str(LOCUSTFILE),
                "--headless",
                "--only-summary",
                "-u",
                str(users),
                "-r",
                str(users),
                "-t",
                f"{duration}s",
                "--host",
                url,
                "--csv",
                str(prefix),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(duration / 2)
        usage = container_usage()
        locust.wait()
        return {"cpus": cpus, "users": users, **summarize(Path(f"{prefix}_stats.csv")), **usage}
    finally:
        subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True, check=False)


def main() -> None:
    """Прогоняет все сочетания лимитов CPU и числа пользователей и сохраняет сводку в JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--cpus", type=float, nargs="+", default=[0.5, 1.0, 2.0])
    parser.add_argument("--users", type=int, nargs="+", default=[1, 4, 16])
    parser.add_argument("--duration", type=int, default=30, help="длительность одного прогона, с")
    args = parser.parse_args()

    runs = []
    with tempfile.TemporaryDirectory() as work_dir:
        for cpus in args.cpus:
            for users in args.users:
                result = run_case(args.image, cpus, users, args.duration, Path(work_dir))
                runs.append(result)
                print(json.dumps(result, ensure_ascii=False))
    report = {
        "image": args.image,
        "host": {"machine": platform.machine(), "processor": platform.processor(), "system": platform.system()},
        "memory_limit": MEMORY_LIMIT,
        "duration_seconds": args.duration,
        "runs": runs,
    }
    RESULT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"сводка: {RESULT_PATH}")


if __name__ == "__main__":
    main()
