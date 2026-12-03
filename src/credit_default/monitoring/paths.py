"""Пути батчей мониторинга и отчётов о дрейфе."""

from credit_default.config import PROJECT_ROOT, REPORTS_DIR

BATCHES_DIR = PROJECT_ROOT / "data" / "monitoring"
DRIFT_DIR = REPORTS_DIR / "drift"
DRIFT_HTML_DIR = DRIFT_DIR / "html"
DRIFT_SUMMARY_PATH = DRIFT_DIR / "summary.json"
