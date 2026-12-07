# Install V3_APP to a user-selected directory.
param(
    [string]$InstallDir = "$env:LOCALAPPDATA\Programs\V3_APP"
)
$ErrorActionPreference = "Stop"
$source = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force $InstallDir | Out-Null
if (Test-Path (Join-Path $source "app")) {
    Copy-Item (Join-Path $source "app") $InstallDir -Recurse -Force
    Copy-Item (Join-Path $source "engine") $InstallDir -Recurse -Force
    Copy-Item (Join-Path $source "start.bat") $InstallDir -Force
    Copy-Item (Join-Path $source "README.md") $InstallDir -Force
}
foreach ($dir in @("data\uploads", "data\jobs", "data\exports", "data\cache", "logs")) {
    New-Item -ItemType Directory -Force (Join-Path $InstallDir $dir) | Out-Null
}
Write-Host "installed: $InstallDir"
Write-Host "run: $InstallDir\start.bat"
