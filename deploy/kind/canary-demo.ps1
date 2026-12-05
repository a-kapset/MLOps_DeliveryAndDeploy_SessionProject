<#
.SYNOPSIS
Показывает canary-выкладку сервиса в production на kind: успешную или с автоматическим откатом.

.DESCRIPTION
Сценарий good меняет метку версии модели: Argo Rollouts переводит на новую версию 25, 50, 75 и 100 % подов,
анализ Prometheus на каждом шаге проходит. Сценарий bad подставляет неверную предобработку: новая версия
отвечает 500, анализ доли ошибок проваливается, Argo Rollouts прерывает выкладку и возвращает весь трафик
стабильной версии. После bad шаблон Deployment возвращается к предыдущей ревизии, и Rollout снова Healthy.
Нужны развёрнутые production (up.ps1 -Overlay production) и мониторинг (deploy/monitoring/install.ps1).
Во время выкладки Locust подаёт на сервис нагрузку, иначе анализу нечего мерить.
Код выхода taskkill при остановке Locust сбрасывается: taskkill возвращает 255, если какой-то дочерний процесс
уже не завершить, и без сброса этот код стал бы кодом выхода скрипта.
#>
param(
    [ValidateSet("good", "bad")]
    [string]$Scenario = "good"
)

$ErrorActionPreference = "Stop"
$Namespace = "credit-scoring-production"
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

function Get-RolloutState {
    <#
    .SYNOPSIS
    Возвращает фазу Rollout, номер шага и сообщение контроллера одной строкой.
    #>
    kubectl -n $Namespace get rollout backend -o jsonpath="{.status.phase} шаг={.status.currentStepIndex} {.status.message}"
}

Push-Location $Root
try {
    $env:LOAD_HOST_HEADER = "production.localhost"
    $Load = Start-Process -FilePath "poetry" -PassThru -NoNewWindow -RedirectStandardOutput "$env:TEMP\canary-locust.log" `
        -RedirectStandardError "$env:TEMP\canary-locust.err" -ArgumentList @("run", "locust", "-f",
        "src/credit_default/benchmark/load_test.py", "--headless", "--host", "http://127.0.0.1:8080",
        "-u", "1", "-r", "1", "-t", "20m", "--only-summary")
    Start-Sleep -Seconds 30

    if ($Scenario -eq "good") {
        $Version = "mlp-onnx-fp32-$(Get-Date -Format 'MMddHHmm')"
        Invoke-Native kubectl @("-n", $Namespace, "set", "env", "deployment/backend", "MODEL_VERSION=$Version")
    }
    else {
        Invoke-Native kubectl @("-n", $Namespace, "set", "env", "deployment/backend",
            "MODEL_VERSION=broken-preprocessor", "PREPROCESSOR_PATH=/app/models/model.joblib")
    }

    $Previous = ""
    $Started = $false
    $Deadline = (Get-Date).AddMinutes(15)
    do {
        Start-Sleep -Seconds 5
        $State = Get-RolloutState
        if ($State -ne $Previous) {
            Write-Output "$(Get-Date -Format 'HH:mm:ss') $State"
            $Previous = $State
        }
        $Started = $Started -or $State -notlike "Healthy*"
        $Finished = $Started -and ($State -like "Healthy*" -or $State -like "Degraded*")
    } until ($Finished -or (Get-Date) -gt $Deadline)

    Invoke-Native kubectl @("-n", $Namespace, "get", "analysisrun", "--sort-by=.metadata.creationTimestamp")
    if ($Scenario -eq "bad") {
        $ErrorActionPreference = "Continue"
        kubectl -n $Namespace rollout undo deployment/backend 2>$null
        $ErrorActionPreference = "Stop"
        if ($LASTEXITCODE -ne 0) { throw "kubectl rollout undo завершилась с кодом $LASTEXITCODE" }
        Write-Output "Шаблон Deployment возвращён к предыдущей ревизии."
    }
}
finally {
    if ($Load -and -not $Load.HasExited) {
        taskkill.exe /PID $Load.Id /T /F | Out-Null
        $global:LASTEXITCODE = 0
    }
    Remove-Item Env:LOAD_HOST_HEADER -ErrorAction SilentlyContinue
    Pop-Location
}
