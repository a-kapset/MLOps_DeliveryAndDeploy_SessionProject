"""Проверки развёрнутого сервиса для CI/CD: дымовой тест, тестовый трафик, метрики подов, итог canary-выкладки.

Модуль использует только стандартную библиотеку и kubectl: в задании CI не нужны зависимости проекта.
Сервис вызывается через Ingress на 127.0.0.1:8080, окружение выбирается заголовком Host.
"""

import argparse
import io
import json
import os
import random
import re
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

BASE_URL = "http://127.0.0.1:8080"
EXAMPLE_PATH = Path(__file__).resolve().parents[2] / "examples" / "client.json"
METRICS_SCRIPT = "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode())"
REQUESTS_PATTERN = re.compile(r"^http_requests_total\{(?P<labels>[^}]*)\} (?P<value>[0-9.e+]+)$")


class CheckError(Exception):
    """Проверка не прошла; сообщение объясняет, что именно не так."""


def call(path: str, host: str, body: dict[str, Any] | None = None, client_id: str | None = None) -> tuple[Any, str]:
    """Вызывает сервис через Ingress и возвращает JSON ответа и версию модели из X-Model-Version."""
    headers = {"Host": host, "Content-Type": "application/json"}
    if client_id:
        headers["X-Client-ID"] = client_id
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read()), response.headers.get("X-Model-Version", "")


def random_client(rng: random.Random) -> dict[str, Any]:
    """Возвращает клиента со случайными значениями в допустимых схемой запроса диапазонах."""
    client: dict[str, Any] = {
        "LIMIT_BAL": float(rng.randrange(10_000, 500_000, 10_000)),
        "SEX": rng.choice([1, 2]),
        "EDUCATION": rng.choice([1, 2, 3, 4]),
        "MARRIAGE": rng.choice([1, 2, 3]),
        "AGE": rng.randint(21, 70),
    }
    for month in range(1, 7):
        client[f"PAY_{month}"] = rng.choice([-1, 0, 0, 0, 1, 2])
        client[f"BILL_AMT{month}"] = float(rng.randrange(0, 200_000, 500))
        client[f"PAY_AMT{month}"] = float(rng.randrange(0, 20_000, 100))
    return client


def smoke(host: str) -> list[str]:
    """Проверяет готовность сервиса и прогноз для клиента из examples/client.json."""
    ready, _ = call("/ready", host)
    if ready.get("status") != "ready":
        raise CheckError(f"/ready вернул {ready}")
    prediction, version = call("/predict", host, json.loads(EXAMPLE_PATH.read_text(encoding="utf-8")))
    if prediction.get("prediction") not in (0, 1) or not 0 <= prediction.get("probability", -1) <= 1:
        raise CheckError(f"/predict вернул {prediction}")
    if not version:
        raise CheckError("в ответе /predict нет заголовка X-Model-Version")
    return [f"/ready: {ready}", f"/predict: {prediction}, X-Model-Version: {version}"]


def traffic(host: str, requests: int, expect_versions: int) -> list[str]:
    """Отправляет requests случайных клиентов и проверяет число версий модели, ответивших на запросы.

    expect_versions = 2 проверяет, что A/B-тест делит клиентов между двумя моделями.
    """
    rng = random.Random(0)
    versions: Counter[str] = Counter()
    for index in range(requests):
        _, version = call("/predict", host, random_client(rng), client_id=f"ci-client-{index}")
        versions[version] += 1
    if len(versions) != expect_versions:
        raise CheckError(f"ожидалось версий модели: {expect_versions}, ответили: {dict(versions)}")
    return [f"трафик: {requests} запросов, версии: {dict(versions)}"]


def count_requests(metrics: str) -> tuple[float, float]:
    """Считает запросы к /predict и ответы 5xx в тексте метрик Prometheus одного пода."""
    total = errors = 0.0
    for line in metrics.splitlines():
        match = REQUESTS_PATTERN.match(line)
        if match is None or 'path="/predict"' not in match["labels"]:
            continue
        value = float(match["value"])
        total += value
        if re.search(r'status="5\d\d"', match["labels"]):
            errors += value
    return total, errors


