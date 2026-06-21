$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$ActivateScript = Join-Path $ProjectRoot ".venv\Scripts\Activate.ps1"
$SourcePath = Join-Path $ProjectRoot "src"

if (Test-Path $ActivateScript) {
    . $ActivateScript
}

$env:PYTHONPATH = $SourcePath

Push-Location $ProjectRoot
try {
    python -m etf_trading_data --tickers SPY QQQ --interval 1d --period max --limit 2
}
finally {
    Pop-Location
}
