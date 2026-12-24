$ErrorActionPreference = "Stop"

# Run on Windows 10/11 with Node.js 20+ and npm installed.
# The script downloads a Windows Python runtime, installs backend dependencies,
# builds the React frontend, and produces an unsigned NSIS installer.

Set-Location $PSScriptRoot/..

Write-Host "Installing desktop dependencies..."
npm install

Write-Host "Building frontend..."
npm run build:frontend

Write-Host "Preparing Windows Python runtime..."
node scripts/prepare-python.mjs --target=win32

Write-Host "Building Windows NSIS installer..."
npx electron-builder --win nsis

Write-Host "Installer output: desktop/release/"
