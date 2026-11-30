"""Инференс ONNX-модели через ONNX Runtime; модуль не зависит от PyTorch."""

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
import onnxruntime as ort

CPU_PROVIDERS = ("CPUExecutionProvider",)


class OnnxModel:
    """Сессия ONNX Runtime для модели с входом features (N, признаки) и выходом probability (N,)."""

    def __init__(self, path: Path, threads: int = 0, providers: Sequence[str] = CPU_PROVIDERS) -> None:
        """Открывает сессию; threads = 0 оставляет выбор числа потоков ONNX Runtime."""
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(path), sess_options=options, providers=list(providers))
        self.input_name: str = self.session.get_inputs()[0].name

    def predict_proba(self, features: npt.NDArray[np.float32]) -> npt.NDArray[np.float64]:
        """Возвращает вероятности дефолта формы (N,)."""
        (proba,) = self.session.run(None, {self.input_name: features})
        return np.asarray(proba, dtype=np.float64).reshape(-1)
