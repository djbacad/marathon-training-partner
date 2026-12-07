$ErrorActionPreference = 'Stop'
$backendPath = Join-Path $PSScriptRoot 'backend'
$frontendPath = Join-Path $PSScriptRoot 'frontend'
$pythonPath = Join-Path $backendPath '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    python -m venv (Join-Path $backendPath '.venv')
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Push-Location $backendPath
try {
    Write-Host 'Checking RunPilot dependencies...'
    & $pythonPath -m pip install --quiet --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally { Pop-Location }
Push-Location $frontendPath
try {
    if (-not (Test-Path -LiteralPath 'node_modules')) {
        npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally { Pop-Location }
Push-Location $backendPath
try {
    Write-Host 'RunPilot is starting at http://127.0.0.1:8000'
    & $pythonPath -m uvicorn app.main:app --host 127.0.0.1 --port 8000
} finally { Pop-Location }
