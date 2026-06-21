param(
    [string]$TaskName = "ETF Trading Data Daily Update",
    [string]$At = "23:00"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$RunScript = Resolve-Path (Join-Path $PSScriptRoot "run_daily_update.ps1")
$RunAt = [DateTime]::ParseExact($At, "HH:mm", $null)

$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$RunScript`"" `
    -WorkingDirectory $ProjectRoot

$Trigger = New-ScheduledTaskTrigger -Daily -At $RunAt
$Principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel LeastPrivilege

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Principal $Principal `
    -Description "Actualiza diariamente datos historicos de ETFs con yfinance." `
    -Force

Write-Host "Tarea programada registrada: $TaskName a las $At"
