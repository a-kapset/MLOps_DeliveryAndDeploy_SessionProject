# Облачная инфраструктура: Google Cloud и Terraform

Инфраструктура описана в Terraform (инструмент «инфраструктура как код») в папке [infrastructure/](../infrastructure/). Провайдер `hashicorp/google` 8.12, Terraform 1.17.2. Состояние окружений хранится в бакете Cloud Storage, доступ из GitHub Actions идёт без ключей сервисных аккаунтов.

## Почему Google Cloud

- **Бюджет.** Пробный период Google Cloud даёт кредиты на 90 дней, примерно 300 долларов. Их хватает на кластер staging на время проверки и на повторные запуски. Стенд живёт несколько часов, потом удаляется командой `destroy`.
- **Managed Kubernetes с нужными функциями.** В GKE (Google Kubernetes Engine, управляемый Kubernetes) уже есть:
  - Dataplane V2: сетевой слой на eBPF, исполняет те же NetworkPolicy, что проверены в kind;
  - Workload Identity: поды получают права сервисного аккаунта Google без файлов ключей;
  - автомасштабирование пулов узлов;
  - пулы с GPU NVIDIA T4.
- **Вход из CI без секретов.** Workload Identity Federation (обмен OIDC-токена GitHub на временный токен Google) позволяет workflow выкладки работать без долгоживущих ключей. DNS-эндпоинт плоскости управления проверяет права через IAM (управление доступом), поэтому runner'ам GitHub с меняющимися IP не нужен белый список адресов.
- **Зрелый провайдер Terraform.** `hashicorp/google` поддерживается HashiCorp и Google и покрывает все ресурсы проекта: сеть, GKE, Cloud Storage, Cloud Monitoring, IAM.

Всё, что относится к облаку, лежит в `infrastructure/`. Манифесты Kubernetes, образы и workflow от облака почти не зависят: если сменить провайдера, придётся переписать модули Terraform и шаг, которым workflow входит в кластер.

## Структура

```
infrastructure/
├── bootstrap/                  # API проекта, бакет состояния, Workload Identity Federation, сервисный аккаунт выкладки
├── modules/
│   ├── network/                # VPC, подсеть с диапазонами подов и сервисов, Cloud NAT, правила firewall
│   ├── kubernetes/             # кластер GKE, пулы узлов CPU и GPU, сервисный аккаунт узлов
│   ├── storage/                # бакет артефактов, доступ задач кластера через Workload Identity
│   └── monitoring/             # Cloud Monitoring: метрика по журналам, алерты, дашборд
├── environments/
│   ├── staging/                # зональный кластер, spot-узлы, без GPU
│   └── production/             # региональный кластер, пул GPU, защита от удаления
└── scripts/terraform.ps1, .sh  # init и plan / apply / destroy с записью лога в reports/terraform/
```

Bootstrap выполняется один раз и хранит своё состояние локально: он создаёт бакет, в котором потом лежит состояние окружений. Окружения подключают общие модули с разными параметрами и пишут состояние в бакет `<project_id>-tfstate` с префиксом `credit-scoring/<окружение>`. Бакет версионируется: прежние версии состояния хранятся, публичный доступ запрещён.

## Модули

**network.** Отдельная VPC на окружение. В подсети узлов заданы вторичные диапазоны для подов и сервисов (VPC-native кластер). Узлы не получают внешних адресов, выход в интернет идёт через Cloud NAT: так узлы скачивают образы из GHCR. Роль security groups выполняют правила firewall, привязанные к сетевому тегу узлов:

