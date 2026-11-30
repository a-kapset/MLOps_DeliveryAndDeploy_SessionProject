"""Замер скорости инференса MLP в PyTorch, ONNX Runtime и ONNX Runtime INT8 на CPU или GPU.

Скорость не зависит от значений весов, поэтому сети создаются со случайными весами
и замер не требует данных и обученной модели: один и тот же скрипт запускается локально и в Google Colab.
"""

import argparse
import json
import platform
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import onnxruntime as ort
import torch

from credit_default.config import load_params
from credit_default.nn.export import export_onnx
from credit_default.nn.network import CreditMLP, ProbabilityModel
from credit_default.nn.paths import BENCHMARK_DIR
from credit_default.nn.quantize import quantize
from credit_default.nn.runtime import CPU_PROVIDERS, OnnxModel

N_FEATURES = 31
BATCH_SIZES = (1, 64, 4096)
WARMUP_CALLS = 20
TIMED_CALLS = 200
CUDA_PROVIDERS = ("CUDAExecutionProvider", "CPUExecutionProvider")

Features = npt.NDArray[np.float32]


def measure(call: Callable[[], object], rows: int) -> dict[str, float]:
    """Возвращает медиану и 95-й перцентиль времени вызова в миллисекундах и пропускную способность в строках/с."""
    for _ in range(WARMUP_CALLS):
        call()
    timings = []
    for _ in range(TIMED_CALLS):
        start = time.perf_counter()
        call()
        timings.append((time.perf_counter() - start) * 1000)
    median = float(np.median(timings))
    return {"median_ms": median, "p95_ms": float(np.percentile(timings, 95)), "rows_per_s": rows / median * 1000}


def torch_call(network: CreditMLP, features: Features, device: str) -> Callable[[], object]:
    """Готовит вызов инференса PyTorch; на GPU ждёт конца вычислений, иначе замер покажет лишь постановку в очередь."""
    model = ProbabilityModel(network).eval().to(device)
    batch = torch.from_numpy(features).to(device)

    def call() -> object:
        """Выполняет один прямой проход."""
        with torch.inference_mode():
            result = model(batch)
        if device == "cuda":
            torch.cuda.synchronize()
        return result

    return call


def onnx_call(path: Path, features: Features, threads: int, device: str) -> Callable[[], object]:
    """Готовит вызов инференса ONNX Runtime с заданным числом потоков или на GPU.

    ONNX Runtime без рабочей CUDA молча переходит на CPU, поэтому такой случай считается ошибкой замера.
    """
    model = OnnxModel(path, threads=threads, providers=CUDA_PROVIDERS if device == "cuda" else CPU_PROVIDERS)
    if device == "cuda" and model.session.get_providers()[0] != CUDA_PROVIDERS[0]:
        raise RuntimeError(f"ONNX Runtime не использует GPU: {model.session.get_providers()}")
    return lambda: model.predict_proba(features)


def benchmark_architecture(
    name: str, hidden: list[int], device: str, threads: int, workdir: Path
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Замеряет одну архитектуру во всех форматах и размерах батча; возвращает размеры файлов и строки замеров.

    Квантованная модель замеряется только на CPU: целочисленные операторы ONNX Runtime на GPU не ускоряются.
    """
    network = CreditMLP(N_FEATURES, hidden, dropout=0.0)
    fp32, int8 = workdir / f"{name}.onnx", workdir / f"{name}.int8.onnx"
    export_onnx(network, fp32)
    quantize(fp32, int8)
    sizes = {
        "architecture": name,
        "hidden": hidden,
        "parameters": sum(p.numel() for p in network.parameters()),
        "onnx_fp32_bytes": fp32.stat().st_size,
        "onnx_int8_bytes": int8.stat().st_size,
    }
    rows = []
    for batch in BATCH_SIZES:
        features = np.random.default_rng(0).normal(size=(batch, N_FEATURES)).astype(np.float32)
        calls = {
            "torch": torch_call(network, features, device),
            "onnx_fp32": onnx_call(fp32, features, threads, device),
        }
        if device == "cpu":
            calls["onnx_int8"] = onnx_call(int8, features, threads, device)
        for model_format, call in calls.items():
            key = {"architecture": name, "format": model_format, "device": device, "threads": threads, "batch": batch}
            rows.append(key | measure(call, batch))
    return sizes, rows


def describe_environment(device: str) -> dict[str, Any]:
    """Описывает оборудование и версии библиотек, без которых цифры замера несопоставимы."""
    return {
        "device": device,
        "processor": platform.processor() or platform.machine(),
        "logical_cores": torch.get_num_threads(),
        "gpu": torch.cuda.get_device_name(0) if device == "cuda" else None,
        "torch": torch.__version__,
        "onnxruntime": ort.__version__,
        "onnxruntime_providers": ort.get_available_providers(),
    }


def main() -> None:
    """Замеряет архитектуры из params.yaml: на CPU — в один поток и на всех ядрах, на GPU — один прогон."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--output", type=Path, help="по умолчанию reports/benchmark/inference_<device>.json")
    args = parser.parse_args()
    if args.device == "cuda" and not torch.cuda.is_available():
        parser.error("GPU недоступен: torch.cuda.is_available() вернул False")

    environment = describe_environment(args.device)
    all_cores = int(environment["logical_cores"])
    sizes: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as workdir:
        for threads in [all_cores] if args.device == "cuda" else sorted({1, all_cores}):
            torch.set_num_threads(threads)
            for name, hidden in load_params("train_nn")["architectures"].items():
                torch.manual_seed(0)
                size, measured = benchmark_architecture(name, hidden, args.device, threads, Path(workdir))
                rows += measured
                if size not in sizes:
                    sizes.append(size)
    report = {"environment": environment, "models": sizes, "results": rows}
    output: Path = args.output or BENCHMARK_DIR / f"inference_{args.device}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"benchmark: device={args.device}, measurements={len(rows)}, output={output}")


if __name__ == "__main__":
    main()
