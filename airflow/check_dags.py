"""Проверка DAG для CI: файлы из airflow/dags импортируются в образе Airflow без ошибок.

Запускается внутри контейнера apache/airflow, база метаданных Airflow не нужна.
"""

import sys

from airflow.dag_processing.dagbag import DagBag

EXPECTED = {"retraining": 10, "register_labelled_batch": 1}


def main() -> None:
    """Разбирает каталог DAG и завершается с кодом 1, если есть ошибки импорта или не тот состав задач."""
    bag = DagBag("/opt/airflow/dags")
    found = {dag_id: len(dag.tasks) for dag_id, dag in bag.dags.items()}
    print(f"DAG: {found}, ошибки импорта: {bag.import_errors}")
    if bag.import_errors or found != EXPECTED:
        sys.exit(1)


if __name__ == "__main__":
    main()