| Правило | Источник | Что разрешает |
|---|---|---|
| `allow-internal` | подсеть узлов и подов | трафик между узлами и подами |
| `allow-webhooks` | плоскость управления GKE | порты 8443, 9443, 10250 (webhook'и, kubelet) |
| `allow-health-checks` | диапазоны проверок балансировщика Google | проверки состояния NodePort |
| `deny-all-ingress` | 0.0.0.0/0, приоритет 65000 | запрещает весь остальной входящий трафик |

**kubernetes.** Кластер GKE с приватными узлами. Публичный IP-эндпоинт плоскости управления открыт только сетям из `authorized_networks`. Кроме него включён DNS-эндпоинт с проверкой IAM, через него входят workflow. Дополнительно в кластере:

- Dataplane V2 исполняет NetworkPolicy из манифестов, включая запрет по умолчанию;
- Workload Identity, метаданные узла скрыты от подов (`GKE_METADATA`);
- Shielded Nodes с Secure Boot, образ узлов `COS_CONTAINERD`, клиентские сертификаты отключены;
- журналы системы и приложений уходят в Cloud Logging.

Managed Prometheus и балансировщик GKE Ingress выключены: в кластере работают свои Prometheus и Traefik, как в kind. Пулов узлов два, оба с автомасштабированием:

| Пул | Тип узлов | Назначение |
|---|---|---|
| `cpu` | e2-standard-2 (staging, spot), e2-standard-4 (production) | сервис, веб-форма, Redis, мониторинг |
| `gpu` | n1-standard-4 + NVIDIA T4, от 0 узлов | обучение и тяжёлый инференс; taint `nvidia.com/gpu` пускает только поды с toleration |

Пул GPU стоит на минимуме 0: пока нет подов с запросом GPU, узлы не создаются и не оплачиваются. Узлы работают от отдельного сервисного аккаунта, которому разрешено только писать журналы и метрики.

**storage.** Бакет артефактов окружения: модели и отчёты. Читать его могут поды с сервисным аккаунтом Kubernetes `trainer` через Workload Identity, ключи для этого не выдаются. Версионирование включено, публичный доступ запрещён.

**monitoring.** Cloud Monitoring следит за кластером снаружи и дополняет Prometheus и Grafana внутри него:

- метрика по журналам: число записей `ERROR` от контейнера `backend`;
- алерты: больше 10 ошибок за 5 минут, больше 3 перезапусков контейнеров за 15 минут, загрузка CPU узла выше 80 % дольше 10 минут;
- дашборд кластера в Cloud Monitoring;
- проверка доступности (uptime check) и уведомления на почту включаются переменными `uptime_host` и `alert_email`.

## Окружения

| Параметр | staging | production |
|---|---|---|
| Расположение кластера | зона `europe-west1-b` | регион `europe-west1`, три зоны |
| Пул `cpu` | e2-standard-2, spot, 2–4 узла | e2-standard-4, 1–4 узла на зону |
| Пул `gpu` | выключен | n1-standard-4 + T4, 0–2 узла |
| Защита от удаления | нет | `deletion_protection` |
| Удаление бакета вместе с объектами | да | нет |
| Подсеть узлов | 10.10.0.0/20 | 10.40.0.0/20 |

Staging дешевле: плата за управление одним зональным кластером на платёжный аккаунт покрывается бесплатным уровнем GKE, а spot-узлы стоят на 60–90 % меньше обычных. В пробном периоде квота на GPU равна нулю, поэтому пул GPU в staging выключен. В production он включён и проверен в плане.

## Безопасность конфигурации

- Ключей сервисных аккаунтов нет нигде. CI входит через Workload Identity Federation: провайдер принимает токены только этого репозитория, а сервисный аккаунт `github-deployer` выдаётся только заданиям в окружении GitHub `production`. Это окружение требует ручного одобрения. У аккаунта две роли: `container.developer` и `container.clusterViewer`.
- `terraform.tfvars` с идентификатором проекта и адресами `authorized_networks` не попадает в git, в репозитории лежат только `terraform.tfvars.example`. Скрипты заменяют в логах идентификатор проекта, его номер и разрешённые адреса метками.
- В CI задание `terraform` проверяет форматирование (`terraform fmt -check`) и конфигурацию (`terraform validate`) bootstrap и обоих окружений. Задание `Security scan` прогоняет конфигурацию через Trivy, уровней HIGH и CRITICAL нет. Пять находок уровня LOW приняты:
  - бакеты шифруются ключами Google, а не своими ключами KMS: свой ключ стоит денег и усложняет `destroy` короткоживущего стенда;
  - правила `allow-internal` и `allow-health-checks` открывают все TCP-порты, потому что поды и проверки балансировщика обращаются к произвольным NodePort.

## Запуск

Нужны Terraform 1.9+, Google Cloud SDK, kubectl, Helm и проект с включённым биллингом.

```powershell
gcloud auth login
gcloud auth application-default login
Copy-Item infrastructure\bootstrap\terraform.tfvars.example infrastructure\bootstrap\terraform.tfvars
Copy-Item infrastructure\environments\staging\terraform.tfvars.example infrastructure\environments\staging\terraform.tfvars
.\infrastructure\scripts\terraform.ps1 -Target bootstrap -Action plan
.\infrastructure\scripts\terraform.ps1 -Target bootstrap -Action apply
.\infrastructure\scripts\terraform.ps1 -Target staging -Action plan
.\infrastructure\scripts\terraform.ps1 -Target staging -Action apply
.\deploy\gke\bootstrap.ps1 -AllowedCidr 203.0.113.10/32
```

В `terraform.tfvars` указываются `project_id` и свой внешний адрес в `authorized_networks`. `apply` применяет только план, сохранённый предыдущим `plan`, поэтому применяется ровно то, что было в логе. В Linux и macOS те же действия выполняют `infrastructure/scripts/terraform.sh <цель> <действие>` и `deploy/gke/bootstrap.sh <CIDR>`.

`deploy/gke/bootstrap.ps1` получает доступ к кластеру и ставит в него:

- Traefik за балансировщиком L4 (сетевым балансировщиком Google), который принимает запросы только из сети `AllowedCidr`;
- Argo Rollouts;
- мониторинг тем же скриптом, что и в kind.

Grafana, Prometheus, Alertmanager и панель Argo Rollouts наружу не публикуются. Они открываются через `kubectl -n traefik port-forward service/traefik 8080:80` по тем же адресам, что и в kind: `http://grafana.localhost:8080` и другим.

Bootstrap выводит значения для переменных репозитория GitHub `GCP_WIF_PROVIDER` и `GCP_SERVICE_ACCOUNT`. После `apply` окружения задаются `GKE_CLUSTER` и `GKE_LOCATION`, и с ними workflow `Deploy production` выкладывает сервис в кластер canary-релизом после ручного одобрения.

Перед удалением стенда снимается релиз Traefik и тома с данными (`helm -n traefik uninstall traefik`, `helm -n monitoring uninstall loki`, `kubectl -n monitoring delete pvc --all`). Балансировщик и диски томов создаёт Kubernetes, а не Terraform: если их не удалить, балансировщик не даст удалить сеть, а диски останутся и будут оплачиваться. Затем:

```powershell
.\infrastructure\scripts\terraform.ps1 -Target staging -Action destroy
```

## Проверка в облаке

Окружение staging развёрнуто в проекте Google Cloud, проверено и удалено:

1. `apply` создал 25 ресурсов. Кластер создавался 7 минут 22 секунды, пул узлов ещё 1 минуту 13 секунд.
2. `deploy/gke/bootstrap.ps1` поставил Traefik, Argo Rollouts и мониторинг. Балансировщик открыт только для одного адреса.
3. Workflow `Deploy production` после ручного одобрения вошёл в кластер через Workload Identity Federation и выложил образы коммита за 2 минуты 22 секунды. `/predict` через балансировщик ответил за 0,1 секунды.
4. Следующие коммиты выкладывались canary-релизом. После исправлений, описанных ниже, ревизия прошла шаги 25, 50, 75 и 100 % с анализом метрик за 6 минут.
5. Под нагрузкой из одного клиента Locust за 20 минут прошло 21 221 запрос: медиана 50 мс, p95 79 мс с учётом сети до `europe-west1`.
6. Autoscaler кластера добавлял узел, когда подам не хватало места, и убирал его после спада нагрузки. Отобранный облаком spot-узел был заменён автоматически, поды переехали на другие узлы.
7. `destroy` удалил 25 ресурсов. После него в проекте остались только бакет состояния и сервисный аккаунт выкладки из bootstrap.

Проверка нашла два дефекта, которых в kind не было. Оба раза анализ Argo Rollouts прервал canary и вернул трафик стабильной версии:

- **DNS.** В GKE с Dataplane V2 включён NodeLocal DNSCache: DNS-запросы подов принимают поды `node-local-dns`, а NetworkPolicy `allow-dns` разрешала только `kube-dns`. Backend не мог разрешить имя `redis`, около 5 % запросов ждали тайм-аута резолвера до 20 секунд, и проверка p95 задержки не прошла. В политику добавлен доступ к `node-local-dns`.
- **Квота дисков.** В пробном периоде квота `SSD_TOTAL_GB` равна 250 ГБ, а диски узлов `pd-balanced` по 50 ГБ входят в неё. Под нагрузкой HPA поднял backend до 5 реплик, и autoscaler не смог добавить узел, пока удаляемый узел ещё занимал диск. Новые поды canary не запустились за отведённое время. Повтор при обычной нагрузке прошёл.

## Логи

Логи лежат в [reports/terraform/](../reports/terraform/):

| Файл | Результат |
|---|---|
| `bootstrap-plan.log`, `bootstrap-apply.log` | 17 ресурсов создано: 10 API, бакет состояния, пул и провайдер Workload Identity, сервисный аккаунт выкладки и его роли |
| `staging-plan-initial.log` | 25 ресурсов к созданию |
| `staging-apply-initial.log` | первый `apply`: 24 ресурса созданы, привязка Workload Identity к сервисному аккаунту не создана, потому что пул Workload Identity появляется только вместе с кластером |
| `staging-plan.log`, `staging-apply.log` | после исправления зависимости создан недостающий ресурс |
| `staging-destroy.log` | 25 ресурсов удалено |
| `production-plan.log` | 26 ресурсов к созданию: то же, что в staging, и пул GPU |

Все планы выводят одно предупреждение: аргумент `remove_default_node_pool` устарел для GKE 1.36.4 и новее. Аргумент оставлен, потому что без него в кластере остался бы пул узлов по умолчанию рядом с пулом `cpu`.
