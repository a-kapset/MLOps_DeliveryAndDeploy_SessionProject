"""Веб-форма Streamlit: ввод данных клиента и показ прогноза, полученного от сервиса."""

import os
from typing import Any

import httpx
import streamlit as st

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
TIMEOUT_SECONDS = 5.0

SEX = {1: "мужской", 2: "женский"}
EDUCATION = {1: "аспирантура", 2: "университет", 3: "школа", 4: "другое"}
MARRIAGE = {1: "в браке", 2: "не в браке", 3: "другое"}
MONTHS = ["сентябрь", "август", "июль", "июнь", "май", "апрель"]
PAY_STATUS_HELP = "−2 — нет операций, −1 — оплачено полностью, 0 — минимальный платёж, 1–8 — месяцев просрочки"


def client_form() -> dict[str, Any] | None:
    """Рисует форму и возвращает тело запроса /predict после нажатия кнопки, иначе None."""
    with st.form("client"):
        left, right = st.columns(2)
        features: dict[str, Any] = {
            "LIMIT_BAL": left.number_input("Кредитный лимит", min_value=1.0, value=50000.0, step=10000.0),
            "AGE": right.number_input("Возраст", min_value=18, max_value=100, value=35),
            "SEX": left.selectbox("Пол", list(SEX), format_func=SEX.__getitem__),
            "EDUCATION": right.selectbox("Образование", list(EDUCATION), format_func=EDUCATION.__getitem__, index=1),
            "MARRIAGE": left.selectbox("Семейное положение", list(MARRIAGE), format_func=MARRIAGE.__getitem__),
        }
        st.subheader("История за шесть месяцев")
        for number, (month, column) in enumerate(zip(MONTHS, st.columns(len(MONTHS)), strict=True), start=1):
            column.caption(month)
            features[f"PAY_{number}"] = column.number_input(
                "Статус", min_value=-2, max_value=8, value=0, key=f"pay_{number}", help=PAY_STATUS_HELP
            )
            features[f"BILL_AMT{number}"] = column.number_input("Счёт", value=20000.0, key=f"bill_{number}")
            features[f"PAY_AMT{number}"] = column.number_input(
                "Платёж", min_value=0.0, value=1000.0, key=f"amt_{number}"
            )
        submitted = st.form_submit_button("Оценить", type="primary")
    return features if submitted else None


def show_prediction(features: dict[str, Any]) -> None:
    """Отправляет клиента в сервис и показывает вероятность, класс и версию модели либо текст ошибки."""
    try:
        response = httpx.post(f"{BACKEND_URL}/predict", json=features, timeout=TIMEOUT_SECONDS)
        response.raise_for_status()
    except httpx.HTTPError as error:
        st.error(f"Сервис прогнозов недоступен: {error}")
        return
    result = response.json()
    probability, verdict = st.columns(2)
    probability.metric("Вероятность дефолта", f"{result['probability']:.1%}")
    verdict.metric("Решение модели", "дефолт" if result["prediction"] else "нет дефолта")
    st.caption(f"Версия модели: {response.headers.get('x-model-version', 'неизвестна')}")


def main() -> None:
    """Собирает страницу: заголовок, форма клиента и результат."""
    st.set_page_config(page_title="Кредитный скоринг", layout="wide")
    st.title("Оценка вероятности дефолта по кредитной карте")
    features = client_form()
    if features is not None:
        show_prediction(features)


main()
