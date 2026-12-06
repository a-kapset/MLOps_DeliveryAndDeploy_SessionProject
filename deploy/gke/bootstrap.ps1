<#
.SYNOPSIS
Готовит кластер GKE к выкладке: Traefik за балансировщиком L4, Argo Rollouts, мониторинг.

.DESCRIPTION
Балансировщик принимает запросы только из сети AllowedCidr. Интерфейсы мониторинга и Argo Rollouts открываются
через kubectl port-forward к Traefik по тем же адресам, что и в kind: http://grafana.localhost:8080 и т. д.
Проект по умолчанию берётся из gcloud config.

.EXAMPLE
.\deploy\gke\bootstrap.ps1 -AllowedCidr 203.0.113.10/32
#>
param(
    [Parameter(Mandatory = $true)][string]$AllowedCidr,
    [string]$Cluster = "credit-scoring-staging",
    [string]$Location = "europe-west1-b",
    [string]$Project = ""
)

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
    if (-not $Project) { $Project = (gcloud config get-value project) }
    Invoke-Native gcloud @("container", "clusters", "get-credentials", $Cluster, "--location", $Location, "--project", $Project)

    Invoke-Native helm @("repo", "add", "traefik", "https://traefik.github.io/charts", "--force-update")
    Invoke-Native helm @("repo", "add", "argo", "https://argoproj.github.io/argo-helm", "--force-update")
    Invoke-Native helm @("upgrade", "--install", "traefik", "traefik/traefik", "--version", "43.0.0",
        "--namespace", "traefik", "--create-namespace", "-f", "deploy/gke/traefik-values.yaml",
        "--set", "service.spec.loadBalancerSourceRanges={$AllowedCidr}", "--wait", "--timeout", "10m")
    Invoke-Native helm @("upgrade", "--install", "argo-rollouts", "argo/argo-rollouts", "--version", "2.43.12",
        "--namespace", "argo-rollouts", "--create-namespace", "-f", "deploy/kind/argo-rollouts-values.yaml",
        "--wait", "--timeout", "10m")

    & (Join-Path $Root "deploy\monitoring\install.ps1")

    $Address = kubectl -n traefik get service traefik -o "jsonpath={.status.loadBalancer.ingress[0].ip}"
    Write-Output "Балансировщик: http://$Address/ (открыт для $AllowedCidr)"
    Write-Output "Интерфейсы: kubectl -n traefik port-forward service/traefik 8080:80, затем http://grafana.localhost:8080, http://prometheus.localhost:8080, http://alertmanager.localhost:8080, http://rollouts.localhost:8080"
}
finally {
    Pop-Location
}
