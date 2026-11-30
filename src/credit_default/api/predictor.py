"""Модели сервиса: Pipeline sklearn из joblib или предобработка sklearn с сетью в ONNX Runtime."""

from pathlib import Path
from typing import Protocol

import joblib
import numpy as np
import numpy.typing as npt
import pandas as pd

from credit_default.nn.runtime import OnnxModel


class Predictor(Protocol):
    """Модель, которая по таблице клиентов возвращает вероятности дефолта."""

    def predict_proba(self, clients: pd.DataFrame) -> npt.NDArray[np.float64]:
        """Возвращает вероятности дефолта формы (N,)."""
        ...


class SklearnPredictor:
    """Pipeline sklearn целиком: предобработка и классификатор в одном файле joblib."""

    def __init__(self, path: Path) -> None:
        """Загружает Pipeline."""
        self.pipeline = joblib.load(path)

    def predict_proba(self, clients: pd.DataFrame) -> npt.NDArray[np.float64]:
        """Возвращает вероятность класса «дефолт»."""
        return np.asarray(self.pipeline.predict_proba(clients)[:, 1], dtype=np.float64)


class OnnxPredictor:
    """Предобработка sklearn и нейросеть в ONNX Runtime."""

    def __init__(self, path: Path, preprocessor_path: Path) -> None:
        """Загружает предобработку и открывает сессию ONNX Runtime."""
        self.preprocessor = joblib.load(preprocessor_path)
        self.model = OnnxModel(path)

    def predict_proba(self, clients: pd.DataFrame) -> npt.NDArray[np.float64]:
        """Преобразует клиентов в признаки float32 и возвращает вероятности сети."""
        features = np.asarray(self.preprocessor.transform(clients), dtype=np.float32)
        return self.model.predict_proba(features)


def load_predictor(path: Path, preprocessor_path: Path) -> Predictor:
    """Выбирает тип модели по расширению файла: .onnx — сеть с отдельной предобработкой, иначе Pipeline sklearn.

    Отсутствующий файл — ошибка старта: сервис без модели не должен принимать запросы.
    """
    if not path.is_file():
        raise RuntimeError(f"Модель не найдена: {path}. Получите её через dvc pull или dvc repro.")
    if path.suffix != ".onnx":
        return SklearnPredictor(path)
    if not preprocessor_path.is_file():
        raise RuntimeError(f"Предобработка не найдена: {preprocessor_path}. Получите её через dvc pull или dvc repro.")
    return OnnxPredictor(path, preprocessor_path)
