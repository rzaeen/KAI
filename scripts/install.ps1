# KAI installer for Windows (PowerShell). Creates .venv, installs packages, builds the web UI.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtualenv .venv ..."
    python -m venv .venv
}
$Py = ".\.venv\Scripts\python.exe"
& $Py -m pip install --upgrade pip | Out-Null
Write-Host "Installing KAI packages ..."
& $Py -m pip install -q -e packages/kai-core -e packages/kai-models -e packages/kai-memory `
    -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents `
    -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram -e packages/kai-channels -e packages/kai-bots -e packages/kai-api
& $Py -m pip install -q pytest pytest-asyncio python-multipart

if (Get-Command npm -ErrorAction SilentlyContinue) {
    Write-Host "Building web interface ..."
    Push-Location apps\web
    npm install --no-audit --no-fund
    npm run build
    Pop-Location
} else {
    Write-Warning "npm not found: skipping web UI build (API and CLI still work)."
}

Write-Host ""
Write-Host "KAI installed. Activate with: .venv\Scripts\Activate.ps1"
Write-Host "Then run: kai serve --open    or: kai doctor"
