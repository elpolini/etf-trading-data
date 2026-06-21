$ErrorActionPreference = "Stop"

$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$ActivateScript = Join-Path $ProjectRoot ".venv\Scripts\Activate.ps1"
$SourcePath = Join-Path $ProjectRoot "src"

if (Test-Path $ActivateScript) {
    . $ActivateScript
}
else {
    Write-Warning "No se encontro .venv. Se usara el Python disponible en PATH."
}

$env:PYTHONPATH = $SourcePath

Push-Location $ProjectRoot
try {
    python -m etf_trading_data --refresh-universe --use-settings
}
finally {
    Pop-Location
}
