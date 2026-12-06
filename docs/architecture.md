# Архитектура системы кредитного скоринга

Документ описывает, из каких частей состоит система, как модель проходит путь от данных до production и как система ведёт себя под нагрузкой и при сбоях. Подробности по каждой части вынесены в README и в остальные документы папки `docs/`.

## Состав системы

| Подсистема | Компоненты | Где описано |
|---|---|---|
| Данные и обучение | DVC-пайплайн из девяти стадий, хранилище DVC и MLflow на DagsHub | README, разделы «Пайплайн», «Нейросетевая модель, ONNX и квантование» |
| Обслуживание | сервис FastAPI с ONNX Runtime, веб-форма Streamlit, кеш Redis | README, разделы «API», «Веб-форма», «Kubernetes» |
| Доставка | GitHub Actions, GitHub Container Registry, Argo Rollouts | README, раздел «CI/CD» |
| Наблюдаемость | Prometheus, Alertmanager, Grafana, Loki, Alloy, Pushgateway | README, раздел «Мониторинг»; [runbook.md](runbook.md) |
| Управление моделью | Evidently, реестр MLflow, Airflow | README, разделы «Мониторинг дрейфа», «Переобучение (Airflow)» |
| Инфраструктура | Terraform, Google Cloud: VPC, GKE, Cloud Storage, Cloud Monitoring | [cloud.md](cloud.md) |

## Сервис в кластере

```mermaid
flowchart LR
    client(["Клиент банка, оператор"])
    subgraph k8s["Кластер Kubernetes, пространство credit-scoring-*"]
        ingress["Traefik Ingress"]
        frontend["frontend<br/>Streamlit"]
        backend["backend<br/>FastAPI + ONNX Runtime<br/>основная, теневая и A/B-модели"]
        redis[("Redis<br/>кеш прогнозов")]
        hpa["HPA"]
        rollout["Argo Rollouts<br/>canary в production"]
    end
    subgraph mon["Пространство monitoring"]
        prom["Prometheus"]
        alloy["Alloy"]
        loki[("Loki")]
        am["Alertmanager"]
        grafana["Grafana"]
        pgw["Pushgateway"]
    end
    drift["Проверка дрейфа<br/>Evidently"]

    client --> ingress
    ingress -->|"/predict, /health, /ready, /docs"| backend
    ingress -->|"остальные пути"| frontend
    frontend --> backend
    backend --> redis
    hpa -.->|"реплики по CPU"| backend
    rollout -.->|"шаги 25-50-75-100 %"| backend
    rollout -->|"анализ: 5xx, p95, доля дефолтов"| prom
    prom -->|"/metrics каждые 15 с"| backend
    prom --> pgw
    drift --> pgw
    alloy -->|"журналы подов через API Kubernetes"| loki
    prom --> am
    loki --> am
    grafana --> prom
    grafana --> loki
```

Запрос к `/predict` проходит так:

1. Traefik принимает запрос и передаёт его одной из готовых реплик `backend`. Реплика считается готовой, когда загрузила модель и ответила на `/ready`.
2. Сервис проверяет вход по схеме pydantic и ищет прогноз в Redis. Ключ кеша включает версию модели, поэтому после смены модели старые ответы не используются.
3. При промахе сервис считает признаки, прогоняет sklearn-предобработку и ONNX-модель и записывает ответ в кеш. Версия модели возвращается в заголовке `X-Model-Version`, идентификатор запроса в `X-Request-ID`.
4. Если включён A/B-тест, вариант выбирается по `X-Client-ID`: один клиент всегда попадает в одну группу. Теневая модель считается в фоновой задаче после ответа и на него не влияет; расхождение с основной моделью попадает в метрики.
5. Каждый запрос оставляет метрики Prometheus и строку журнала в JSON.

Образ сервиса не содержит PyTorch, MLflow и DVC: для прогноза нужны только ONNX Runtime и scikit-learn. Образ обучения с PyTorch весит 2,3 ГБ, и сервису этот груз не нужен.

## Путь модели от данных до production

