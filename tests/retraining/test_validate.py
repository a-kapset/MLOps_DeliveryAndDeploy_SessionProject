"""Тесты автоматической проверки новой версии модели."""

import numpy as np
import numpy.typing as npt
import pandas as pd
import pytest

from credit_default.config import TARGET
from credit_default.retraining.validate import check_default_share, check_delay_raises_risk, check_not_worse


@pytest.mark.parametrize(("challenger", "expected"), [(0.75, True), (0.5, True), (0.49, False)])
def test_not_worse_accepts_drop_up_to_tolerance(challenger: float, expected: bool) -> None:
    """Ловит строгое сравнение вместо нестрогого и неверный знак допуска.

    Граничные значения разности с текущей моделью: 0, ровно −допуск и чуть ниже.
    """
    assert check_not_worse(challenger, champion_auc=0.75, max_drop=0.25).passed is expected


@pytest.mark.parametrize(("defaults", "expected"), [(1, False), (2, True), (35, True), (36, False)])
def test_default_share_bounds_are_inclusive(defaults: int, expected: bool) -> None:
    """Ловит вырожденную модель на границах допустимой доли прогнозов «дефолт» 2 и 35 % из 100 клиентов."""
    probabilities = np.array([0.9] * defaults + [0.1] * (100 - defaults))

    assert check_default_share(probabilities, low=0.02, high=0.35).passed is expected


class DelayBlindModel:
    """Модель, у которой просрочка снижает вероятность дефолта: так ведёт себя модель с перепутанными признаками."""

    def predict_proba(self, clients: pd.DataFrame) -> npt.NDArray[np.float64]:
        """Чем больше PAY_1, тем ниже вероятность."""
        return np.asarray(0.5 - clients["PAY_1"] * 0.1, dtype=np.float64)


def test_delay_check_rejects_model_that_lowers_risk_for_late_payers() -> None:
    """Ловит поведенческую ошибку: модель, которой просрочка снижает риск, не должна пройти проверку."""
    clients = pd.DataFrame({"PAY_1": [0, 1, 2], "AGE": [30, 40, 50], TARGET: [0, 1, 0]})

    assert not check_delay_raises_risk(DelayBlindModel(), clients, months=3).passed
