# Build a portable V3_APP distribution.
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $root = Split-Path -Parent $PSScriptRoot
    $dist = Join-Path $PSScriptRoot "dist"
    $pkg = Join-Path $dist "V3_APP"
    Remove-Item $dist -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force $pkg | Out-Null

    Copy-Item (Join-Path $root "app") (Join-Path $pkg "app") -Recurse -Force
    Copy-Item (Join-Path $root "engine") (Join-Path $pkg "engine") -Recurse -Force
    Copy-Item (Join-Path $root "start.bat") (Join-Path $pkg "start.bat") -Force
    Copy-Item (Join-Path $root "README.md") (Join-Path $pkg "README.md") -Force

    foreach ($dir in @("data\uploads", "data\jobs", "data\exports", "data\cache", "logs")) {
        New-Item -ItemType Directory -Force (Join-Path $pkg $dir) | Out-Null
    }
    Get-ChildItem $pkg -Recurse -Directory -Filter "__pycache__" |
        Remove-Item -Recurse -Force
    Get-ChildItem $pkg -Recurse -File -Include "*.pyc" |
        Remove-Item -Force

    $zip = Join-Path $dist "V3_APP.zip"
    Compress-Archive -Path (Join-Path $pkg "*") -DestinationPath $zip -Force
    Write-Host "built: $zip"
} finally {
    Pop-Location
}