```mermaid
flowchart LR
    raw[("CSV в хранилище DVC<br/>DagsHub")]
    subgraph dvc["Пайплайн DVC"]
        direction TB
        validate["validate"] --> prepare["prepare"]
        prepare --> train["train<br/>случайный лес"]
        prepare --> train_nn["train_nn<br/>MLP"]
        train_nn --> export["export_onnx<br/>проверка расхождения"]
        export --> quantize["quantize<br/>INT8"]
        prepare --> simulate["simulate_batches"]
        simulate --> driftstage["drift<br/>Evidently"]
    end
    mlflow[("MLflow<br/>эксперименты и реестр")]
    image["Образ backend<br/>dvc pull при сборке"]
    ghcr[("GHCR")]
    cluster["Kubernetes"]
    airflow["Airflow DAG retraining"]

    raw --> validate
    train --> mlflow
    train_nn --> mlflow
    export --> image
    train --> image
    image --> ghcr --> cluster
    driftstage -.->|"решение retrain"| airflow
    airflow -->|"новая версия, алиас champion"| mlflow
```

- Каждая стадия DVC зафиксирована в `dvc.lock`: по хэшам видно, из каких данных и кода получена модель. Модели и выборки лежат в хранилище DVC на DagsHub, в git только указатели.
- Образ `backend` получает модели командой `dvc pull` на стадии сборки, логин и токен DagsHub передаются секретами сборки и в слои образа не попадают.
- Airflow переобучает модель в образе `trainer` по расписанию, по новым размеченным данным или по дрейфу. Новая версия проходит пять проверок против текущего `champion` и только после них получает алиас `champion` в реестре MLflow. Откат модели переносит алиас обратно (workflow `Rollback`).

## Доставка изменений

```mermaid
flowchart LR
    push["push в main"]
    subgraph ci["CI"]
        direction TB
        checks["lint, mypy, pytest,<br/>валидация данных,<br/>gitleaks, Trivy, pip-audit,<br/>kubeconform, импорт DAG"]
        images["сборка 3 образов,<br/>Trivy образов"]
        checks --> images
    end
    ghcr[("GHCR<br/>тег = коммит")]
    staging["Deploy staging<br/>kind в runner:<br/>smoke, 200 запросов, A/B"]
    approve{"ручное<br/>одобрение"}
    prod["Deploy production<br/>WIF → GKE,<br/>canary Argo Rollouts"]
    ok(["новая версия<br/>получает 100 %"])
    abort(["анализ провален:<br/>откат на стабильную"])

    push --> ci
    images --> ghcr
    ci --> staging --> approve --> prod
    prod --> ok
    prod --> abort
```

- Стадии идут по схеме build → test → deploy → monitor. Monitor здесь означает проверки после выкладки: `deploy_check` в staging и анализ метрик Prometheus во время canary в production.
- Ошибка на любой стадии останавливает дальнейшие: staging запускается только после зелёного CI, production только после зелёного staging и одобрения владельца репозитория.
- Автоматический откат выполняет Argo Rollouts без участия CI: при провале анализа трафик возвращается стабильной версии, а workflow завершается ошибкой с причиной. Ручной откат модели или сервиса выполняет workflow `Rollback`.
- Workflow выкладки и отката входят в одну группу конкурентности, поэтому два изменения production не идут одновременно.

## Окружения

| Окружение | Где работает | Что проверяется |
|---|---|---|
| локальное | `compose.yaml`: backend, frontend, Redis | сервис и форма на рабочей машине |
| staging в kind | `deploy/kind/up.ps1` локально и в runner GitHub | манифесты, Ingress, сетевые политики, HPA, A/B-тест 50/50 |
| production в kind | `up.ps1 -Overlay production` | canary-выкладка, анализ метрик, автоматический откат |
| GKE | кластер `credit-scoring-staging` в Google Cloud, overlay production | те же манифесты в облаке: вход CI через WIF, балансировщик, автомасштабирование узлов |
| Airflow | `airflow/compose.yaml`: Airflow, PostgreSQL, MLflow | пайплайн переобучения и реестр моделей |

Манифесты окружений собираются Kustomize из общей основы. Overlay `production` отличается числом реплик, порогами HPA и PDB, адресом образов в реестре и компонентом canary. В облаке развёрнут только кластер staging: production-конфигурация Terraform проверена планом, а overlay production выложен в кластер staging, чтобы проверить canary в облаке без второго кластера.

## Инфраструктура Google Cloud

