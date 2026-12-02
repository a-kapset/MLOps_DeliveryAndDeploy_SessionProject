<#
.SYNOPSIS
Разворачивает staging в локальном кластере kind: кластер, Traefik, metrics-server, образы, манифесты.

.DESCRIPTION
Скрипт идемпотентен: существующий кластер и релизы Helm обновляются, а не создаются заново.
Модели должны лежать в models/ (dvc pull или dvc repro). Сервис открывается на http://127.0.0.1:8080.
#>
param(
    [string]$Overlay = "staging"
)

$ErrorActionPreference = "Stop"
$Cluster = "credit-scoring"
$Namespace = "credit-scoring-$Overlay"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$OverlayDir = Join-Path $Root "deploy\k8s\overlays\$Overlay"
$Images = @("credit-scoring-backend:local", "credit-scoring-frontend:local")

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
    if (-not ((kind get clusters) -contains $Cluster)) {
        Invoke-Native kind @("create", "cluster", "--config", "deploy/kind/cluster.yaml")
    }
    Invoke-Native kubectl @("config", "use-context", "kind-$Cluster")

    Invoke-Native helm @("repo", "add", "traefik", "https://traefik.github.io/charts", "--force-update")
    Invoke-Native helm @("repo", "add", "metrics-server", "https://kubernetes-sigs.github.io/metrics-server/", "--force-update")
    Invoke-Native helm @("upgrade", "--install", "traefik", "traefik/traefik", "--version", "43.0.0",
        "--namespace", "traefik", "--create-namespace", "-f", "deploy/kind/traefik-values.yaml", "--wait")
    Invoke-Native helm @("upgrade", "--install", "metrics-server", "metrics-server/metrics-server", "--version", "3.14.0",
        "--namespace", "kube-system", "-f", "deploy/kind/metrics-server-values.yaml", "--wait")

    Invoke-Native docker @("build", "-f", "deploy/docker/backend.Dockerfile", "--build-arg", "ARTIFACTS=local",
        "-t", "credit-scoring-backend:local", ".")
    Invoke-Native docker @("build", "-f", "deploy/docker/frontend.Dockerfile", "-t", "credit-scoring-frontend:local", ".")
    $Archive = Join-Path ([IO.Path]::GetTempPath()) "credit-scoring-images.tar"
    Invoke-Native docker (@("save", "--platform", "linux/amd64", "-o", $Archive) + $Images)
    Invoke-Native kind @("load", "image-archive", $Archive, "--name", $Cluster)
    Remove-Item $Archive

    $SecretFile = Join-Path $OverlayDir "redis.env"
    if (-not (Test-Path $SecretFile)) {
        "REDIS_PASSWORD=$([guid]::NewGuid().ToString('N'))" | Out-File -Encoding ascii -NoNewline $SecretFile
    }

    $Existed = (kubectl get namespace $Namespace --ignore-not-found) -ne $null
    Invoke-Native kubectl @("apply", "-k", "deploy/k8s/overlays/$Overlay")
    if ($Existed) {
        Invoke-Native kubectl @("-n", $Namespace, "rollout", "restart", "deployment/backend", "deployment/frontend")
    }
    foreach ($Deployment in @("redis", "backend", "frontend")) {
        Invoke-Native kubectl @("-n", $Namespace, "rollout", "status", "deployment/$Deployment", "--timeout=300s")
    }

    Invoke-Native curl.exe @("-fsS", "http://127.0.0.1:8080/ready")
    Write-Output ""
    Write-Output "Сервис: http://127.0.0.1:8080/predict, документация: http://127.0.0.1:8080/docs, форма: http://127.0.0.1:8080/"
}
finally {
    Pop-Location
}
