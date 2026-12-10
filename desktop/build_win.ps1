# Seclus Data (V3) - Windows desktop build (ASCII-only on purpose:
# Windows PowerShell 5.1 misreads UTF-8 without BOM, so keep this file ASCII).
#
#    powershell -NoProfile -ExecutionPolicy Bypass -File desktop\build_win.ps1
#    powershell ... -File desktop\build_win.ps1 -SkipInstall -TestInstaller
#
# Outputs:
#   dist\Seclus_Data\                                     PyInstaller onedir
#   out\desktop\Seclus_Data-<ver>-win64-portable.zip      portable zip
#   dist_installer\Seclus_Data_Setup_<ver>_x64.exe        Inno Setup installer
#   dist_installer\SHA256SUMS-<ver>.txt
#
# Notes:
#   - Windows only. macOS DMG is built by .github/workflows/build-macos.yml.
#   - Regenerates desktop\assets\app.ico / app.icns from the brand source.
#   - Fails fast on layout problems and on the health + E2E smoke test.
param(
    [switch]$SkipInstall,
    [switch]$SkipInstaller,
    [switch]$SkipE2E,
    [switch]$TestInstaller
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$LogDir = Join-Path $Root "out\desktop"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$LogFile = Join-Path $LogDir "build-win-$Stamp.log"
Start-Transcript -Path $LogFile -Force | Out-Null

function Write-Step($text) {
    Write-Host ""
    Write-Host "==== $text" -ForegroundColor Cyan
}

function Stop-Tree($procId) {
    try {
        & taskkill.exe /PID $procId /T /F 2>$null | Out-Null
    } catch { }
}

function Start-Hidden($exe, $arguments, $workDir) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $exe
    $psi.Arguments = $arguments
    $psi.WorkingDirectory = $workDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $false
    $psi.RedirectStandardError = $false
    return [System.Diagnostics.Process]::Start($psi)
}

function Wait-Health($port, $timeoutSec = 180) {
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/health" -TimeoutSec 3
            if ($resp.v3) { return $resp }
        } catch { }
        Start-Sleep -Seconds 1
    }
    return $null
}

