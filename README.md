# Кредитный скоринг: вероятность дефолта (UCI Credit Card Default)

Сессионный проект по курсу «Автоматизация процессов доставки и развертывания моделей ML». Система оценивает вероятность дефолта клиента по кредитной карте. Данные, валидация, обучение базовой модели и API перенесены из проекта курса «Автоматизация процессов разработки и тестирования моделей ML». Поверх них построены нейросетевая модель в формате ONNX с замерами производительности, сервис с метриками и кешем, веб-форма, Docker-образы, развёртывание в Kubernetes с canary-выкладкой, мониторинг сервиса и дрейфа, переобучение в Airflow и CI/CD. Облачная инфраструктура в Google Cloud описана в Terraform. Окружение staging развёрнуто в GKE, проверено canary-выкладкой из CI/CD и удалено; логи plan, apply и destroy лежат в репозитории.

Устройство системы со схемами описано в [docs/architecture.md](docs/architecture.md), снимки работающих компонентов собраны в [docs/screenshots.md](docs/screenshots.md).

[![CI](https://github.com/a-kapset/MLOps_DeliveryAndDeploy_SessionProject/actions/workflows/ci.yml/badge.svg)](https://github.com/a-kapset/MLOps_DeliveryAndDeploy_SessionProject/actions/workflows/ci.yml)

## Что сделано

Пайплайн DVC (система версионирования данных и стадий) состоит из девяти стадий, каждая запускается одной командой:

1. `validate`: Great Expectations проверяет исходные данные 70 правилами и останавливает пайплайн при аномалиях.
2. `prepare`: очистка, удаление дубликатов, стратифицированное разбиение на train и test.
3. `eda`: графики разведочного анализа, выводы и решения для модели в [reports/eda.md](reports/eda.md).
4. `train`: базовая модель. sklearn Pipeline с доменными признаками, подбор гиперпараметров логистической регрессии и случайного леса через GridSearchCV, трекинг экспериментов в MLflow.
5. `train_nn`: нейросеть MLP (многослойный перцептрон) на PyTorch с ранней остановкой, выбор архитектуры по ROC-AUC на валидации, трекинг в MLflow.
6. `export_onnx`: экспорт сети в ONNX (открытый формат обмена моделями) и проверка, что вероятности PyTorch и ONNX Runtime совпадают.
7. `quantize`: квантование весов сети в INT8 (8-битные целые) и сравнение с исходной моделью.
8. `simulate_batches`: три батча «новых» клиентов из тестовой выборки: без изменений, со сдвигом состава клиентов и с изменением связи признаков с дефолтом.
9. `drift`: проверка каждого батча через Evidently: дрейф признаков, прогнозов и целевой переменной, качество модели, решение о переобучении.

Вокруг моделей собраны:

- сервис на FastAPI и ONNX Runtime: `POST /predict`, проверки состояния, метрики Prometheus, журнал в формате JSON, кеш прогнозов в Redis, теневая модель (считается параллельно с основной и на ответ не влияет);
- веб-форма на Streamlit, которая обращается к сервису;
- многостадийные Docker-образы сервиса, формы и обучения и `compose.yaml` для запуска сервиса и формы вместе с Redis;
- манифесты Kubernetes для окружений staging и production и скрипт развёртывания в локальный кластер kind; в production сервис выкладывается canary-релизом через Argo Rollouts с автоматическим откатом по метрикам Prometheus;
- мониторинг: Prometheus, Grafana с дашбордами сервиса и журналов, Loki, алерты по метрикам и журналам, runbook;
- контроль дрейфа (data drift и concept drift) и падения качества модели на Evidently: HTML-отчёты, метрики в Prometheus через Pushgateway, дашборд и алерты;
- реестр моделей MLflow с алиасами `challenger` и `champion` и A/B-тест версий модели в сервисе с оценкой по размеченным клиентам;
- пайплайн переобучения в Airflow: запуск по расписанию, по новым размеченным данным и по дрейфу, автоматическая проверка новой версии перед переводом в `champion`;
- замеры скорости инференса (расчёта прогноза) на CPU и GPU, то есть на процессоре и видеокарте, и нагрузочный тест сервиса с рекомендациями по ресурсам.

Данные и модели версионируются DVC в хранилище на DagsHub. Тесты (pytest, 107 проверок) покрывают очистку, разбиение, правила валидации, признаки, Pipeline, метрики, обучение сети, экспорт в ONNX, сервис с кешем, метриками, теневой моделью и A/B-тестом, генерацию батчей, решения по дрейфу, оценку A/B-теста, реестр моделей, подготовку данных для переобучения, проверки новой версии, решения пайплайна и проверки развёртывания. CI/CD (непрерывная интеграция и доставка) в GitHub Actions проверяет код, данные, безопасность и манифесты, собирает образы, разворачивает staging и проверяет сервис под трафиком; production выкладывается canary-релизом после ручного одобрения.

Качество на тестовой выборке: случайный лес даёт ROC-AUC 0,777, нейросеть 0,771. Сервис отдаёт прогноз нейросети в формате ONNX, случайный лес подключается как теневая модель. Подробности приведены в разделах «Эксперименты MLflow», «Нейросетевая модель, ONNX и квантование» и «Производительность».

## Демонстрация

**Без запуска.** Результаты лежат в репозитории и на DagsHub:

- [docs/architecture.md](docs/architecture.md): компоненты, путь модели до production, доставка, окружения, отказоустойчивость;
- [docs/screenshots.md](docs/screenshots.md): Terraform и GKE, Kubernetes, CI/CD и canary, Grafana, Prometheus, Alertmanager, Evidently, MLflow, Airflow;
- [reports/eda.md](reports/eda.md): разведочный анализ с графиками и решениями для модели;
- [reports/validation.json](reports/validation.json): результат каждого правила валидации;
- [reports/metrics.json](reports/metrics.json) и [reports/roc_curve.png](reports/roc_curve.png): параметры, метрики и ROC-кривая базовой модели;
- [reports/nn_metrics.json](reports/nn_metrics.json) и [reports/nn_roc_curve.png](reports/nn_roc_curve.png): архитектуры, метрики и ROC-кривая нейросети;
- [reports/onnx_validation.json](reports/onnx_validation.json): результат проверки конвертации в ONNX;
- [reports/quantization.json](reports/quantization.json): сравнение модели до и после квантования;
- [docs/benchmark.md](docs/benchmark.md): отчёт о производительности модели и сервиса, рекомендации по ресурсам;
- [reports/drift/summary.json](reports/drift/summary.json): результат проверки дрейфа трёх батчей с решением по каждому;
- [reports/ab_test.json](reports/ab_test.json): результат A/B-теста нейросети и случайного леса на стенде kind;
- [reports/benchmark/](reports/benchmark/): замеры скорости инференса на CPU и GPU и сводка нагрузочного теста;
- эксперименты MLflow на DagsHub, вход не нужен: [credit-default](https://dagshub.com/artem_vk/MLOps_DeliveryAndDeploy_SessionProject.mlflow/#/experiments/0) (2 родительских и 7 вложенных runs базовой модели) и [credit-default-nn](https://dagshub.com/artem_vk/MLOps_DeliveryAndDeploy_SessionProject.mlflow/#/experiments/1) (1 родительский и 3 вложенных runs нейросети);
- [запуски CI](https://github.com/a-kapset/MLOps_DeliveryAndDeploy_SessionProject/actions/workflows/ci.yml).

**С запуском.** Команды ниже проверены в PowerShell; справа указан ожидаемый вывод. Данные получаются одним из двух способов из раздела «Данные», здесь показан первый, с токеном DagsHub. Для последних четырёх команд нужен запущенный Docker.

```powershell
git clone https://github.com/a-kapset/MLOps_DeliveryAndDeploy_SessionProject.git
cd MLOps_DeliveryAndDeploy_SessionProject
poetry install
poetry run dvc remote modify --local origin auth basic
poetry run dvc remote modify --local origin user <логин DagsHub>
poetry run dvc remote modify --local origin password <токен DagsHub>
poetry run dvc pull                  # 16 files fetched: исходный CSV, train.csv, test.csv, модели, предобработка, батчи и отчёты о дрейфе
poetry run dvc status                # Data and pipelines are up to date.
poetry run pytest                    # 107 passed
docker compose up --build -d         # сервис, веб-форма и Redis
curl.exe -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" --data-binary "@examples/client.json"
                                     # {"prediction":0,"probability":0.1254735291004181}
start http://127.0.0.1:8501          # веб-форма
docker compose down
```

После `dvc pull` все стадии актуальны, и `dvc repro` ничего не пересчитывает. Чтобы увидеть пайплайн в работе, `poetry run dvc repro -f` перезапускает все стадии принудительно:

```
validate: success=True, checks=70, failed=0
prepare: train=23972, test=5993, default_rate=0.2213
EDA: figures=3, dir=reports/figures
train: best=random_forest, cv_roc_auc=0.7867, test_roc_auc=0.7765
train_nn: best=small, val_roc_auc=0.7976, test_roc_auc=0.7709
export_onnx: passed=True, max_abs_diff=1.19e-07
quantize: size_ratio=0.64, roc_auc 0.7709 -> 0.7697
simulate_batches: stable rows=2000 default_rate=0.227
simulate_batches: covariate_shift rows=2000 default_rate=0.222
simulate_batches: concept_shift rows=2000 default_rate=0.337
drift: concept_shift share=0.00 decision={'data_drift': False, 'performance_decay': True, 'concept_drift': True, 'retrain': True}
drift: covariate_shift share=0.35 decision={'data_drift': True, 'performance_decay': False, 'concept_drift': False, 'retrain': True}
drift: stable share=0.00 decision={'data_drift': False, 'performance_decay': False, 'concept_drift': False, 'retrain': False}
```

Runs этого запуска сохраняются в локальном MLflow и открываются командой `poetry run mlflow ui`.

## Стек

| Инструмент | Зачем |
|---|---|
| Python 3.12, Poetry | окружение и зависимости; `poetry.lock` фиксирует точные версии всех пакетов, включая транзитивные |
| pandas, scikit-learn | обработка данных, предобработка признаков, базовая модель, подбор гиперпараметров |
| PyTorch | обучение нейросети; ставится сборка для CPU |
| ONNX, ONNX Runtime | переносимый формат модели и среда её выполнения в сервисе, квантование |
| joblib | сохранение предобработки и базового Pipeline в файл |
| matplotlib | графики разведочного анализа и ROC-кривые |
| FastAPI, pydantic, uvicorn | REST API модели, проверка входных данных по схеме, ASGI-сервер |
| prometheus-client | метрики сервиса в формате Prometheus (система сбора метрик) |
| Redis | кеш прогнозов (хранилище «ключ-значение» в памяти) |
| Streamlit | веб-форма для запроса прогноза |
| Docker, Docker Compose | многостадийные образы сервиса и формы, совместный запуск с Redis |
| Kubernetes, Kustomize, kind | оркестрация контейнеров, манифесты для окружений, локальный кластер |
| Helm, Traefik, metrics-server | установка сторонних компонентов, Ingress-контроллер, метрики CPU для автомасштабирования |
| Argo Rollouts | canary-выкладка с анализом метрик и автоматическим откатом |
| Prometheus, Alertmanager, Grafana | сбор метрик, алерты, дашборды |
| Loki, Grafana Alloy | централизованное хранение и сбор журналов |
| Evidently | отчёты о дрейфе данных и качестве модели |
| Prometheus Pushgateway | приём метрик от разовых задач, например проверки дрейфа |
| Apache Airflow | оркестрация пайплайна переобучения |
| MLflow | трекинг экспериментов: параметры, метрики, ROC-кривая и модель; сервер MLflow на DagsHub |
| Great Expectations | правила валидации исходных данных |
| DVC, DagsHub | версии данных и моделей, воспроизводимый пайплайн, удалённое хранилище |
| pytest, pytest-cov, fakeredis | тесты, покрытие, Redis в памяти для тестов кеша |
| ruff | линтинг (правила flake8: pycodestyle и pyflakes, а также isort, pyupgrade, bugbear) и форматирование, совместимое с black |
| mypy | проверка типов в строгом режиме |
| pre-commit, gitleaks | проверки перед каждым коммитом, поиск секретов |
| Terraform, Google Cloud | инфраструктура как код: сеть, кластер GKE с пулами CPU и GPU, Cloud Storage, Cloud Monitoring; состояние в Cloud Storage |
| GitHub Actions | CI/CD: проверки, сборка и публикация образов, выкладка staging и production, откат |
| Trivy, gitleaks, pip-audit, kubeconform | поиск уязвимостей и ошибок конфигурации, секретов в истории git, уязвимых зависимостей, проверка манифестов по схемам |

## Структура

```
├── .github/workflows/             # CI, выкладка staging и production, откат, проверка canary
├── data/
│   ├── raw/                        # исходный CSV (в git только указатель .dvc)
│   ├── processed/                  # train.csv и test.csv, выходы стадии prepare
│   └── monitoring/                 # батчи для проверки дрейфа, выход стадии simulate_batches
├── models/                         # модели и предобработка, выходы стадий (в git только через dvc.lock)
├── reports/
│   ├── validation.json             # результат каждой проверки стадии validate
│   ├── eda.md, figures/            # разведочный анализ: выводы и графики
│   ├── metrics.json, roc_curve.png # базовая модель: параметры, метрики, ROC-кривая
│   ├── nn_metrics.json, nn_roc_curve.png  # нейросеть: архитектуры, метрики, ROC-кривая
│   ├── onnx_validation.json        # проверка конвертации в ONNX
│   ├── quantization.json           # сравнение модели до и после квантования
│   ├── benchmark/                  # замеры инференса и нагрузочного теста
│   ├── drift/                      # сводка проверки дрейфа (в git) и HTML-отчёты Evidently (в DVC)
│   ├── ab_test.json                # результат A/B-теста
│   └── terraform/                  # логи terraform plan и apply
├── src/credit_default/
│   ├── config.py                   # пути проекта и чтение params.yaml
│   ├── data/                       # стадии validate и prepare
│   ├── analysis/eda.py             # стадия eda
│   ├── features/build_features.py  # доменные признаки
│   ├── models/                     # предобработка и Pipeline, метрики, стадия train
│   ├── nn/network.py               # архитектура сети, сохранение и загрузка весов
│   ├── nn/train.py                 # стадия train_nn
│   ├── nn/export.py                # стадия export_onnx: экспорт и проверка конвертации
│   ├── nn/quantize.py              # стадия quantize
│   ├── nn/runtime.py               # инференс через ONNX Runtime, без PyTorch
│   ├── benchmark/inference.py      # замер скорости инференса
│   ├── benchmark/load.py           # нагрузочный тест сервиса в Docker
│   ├── benchmark/load_test.py      # сценарий Locust
│   ├── monitoring/simulate.py      # стадия simulate_batches
│   ├── monitoring/drift.py         # стадия drift: Evidently, решение, отправка в Pushgateway
│   ├── monitoring/ab_test.py       # оценка A/B-теста по ответам сервиса
│   ├── registry.py                 # реестр моделей MLflow: register, promote, fetch, ensure-champion
│   ├── deploy_check.py             # проверки развёртывания для CI/CD
│   ├── retraining/                 # переобучение, проверка новой версии, решения пайплайна
│   └── api/                        # сервис: приложение, схемы, загрузка модели, настройки,
│                                   # метрики, кеш, журнал
├── frontend/app.py                 # веб-форма Streamlit
├── airflow/                        # compose.yaml Airflow и MLflow, DAG переобучения, скрипты запуска
├── deploy/docker/                  # Dockerfile сервиса, веб-формы и обучения
├── deploy/k8s/base/                # манифесты Kubernetes, общие для окружений
├── deploy/k8s/overlays/            # staging и production
├── deploy/k8s/components/canary/  # Rollout и AnalysisTemplate для canary-выкладки
├── deploy/kind/                    # локальный кластер kind и скрипты развёртывания
├── deploy/gke/                     # подготовка кластера GKE: Traefik, Argo Rollouts, мониторинг
├── deploy/monitoring/              # значения Helm, алерты, дашборды, установка мониторинга
├── infrastructure/                 # Terraform: bootstrap, модули, окружения staging и production
├── docs/architecture.md            # архитектура системы со схемами
├── docs/benchmark.md               # отчёт о производительности
├── docs/runbook.md                 # действия при алертах
├── docs/cloud.md                   # облачная инфраструктура
├── docs/screenshots.md, images/    # снимки работающей системы
├── compose.yaml                    # сервис, веб-форма и Redis
├── examples/client.json            # пример запроса к /predict
├── tests/                          # тесты
├── dvc.yaml, dvc.lock              # описание пайплайна и зафиксированные хэши
├── params.yaml                     # параметры стадий
├── .env.example                    # переменные для сервера MLflow на DagsHub
└── pyproject.toml, poetry.lock     # зависимости и настройки инструментов
```

Код оформлен пакетом `credit_default` внутри `src/`. Пакет устанавливается в окружение, поэтому импорты одинаково работают в тестах и стадиях DVC без правки `sys.path`. Анализ данных оформляется скриптами `.py`, а не ноутбуками: скрипты проверяют ruff, mypy и CI, а результаты воспроизводятся одной командой. Код нейросети вынесен в подпакет `nn`, и сервису из него нужен только модуль `nn/runtime.py`: он не импортирует PyTorch, поэтому образ сервиса обходится без него.

## Установка

Нужны Python 3.12 и Poetry 2.x.

```bash
git clone https://github.com/a-kapset/MLOps_DeliveryAndDeploy_SessionProject.git
cd MLOps_DeliveryAndDeploy_SessionProject
poetry install
```

`poetry install` ставит все группы зависимостей:

| Группа | Состав | Для чего |
|---|---|---|
| основная | pandas, scikit-learn, joblib, PyYAML, FastAPI, uvicorn, ONNX Runtime, prometheus-client, redis | сервис |
| `train` | matplotlib, Great Expectations, MLflow, python-dotenv | стадии пайплайна |
| `dvc` | DVC | пайплайн и загрузка данных |
| `nn` | PyTorch (сборка для CPU), onnx, onnxscript | обучение сети и экспорт в ONNX |
| `frontend` | Streamlit, httpx | веб-форма |
| `test` | pytest, pytest-cov, httpx, fakeredis | тесты |
| `lint` | ruff, mypy, pre-commit | проверки кода |
| `load` | Locust | нагрузочный тест |
| `monitoring` | Evidently | проверка дрейфа |

Отдельные группы ставятся флагом `--only`, например `poetry install --only main,train,dvc`.

## Данные

Набор данных: [Default of Credit Card Clients Dataset](https://www.kaggle.com/datasets/uciml/default-of-credit-card-clients-dataset), 30 000 клиентов тайваньского банка, 23 признака и целевая переменная. В git хранится только указатель `data/raw/UCI_Credit_Card.csv.dvc` с MD5 файла `940b416bb13a9b24bb5c9e1589284005`, сам файл лежит в хранилище DVC на DagsHub.

DagsHub не отдаёт данные без входа даже из публичного репозитория (ответ 401), поэтому есть два способа их получить.

**Способ 1. Через DVC с аккаунтом DagsHub.** Аккаунт бесплатный, вход возможен через GitHub. Токен берётся в настройках профиля DagsHub (Settings → Tokens). Учётные данные записываются в `.dvc/config.local`, этот файл не попадает в git.

```bash
poetry run dvc remote modify --local origin auth basic
poetry run dvc remote modify --local origin user <логин DagsHub>
poetry run dvc remote modify --local origin password <токен DagsHub>
poetry run dvc pull
```

`dvc pull` скачивает исходный CSV, готовые `train.csv` и `test.csv`, базовую модель `model.joblib`, предобработку `preprocessor.joblib`, веса сети `mlp.pt`, модели `model.onnx` и `model.int8.onnx`, а также батчи и HTML-отчёты проверки дрейфа.

**Способ 2. Без аккаунта DagsHub.** Скачать `UCI_Credit_Card.csv` с Kaggle по ссылке выше, положить в `data/raw/` и собрать выборки заново:

```bash
poetry run dvc repro
```

Файл с Kaggle совпадает с версией в DVC по MD5. `dvc repro` выполняет `prepare`, `train`, `train_nn`, `export_onnx` и `quantize`, а `validate` и `eda` пропускает: их результаты уже есть в git. Модели обучаются заново, runs записываются в локальный MLflow.

## Пайплайн

```bash
poetry run dvc repro     # пересчитать устаревшие стадии
poetry run dvc status    # показать, что изменилось с последнего запуска
poetry run dvc dag       # граф стадий: validate → prepare → eda, prepare → train,
                         # prepare → train_nn → export_onnx → quantize,
                         # prepare → simulate_batches → drift ← export_onnx
```

Стадия `validate` (`src/credit_default/data/validation.py`) проверяет исходный CSV набором из 70 правил Great Expectations:

- полнота: все 25 колонок на месте, лишних нет, пропусков нет;
- типы: во всех колонках только числа;
- уникальность: `ID` не повторяется;
- диапазоны: `AGE` от 18 до 100, `LIMIT_BAL` больше нуля, суммы платежей `PAY_AMT1…6` не отрицательные;
- категории: `SEX` 1–2, `EDUCATION` 0–6, `MARRIAGE` 0–3, статусы `PAY_*` от −2 до 8, целевая переменная 0 или 1. Коды `EDUCATION` 0, 5, 6 и `MARRIAGE` 0 в описании набора отсутствуют, но приходят из источника, поэтому правила их допускают, а `prepare` перекодирует.

Результат каждой проверки записывается в `reports/validation.json`. Если хотя бы одна проверка не прошла, команда завершается с кодом 1 и печатает названия упавших правил. `prepare` зависит от этого отчёта, поэтому DVC запускает стадии по порядку и при провале валидации не доходит до очистки. Проверку можно запустить и без DVC: `poetry run python -m credit_default.data.validation`.

Стадия `prepare` (`src/credit_default/data/make_dataset.py`):

- переименовывает `PAY_0` в `PAY_1`, чтобы нумерация совпадала с `BILL_AMT1…6` и `PAY_AMT1…6`, а целевую колонку `default.payment.next.month` в `default`;
- удаляет `ID`;
- перекодирует коды, которых нет в описании набора данных: `EDUCATION` 0, 5, 6 в 4 («прочее»), `MARRIAGE` 0 в 3 («прочее»);
- удаляет 35 полных дубликатов до разбиения, чтобы одна строка не попала в обе выборки;
- делит данные со стратификацией по целевой переменной: 23 972 строки в train и 5 993 в test, доля дефолтов 0,2213 в обеих.

Параметры разбиения (`test_size`, `random_state`) заданы в `params.yaml`. DVC перезапускает стадию при изменении этих параметров, кода стадии или исходных данных.

Стадия `eda` (`src/credit_default/analysis/eda.py`) читает только `train.csv`, тестовая выборка в анализ не входит. Она сохраняет три графика в `reports/figures/`: баланс классов, распределения числовых признаков по классам и долю дефолтов по статусу последнего платежа `PAY_1`. Графики хранятся в git, а не в кэше DVC (`cache: false`), поэтому GitHub показывает их прямо в [reports/eda.md](reports/eda.md). После изменения данных или кода `dvc repro` строит графики заново.

Стадия `train` (`src/credit_default/models/train.py`) обучает базовую модель на `train.csv`. Модель собрана как sklearn Pipeline (`src/credit_default/models/pipeline.py`):

1. Два доменных признака: `LIMIT_UTILIZATION` (доля использованного лимита в последнем месяце, `BILL_AMT1 / LIMIT_BAL`) и `MAX_DELAY` (максимальная просрочка за полгода по `PAY_1…6`). Обоснование признаков приведено в [reports/eda.md](reports/eda.md).
2. Предобработка: числовые колонки заполняются медианой и масштабируются, категориальные `SEX`, `EDUCATION`, `MARRIAGE` заполняются модой и кодируются one-hot. Неизвестная категория на инференсе кодируется нулями.
3. Классификатор.

Признаки и предобработка входят в Pipeline, поэтому при кросс-валидации медианы, моды и параметры масштабирования считаются только по обучающим фолдам, а на инференсе применяются те же преобразования.

GridSearchCV перебирает сетки из `params.yaml` на стратифицированной кросс-валидации из 5 фолдов по ROC-AUC. Метрика выбрана потому, что модель оценивает вероятность дефолта, а ROC-AUC оценивает ранжирование по вероятности и не зависит от порога. Precision, Recall и F1 считаются для класса «дефолт» при пороге 0,5. Лучшая модель выбирается по ROC-AUC на кросс-валидации, тестовая выборка в выборе не участвует.

Выходы стадии:

- `models/model.joblib`: лучший Pipeline, хранится в кэше DVC и на DagsHub, в git попадает только его хэш в `dvc.lock`;
- `reports/metrics.json`: модель, параметры, ROC-AUC на кросс-валидации и метрики на test;
- `reports/roc_curve.png`: ROC-кривая на test.

Метрики и график хранятся в git (`cache: false`), поэтому результат виден без запуска. Стадии нейросети описаны в разделе «Нейросетевая модель, ONNX и квантование».

## Эксперименты MLflow

Каждый запуск `train` записывает в MLflow эксперимент `credit-default`:

- родительский run на каждую модель: лучшие параметры, ROC-AUC на кросс-валидации, метрики на test с префиксом `test_`, ROC-кривая и сама модель (`mlflow.sklearn.log_model` с примером входа и выведенной сигнатурой);
- вложенный run на каждого кандидата сетки: параметры, среднее и стандартное отклонение ROC-AUC по фолдам.

Итог последнего запуска (2 родительских и 7 вложенных runs):

| Модель | Лучшие параметры | ROC-AUC, CV | ROC-AUC, test | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| Логистическая регрессия | `C=1.0` | 0,749 | 0,741 | 0,684 | 0,262 | 0,379 |
| Случайный лес, 200 деревьев | `max_depth=16`, `min_samples_leaf=20` | 0,787 | 0,777 | 0,671 | 0,354 | 0,464 |

Стадия сохраняет случайный лес: ROC-AUC на кросс-валидации у него выше на 0,04. На test он тоже лучше по ROC-AUC и находит больше дефолтов при пороге 0,5 (Recall 0,354 против 0,262). Внутри сеток разброс небольшой: у регрессии ROC-AUC 0,747–0,749 при `C` от 0,01 до 1, у леса 0,783–0,787. Разница между кандидатами одной модели меньше стандартного отклонения по фолдам (0,008–0,010), поэтому на этих сетках выбор модели дал больше, чем настройка её параметров.

Runs доступны без входа на сервере MLflow в DagsHub: [эксперимент credit-default](https://dagshub.com/artem_vk/MLOps_DeliveryAndDeploy_SessionProject.mlflow/#/experiments/0). Вложенные runs раскрываются под родительским, модели собраны на вкладке Models.

Куда пишет MLflow, определяет переменная `MLFLOW_TRACKING_URI`. Без неё runs сохраняются локально в `mlflow.db` и `mlruns/` (оба в `.gitignore`) и открываются командой:

```bash
poetry run mlflow ui     # http://127.0.0.1:5000, переключатель Model training, эксперимент credit-default
```

Чтобы писать на свой сервер MLflow, нужно скопировать `.env.example` в `.env` и заполнить адрес, логин и токен. `train` читает `.env` при запуске, сам файл в git не попадает.

### Реестр моделей

Версии моделей, которые выкладываются в сервис, хранятся в реестре MLflow на DagsHub: `credit-default-mlp` (ONNX-модель и предобработка) и `credit-default-rf` (Pipeline случайного леса). Версия получает алиас `challenger` при регистрации и `champion` при выкладке. Сервис и пайплайн переобучения ссылаются на алиас, номер версии им не нужен. К версии прикреплены метрики на тестовой выборке, MD5 файлов (тот же хэш DVC хранит в `dvc.lock`) и коммит git, из которого она собрана.

```bash
poetry run python -m credit_default.registry register mlp          # новая версия с алиасом challenger
poetry run python -m credit_default.registry promote mlp 2         # champion на версию 2, печатает прежнюю для отката
poetry run python -m credit_default.registry fetch mlp             # файлы champion в models/registry/
poetry run python -m credit_default.registry fetch mlp --alias challenger
```

Сейчас в реестре по одной версии каждой модели с алиасами `challenger` и `champion`, файлы `champion` совпадают с выходами DVC по MD5. Runs регистрации лежат в эксперименте [credit-default-registry](https://dagshub.com/artem_vk/MLOps_DeliveryAndDeploy_SessionProject.mlflow/#/experiments/2), версии на вкладке Models.

## Нейросетевая модель, ONNX и квантование

Стадия `train_nn` (`src/credit_default/nn/train.py`) обучает многослойный перцептрон на PyTorch. Предобработка та же, что у базовой модели: доменные признаки, медиана и масштабирование для чисел, мода и one-hot для категорий. Она сохраняется отдельно в `models/preprocessor.joblib` и даёт 31 признак на входе сети. От `train.csv` отделяется 15 % на валидацию со стратификацией по целевой переменной, предобработка обучается на оставшейся части.

Сеть состоит из блоков Linear → ReLU → Dropout (линейный слой, функция активации, случайное отключение 20 % нейронов при обучении) и одного выходного логита. Функция потерь: бинарная кросс-энтропия на логитах, оптимизатор Adam (шаг 0,001, weight decay, то есть штраф за величину весов, 0,0001), батч 256. Обучение останавливается, когда ROC-AUC на валидации не растёт 8 эпох подряд, в сети остаются веса лучшей эпохи. Стадия перебирает три архитектуры из `params.yaml` с одним и тем же начальным значением генератора случайных чисел:

| Архитектура | Скрытые слои | Параметров | ROC-AUC, валидация | Эпох до остановки |
|---|---|---|---|---|
| `small` | 32, 16 | 1 569 | 0,7976 | 54 |
| `medium` | 128, 64 | 12 417 | 0,7958 | 27 |
| `large` | 256, 128, 64 | 49 409 | 0,7952 | 17 |

Лучший результат на валидации у архитектуры `small`; три архитектуры различаются не больше чем на 0,0025. На test она даёт ROC-AUC 0,771, Precision 0,685, Recall 0,333 и F1 0,448 при пороге 0,5. У случайного леса на той же выборке 0,777, 0,671, 0,354 и 0,464.

Запуск записывает в MLflow эксперимент [credit-default-nn](https://dagshub.com/artem_vk/MLOps_DeliveryAndDeploy_SessionProject.mlflow/#/experiments/1): родительский run с параметрами, метриками на test и ROC-кривой и вложенный run на каждую архитектуру с `train_loss` и `val_roc_auc` по эпохам. Выходы стадии: `models/preprocessor.joblib`, `models/mlp.pt`, `reports/nn_metrics.json`, `reports/nn_roc_curve.png`.

Стадия `export_onnx` (`src/credit_default/nn/export.py`) экспортирует сеть с сигмоидой на выходе в `models/model.onnx`. Размер батча в графе динамический. После экспорта стадия проверяет конвертацию:

- граф проходит `onnx.checker`;
- вероятности PyTorch и ONNX Runtime на 5 993 строках test расходятся не больше чем на допуск `tolerance` из `params.yaml` (1e-5);
- классы при пороге 0,5 совпадают;
- модель принимает батч из одной строки.

Результат записывается в [reports/onnx_validation.json](reports/onnx_validation.json): максимальное расхождение вероятностей 1,2e-07, расхождений классов нет. Если проверка не прошла, команда завершается с кодом 1, и DVC не доходит до квантования. Проверку можно запустить и без DVC: `poetry run python -m credit_default.nn.export`.

Стадия `quantize` (`src/credit_default/nn/quantize.py`) применяет динамическое квантование ONNX Runtime: веса линейных слоёв переводятся из FP32 (32-битные числа с плавающей точкой) в INT8, активации квантуются во время инференса. Сравнение на test записывается в [reports/quantization.json](reports/quantization.json):

| Модель | Размер файла, байт | ROC-AUC | Precision | Recall | F1 |
|---|---|---|---|---|---|
| `model.onnx`, FP32 | 19 318 | 0,7709 | 0,6848 | 0,3326 | 0,4477 |
| `model.int8.onnx`, INT8 | 12 381 | 0,7697 | 0,6895 | 0,3265 | 0,4432 |

Файл после квантования занимает 64 % исходного. Вероятности расходятся в среднем на 0,006 и максимум на 0,070, класс меняется у 16 клиентов из 5 993. Сервис по умолчанию загружает модель FP32: у сети из 1 569 параметров квантование не ускоряет инференс (см. «Производительность»), а часть прогнозов меняет. Модель INT8 лежит в образе рядом и подключается переменной `MODEL_PATH`.

## Производительность

Скрипт `src/credit_default/benchmark/inference.py` замеряет время одного вызова модели в PyTorch, ONNX Runtime FP32 и ONNX Runtime INT8 для трёх архитектур при батчах 1, 64 и 4096. Сети создаются со случайными весами на 31 признак: скорость от значений весов не зависит, поэтому замер не требует данных. На каждый замер приходится 20 прогревочных и 200 измеряемых вызовов, в отчёт идут медиана и 95-й перцентиль.

```bash
poetry run python -m credit_default.benchmark.inference                 # CPU: один поток и все ядра
poetry run python -m credit_default.benchmark.inference --device cuda   # GPU
```

Результаты лежат в [reports/benchmark/](reports/benchmark/): `inference_cpu.json` (ноутбук, Intel Core i7-1165G7), `inference_colab_cpu.json` и `inference_colab_gpu.json` (Google Colab, видеокарта Tesla T4). Медиана времени вызова в миллисекундах, CPU ноутбука в один поток и GPU в Colab:

| Архитектура | Батч | PyTorch, CPU | ONNX FP32, CPU | ONNX INT8, CPU | PyTorch, GPU | ONNX FP32, GPU |
|---|---|---|---|---|---|---|
| `small` | 1 | 0,046 | 0,014 | 0,019 | 0,186 | 0,107 |
| `small` | 4096 | 0,245 | 0,285 | 0,309 | 0,192 | 0,280 |
| `large` | 1 | 0,067 | 0,017 | 0,022 | 0,239 | 0,118 |
| `large` | 4096 | 3,963 | 4,955 | 2,210 | 0,427 | 0,457 |

Квантованная модель на GPU не замеряется: целочисленные операторы ONNX Runtime там не ускоряются. Размер файла ONNX после квантования зависит от архитектуры:

| Архитектура | FP32, байт | INT8, байт | Доля от исходного |
|---|---|---|---|
| `small` | 19 318 | 12 381 | 0,64 |
| `medium` | 62 724 | 23 673 | 0,38 |
| `large` | 214 857 | 64 800 | 0,30 |

Что следует из замеров:

- На одиночном запросе ONNX Runtime на CPU отвечает за 0,014 мс: в 3,3 раза быстрее PyTorch на том же CPU и в 7,6 раза быстрее ONNX Runtime на GPU. Время на GPU почти не зависит от размера сети и батча до 64 строк: его определяют накладные расходы обращения к видеокарте.
- GPU выигрывает на больших батчах крупной сети: для `large` при батче 4096 это 0,43–0,46 мс против 3,8–4,9 мс на CPU той же машины Colab.
- Квантование ускоряет крупную сеть на больших батчах (2,21 мс против 4,96 мс у FP32), а выбранную сеть `small` замедляет при любом размере батча.
- Для онлайн-скоринга по одному клиенту подходит ONNX FP32 на CPU. GPU оправдан для пакетного пересчёта, если сеть станет крупнее.

Нагрузочный тест (`src/credit_default/benchmark/load.py`) запускает образ сервиса с лимитами `--cpus` 0,5, 1 и 2, Locust отправляет запросы с 1, 4 и 16 пользователями:

```powershell
docker compose build backend
poetry run python -m credit_default.benchmark.load
```

Один процесс сервиса с лимитом в одно ядро обрабатывает около 110 запросов в секунду, задержка без очереди 9 мс, память 150 МиБ. Второе ядро добавляет 9 %, лимит 0,5 CPU вдвое снижает пропускную способность. Из 8 мс обработки запроса 4,9 мс занимает предобработка scikit-learn, вызов сети 0,014 мс. Рекомендованные ресурсы пода: `requests` 500m CPU и 256Mi памяти, `limits` 1 CPU и 512Mi, масштабирование числом подов по загрузке CPU. Таблицы и методика приведены в [docs/benchmark.md](docs/benchmark.md).

## API

Сервис отдаёт прогноз модели, путь к которой задаёт переменная `MODEL_PATH`. Файл `.onnx` загружается в ONNX Runtime вместе с предобработкой из `PREPROCESSOR_PATH`, любой другой файл читается как Pipeline из joblib. Файлы появляются после `dvc pull` или `dvc repro`. Без модели или предобработки сервис не запускается и сообщает, как их получить.

```bash
poetry run uvicorn credit_default.api.app:app --port 8000
```

| Метод | Путь | Ответ |
|---|---|---|
| GET | `/health` | `{"status": "ok"}`, пока процесс сервиса жив |
| GET | `/ready` | `{"status": "ready", "model_version": ...}`, когда модель загружена |
| POST | `/predict` | класс (`1`, если вероятность дефолта не меньше 0,5) и вероятность дефолта |
| GET | `/metrics` | метрики в текстовом формате Prometheus |
| GET | `/docs` | интерактивная документация Swagger UI |

Запрос к `/predict` содержит 23 признака клиента с теми же именами, что в очищенных данных (`PAY_1…6`, а не `PAY_0`). Пример лежит в `examples/client.json`. В PowerShell:

```powershell
curl.exe -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" --data-binary "@examples/client.json"
```

Ответ: `{"prediction":0,"probability":0.1254735291004181}`. Версия модели возвращается в заголовке `X-Model-Version`, идентификатор запроса в заголовке `X-Request-ID`. Если клиент прислал свой `X-Request-ID`, сервис использует его.

Схема запроса (`src/credit_default/api/schemas.py`) отклоняет недопустимые значения ответом 422 с описанием ошибки:

- `LIMIT_BAL` больше нуля: признак `LIMIT_UTILIZATION` делит на него;
- `AGE` от 18 до 100, статусы `PAY_1…6` от −2 до 8, суммы платежей `PAY_AMT1…6` не отрицательные;
- `SEX` 1–2, `EDUCATION` 1–4, `MARRIAGE` 1–3. Коды `EDUCATION` 0, 5, 6 и `MARRIAGE` 0 из исходных данных стадия `prepare` перекодирует в «прочее» (4 и 3), поэтому API ждёт уже перекодированные значения;
- лишние поля, например `ID`, не принимаются.

Настройки читаются из переменных окружения при старте:

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `MODEL_PATH` | `models/model.onnx` | файл основной модели |
| `PREPROCESSOR_PATH` | `models/preprocessor.joblib` | предобработка для модели ONNX |
| `MODEL_VERSION` | имя файла модели | метка версии в метриках, журнале, ключе кеша и заголовке ответа |
| `AB_MODEL_PATH` | не задана | модель варианта b A/B-теста; без переменной теста нет |
| `AB_MODEL_VERSION` | имя файла модели варианта b | метка версии варианта b |
| `AB_SHARE` | 0 | доля клиентов варианта b, от 0 до 1 |
| `SHADOW_MODEL_PATH` | не задана | файл теневой модели; без переменной теневой модели нет |
| `SHADOW_MODEL_VERSION` | имя файла теневой модели | метка теневой модели в метриках и журнале |
| `REDIS_URL` | не задана | адрес Redis; без переменной кеш выключен |
| `CACHE_TTL_SECONDS` | 3600 | время жизни записи кеша |

**Кеш.** Повторный запрос с теми же признаками отдаётся из Redis без расчёта модели. Ключ строится из версии модели и признаков, поэтому после выкладки новой модели прогнозы предыдущей не используются. Недоступный Redis считается промахом: сервис считает прогноз сам, а ответа кеша ждёт не дольше 0,2 секунды.

**Теневая модель.** Если задан `SHADOW_MODEL_PATH`, вторая модель считает тот же запрос в фоне, после отправки ответа. Клиент получает только прогноз основной модели. Совпадение классов и разность вероятностей двух моделей попадают в метрики и журнал, ошибка теневой модели на ответ не влияет.

**A/B-тест.** Если заданы `AB_MODEL_PATH` и ненулевая `AB_SHARE`, доля клиентов `AB_SHARE` получает прогноз второй модели (вариант b), остальные прогноз основной (вариант a). Вариант определяется хэшем SHA-256 от заголовка `X-Client-ID`, а без заголовка от признаков клиента. Поэтому клиент всегда получает прогноз одной модели, и все реплики назначают ему один и тот же вариант. Версия обслужившей модели приходит в `X-Model-Version`, вариант пишется в журнал и в метрику `ab_assignments_total`. Теневая модель сравнивается только с вариантом a.

**Метрики.** `/metrics` отдаёт:

- `http_requests_total`, `http_request_duration_seconds`: число и время запросов по методу, маршруту и коду ответа;
- `predictions_total`, `prediction_probability`: прогнозы по классам и распределение вероятности по версии модели;
- `model_inference_duration_seconds`: время расчёта модели;
- `prediction_cache_requests_total`: попадания, промахи и ошибки кеша;
- `ab_assignments_total`: запросы по вариантам A/B-теста;
- `shadow_predictions_total`, `shadow_probability_difference`: сравнение теневой модели с основной;
- `model_info`: версии основной модели, модели варианта b и теневой модели.

В метку маршрута попадает шаблон (`/predict`), а не адрес запроса, поэтому обращения к несуществующим адресам не создают новых рядов метрик.

**Журнал.** Сервис и uvicorn пишут в stdout по одной строке JSON на событие. Запись о прогнозе содержит идентификатор запроса, версию модели, класс, вероятность и признак попадания в кеш:

```json
{"time": "2026-11-30T15:28:37.959+00:00", "level": "INFO", "logger": "credit_default.api.app", "message": "прогноз", "request_id": "e62e3b6819eb411280d86b2f37d3e21a", "model_version": "mlp-onnx-fp32", "prediction": 0, "probability": 0.1254735291004181, "cached": false}
```

Признаки клиента в журнал не пишутся. Запросы к `/health`, `/ready` и `/metrics` в журнал не попадают.

## Веб-форма

Форма на Streamlit (`frontend/app.py`) собирает 23 признака клиента, отправляет их в `POST /predict` и показывает вероятность дефолта, решение модели и её версию. Адрес сервиса задаёт переменная `BACKEND_URL`, по умолчанию `http://localhost:8000`.

```bash
poetry run streamlit run frontend/app.py     # http://localhost:8501
```

## Docker

`compose.yaml` поднимает три контейнера: сервис (порт 8000), веб-форму (порт 8501) и Redis. Сервис запускается с моделью ONNX FP32 как основной (`mlp-onnx-fp32`), случайным лесом как теневой моделью (`rf-baseline`) и кешем. Перед сборкой нужны файлы моделей в `models/` (`dvc pull` или `dvc repro`, см. «Данные»).

```powershell
docker compose up --build -d
curl.exe -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" --data-binary "@examples/client.json"
start http://127.0.0.1:8501
docker compose down
```

Образ сервиса (`deploy/docker/backend.Dockerfile`) собирается в несколько стадий:

1. `builder`: Poetry 2.4.1 ставит основную группу зависимостей из `poetry.lock`. Версии пакетов совпадают с проверенными в CI.
2. Артефакты модели, один из двух вариантов по аргументу сборки `ARTIFACTS`:
   - `dvc` (по умолчанию): в стадию ставится только группа `dvc`, и `dvc pull` скачивает модели и предобработку из хранилища по хэшам из `dvc.lock`. В образ попадает та версия моделей, которая зафиксирована в коммите;
   - `local`: файлы берутся из папки `models/` контекста сборки. Этот вариант использует `compose.yaml`.
3. `runtime`: в чистый `python:3.12-slim` копируются окружение, код и модели. Poetry, DVC, PyTorch и MLflow в итоговый образ не попадают, сервис работает от пользователя без прав root, состояние контейнера проверяет `HEALTHCHECK` по `/health`. Сервис запускается командой `python -m credit_default.api.serve`: она передаёт uvicorn конфигурацию журнала, и служебные строки uvicorn тоже пишутся в JSON. Переменная `ORT_DISABLE_TELEMETRY=1` выключает телеметрию ONNX Runtime, которая иначе пытается записать идентификатор на файловую систему только для чтения.

Сборка с загрузкой моделей через DVC. Логин и токен DagsHub передаются секретами сборки и в слои образа не записываются:

```powershell
$env:DVC_USER = "<логин DagsHub>"
$env:DVC_PASSWORD = "<токен DagsHub>"
docker build -f deploy/docker/backend.Dockerfile --secret id=dvc_user,env=DVC_USER --secret id=dvc_password,env=DVC_PASSWORD -t credit-scoring-backend .
docker run --rm -p 8000:8000 credit-scoring-backend
```

Образ веб-формы (`deploy/docker/frontend.Dockerfile`) собирается в две стадии: в первой Poetry ставит группу `frontend`, во вторую копируются окружение и код формы.

Образ обучения (`deploy/docker/trainer.Dockerfile`) запускает стадии DVC с обучением сети, экспортом в ONNX и квантованием. В стадии `builder` Poetry ставит группы `main`, `train`, `nn` и `dvc`, PyTorch берётся в сборке для CPU. В итоговый образ копируются окружение, код, `dvc.yaml`, `dvc.lock`, `params.yaml` и `.dvc`-файл исходных данных, сами данные в образ не входят. Скрипт запуска `deploy/docker/trainer-entrypoint.sh`:

1. Записывает логин и токен DagsHub из переменных `DVC_USER` и `DVC_PASSWORD` в локальную конфигурацию DVC контейнера.
2. Скачивает исходный CSV через `dvc pull`, если файла нет.
3. Выполняет `dvc repro` для стадий из аргументов. По умолчанию это `train_nn export_onnx quantize`, предыдущие стадии DVC запускает сам.
4. При `DVC_PUSH=true` отправляет новые модели в хранилище.

Запуски пишутся в MLflow по переменным `MLFLOW_TRACKING_URI`, `MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD`. Если они не заданы, MLflow хранит запуски внутри контейнера.

```powershell
docker build -f deploy/docker/trainer.Dockerfile -t credit-scoring-trainer .
docker run --rm -e DVC_USER -e DVC_PASSWORD credit-scoring-trainer
docker run --rm -e DVC_USER -e DVC_PASSWORD credit-scoring-trainer validate
```

Полный прогон в контейнере на i7-1165G7 занимает около минуты.

Размер образа сервиса 669 МБ, веб-формы 687 МБ, обучения 2,3 ГБ: в нём PyTorch, MLflow, Great Expectations и DVC. `.dockerignore` пропускает в контекст сборки только перечисленные в нём файлы, поэтому `.env` с токенами и данные в образы не попадают. Модели копируются в образ при сборке, поэтому после переобучения образ сервиса собирается заново.

## Kubernetes

Манифесты лежат в `deploy/k8s/` и собираются Kustomize (инструмент сборки манифестов из общей основы и наложений для окружений):

- `base/`: общие объекты для всех окружений;
- `overlays/staging/` и `overlays/production/`: пространство имён, теги образов, число реплик и Secret для каждого окружения;
- `components/canary/`: компонент Kustomize с canary-выкладкой сервиса, подключён в production.

| Объект | Назначение |
|---|---|
| Deployment `backend` | сервис, 2 реплики, rolling update (`maxSurge: 1`, `maxUnavailable: 0`): новый под получает трафик только после проверки готовности, старый удаляется после этого |
| Deployment `frontend`, `redis` | веб-форма и кеш прогнозов |
| ConfigMap `backend-config`, `frontend-config` | пути к моделям, версии основной и теневой моделей, адрес сервиса для формы |
| Secret `redis-auth` | пароль Redis; сервис собирает из него `REDIS_URL` |
| Service `backend`, `frontend`, `redis` | адреса внутри кластера |
| Ingress `credit-scoring` | вход снаружи: `/predict`, `/health`, `/ready`, `/docs`, `/openapi.json` ведут в сервис, остальные пути в веб-форму; `/metrics` наружу не открыт |
| HorizontalPodAutoscaler `backend` | от 2 до 6 реплик по загрузке CPU, цель 70 % от requests |
| PodDisruptionBudget `backend` | при обслуживании узлов остаётся хотя бы одна работающая реплика |
| NetworkPolicy | по умолчанию запрещён весь трафик; разрешены DNS, Ingress-контроллер к сервису и форме, форма к сервису, сервис к Redis, сбор метрик из пространства `monitoring` |

ConfigMap и Secret создаются генераторами Kustomize, к имени добавляется хэш содержимого. Изменение конфигурации меняет имя, и Deployment сам перезапускает поды через rolling update.

Ресурсы сервиса взяты из нагрузочного теста ([docs/benchmark.md](docs/benchmark.md)): requests 500m CPU и 256Mi памяти, limits 1 CPU и 512Mi. Пробы: `startupProbe` и `readinessProbe` по `/ready`, `livenessProbe` по `/health`. Перед остановкой под ждёт 5 секунд (`preStop`), чтобы Ingress успел убрать его из маршрутов. Пространства имён создаются с уровнем Pod Security `restricted`: контейнеры работают от пользователя без прав root, без повышения привилегий, без Linux capabilities и с корневой файловой системой только для чтения.

Overlay `production` поднимает минимум HPA до 3 реплик, максимум до 10, PDB до 2, веб-форму до 2 реплик и выкладывает сервис canary-релизом (раздел «Canary-выкладка в production»). Адрес реестра образов и тег в нём заданы заглушками (`REGISTRY`, `IMAGE_TAG`), при развёртывании их подставляет `kustomize edit set image`.

### Локальный кластер kind

kind запускает кластер Kubernetes в контейнерах Docker. `deploy/kind/cluster.yaml` описывает три узла: управляющий и два рабочих. Порт 30080 Ingress-контроллера Traefik проброшен на `127.0.0.1:8080`. Скрипт `deploy/kind/up.ps1` (для Linux и Git Bash `deploy/kind/up.sh`) выполняет все шаги:

1. Создаёт кластер, если его нет.
2. Ставит из Helm-чартов Traefik 43.0.0 (Ingress-контроллер), metrics-server 3.14.0 (метрики CPU для HPA) и Argo Rollouts 2.43.12 (контроллер canary-выкладки и его веб-интерфейс на `http://rollouts.localhost:8080`).
3. Собирает образы сервиса и формы из локальной папки `models/` и загружает их в узлы kind.
4. Создаёт `deploy/k8s/overlays/staging/redis.env` со случайным паролем Redis, если файла нет. Файл в git не попадает, формат показан в `deploy/k8s/overlays/redis.env.example`.
5. Применяет `kubectl apply -k deploy/k8s/overlays/staging`, ждёт завершения rollout и проверяет `/ready` через Ingress.

С параметром `-Overlay production` (в `up.sh` первым аргументом) скрипт разворачивает production из `deploy/kind/production/`. Это обёртка над overlay production: она подставляет локальные образы вместо заглушек реестра и вешает Ingress на имя `production.localhost`, чтобы оба окружения работали в одном кластере. Повторный запуск перезапускает сервис через canary-выкладку, поэтому занимает около 10 минут.

Нужны Docker, kind, kubectl, Helm и модели в `models/` (`dvc pull` или `dvc repro`).

```powershell
.\deploy\kind\up.ps1
curl.exe -X POST http://127.0.0.1:8080/predict -H "Content-Type: application/json" --data-binary "@examples/client.json"
start http://127.0.0.1:8080/
kubectl -n credit-scoring-staging get pods,hpa,pdb
kind delete cluster --name credit-scoring
```

Развёртывание в пустой кластер занимает около двух минут, повторный запуск обновляет образы и перезапускает поды. Проверки на этом стенде:

- запрос `/predict` через Ingress возвращает тот же прогноз, что `compose.yaml`, и заголовок `X-Model-Version`; повторный запрос попадает в кеш Redis;
- сетевые политики: форма достаёт до сервиса, но не до Redis; сервис достаёт до Redis, но не до формы; выход в интернет закрыт для обоих;
- смена версии модели и откат `kubectl rollout undo` под непрерывным потоком запросов: 1 362 запроса, все с ответом 200, ответы переключились с одной версии на другую;
- `kubectl drain` второго узла при занятом первом не вытесняет последнюю реплику сервиса: PDB отклоняет вытеснение;
- под нагрузкой Locust через Ingress HPA увеличил число реплик с 2 до 6.

### Canary-выкладка в production

В production сервис выкладывается не rolling update, а canary-релизом (канареечным): новая версия сначала получает часть трафика, и выкладка продолжается, только пока метрики новой версии в норме. Компонент `deploy/k8s/components/canary/` добавляет к overlay:

- Rollout `backend` (ресурс Argo Rollouts) со ссылкой `workloadRef` на Deployment `backend`. Шаблон пода по-прежнему задаёт Deployment, его реплики компонент обнуляет, а поды создаёт Rollout. HPA масштабирует Rollout.
- Шаги: 25 % подов новой версии, пауза 2 минуты, 50 %, пауза 2 минуты, 75 %, пауза 1 минута, 100 %. Трафик делится пропорционально числу подов: Service выбирает поды обеих версий. Отдельный маршрутизатор трафика для этого не нужен, и манифесты не зависят от Ingress-контроллера.
- AnalysisTemplate `backend-canary`: с первой паузы до конца выкладки Argo Rollouts каждые 20–30 секунд запрашивает Prometheus. Метрики canary-подов выбираются по метке `rollouts_pod_template_hash`: ServiceMonitor переносит её из пода в метрики.

| Проверка | Запрос | Условие успеха | Провалов до отката |
|---|---|---|---|
| `error-rate` | доля ответов 5xx на `/predict` за минуту | не выше 5 % | первый же |
| `latency-p95` | p95 времени ответа `/predict` за минуту | не выше 250 мс | 3 |
| `default-share` | доля прогнозов «дефолт» за 2 минуты | от 2 до 35 % (на тесте 10,7 %) | 3 |

Последняя проверка относится к модели, а не к сервису: она ловит версию, которая отвечает без ошибок, но выдаёт вырожденные прогнозы, например всем «дефолт». При провале Argo Rollouts прерывает выкладку (`RolloutAborted`), удаляет поды новой версии и возвращает весь трафик стабильной. Если новая версия за 180 секунд не стала готовой, выкладка тоже прерывается (`progressDeadlineAbort`).

Демонстрация на kind (нужны развёрнутые production и мониторинг). Во время выкладки скрипт подаёт нагрузку через Locust, иначе анализу нечего мерить:

```powershell
.\deploy\kind\up.ps1 -Overlay production
.\deploy\monitoring\install.ps1
.\deploy\kind\canary-demo.ps1 -Scenario good   # новая метка версии модели, выкладка до 100 %
.\deploy\kind\canary-demo.ps1 -Scenario bad    # неверная предобработка, ответы 500, автоматический откат
```

Результаты на стенде:

- сценарий `good`: все шаги от 25 до 100 % за 7 минут, AnalysisRun `Successful`; на canary-подах p95 25 мс, доля 5xx 0, доля прогнозов «дефолт» 10,5 %;
- сценарий `bad`: через 20 секунд после выхода новой версии на 25 % проверка `error-rate` провалилась, выкладка прервана, весь трафик вернулся на стабильную версию. За 2,5 минуты клиенты получили 334 ответа 500 из 11 763 запросов (2,8 %). С первой настройкой (замер раз в 30 секунд, откат после второго провала) ошибок было 2 566 из 23 125 за 5 минут. Поэтому для доли 5xx откат идёт с первого провала;
- после отката шаблон Deployment всё ещё содержит неисправную версию; скрипт возвращает его командой `kubectl rollout undo deployment/backend`, и Rollout сразу становится `Healthy` без новой выкладки, потому что шаблон совпадает со стабильным.

## Мониторинг

Мониторинг ставится в пространство имён `monitoring` из Helm-чартов, настройки лежат в `deploy/monitoring/`:

| Компонент | Чарт | Роль |
|---|---|---|
| Prometheus, Alertmanager, Grafana, kube-state-metrics, node-exporter | kube-prometheus-stack 94.4.0 | метрики сервиса и кластера, алерты, дашборды |
| Loki 3.7 | grafana-community/loki 21.6.4 | хранение журналов и алерты по журналам |
| Grafana Alloy 1.22 | grafana/alloy 1.16.0 | сбор журналов всех подов через API Kubernetes |
| Pushgateway 1.11 | prometheus-community/prometheus-pushgateway 3.11.2 | приём метрик проверки дрейфа |

`kubectl apply -k deploy/monitoring` добавляет к ним объекты проекта:

- ServiceMonitor `credit-scoring-backend`: Prometheus каждые 15 секунд собирает `/metrics` сервиса во всех окружениях. PodMonitor `traefik` собирает метрики Ingress-контроллера.
- PrometheusRule `credit-scoring`: 12 алертов по метрикам, из них 4 по дрейфу.
- ConfigMap с правилами Loki: 3 алерта по журналам. Sidecar Loki подхватывает их по метке `loki_rule`, ruler Loki отправляет сработавшие алерты в тот же Alertmanager.
- ConfigMap с тремя дашбордами Grafana. Sidecar Grafana подхватывает их по метке `grafana_dashboard` и кладёт в папку «Credit scoring».

Alloy разбирает JSON-журнал сервиса: уровень записи становится меткой `level`, а `request_id` и имя логгера сохраняются как структурированные метаданные Loki. По ним запрос находится без полнотекстового поиска. Traefik пишет журнал доступа в JSON, он тоже попадает в Loki.

| Алерт | Источник | Условие | severity |
|---|---|---|---|
| `CreditScoringBackendDown` | метрики | нет готовых реплик сервиса 1 минуту | critical |
| `CreditScoringHighErrorRate` | метрики | доля ответов 5xx выше 5 % за 5 минут | critical |
| `CreditScoringHighLatency` | метрики | p95 `/predict` выше 250 мс 10 минут | warning |
| `CreditScoringPodRestarts` | метрики | больше 2 перезапусков контейнера за 15 минут | warning |
| `CreditScoringAutoscalerAtMax` | метрики | HPA на `maxReplicas` 15 минут | warning |
| `CreditScoringCacheErrors` | метрики | ошибки обращения к Redis 2 минуты | warning |
| `CreditScoringShadowDisagreement` | метрики | основная и теневая модели расходятся по классу в более чем 10 % запросов (на test 2,1 %) | warning |
| `CreditScoringShadowErrors` | метрики | теневая модель завершается ошибкой | warning |
| `CreditScoringDataDrift` | проверка дрейфа | дрейф не меньше чем у 30 % признаков батча | warning |
| `CreditScoringPerformanceDecay` | проверка дрейфа | ROC-AUC на размеченном батче ниже 0,721 | critical |
| `CreditScoringConceptDrift` | проверка дрейфа | качество упало без дрейфа признаков | warning |
| `CreditScoringDriftCheckStale` | проверка дрейфа | проверка не запускалась больше двух суток | warning |
| `CreditScoringErrorLogs` | журналы | записи уровня ERROR или CRITICAL | warning |
| `CreditScoringCacheUnavailableLogs` | журналы | больше 10 записей «кеш недоступен» за 5 минут | warning |
| `CreditScoringClientErrorsSpike` | журналы | больше 50 ответов 4xx за 5 минут по журналу запросов | warning |

Пороги задержки и расхождения моделей взяты из нагрузочного теста и сравнения моделей на test-выборке. Что делать при каждом алерте, описано в [docs/runbook.md](docs/runbook.md), ссылка на раздел приходит в аннотации `runbook_url`.

Дашборды:

- «Credit scoring: сервис и модель»: готовые реплики, запросы в секунду, доли 5xx и 4xx, p50/p95/p99 времени ответа, прогнозы по классам, доля прогнозов «дефолт», средняя вероятность и её распределение, время расчёта модели, кеш, совпадение с теневой моделью, CPU и память подов относительно requests и limits, перезапуски;
- «Credit scoring: журналы»: записи по уровням, коды ответа по журналу запросов, счётчики ошибок, предупреждений и медленных запросов, журнал с фильтром по тексту и `request_id`;
- «Credit scoring: дрейф и качество модели»: описан в разделе «Мониторинг дрейфа».

Установка в кластер, где уже развёрнут сервис:

```powershell
.\deploy\monitoring\install.ps1
```

Grafana открывается на `http://grafana.localhost:8080` (логин `admin`, пароль скрипт печатает в конце), Prometheus на `http://prometheus.localhost:8080`, Alertmanager на `http://alertmanager.localhost:8080`, Pushgateway на `http://127.0.0.1:9091` (порт узла kind проброшен на хост). Имена `*.localhost` браузеры и curl направляют на `127.0.0.1` сами. Системный резолвер Windows их не знает, поэтому из других программ нужен заголовок `Host`. Стек занимает в кластере около 1,3 ГБ памяти (Grafana и Prometheus примерно по 470 МиБ, Loki 190 МиБ).

Проверки на стенде:

- Prometheus собирает метрики обеих реплик сервиса и Traefik, сетевая политика сервиса пропускает сбор из пространства `monitoring`;
- остановка Redis под трафиком: в Alertmanager пришли `CreditScoringCacheErrors` по метрикам и `CreditScoringCacheUnavailableLogs` по журналам;
- 30 % запросов без обязательного поля: `CreditScoringClientErrorsSpike` по журналам;
- `kubectl scale deployment/backend --replicas=0`: `CreditScoringBackendDown` примерно через 2 минуты;
- все запросы трёх дашбордов выполняются в Prometheus и Loki без ошибок.

Мониторинг нашёл недостаток сервиса. При остановленном Redis p95 `/predict` вырос с 10 до 480 мс: каждый запрос дважды ждал таймаут подключения, при чтении кеша и при записи. Теперь после ошибки Redis кеш 30 секунд не опрашивается, такие обращения считаются в метрике с меткой `bypass`. С этим изменением p95 при остановленном Redis равен 22 мс.

## Мониторинг дрейфа

Дрейф (drift) означает, что данные в эксплуатации перестали походить на обучающие. Различаются два вида. При дрейфе данных (data drift) меняется распределение признаков, например приходит больше молодых клиентов. При дрейфе концепции (concept drift) меняется сама связь признаков с дефолтом: те же клиенты начинают платить иначе. Первый виден по входным данным сразу, второй только по меткам, то есть по факту дефолта, который становится известен позже.

Проверка (`src/credit_default/monitoring/drift.py`) сравнивает батч клиентов с эталоном. Эталоном (reference) служит обучающая выборка с прогнозами нейросети. Отчёт Evidently включает:

- дрейф каждого из 23 признаков: нормированное расстояние Вассерштейна для числовых, расстояние Йенсена-Шеннона для `SEX`, `EDUCATION`, `MARRIAGE`; признак дрейфует при оценке не ниже 0,1;
- дрейф прогнозов: распределение вероятности дефолта на батче против эталона;
- для размеченного батча: дрейф целевой переменной, ROC-AUC, precision, recall и F1.

Методы заданы явно. По умолчанию Evidently выбирает статистический тест по размеру выборки, и тогда оценки батчей разного размера нельзя сравнивать.

Решение по батчу (пороги в `params.yaml`, раздел `monitoring.drift`):

| Флаг | Условие |
|---|---|
| `data_drift` | дрейфует не меньше 30 % признаков |
| `performance_decay` | ROC-AUC ниже эталонной (0,771 на test) больше чем на 0,05 |
| `concept_drift` | падение качества без дрейфа данных |
| `retrain` | дрейф данных или падение качества |

Стадия `simulate_batches` строит из тестовой выборки, которую модель не видела, три батча по 2 000 клиентов. Каждый моделирует одну ситуацию:

- `stable`: случайная выборка, поток клиентов не изменился;
- `covariate_shift`: новый сегмент, молодые клиенты отбираются чаще (вес `exp(−(AGE − 21) / 8)`), метки не меняются;
- `concept_shift`: кризис, 20 % клиентов без единой просрочки и без дефолта получают метку «дефолт», признаки не меняются.

Результат стадии `drift` ([reports/drift/summary.json](reports/drift/summary.json)):

| Батч | Признаков с дрейфом | Дрейф прогнозов | Доля дефолтов | ROC-AUC | Вывод |
|---|---|---|---|---|---|
| `stable` | 0 из 23 | 0,025 | 22,7 % | 0,759 | дрейфа нет |
| `covariate_shift` | 8 из 23 (`AGE` 0,74, `LIMIT_BAL` 0,25, `MARRIAGE`, `PAY_2…6`) | 0,019 | 22,2 % | 0,771 | дрейф данных, качество в норме |
| `concept_shift` | 0 из 23 | 0,022 | 33,7 % | 0,626 | concept drift, падение качества |

Таблица показывает, почему нужны оба сигнала. Сдвиг состава клиентов проверка признаков находит сразу, хотя модель на нём не теряет качества. Concept drift по признакам не виден совсем, его выдаёт только ROC-AUC на размеченном батче. Дрейф целевой переменной в этом сценарии равен 0,091 при росте доли дефолтов с 22 до 34 %, то есть порог 0,1 он не проходит. Дрейф прогнозов во всех батчах меньше 0,03.

HTML-отчёты Evidently лежат в `reports/drift/html/` (5 МБ каждый, поэтому в DVC, а не в git) и открываются в браузере после `dvc pull`. Проверка произвольного файла с клиентами в формате `test.csv` (с колонкой `default` или без неё). Итог и HTML-отчёт пишутся во временную папку, чтобы не перезаписать результаты стадии `drift`:

```powershell
$env:PUSHGATEWAY_URL = "http://127.0.0.1:9091"
poetry run python -m credit_default.monitoring.drift data\monitoring\stable.csv --summary $env:TEMP\drift\summary.json --html-dir $env:TEMP\drift
```

С переменной `PUSHGATEWAY_URL` метрики батча уходят в Pushgateway с меткой `batch`: доля и число признаков с дрейфом, оценка каждого признака, дрейф прогнозов и цели, доля дефолтов, метрики качества, флаги решения и время проверки. Для батча без меток метрики качества не отправляются: на дашборде ноль читался бы как авария, а качество просто неизвестно. Если Pushgateway недоступен, ошибка печатается в stderr, а проверка продолжается.

Дашборд «Credit scoring: дрейф и качество модели» показывает итог последней проверки каждого батча (доля признаков с дрейфом, три флага, ROC-AUC), оценки дрейфа признаков и качество выбранного батча, динамику проверок и онлайн-сигналы сервиса без меток: долю прогнозов «дефолт» и среднюю вероятность по окружениям и версиям модели. Алерты дрейфа перечислены в разделе «Мониторинг».

Проверено на стенде kind: после отправки трёх батчей `CreditScoringDataDrift` сработал на `covariate_shift`, `CreditScoringPerformanceDecay` и `CreditScoringConceptDrift` на `concept_shift`, на `stable` алертов нет. Все 16 запросов дашборда выполняются без ошибок.

## A/B-тест версий модели

В окружении staging A/B-тест включён: половина клиентов получает прогноз нейросети (`mlp-onnx-fp32`, вариант a), половина прогноз случайного леса (`rf-baseline`, вариант b). Настройка лежит в overlay staging (`AB_MODEL_PATH`, `AB_MODEL_VERSION`, `AB_SHARE=0.5`).

Оценка эксперимента (`src/credit_default/monitoring/ab_test.py`) отправляет в сервис всех 5 993 клиентов тестовой выборки с `X-Client-ID`, по заголовку `X-Model-Version` раскладывает ответы по версиям и сравнивает их с фактическими метками. Разность ROC-AUC оценивается бутстрэпом (1 000 повторов, группы пересэмплируются независимо). Победитель объявляется, только если 95-процентный интервал разности не содержит нуля.

```powershell
poetry run python -m credit_default.monitoring.ab_test --url http://127.0.0.1:8080
```

Результат на стенде kind ([reports/ab_test.json](reports/ab_test.json)):

| Версия | Клиентов | Доля дефолтов | ROC-AUC | Доля одобренных |
|---|---|---|---|---|
| `mlp-onnx-fp32` (a) | 3 014 | 22,7 % | 0,777 | 88,8 % |
| `rf-baseline` (b) | 2 979 | 21,6 % | 0,774 | 88,7 % |

Разность ROC-AUC (b минус a) равна −0,003, 95-процентный интервал [−0,032; +0,026] содержит ноль: на 3 000 клиентов в группе модели неразличимы. Без значимого выигрыша основная модель не меняется, нейросеть остаётся в варианте a. Чтобы различить разность в 0,003, интервал должен сузиться примерно в 10 раз, то есть выборка вырасти примерно в 100 раз.

## Переобучение (Airflow)

Пайплайн переобучения работает в Apache Airflow 3.4. Airflow запускается из `airflow/compose.yaml` вместе с PostgreSQL (база метаданных Airflow) и локальным сервером MLflow с реестром моделей. Шаги машинного обучения выполняются в образе trainer через DockerOperator: в контейнерах Airflow нет зависимостей проекта, и версии пакетов Airflow и проекта не конфликтуют. Шаги обмениваются файлами через общий том Docker, данные и модели берут из хранилища DVC, версии моделей хранят в реестре MLflow.

DAG `retraining` запускается тремя способами:

| Триггер | Как запускается | Переобучение |
|---|---|---|
| расписание | ежедневно в 06:00 UTC, батч из переменной Airflow `credit_scoring_batch` | только если проверка дрейфа решила `retrain` |
| данные | событие Asset `labelled_batch`: его публикует DAG `register_labelled_batch` с именем нового размеченного батча | всегда |
| вручную | запуск с параметрами `{"batch": ..., "force": ...}` | по дрейфу или при `force: true` |

Шаги DAG:

1. `resolve_trigger` определяет батч и причину запуска.
2. `check_drift` проверяет батч на дрейф (стадия `drift` из раздела «Мониторинг дрейфа») и отправляет метрики в Pushgateway.
3. `ensure_champion` в пустом реестре регистрирует текущую модель из DVC как `champion`, иначе ничего не делает.
4. `decide` выбирает ветку: `retrain` или `no_retraining`.
5. `retrain` (`src/credit_default/retraining/retrain.py`) делит батч пополам со стратификацией. Первая половина добавляется к обучающей выборке с весом 5 (строки повторяются), иначе тысяча новых строк теряется среди 24 тысяч старых. Вторая половина откладывается для проверки. Архитектура сети берётся из последнего полного обучения, сеть экспортируется в ONNX с проверкой конвертации.
6. `validate` скачивает `champion` из реестра и проверяет новую версию (`src/credit_default/retraining/validate.py`).
7. `gate` пропускает версию в `promote` (регистрация и перевод в `champion`) или в `reject`.

Автоматическая проверка новой версии (пороги в `params.yaml`, раздел `retraining.checks`):

| Проверка | Условие |
|---|---|
| качество на свежих данных | ROC-AUC на отложенной половине батча не ниже, чем у `champion`, больше чем на 0,01 |
| качество на прежних клиентах | ROC-AUC на тестовой выборке не ниже 0,70 |
| доля прогнозов «дефолт» | от 2 до 35 % на свежих данных |
| поведение | просрочка последнего платежа на 3 месяца в среднем повышает вероятность дефолта |
| скорость | p95 прогноза одной строки (предобработка и модель) не больше 50 мс |

Прогоны на локальном стенде:

| Запуск | Батч | Решение проверки дрейфа | Ветка | Результат |
|---|---|---|---|---|
| по расписанию | `stable` | дрейфа нет | `no_retraining` | `champion` v1 зарегистрирован из DVC |
| по данным | `concept_shift` | concept drift | `retrain` → `promote` | v2: ROC-AUC 0,776 на тесте, 0,649 на свежих данных (+0,003 к v1) |
| вручную, без `force` | `covariate_shift` | дрейф данных | `retrain` → `promote` | v3: ROC-AUC 0,779 на тесте, 0,791 на свежих данных (+0,007 к v2) |

Переобучение на 26 тысячах строк занимает около 30 секунд, весь запуск с загрузкой данных из DVC около 2 минут.

Запуск (нужен Docker и файл `airflow/.env` с логином и токеном DagsHub по образцу `airflow/.env.example`):

```powershell
.\airflow\up.ps1
docker compose -f airflow/compose.yaml exec airflow-scheduler airflow dags trigger register_labelled_batch --conf '{\"batch\": \"concept_shift\"}'
docker compose -f airflow/compose.yaml exec airflow-scheduler airflow variables set credit_scoring_batch covariate_shift
docker compose -f airflow/compose.yaml down
```

Airflow открывается на `http://127.0.0.1:8081`, MLflow на `http://127.0.0.1:5000`. Если запущен стенд kind с мониторингом, метрики дрейфа из Airflow попадают в тот же Pushgateway (`host.docker.internal:9091`), и дашборд дрейфа показывает их. Чтобы работать с реестром на DagsHub, в `airflow/.env` задаются `MLFLOW_TRACKING_URI`, `MLFLOW_TRACKING_USERNAME` и `MLFLOW_TRACKING_PASSWORD`.

Задачи запускает scheduler (LocalExecutor), поэтому сокет Docker смонтирован только в него. Для локального стенда это допустимо; в кластере Kubernetes те же шаги можно запускать KubernetesPodOperator с тем же образом, без доступа к Docker.

## Облачная инфраструктура (Google Cloud)

Облако выбрано Google Cloud. Причины:

- пробный период даёт кредиты на 90 дней, их хватает на кластер staging на время проверки;
- в GKE (управляемый Kubernetes) есть всё, что нужно манифестам и CI/CD: Dataplane V2 исполняет NetworkPolicy, Workload Identity выдаёт подам права без файлов ключей, пулы узлов масштабируются автоматически, есть пулы с GPU NVIDIA T4;
- GitHub Actions входит в проект через Workload Identity Federation (обмен OIDC-токена GitHub на временный токен Google), долгоживущих ключей нет;
- провайдер Terraform `hashicorp/google` покрывает все нужные ресурсы.

Конфигурация лежит в [infrastructure/](infrastructure/) и разбита на модули `network` (VPC, Cloud NAT, правила firewall), `kubernetes` (приватный кластер GKE, пулы `cpu` и `gpu`), `storage` (бакет артефактов) и `monitoring` (алерты и дашборд Cloud Monitoring). Окружения `staging` и `production` подключают модули с разными параметрами и хранят состояние в бакете Cloud Storage. Bootstrap один раз создаёт этот бакет, включает API и настраивает вход из CI.

```powershell
.\infrastructure\scripts\terraform.ps1 -Target staging -Action plan
```

Скрипт пишет лог в [reports/terraform/](reports/terraform/) и заменяет в нём идентификатор и номер проекта и разрешённые адреса метками. Bootstrap применён (17 ресурсов). Staging (25 ресурсов) развёрнут, проверен и удалён, для production (26 ресурсов, добавляется пул GPU) сохранён план.

Кластер к выкладке готовит `deploy/gke/bootstrap.ps1` (или `.sh`): Traefik за балансировщиком, открытым только для заданной сети, Argo Rollouts и мониторинг. Затем workflow `Deploy production` после ручного одобрения выкладывает сервис canary-релизом. В облаке выкладка прошла шаги 25, 50, 75 и 100 % с анализом метрик, автоскейлер добавлял и убирал узлы, а отобранный spot-узел был заменён автоматически. Проверка нашла два дефекта, которых не было в kind: NetworkPolicy не пропускала DNS-запросы к NodeLocal DNSCache, а квота дисков пробного аккаунта не дала добавить узел под нагрузкой. В обоих случаях анализ прервал canary и вернул трафик стабильной версии.

Устройство модулей, параметры окружений, меры безопасности, порядок запуска и удаления и результаты проверки описаны в [docs/cloud.md](docs/cloud.md).

## Тесты и проверки кода

```bash
poetry run pytest                 # unit-тесты с отчётом о покрытии
poetry run ruff format --check .  # форматирование
poetry run ruff check .           # линтинг
poetry run mypy                   # проверка типов (strict)
poetry run pre-commit install     # те же проверки перед каждым коммитом
```

## CI/CD

Пайплайн построен по схеме build → test → deploy → monitor из пяти workflow GitHub Actions. Сторонние actions закреплены по SHA коммита, а не по тегу: подменённый тег не попадёт в сборку.

**`CI`** запускается на каждый push в `main`, на pull request и вручную. Первые пять заданий идут параллельно:

| Задание | Что проверяет |
|---|---|
| `Lint and type check` | ruff (форматирование и линтинг), mypy в строгом режиме |
| `Unit tests` | pytest, 107 проверок |
| `Data validation` | исходный CSV из DagsHub по правилам Great Expectations |
| `Security scan` | секреты во всей истории git (gitleaks); ошибки конфигурации Dockerfile и отрендеренных манифестов (Trivy, уровни HIGH и CRITICAL); уязвимые Python-зависимости всех групп, кроме инструментов разработки (pip-audit) |
| `Manifests and DAG` | все overlay, обёртка kind и мониторинг по схемам Kubernetes 1.34 и CRD Argo Rollouts и Prometheus Operator (kubeconform, 63 объекта); импорт DAG в образе Airflow 3.4 |

После них задание `Image` собирает образы сервиса, веб-формы и обучения. Модели попадают в образ сервиса через `dvc pull` с секретами сборки. Trivy сканирует каждый образ: уязвимость CRITICAL, для которой есть исправление, останавливает пайплайн, а найденные HIGH выводятся в отчёт задания. На push в `main` образы публикуются в GitHub Container Registry с тегами коммита и `latest`: `ghcr.io/a-kapset/credit-scoring-{backend,frontend,trainer}`.

Одна уязвимость исключена явно: `PYSEC-2026-2447` в `diskcache`, зависимости DVC, исправленной версии нет. Остальные найденные pip-audit пакеты обновлены (mlflow 3.18.0, opentelemetry 1.45.3, hydra-core 1.3.8, semver 3.2.0, virtualenv 21.15.14). При сборке runtime-стадий выполняется `apt-get upgrade`, чтобы в образ попали исправления Debian, вышедшие после базового образа.

**`Deploy staging`** запускается после успешного `CI` на `main`. Он поднимает в runner кластер kind тем же скриптом `deploy/kind/up.sh`, но с образами этого коммита из GHCR (`SKIP_BUILD=true`). Затем `src/credit_default/deploy_check.py` проверяет `/ready` и `/predict` и отправляет 200 случайных клиентов с разными `X-Client-ID`. Он убеждается, что A/B-тест отдаёт прогнозы обеих моделей, и собирает `/metrics` со всех подов: запросы должны дойти, ответов 5xx быть не должно. При ошибке задание выводит состояние подов, события и журнал сервиса.

**`Deploy production`** запускается после успешного staging. Задание ждёт ручного одобрения в окружении GitHub `production` (рецензент: владелец репозитория). Затем оно входит в GKE через Workload Identity Federation без ключей сервисного аккаунта, подставляет образы коммита вместо заглушек `REGISTRY` и `IMAGE_TAG` и применяет overlay. Дальше задание ждёт итога canary-выкладки: если анализ Argo Rollouts прервал её и вернул трафик стабильной версии, задание завершается ошибкой с причиной отката. Пока кластер GKE не создан (переменная репозитория `GKE_CLUSTER` пуста), выкладка пропускается, и в отчёте запуска об этом есть запись.

**`Rollback`** запускается вручную и тоже требует одобрения `production`. С `target=model` он переносит алиас `champion` в реестре MLflow на DagsHub на указанную версию, с `target=service` возвращает шаблон пода сервиса в GKE к предыдущей ревизии и ждёт завершения выкладки.

**`Canary rollback e2e`** запускается вручную. Он поднимает в runner production с canary и полный мониторинг, выкатывает версию с неверной предобработкой (`deploy/kind/canary-demo.sh bad`) и проверяет, что анализ прервал выкладку и Rollout снова `Healthy`.

Workflow выкладки и отката используют одну группу конкурентности: два изменения production одновременно не выполняются.

Результаты первых запусков:

- `CI` целиком около 4 минут, сборка образов из кеша 1–2 минуты;
- `Deploy staging` 2,5 минуты: 200 запросов, A/B 106 и 94, ответов 5xx нет;
- `Canary rollback e2e` 7 минут, включая установку мониторинга: canary с неверной предобработкой вышел на 25 %, через 41 секунду проверка `error-rate` прервала выкладку, после отката шаблона Rollout снова `Healthy`.

Секреты репозитория: `DAGSHUB_USER` и `DAGSHUB_TOKEN` (DVC и MLflow на DagsHub), `REDIS_PASSWORD` в окружении `production`. Переменные: `MLFLOW_TRACKING_URI`, а для GKE `GKE_CLUSTER`, `GKE_LOCATION`, `GCP_PROJECT_ID`, `GCP_WIF_PROVIDER`, `GCP_SERVICE_ACCOUNT`. В форке секретов нет, поэтому задания с DagsHub и сборка образа сервиса там не пройдут.

## Запуск на Windows

- Пути внутри кэша DVC длинные. Если репозиторий лежит в глубокой папке, `dvc repro` падает с `[WinError 3]` из-за ограничения Windows в 260 символов. Решение: включить длинные пути (PowerShell от администратора, затем новый терминал):

  ```powershell
  New-ItemProperty -Path HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem -Name LongPathsEnabled -Value 1 -PropertyType DWORD -Force
  ```

- После `dvc repro` или `dvc pull` git может показать изменёнными `dvc.lock`, `.dvc`-файлы и `.gitignore` в папках с данными. DVC на Windows записывает их с CRLF, содержимое не меняется: `git diff --ignore-cr-at-eol` пуст.

- `kind load docker-image` в Docker Desktop с хранилищем образов containerd завершается ошибкой `content digest ... not found`. Скрипты развёртывания поэтому выгружают образы в архив (`docker save --platform linux/amd64`) и загружают его командой `kind load image-archive`.

- `docker compose` запускается из PowerShell. В Git Bash сборка завершается ошибкой `additional privileges requested`, а пути вида `/app/...` в аргументах `docker run` оболочка превращает в пути Windows.
