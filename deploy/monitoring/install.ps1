<#
.SYNOPSIS
Ставит мониторинг в текущий кластер: kube-prometheus-stack, Loki, Alloy, Pushgateway, правила алертов и дашборды.

.DESCRIPTION
Скрипт идемпотентен: повторный запуск обновляет релизы Helm и манифесты. Пароль администратора Grafana
создаётся один раз и хранится в Secret grafana-admin пространства monitoring.
#>
$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")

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
    kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
    if ($LASTEXITCODE -ne 0) { throw "не удалось создать пространство monitoring" }
    if (-not (kubectl -n monitoring get secret grafana-admin --ignore-not-found)) {
        Invoke-Native kubectl @("-n", "monitoring", "create", "secret", "generic", "grafana-admin",
            "--from-literal=admin-user=admin", "--from-literal=admin-password=$([guid]::NewGuid().ToString('N'))")
    }

    Invoke-Native helm @("repo", "add", "prometheus-community", "https://prometheus-community.github.io/helm-charts", "--force-update")
    Invoke-Native helm @("repo", "add", "grafana", "https://grafana.github.io/helm-charts", "--force-update")
    Invoke-Native helm @("repo", "add", "grafana-community", "https://grafana-community.github.io/helm-charts", "--force-update")
    Invoke-Native helm @("upgrade", "--install", "kube-prometheus-stack", "prometheus-community/kube-prometheus-stack",
        "--version", "94.4.0", "--namespace", "monitoring", "-f", "deploy/monitoring/kube-prometheus-stack-values.yaml",
        "--wait", "--timeout", "10m")
    Invoke-Native helm @("upgrade", "--install", "loki", "grafana-community/loki", "--version", "21.6.4",
        "--namespace", "monitoring", "-f", "deploy/monitoring/loki-values.yaml", "--wait", "--timeout", "10m")
    Invoke-Native helm @("upgrade", "--install", "alloy", "grafana/alloy", "--version", "1.16.0",
        "--namespace", "monitoring", "-f", "deploy/monitoring/alloy-values.yaml", "--wait", "--timeout", "5m")
    Invoke-Native helm @("upgrade", "--install", "pushgateway", "prometheus-community/prometheus-pushgateway",
        "--version", "3.11.2", "--namespace", "monitoring", "-f", "deploy/monitoring/pushgateway-values.yaml",
        "--wait", "--timeout", "5m")
    Invoke-Native kubectl @("apply", "-k", "deploy/monitoring")

    Write-Output "Grafana: http://grafana.localhost:8080 (логин admin), Prometheus: http://prometheus.localhost:8080, Alertmanager: http://alertmanager.localhost:8080, Pushgateway: http://127.0.0.1:9091"
    $Encoded = kubectl -n monitoring get secret grafana-admin -o jsonpath="{.data.admin-password}"
    Write-Output "Пароль Grafana: $([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($Encoded)))"
}
finally {
    Pop-Location
}
