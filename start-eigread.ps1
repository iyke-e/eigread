$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue

Write-Host "Starting eigRead..." -ForegroundColor Cyan
Set-Location (Join-Path $Root "desktop")

if (-not (Test-Path "dist\index.html") -or -not (Test-Path "dist-electron\main.js")) {
    npm run build
}
npm start
