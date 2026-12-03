"""DAG переобучения модели кредитного скоринга.

Запуск по расписанию (ежедневно в 06:00 UTC) проверяет дрейф батча и переобучает модель только при дрейфе.
Запуск по данным (событие Asset о новом размеченном батче) переобучает модель всегда. Новая версия проходит
автоматическую проверку и только после неё становится champion в реестре MLflow.

Шаги машинного обучения выполняются в образе trainer через DockerOperator: зависимости проекта
не смешиваются с зависимостями Airflow. Шаги обмениваются файлами через общий том WORK_VOLUME,
данные и модели берут из хранилища DVC, версии моделей хранятся в MLflow.
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from airflow.providers.docker.operators.docker import DockerOperator
from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.sdk import DAG, Asset, Context, Param, Variable, get_current_context, task
from airflow.timetables.assets import AssetOrTimeSchedule
from airflow.timetables.trigger import CronTriggerTimetable
from docker.types import Mount

from credit_default.retraining.decisions import (
    Trigger,
    read_drift_decision,
    resolve_trigger,
    should_retrain,
    validation_passed,
)

LABELLED_BATCH = Asset(name="labelled_batch", uri="credit-scoring://labelled-batch")
WORK = Path("/opt/airflow/work")
RUN_DIR = "{{ run_id | replace(':', '-') | replace('+', '-') }}"
BATCH = "{{ ti.xcom_pull(task_ids='resolve_trigger')['batch'] }}"
DEFAULT_BATCH = "stable"
BATCH_VARIABLE = "credit_scoring_batch"


def work_dir(context: Context) -> Path:
    """Каталог запуска в общем томе; двоеточия и плюс из run_id заменяются, как в шаблоне RUN_DIR."""
    return WORK / context["run_id"].replace(":", "-").replace("+", "-")


def trainer(task_id: str, script: str) -> DockerOperator:
    """Задача в образе trainer: настраивает доступ к DVC и выполняет shell-скрипт в /app.

    Учётные данные DVC передаются через private_environment и не показываются в интерфейсе Airflow.
    Последняя строка вывода (JSON итог шага) попадает в XCom.
    """
    return DockerOperator(
        task_id=task_id,
        image=os.environ["TRAINER_IMAGE"],
        command=["exec", "sh", "-c", f"set -e; mkdir -p /work/{RUN_DIR}; {script}"],
        network_mode=os.environ["TRAINER_NETWORK"],
        mounts=[Mount(source=os.environ["WORK_VOLUME"], target="/work", type="volume")],
        mount_tmp_dir=False,
        auto_remove="success",
        environment={
            "MLFLOW_TRACKING_URI": os.environ["MLFLOW_TRACKING_URI"],
            "PUSHGATEWAY_URL": os.environ.get("PUSHGATEWAY_URL", ""),
        },
        private_environment={
            "DVC_USER": os.environ.get("DVC_USER", ""),
            "DVC_PASSWORD": os.environ.get("DVC_PASSWORD", ""),
            "MLFLOW_TRACKING_USERNAME": os.environ.get("MLFLOW_TRACKING_USERNAME", ""),
            "MLFLOW_TRACKING_PASSWORD": os.environ.get("MLFLOW_TRACKING_PASSWORD", ""),
        },
        do_xcom_push=True,
    )


with DAG(
    dag_id="register_labelled_batch",
    description="Сообщает о новом размеченном батче: событие Asset запускает переобучение",
    schedule=None,
    start_date=datetime(2026, 12, 1),
    catchup=False,
    params={"batch": Param(DEFAULT_BATCH, type="string", description="имя батча в data/monitoring")},
    tags=["credit-scoring"],
):

    @task(outlets=[LABELLED_BATCH])
    def publish() -> None:
        """Публикует событие Asset с именем батча в extra."""
        context = get_current_context()
        context["outlet_events"][LABELLED_BATCH].extra = {"batch": context["params"]["batch"]}

    publish()


with DAG(
    dag_id="retraining",
    description="Проверка дрейфа, переобучение, автоматическая проверка и выкладка новой версии в реестр",
    schedule=AssetOrTimeSchedule(timetable=CronTriggerTimetable("0 6 * * *", timezone="UTC"), assets=LABELLED_BATCH),
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    tags=["credit-scoring"],
):

    @task
    def resolve_trigger_task() -> dict[str, Any]:
        """Определяет батч и причину запуска: событие Asset, ручной запуск с conf или расписание.

        Плановый запуск проверяет батч из переменной Airflow credit_scoring_batch (по умолчанию stable).
        """
        context = get_current_context()
        events = context.get("triggering_asset_events") or {}
        extras = [dict(event.extra or {}) for asset_events in events.values() for event in asset_events]
        scheduled_batch = Variable.get(BATCH_VARIABLE, default=DEFAULT_BATCH)
        trigger = resolve_trigger(extras, dict(context["dag_run"].conf or {}), scheduled_batch)
        return {"batch": trigger.batch, "reason": trigger.reason, "force": trigger.force}

    resolve = resolve_trigger_task.override(task_id="resolve_trigger")()

    check_drift = trainer(
        "check_drift",
        "dvc pull data/processed/train.csv data/monitoring models/model.onnx models/preprocessor.joblib; "
        f"python -m credit_default.monitoring.drift data/monitoring/{BATCH}.csv "
        f"--summary /work/{RUN_DIR}/drift.json --html-dir /work/{RUN_DIR}/html; "
        f"python -c \"import json; print(json.dumps(json.load(open('/work/{RUN_DIR}/drift.json'))"
        f"['batches']['{BATCH}']['decision']))\"",
    )

    ensure_champion = trainer(
        "ensure_champion",
        "dvc pull models/model.onnx models/preprocessor.joblib; python -m credit_default.registry ensure-champion mlp",
    )

    @task.branch
    def decide() -> str:
        """Выбирает ветку: переобучение или завершение без изменений."""
        context = get_current_context()
        info = context["ti"].xcom_pull(task_ids="resolve_trigger")
        trigger = Trigger(info["batch"], info["reason"], info["force"])
        decision = read_drift_decision(work_dir(context) / "drift.json", info["batch"])
        return "retrain" if should_retrain(trigger, decision) else "no_retraining"

    no_retraining = EmptyOperator(task_id="no_retraining")

    retrain = trainer(
        "retrain",
        "dvc pull data/processed/train.csv data/processed/test.csv data/monitoring; "
        f"python -m credit_default.retraining.retrain --batch data/monitoring/{BATCH}.csv "
        f"--output /work/{RUN_DIR}/challenger",
    )

    validate = trainer(
        "validate",
        "dvc pull data/processed/test.csv; "
        f"python -m credit_default.registry fetch mlp --alias champion --dest /work/{RUN_DIR}/champion; "
        f"python -m credit_default.retraining.validate --challenger /work/{RUN_DIR}/challenger "
        f"--champion /work/{RUN_DIR}/champion --report /work/{RUN_DIR}/validation.json",
    )

    @task.branch
    def gate() -> str:
        """Пропускает новую версию в реестр, только если все проверки прошли."""
        context = get_current_context()
        return "promote" if validation_passed(work_dir(context) / "validation.json") else "reject"

    promote = trainer(
        "promote",
        f"python -m credit_default.registry register mlp --from-dir /work/{RUN_DIR}/challenger --promote",
    )
    reject = EmptyOperator(task_id="reject")

    resolve >> check_drift >> decide() >> [retrain, no_retraining]
    ensure_champion >> retrain
    retrain >> validate >> gate() >> [promote, reject]
