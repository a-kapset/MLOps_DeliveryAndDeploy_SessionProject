"""Запуск сервиса через uvicorn с журналом в JSON с первой строки процесса."""

import uvicorn

from credit_default.api.logs import LOGGING_CONFIG


def main() -> None:
    """Запускает приложение на порту 8000 всех интерфейсов.

    Конфигурация журнала передаётся uvicorn до старта, поэтому его служебные строки тоже идут в JSON.
    Журнал доступа uvicorn выключен: каждый запрос записывает сам сервис.
    """
    uvicorn.run("credit_default.api.app:app", host="0.0.0.0", port=8000, access_log=False, log_config=LOGGING_CONFIG)


if __name__ == "__main__":
    main()
