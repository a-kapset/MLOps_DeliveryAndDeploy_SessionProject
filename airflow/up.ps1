<#
.SYNOPSIS
Запускает Airflow с пайплайном переобучения: собирает образ trainer и поднимает airflow/compose.yaml.

.DESCRIPTION
Нужен файл airflow/.env с учётными данными DagsHub для DVC (образец в airflow/.env.example).
Airflow открывается на http://127.0.0.1:8081, локальный сервер MLflow с реестром моделей на http://127.0.0.1:5000.
Метрики проверки дрейфа уходят в Pushgateway стенда kind, если он запущен (deploy/monitoring/install.ps1).
#>
$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")

function Invoke-Native {
    <#
    .SYNOPSIS
    Запускает внешнюю команду и останавливает скрипт, если она завершилась с ошибкой.
    #>
    param([string]$Command, [string[]]$Arguments)
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Command $($Arguments -join ' ') завершилась с кодом $LASTEXITCODE" }
}

Push-Location $Root
try {
    if (-not (Test-Path "airflow/.env")) {
        throw "Нет airflow/.env: скопируйте airflow/.env.example и впишите логин и токен DagsHub"
    }
    Invoke-Native docker @("build", "-f", "deploy/docker/trainer.Dockerfile", "-t", "credit-scoring-trainer:local", ".")
    Invoke-Native docker @("compose", "-f", "airflow/compose.yaml", "up", "-d", "--wait")
    Write-Output "Airflow: http://127.0.0.1:8081 (логин и пароль из airflow/.env), MLflow: http://127.0.0.1:5000"
}
finally {
    Pop-Location
}
