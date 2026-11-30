"""Пути артефактов и отчётов нейросетевой модели."""

from credit_default.config import PROJECT_ROOT, REPORTS_DIR

MODELS_DIR = PROJECT_ROOT / "models"
PREPROCESSOR_PATH = MODELS_DIR / "preprocessor.joblib"
WEIGHTS_PATH = MODELS_DIR / "mlp.pt"
ONNX_PATH = MODELS_DIR / "model.onnx"
ONNX_INT8_PATH = MODELS_DIR / "model.int8.onnx"

NN_METRICS_PATH = REPORTS_DIR / "nn_metrics.json"
NN_ROC_CURVE_PATH = REPORTS_DIR / "nn_roc_curve.png"
ONNX_VALIDATION_PATH = REPORTS_DIR / "onnx_validation.json"
QUANTIZATION_PATH = REPORTS_DIR / "quantization.json"
INFERENCE_BENCHMARK_PATH = REPORTS_DIR / "benchmark_inference.json"
