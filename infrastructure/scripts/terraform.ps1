<#
.SYNOPSIS
Запускает Terraform для bootstrap или окружения и пишет лог в reports/terraform/<цель>-<действие>.log.

.DESCRIPTION
Проект берётся из terraform.tfvars цели. Окружения хранят состояние в бакете <project_id>-tfstate,
который создаёт bootstrap. apply применяет только план, сохранённый предыдущим запуском plan.
В логе идентификатор проекта, его номер и адреса authorized_networks заменяются метками.

.EXAMPLE
.\infrastructure\scripts\terraform.ps1 -Target staging -Action plan
#>
param(
    [Parameter(Mandatory = $true)][ValidateSet("bootstrap", "staging", "production")][string]$Target,
    [Parameter(Mandatory = $true)][ValidateSet("plan", "apply", "destroy")][string]$Action
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$Dir = if ($Target -eq "bootstrap") { Join-Path $Root "infrastructure\bootstrap" } else { Join-Path $Root "infrastructure\environments\$Target" }
$VarsFile = Join-Path $Dir "terraform.tfvars"
if (-not (Test-Path $VarsFile)) { throw "Нет $VarsFile`: скопируйте terraform.tfvars.example и заполните" }
$ProjectId = (Select-String -Path $VarsFile -Pattern '^project_id\s*=\s*"(.*)"').Matches[0].Groups[1].Value
$Networks = @(Select-String -Path $VarsFile -Pattern 'cidr_block\s*=\s*"(.*)"' | ForEach-Object { $_.Matches[0].Groups[1].Value })
$Previous = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$ProjectNumber = "$(gcloud projects describe $ProjectId --format="value(projectNumber)" 2>$null)".Trim()
$ErrorActionPreference = $Previous
$LogDir = Join-Path $Root "reports\terraform"
$Log = Join-Path $LogDir "$Target-$Action.log"
$Plan = "$Target.tfplan"
New-Item -ItemType Directory -Force $LogDir | Out-Null

function Invoke-Terraform {
    <#
    .SYNOPSIS
    Запускает terraform, возвращает его вывод построчно с метками вместо проекта и сетей и останавливает скрипт при ошибке.
    Вывод читается как UTF-8, а строки stderr берутся из текста исключения: иначе Windows PowerShell 5.1 искажает
    псевдографику и печатает пустые строки stderr как System.Management.Automation.RemoteException.
    #>
    param([string[]]$Arguments)
    $Previous = $ErrorActionPreference
    $PreviousEncoding = [Console]::OutputEncoding
    $ErrorActionPreference = "Continue"
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    try {
        & terraform @Arguments 2>&1 | ForEach-Object {
            $Text = if ($_ -is [System.Management.Automation.ErrorRecord]) { "$($_.Exception.Message)" } else { "$_" }
            $Line = ($Text.Replace($ProjectId, "<project_id>")) -replace "projects/\d{6,}/", "projects/<project_number>/"
            if ($ProjectNumber) { $Line = $Line.Replace($ProjectNumber, "<project_number>") }
            foreach ($Network in $Networks) { $Line = $Line.Replace($Network, "<authorized_network>") }
            $Line
        }
        $Code = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $Previous
        [Console]::OutputEncoding = $PreviousEncoding
    }
    if ($Code -ne 0) { throw "terraform $($Arguments -join ' ') завершилась с кодом $Code" }
}

Push-Location $Dir
try {
    if ($Target -eq "bootstrap") {
        Invoke-Terraform @("init", "-input=false", "-no-color") | Write-Output
    }
    else {
        Invoke-Terraform @("init", "-input=false", "-no-color", "-reconfigure", "-backend-config=bucket=$ProjectId-tfstate") | Write-Output
    }
    $Version = (terraform version)[0]
    $Header = "# terraform $Action, цель $Target, $((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')), $Version"
    $Lines = [System.Collections.Generic.List[string]]::new()
    $Lines.Add($Header)
    try {
        switch ($Action) {
            "plan" { Invoke-Terraform @("plan", "-input=false", "-no-color", "-out=$Plan") | ForEach-Object { $Lines.Add($_); $_ } }
            "apply" {
                Invoke-Terraform @("apply", "-input=false", "-no-color", $Plan) | ForEach-Object { $Lines.Add($_); $_ }
            }
            "destroy" { Invoke-Terraform @("destroy", "-input=false", "-no-color", "-auto-approve") | ForEach-Object { $Lines.Add($_); $_ } }
        }
    }
    finally {
        [IO.File]::WriteAllText($Log, (($Lines -join "`n") + "`n"), [Text.UTF8Encoding]::new($false))
        Write-Output "Лог: $Log"
    }
}
finally {
    Pop-Location
}
