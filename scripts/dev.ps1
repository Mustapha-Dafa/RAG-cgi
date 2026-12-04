# Start both servers for local development (Windows / PowerShell).
#
#   .\scripts\dev.ps1                  API on 8000, front end on 5173
#   .\scripts\dev.ps1 -ApiPort 8010    another port (the proxy follows)
#   .\scripts\dev.ps1 -ApiOnly         API alone (e.g. to use curl or /api/docs)
#
# Ctrl+C stops both: the front end runs in this window, the API in a job that is cleaned up
# on exit.
param(
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173,
    [string]$Config = "config/retrieval.yaml",
    [switch]$ApiOnly,
    [switch]$NoWarmUp
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

$apiArgs = @("app/backend/main.py", "--config", $Config, "--port", "$ApiPort")
if ($NoWarmUp) { $apiArgs += "--no-warm-up" }

Write-Host "API      : http://127.0.0.1:$ApiPort/api/health" -ForegroundColor Cyan
Write-Host "Docs     : http://127.0.0.1:$ApiPort/api/docs" -ForegroundColor Cyan
if (-not $ApiOnly) {
    Write-Host "Front end: http://127.0.0.1:$WebPort" -ForegroundColor Cyan
}
Write-Host ""

if ($ApiOnly) {
    & $python @apiArgs
    exit $LASTEXITCODE
}

$api = Start-Process -FilePath $python -ArgumentList $apiArgs -PassThru -NoNewWindow
try {
    $frontend = Join-Path $root "app\frontend"
    if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
        Write-Host "Installing front-end dependencies (first run)…" -ForegroundColor Yellow
        Push-Location $frontend; npm install; Pop-Location
    }
    Push-Location $frontend
    $env:VITE_API_TARGET = "http://127.0.0.1:$ApiPort"
    npm run dev -- --port $WebPort
}
finally {
    Pop-Location -ErrorAction SilentlyContinue
    if ($api -and -not $api.HasExited) {
        Write-Host "`nStopping the API (pid $($api.Id))…" -ForegroundColor Yellow
        Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue
    }
}
