<#
.SYNOPSIS
Разворачивает окружение в локальном кластере kind: кластер, Traefik, metrics-server, Argo Rollouts, образы, манифесты.

.DESCRIPTION
Скрипт идемпотентен: существующий кластер и релизы Helm обновляются, а не создаются заново.
Модели должны лежать в models/ (dvc pull или dvc repro). С -SkipBuild образы не собираются,
а берутся готовые credit-scoring-backend:local и credit-scoring-frontend:local. Staging открывается на http://127.0.0.1:8080,
production (canary-выкладка через Argo Rollouts) на http://production.localhost:8080.
#>
param(
    [string]$Overlay = "staging",
    [switch]$SkipBuild
)

$ErrorActionPreference = "Stop"
$Cluster = "credit-scoring"
$Namespace = "credit-scoring-$Overlay"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$OverlayDir = Join-Path $Root "deploy\k8s\overlays\$Overlay"
$KustomizeDir = if ($Overlay -eq "production") { "deploy/kind/production" } else { "deploy/k8s/overlays/$Overlay" }
$HostName = if ($Overlay -eq "production") { "production.localhost" } else { "localhost" }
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
    Invoke-Native helm @("repo", "add", "argo", "https://argoproj.github.io/argo-helm", "--force-update")
    Invoke-Native helm @("upgrade", "--install", "traefik", "traefik/traefik", "--version", "43.0.0",
        "--namespace", "traefik", "--create-namespace", "-f", "deploy/kind/traefik-values.yaml", "--wait")
    Invoke-Native helm @("upgrade", "--install", "metrics-server", "metrics-server/metrics-server", "--version", "3.14.0",
        "--namespace", "kube-system", "-f", "deploy/kind/metrics-server-values.yaml", "--wait")
    Invoke-Native helm @("upgrade", "--install", "argo-rollouts", "argo/argo-rollouts", "--version", "2.43.12",
        "--namespace", "argo-rollouts", "--create-namespace", "-f", "deploy/kind/argo-rollouts-values.yaml", "--wait")

    if (-not $SkipBuild) {
        Invoke-Native docker @("build", "-f", "deploy/docker/backend.Dockerfile", "--build-arg", "ARTIFACTS=local",
            "-t", "credit-scoring-backend:local", ".")
        Invoke-Native docker @("build", "-f", "deploy/docker/frontend.Dockerfile", "-t", "credit-scoring-frontend:local", ".")
    }
    $Archive = Join-Path ([IO.Path]::GetTempPath()) "credit-scoring-images.tar"
    Invoke-Native docker (@("save", "--platform", "linux/amd64", "-o", $Archive) + $Images)
    Invoke-Native kind @("load", "image-archive", $Archive, "--name", $Cluster)
    Remove-Item $Archive

    $SecretFile = Join-Path $OverlayDir "redis.env"
    if (-not (Test-Path $SecretFile)) {
        "REDIS_PASSWORD=$([guid]::NewGuid().ToString('N'))" | Out-File -Encoding ascii -NoNewline $SecretFile
    }

    $Existed = (kubectl get namespace $Namespace --ignore-not-found) -ne $null
    Invoke-Native kubectl @("apply", "-k", $KustomizeDir)
    if ($Existed) {
        Invoke-Native kubectl @("-n", $Namespace, "rollout", "restart", "deployment/backend", "deployment/frontend")
    }
    foreach ($Deployment in @("redis", "frontend")) {
        Invoke-Native kubectl @("-n", $Namespace, "rollout", "status", "deployment/$Deployment", "--timeout=300s")
    }
    if ($Overlay -eq "production") {
        Invoke-Native kubectl @("-n", $Namespace, "wait", "rollout/backend", "--for=condition=Healthy", "--timeout=900s")
    }
    else {
        Invoke-Native kubectl @("-n", $Namespace, "rollout", "status", "deployment/backend", "--timeout=300s")
    }

    Invoke-Native curl.exe @("-fsS", "-H", "Host: $HostName", "http://127.0.0.1:8080/ready")
    Write-Output ""
    Write-Output "Сервис: http://${HostName}:8080/predict, документация: http://${HostName}:8080/docs, форма: http://${HostName}:8080/"
    Write-Output "Argo Rollouts: http://rollouts.localhost:8080"
}
finally {
    Pop-Location
}