try {
    $Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
    if (-not $Version) { throw "VERSION file is empty" }
    Write-Host "Seclus Data desktop build - version $Version"
    $Python = (Get-Command python).Source
    Write-Host "python: $Python"

    # ---- 1. dependencies ------------------------------------------------
    Write-Step "1/8 check dependencies"
    $Req = Join-Path $Root "desktop\requirements-desktop.txt"
    $depOut = & $Python (Join-Path $Root "desktop\check_deps.py") 2>&1
    $depOut | Out-Host
    if ($LASTEXITCODE -ne 0) {
        if ($SkipInstall) { throw "dependencies missing (-SkipInstall): $depOut" }
        Write-Host "installing dependencies (first run: 2-5 min) ..."
        & $Python -m pip install --upgrade pip | Out-Host
        & $Python -m pip install -r $Req pyinstaller pywebview "extract-msg>=0.48" | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
    } else {
        Write-Host "dependencies OK"
    }

    # ---- 2. icons + cleanup --------------------------------------------
    Write-Step "2/8 refresh icons / clean old artifacts"
    & $Python (Join-Path $Root "desktop\assets\make_icons.py") | Out-Host
    Remove-Item (Join-Path $Root "dist\Seclus_Data") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Root "build\Seclus_Data") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Root "build\_web_stage") -Recurse -Force -ErrorAction SilentlyContinue

    # ---- 3. PyInstaller ------------------------------------------------
    Write-Step "3/8 PyInstaller build (onedir)"
    & $Python -m PyInstaller --clean --noconfirm "desktop\app.spec" | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

    # ---- 4. layout assertions -----------------------------------------
    Write-Step "4/8 layout assertions"
    $Dist = Join-Path $Root "dist\Seclus_Data"
    $Exe = Join-Path $Dist "Seclus_Data.exe"
    $WorkerExe = Join-Path $Dist "Seclus_Data_Worker.exe"
    foreach ($p in @($Exe, $WorkerExe)) {
        if (-not (Test-Path $p)) { throw "missing artifact: $p" }
    }
    $Internal = Join-Path $Dist "_internal"
    $WebDir = Join-Path $Internal "app\web"
    if (-not (Test-Path $WebDir)) { throw "missing web dir: $WebDir" }
    $webFiles = (Get-ChildItem $WebDir -Recurse -File).Count
    $backups = (Get-ChildItem $WebDir -Recurse -Directory -Filter "_backup_*" -ErrorAction SilentlyContinue).Count
    $downloads = Test-Path (Join-Path $WebDir "downloads")
    Write-Host "web files=$webFiles  _backup_=$backups  downloads=$downloads"
    if ($webFiles -lt 100) { throw "too few web files: $webFiles" }
    if ($backups -ne 0) { throw "_backup_* dirs leaked into the package" }
    $rules = (Get-ChildItem (Join-Path $Internal "zy_v3\rules") -File -ErrorAction SilentlyContinue).Count
    Write-Host "rule files=$rules"
    if ($rules -lt 10) { throw "rules pack incomplete: $rules" }
    if (-not (Test-Path (Join-Path $Internal "zy_v3\models\ocr\chinese_cht"))) {
        throw "missing Traditional-Chinese OCR model"
    }
    $exeSize = [math]::Round((Get-ChildItem $Dist -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
    Write-Host "onedir size = $exeSize MB"

    # ---- 5. run the built app headless: health + E2E -------------------
    Write-Step "5/8 headless self-check (health + E2E redaction)"
    # NOTE: under the local DSH sandbox, new exes located inside the workspace
    # may only write inside the workspace. Keep the probe dir in-repo
    # (out\desktop\_probe) instead of %TEMP%.
    $ProbeDir = Join-Path $Root "out\desktop\_probe"
    Remove-Item $ProbeDir -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $ProbeDir | Out-Null
    $ProbeData = Join-Path $ProbeDir "data"
    $ProbePort = 18771
    $env:V3_APP_PORT = "$ProbePort"
    $env:V3_APP_HOST = "127.0.0.1"
    $env:V3_DATA_DIR = $ProbeData
    $env:V3_PAYWALL = "0"
    $env:V3_WORKER_DAEMON = "1"
    $env:V3_WORKER_CONCURRENCY = "2"
    $env:ZY_V3_VISUAL_MODELS = "0"
    $proc = $null
    try {
        $proc = Start-Hidden $Exe "--serve-only --port $ProbePort --data-dir `"$ProbeData`"" $Dist
        Write-Host "probe pid=$($proc.Id) port=$ProbePort"
        $health = Wait-Health $ProbePort 240
        if ($null -eq $health) {
            throw "self-check failed: /api/health did not respond (see $ProbeData\logs\desktop.log)"
        }
        Write-Host ("health: " + ($health | ConvertTo-Json -Compress))
        if ($health.version -ne $Version) { throw "health.version=$($health.version) expected $Version" }
        if (-not $health.ocr) { throw "health.ocr=false (OCR unavailable)" }
        if (-not $SkipE2E) {
            & $Python (Join-Path $Root "desktop\smoke_check.py") --port $ProbePort --expect-version $Version --e2e
            if ($LASTEXITCODE -ne 0) { throw "smoke/E2E failed" }
        }
    } finally {
        if ($proc) { Stop-Tree $proc.Id }
        Start-Sleep -Seconds 1
    }
    Remove-Item $ProbeDir -Recurse -Force -ErrorAction SilentlyContinue

    # ---- 6. portable zip ----------------------------------------------
    Write-Step "6/8 portable zip"
    $Zip = Join-Path $LogDir "Seclus_Data-$Version-win64-portable.zip"
    Remove-Item $Zip -Force -ErrorAction SilentlyContinue
    $SevenZip = "C:\Program Files\7-Zip\7z.exe"
    if (Test-Path $SevenZip) {
        & $SevenZip a -tzip -mx=5 -bso0 -bsp0 $Zip (Join-Path $Dist "*") | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "7z compression failed" }
    } else {
        Compress-Archive -Path (Join-Path $Dist "*") -DestinationPath $Zip -CompressionLevel Optimal -Force
    }
    $zipMB = [math]::Round((Get-Item $Zip).Length / 1MB, 1)
    Write-Host "portable: $Zip ($zipMB MB)"

    # ---- 7. Inno Setup installer --------------------------------------
    Write-Step "7/8 Inno Setup installer"
    $Setup = $null
    if (-not $SkipInstaller) {
        $Iscc = $null
        foreach ($candidate in @("C:\Program Files\Inno Setup 7\ISCC.exe",
                                 "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
                                 "C:\Program Files\Inno Setup 6\ISCC.exe")) {
            if (Test-Path $candidate) { $Iscc = $candidate; break }
        }
        if (-not $Iscc) {
            Write-Warning "ISCC.exe not found; skipping installer (portable zip still produced)"
        } else {
            $OutDir = Join-Path $Root "dist_installer"
            New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
            & $Iscc "/DMyAppVersion=$Version" "desktop\installer.iss" | Out-Host
            if ($LASTEXITCODE -ne 0) { throw "Inno Setup compile failed" }
            $Setup = Join-Path $OutDir "Seclus_Data_Setup_${Version}_x64.exe"
            if (-not (Test-Path $Setup)) { throw "missing installer: $Setup" }
            $setupMB = [math]::Round((Get-Item $Setup).Length / 1MB, 1)
            Write-Host "installer: $Setup ($setupMB MB)"
        }
    }

    # ---- 8. hashes -----------------------------------------------------
    Write-Step "8/8 SHA256 manifest"
    $SumFile = Join-Path $Root "dist_installer\SHA256SUMS-$Version.txt"
    $lines = @()
    foreach ($item in @($Zip, $Setup)) {
        if ($item -and (Test-Path $item)) {
            $hash = (Get-FileHash $item -Algorithm SHA256).Hash.ToUpper()
            $lines += "$hash  $(Split-Path $item -Leaf)"
            Write-Host "$hash  $(Split-Path $item -Leaf)"
        }
    }
    if ($lines.Count -gt 0) {
        New-Item -ItemType Directory -Force -Path (Split-Path $SumFile) | Out-Null
        $lines | Set-Content -Path $SumFile -Encoding ASCII
        Write-Host "manifest: $SumFile"
    }

    # ---- optional: installer E2E --------------------------------------
    if ($TestInstaller -and $Setup) {
        Write-Step "extra: installer E2E (install -> run -> uninstall)"
        $work = Join-Path $env:TEMP "seclus_setup_probe"
        Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force -Path $work | Out-Null
        $localSetup = Join-Path $work "setup.exe"
        Copy-Item $Setup $localSetup
        $installDir = Join-Path $work "installed"
        $installData = Join-Path $work "data"
        $args = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR=`"$installDir`""
        $p = Start-Hidden $localSetup $args $work
        if (-not $p.WaitForExit(600000)) { throw "installer timed out" }
        if ($p.ExitCode -ne 0) { throw "installer exit code $($p.ExitCode)" }
        $installedExe = Join-Path $installDir "Seclus_Data.exe"
        if (-not (Test-Path $installedExe)) { throw "missing installed exe: $installedExe" }
        $instPort = 18772
        $proc2 = $null
        try {
            $proc2 = Start-Hidden $installedExe "--serve-only --port $instPort --data-dir `"$installData`"" $installDir
            $h2 = Wait-Health $instPort 240
            if ($null -eq $h2) { throw "installed app health check failed" }
            Write-Host ("installed health: " + ($h2 | ConvertTo-Json -Compress))
        } finally {
            if ($proc2) { Stop-Tree $proc2.Id }
        }
        $unins = Join-Path $installDir "unins000.exe"
        if (Test-Path $unins) {
            $pu = Start-Hidden $unins "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" $installDir
            $pu.WaitForExit(300000) | Out-Null
            Start-Sleep -Seconds 2
            $left = (Get-ChildItem $installDir -Recurse -File -ErrorAction SilentlyContinue).Count
            Write-Host "files left after uninstall=$left"
        }
        Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-Host ""
    Write-Host "BUILD OK - version $Version" -ForegroundColor Green
    Write-Host "  portable : $Zip"
    if ($Setup) { Write-Host "  installer: $Setup" }
    Write-Host "  log      : $LogFile"
}
finally {
    Stop-Transcript | Out-Null
}
