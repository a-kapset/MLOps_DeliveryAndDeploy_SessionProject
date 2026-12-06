# Скриншоты работающей системы

Снимки сделаны на локальном стенде kind с Airflow (3–5 декабря 2026 года) и в кластере GKE (6 декабря 2026 года). Кластер GKE после проверки удалён. На снимках консоли Google Cloud скрыты номер проекта, внешние адреса и учётная запись.

## Облачная инфраструктура: Terraform и Google Cloud

**План staging.** Инициализация с бэкендом в Cloud Storage, кластер с Dataplane V2 (`ADVANCED_DATAPATH`):

![terraform plan, начало](images/terraform-plan-1.png)

Итог плана: 25 ресурсов к созданию, предупреждение об устаревшем `remove_default_node_pool`, план сохранён в файл:

![terraform plan, итог](images/terraform-plan-2.png)

**Apply.** Terraform создаёт ресурсы, кластер создавался 7 минут 22 секунды. Первый запуск не создал привязку Workload Identity, потому что пул идентификаторов появляется только вместе с кластером. После исправления зависимости повторный запуск создал недостающий ресурс:

![terraform apply, создание](images/terraform-apply-1.png)
![terraform apply, ошибка привязки Workload Identity](images/terraform-apply-2.png)
![terraform apply, повторный запуск](images/terraform-apply-3.png)

Состояние после apply, 25 ресурсов:

![terraform state list](images/terraform-state-list.png)

**Кластер GKE.** Зональный кластер, три узла:

![кластер GKE](images/gke-cluster.png)

Плоскость управления: DNS-эндпоинт, публичный эндпоинт с authorised networks, приватный эндпоинт:

![плоскость управления GKE](images/gke-control-plane.png)

Сеть: диапазоны подов и сервисов, Dataplane V2, NodeLocal DNSCache:

![сеть GKE](images/gke-networking.png)

Безопасность: Workload Identity, Shielded GKE nodes, отключённая базовая аутентификация:

![безопасность GKE](images/gke-security.png)

Пул `cpu`: e2-standard-2, автомасштабирование от 2 до 4 узлов:

![пул узлов cpu](images/gke-node-pool.png)

Нагрузки кластера: сервис, мониторинг, Traefik, Argo Rollouts. `backend` 0/0 в production: поды создаёт Rollout (ReplicaSet 3/3):

![нагрузки GKE](images/gke-workloads.png)

Бакеты: состояние Terraform и артефакты, оба без публичного доступа:

![бакеты Cloud Storage](images/gcs-buckets.png)

Алерты Cloud Monitoring из модуля `monitoring`:

![алерты Cloud Monitoring](images/cloud-monitoring-alerts.png)

Правила firewall окружения, включая запрет всего остального входящего трафика:

![правила firewall](images/gcp-firewall.png)

**Destroy.** Удаление окружения, 25 ресурсов:

![terraform destroy, начало](images/terraform-destroy-1.png)
![terraform destroy, итог](images/terraform-destroy-2.png)

## Контейнеризация и Kubernetes

Staging в kind: Deployment, поды, Service, Ingress, HPA, PDB, NetworkPolicy:

![kubectl в kind](images/kubectl-kind.png)

Production в GKE: узлы, Rollout, поды, HPA, Ingress за балансировщиком:

![kubectl в GKE](images/kubectl-gke.png)

Веб-форма в kind и в GKE (с ответом сервиса):

![веб-форма в kind](images/web-form-kind.png)
![веб-форма в GKE](images/web-form-gke.png)

## CI/CD

Workflow `CI`: проверки кода, тесты, валидация данных, сканирование безопасности, манифесты и DAG, Terraform, сборка трёх образов:

![CI](images/github-ci.png)

`Deploy staging`: kind в runner, проверки `/ready` и `/predict`, 200 запросов, A/B 106 и 94, ответов 5xx нет:

![Deploy staging](images/github-deploy-staging.png)

`Deploy production`: ожидание ручного одобрения и итог canary-выкладки в GKE:

![одобрение выкладки production](images/github-production-approval.png)
![Deploy production выполнен](images/github-production-success.png)

`Canary rollback e2e`: canary с неисправной версией откатывается автоматически:

![Canary rollback e2e](images/github-canary-e2e.png)

`Rollback`: откат модели в реестре после одобрения:

![одобрение отката](images/github-rollback-approval.png)
![откат выполнен](images/github-rollback-success.png)

**Canary в Argo Rollouts.** В GKE: шаг 1 из 6, новая версия получает 25 % трафика, выкладка на паузе с анализом метрик:

![canary на 25 %](images/argo-canary-paused.png)

Выкладка завершена: шаг 6 из 6, 100 %, ревизия стабильна:

![canary завершён](images/argo-canary-healthy.png)

То же в kind, история ревизий:

![Argo Rollouts в kind](images/argo-rollouts-kind.png)

## Мониторинг

Дашборд «сервис и модель» в production в GKE: реплики, запросы в секунду, доли 5xx и 4xx, p95 `/predict`, HPA:

![Grafana: сервис и модель](images/grafana-service-gke.png)

Дашборд журналов в production на kind: записи по уровням, коды ответа, счётчики ошибок и медленных запросов, журнал с traceback ошибки:

![Grafana: журналы](images/grafana-logs.png)

Правила Prometheus: алерты дрейфа в состоянии firing после проверки батчей:

![Prometheus: алерты](images/prometheus-alerts.png)

Alertmanager получил эти алерты:

![Alertmanager](images/alertmanager.png)

## Мониторинг дрейфа и управление моделями

Дашборд дрейфа: итог трёх батчей, оценки признаков и качество выбранного батча. `covariate_shift`: дрейф `AGE`, `LIMIT_BAL`, `MARRIAGE`; `concept_shift`: признаки без дрейфа, ROC-AUC 0,626:

![дрейф: covariate_shift](images/grafana-drift-covariate-shift.png)
![дрейф: concept_shift](images/grafana-drift-concept-shift.png)

Отчёт Evidently по батчу `concept_shift`: дрейф признаков не найден, падение качества видно только по меткам:

![Evidently: concept_shift](images/evidently-concept-shift.png)

Реестр MLflow на локальном стенде: версии `credit-default-mlp`, алиасы `champion` и `challenger`:

![реестр MLflow](images/mlflow-registry.png)

Реестр MLflow на DagsHub:

![MLflow на DagsHub](images/mlflow-dagshub.png)

Сравнение runs переобучения:

![runs переобучения](images/mlflow-retraining-runs.png)

## Автоматизация: Airflow

DAG `retraining`: расписание и Asset `labelled_batch`, история запусков:

![DAG retraining](images/airflow-dag.png)

Ручной запуск с батчем `covariate_shift`: дрейф найден, модель переобучена, проверена и переведена в `champion`:

![запуск с переобучением](images/airflow-run-retrain.png)

Запуск по расписанию: дрейфа нет, ветка `no_retraining`:

![запуск без переобучения](images/airflow-run-no-retrain.png)
