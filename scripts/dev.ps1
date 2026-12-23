# Run KAI locally; installs first if needed.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
if (-not (Test-Path ".venv\Scripts\kai.exe")) { & .\scripts\install.ps1 }
& .\.venv\Scripts\kai.exe serve --open @args