def kubectl(*args: str) -> str:
    """Выполняет kubectl и возвращает stdout в UTF-8; ошибка kubectl останавливает проверку."""
    return subprocess.run(["kubectl", *args], capture_output=True, encoding="utf-8", check=True).stdout


def monitor(namespace: str, min_requests: int) -> list[str]:
    """Собирает /metrics со всех подов сервиса и проверяет, что запросы дошли и ответов 5xx нет."""
    pods = kubectl("-n", namespace, "get", "pods", "-l", "app.kubernetes.io/name=backend", "-o", "name").split()
    total = errors = 0.0
    for pod in pods:
        pod_total, pod_errors = count_requests(
            kubectl("-n", namespace, "exec", pod, "--", "python", "-c", METRICS_SCRIPT)
        )
        total, errors = total + pod_total, errors + pod_errors
    if total < min_requests or errors > 0:
        raise CheckError(
            f"запросов к /predict: {total:.0f} (нужно не меньше {min_requests}), ответов 5xx: {errors:.0f}"
        )
    return [f"метрики {len(pods)} подов: запросов к /predict {total:.0f}, ответов 5xx 0"]


def rollout_outcome(status: dict[str, Any]) -> str | None:
    """Возвращает healthy, aborted или None, пока canary-выкладка Argo Rollouts не завершилась."""
    phase = status.get("phase")
    if phase == "Healthy":
        return "healthy"
    if phase == "Degraded" or status.get("abort"):
        return "aborted"
    return None


def wait_rollout(namespace: str, timeout: int) -> list[str]:
    """Ждёт завершения canary-выкладки; прерванная анализом выкладка означает автоматический откат и ошибку."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = json.loads(kubectl("-n", namespace, "get", "rollout", "backend", "-o", "json")).get("status", {})
        outcome = rollout_outcome(status)
        if outcome == "healthy":
            return [f"canary-выкладка завершена, стабильная версия {status.get('stableRS')}"]
        if outcome == "aborted":
            raise CheckError(f"canary-выкладка прервана, трафик возвращён стабильной версии: {status.get('message')}")
        time.sleep(10)
    raise CheckError(f"canary-выкладка не завершилась за {timeout} секунд")


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    """Разбирает команду проверки и её параметры."""
    parser = argparse.ArgumentParser(description="Проверки развёрнутого сервиса")
    commands = parser.add_subparsers(dest="command", required=True)
    service = commands.add_parser("service", help="дымовой тест, трафик и метрики подов")
    service.add_argument("--host", default="localhost")
    service.add_argument("--namespace", default="credit-scoring-staging")
    service.add_argument("--requests", type=int, default=200)
    service.add_argument("--expect-versions", type=int, default=1)
    rollout = commands.add_parser("wait-rollout", help="дождаться итога canary-выкладки")
    rollout.add_argument("--namespace", default="credit-scoring-production")
    rollout.add_argument("--timeout", type=int, default=900)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Выполняет проверки, печатает итог и дописывает его в отчёт задания GitHub Actions, если он доступен.

    В консоли Windows с кодировкой cp1252 символы, которых в ней нет, заменяются.
    """
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace")
    args = parse_args(argv)
    try:
        if args.command == "service":
            lines = smoke(args.host) + traffic(args.host, args.requests, args.expect_versions)
            lines += monitor(args.namespace, args.requests)
        else:
            lines = wait_rollout(args.namespace, args.timeout)
    except CheckError as error:
        lines, failed = [f"ОШИБКА: {error}"], True
    else:
        failed = False
    report = "\n".join(f"- {line}" for line in lines)
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as file:
            file.write(f"### Проверка развёртывания ({args.command})\n\n{report}\n\n")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