```mermaid
flowchart TB
    gh["GitHub Actions"]
    subgraph gcp["Проект Google Cloud"]
        wif["Workload Identity Federation<br/>+ сервисный аккаунт github-deployer"]
        state[("Cloud Storage<br/>состояние Terraform")]
        subgraph vpc["VPC окружения"]
            nat["Cloud NAT"]
            fw["правила firewall,<br/>deny-all по умолчанию"]
            subgraph gke["GKE, приватные узлы, Dataplane V2"]
                cpu["пул cpu<br/>e2-standard, автомасштабирование"]
                gpu["пул gpu<br/>T4, от 0 узлов"]
            end
            lb["балансировщик L4<br/>доступ только с разрешённых адресов"]
        end
        art[("Cloud Storage<br/>артефакты, доступ через Workload Identity")]
        cm["Cloud Monitoring<br/>алерты и дашборд"]
    end
    ghcr[("GHCR")]

    gh -->|"OIDC-токен"| wif -->|"DNS-эндпоинт с IAM"| gke
    gke --> nat --> ghcr
    lb --> gke
    gke --> art
    gke --> cm
```

Модули Terraform `network`, `kubernetes`, `storage` и `monitoring` используются обоими окружениями. Bootstrap один раз создаёт бакет состояния, включает API и настраивает вход из CI. Устройство модулей и меры безопасности описаны в [cloud.md](cloud.md).

## Масштабирование и отказоустойчивость

| Механизм | Что защищает |
|---|---|
| HPA: 2–6 реплик в staging, 3–10 в production, цель 70 % CPU | рост нагрузки |
| автомасштабирование пулов узлов GKE | нехватка места для новых подов |
| PodDisruptionBudget | обслуживание узлов: последняя реплика не вытесняется |
| rolling update с `maxUnavailable: 0`, readiness по `/ready`, пауза `preStop` | обновление без потери запросов |
| canary с анализом метрик | выкладка неисправной версии сервиса или модели |
| кеш Redis с отключением на 30 секунд после ошибки | повторные запросы; при падении Redis сервис отвечает без кеша без роста задержки |
| spot-узлы в staging | экономия; отобранный узел заменяется, поды переезжают |

Ресурсы пода сервиса (requests 500m CPU и 256Mi, limits 1 CPU и 512Mi) взяты из нагрузочного теста в [benchmark.md](benchmark.md): один процесс uvicorn упирается в одно ядро примерно на 110 запросах в секунду.

## Наблюдаемость

- **Метрики.** Сервис отдаёт запросы, задержки, прогнозы по классам, долю «дефолтов», время расчёта модели, обращения к кешу и расхождение с теневой моделью. Prometheus собирает их вместе с метриками кластера и Traefik.
- **Журналы.** Сервис и Traefik пишут JSON. Alloy читает журналы всех подов через API Kubernetes и передаёт их в Loki, уровень записи становится меткой, `request_id` сохраняется как метаданные.
- **Дрейф.** Проверка Evidently из пайплайна или из Airflow отправляет итог по батчу в Pushgateway, откуда его забирает Prometheus.
- **Алерты.** 12 правил по метрикам и 3 по журналам уходят в один Alertmanager. У каждого алерта есть ссылка на раздел [runbook.md](runbook.md).
- **Дашборды.** Три дашборда Grafana: сервис и модель, журналы, дрейф и качество модели. В облаке кластер дополнительно контролирует Cloud Monitoring.

## Решения и причины

| Решение | Причина |
|---|---|
| нейросеть в ONNX, предобработка в sklearn | ONNX Runtime считает сеть в 3 раза быстрее PyTorch на одной строке и не тянет PyTorch в образ; предобработка переиспользует проверенный код базовой модели |
| FP32-модель в сервисе, INT8 только в отчёте | у маленькой сети квантование уменьшает файл, но не ускоряет расчёт и снижает ROC-AUC на 0,001 |
| canary делит трафик по числу подов | не нужен отдельный маршрутизатор трафика, манифесты не зависят от Ingress-контроллера |
| анализ canary проверяет долю прогнозов «дефолт» | версия может отвечать без ошибок, но выдавать вырожденные прогнозы |
| шаги Airflow в образе `trainer` через DockerOperator | зависимости Airflow и проекта не конфликтуют, тот же образ запускает пайплайн DVC |
| метрики дрейфа через Pushgateway | проверка дрейфа запускается разово и завершается раньше, чем Prometheus успел бы собрать её метрики |
| вход CI в Google Cloud через Workload Identity Federation | в репозитории и секретах нет долгоживущих ключей |
| kind как локальный стенд и стенд в CI | те же манифесты и скрипты проверяются бесплатно до облака |
