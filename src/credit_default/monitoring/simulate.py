"""Стадия simulate_batches: батчи «новых» клиентов из отложенной выборки для проверки мониторинга дрейфа.

Батчи строятся только из тестовой выборки, которую модель не видела при обучении.
Каждый батч моделирует один вид изменений, чтобы было видно, какой сигнал на него реагирует.
"""

import numpy as np
import pandas as pd

from credit_default.config import TARGET, TEST_PATH, load_params
from credit_default.features.build_features import PAY_STATUS
from credit_default.monitoring.paths import BATCHES_DIR


def stable_batch(source: pd.DataFrame, size: int, seed: int) -> pd.DataFrame:
    """Случайная выборка без изменений: поток клиентов таков же, как при обучении."""
    return source.sample(size, random_state=seed).reset_index(drop=True)


def covariate_shift_batch(source: pd.DataFrame, size: int, seed: int, age_scale: float) -> pd.DataFrame:
    """Новый сегмент клиентов: молодые заёмщики встречаются чаще, связь признаков с дефолтом прежняя.

    Строки отбираются с возвращением и весом exp(−(AGE − min AGE) / age_scale); метки не меняются,
    поэтому меняется распределение признаков (data drift), а зависимость P(дефолт | признаки) остаётся.
    """
    weights = np.exp(-(source["AGE"] - source["AGE"].min()) / age_scale)
    return source.sample(size, replace=True, weights=weights, random_state=seed).reset_index(drop=True)


def concept_shift_batch(source: pd.DataFrame, size: int, seed: int, flip_share: float) -> pd.DataFrame:
    """Кризис: часть клиентов без просрочек перестаёт платить, распределение признаков прежнее.

    Среди строк с меткой 0 и без просрочки ни в одном из шести месяцев (все PAY ≤ 0) доля flip_share
    получает метку 1. Меняется зависимость дефолта от признаков (concept drift), а не сами признаки.
    """
    batch = source.sample(size, random_state=seed).reset_index(drop=True)
    eligible = batch.index[(batch[TARGET] == 0) & (batch[PAY_STATUS] <= 0).all(axis=1)]
    flipped = np.random.default_rng(seed).choice(eligible, size=round(flip_share * len(eligible)), replace=False)
    batch.loc[flipped, TARGET] = 1
    return batch


def main() -> None:
    """Выполняет стадию simulate_batches: пишет батчи stable, covariate_shift и concept_shift в CSV."""
    params = load_params("monitoring")["simulate"]
    source = pd.read_csv(TEST_PATH)
    size, seed = params["size"], params["random_state"]
    batches = {
        "stable": stable_batch(source, size, seed),
        "covariate_shift": covariate_shift_batch(source, size, seed + 1, params["age_scale"]),
        "concept_shift": concept_shift_batch(source, size, seed + 2, params["flip_share"]),
    }
    BATCHES_DIR.mkdir(parents=True, exist_ok=True)
    for name, batch in batches.items():
        batch.to_csv(BATCHES_DIR / f"{name}.csv", index=False, lineterminator="\n")
        print(f"simulate_batches: {name} rows={len(batch)} default_rate={batch[TARGET].mean():.3f}")


if __name__ == "__main__":
    main()
