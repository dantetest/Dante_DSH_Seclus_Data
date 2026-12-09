# Seclus Data (V3) · Windows desktop build
#
#    powershell -NoProfile -ExecutionPolicy Bypass -File desktop\build_win.ps1
#    powershell ... -File desktop\build_win.ps1 -SkipInstall -TestInstaller
#
# 产物（约定）：
#   dist\Seclus_Data\                                     PyInstaller onedir
#   out\desktop\Seclus_Data-<ver>-win64-portable.zip      绿色版
#   dist_installer\Seclus_Data_Setup_<ver>_x64.exe        Inno 安装包
#   dist_installer\SHA256SUMS-<ver>.txt
#
# 说明：
#   - 本脚本只能在 Windows 上跑；macOS 包走 .github/workflows/build-macos.yml。
#   - 打包前会强制刷新 desktop\assets\app.ico / app.icns（同一品牌源）。
#   - 自带「解压实跑 + /api/health + E2E 脱敏」自检，失败即停。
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
    if (-not $Version) { throw "VERSION 文件为空" }
    Write-Host "Seclus Data desktop build · version $Version"
    $Python = (Get-Command python).Source
    Write-Host "python: $Python"

    # ── 1. 依赖 ────────────────────────────────────────────
    Write-Step "1/8 检查依赖"
    $Req = Join-Path $Root "desktop\requirements-desktop.txt"
    $depOut = & $Python (Join-Path $Root "desktop\check_deps.py") 2>&1
    $depOut | Out-Host
    if ($LASTEXITCODE -ne 0) {
        if ($SkipInstall) { throw "依赖缺失（-SkipInstall）：$depOut" }
        Write-Host "安装依赖（首次约 2-5 分钟）…"
        & $Python -m pip install --upgrade pip | Out-Host
        & $Python -m pip install -r $Req pyinstaller pywebview | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "pip install 失败" }
    } else {
        Write-Host "依赖齐全"
    }

    # ── 2. 图标与清理 ──────────────────────────────────────
    Write-Step "2/8 刷新图标 / 清理旧产物"
    & $Python (Join-Path $Root "desktop\assets\make_icons.py") | Out-Host
    Remove-Item (Join-Path $Root "dist\Seclus_Data") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Root "build\Seclus_Data") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $Root "build\_web_stage") -Recurse -Force -ErrorAction SilentlyContinue

    # ── 3. PyInstaller ─────────────────────────────────────
    Write-Step "3/8 PyInstaller 打包（onedir）"
    & $Python -m PyInstaller --clean --noconfirm "desktop\app.spec" | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 失败" }

    # ── 4. 布局断言 ────────────────────────────────────────
    Write-Step "4/8 包布局断言"
    $Dist = Join-Path $Root "dist\Seclus_Data"
    $Exe = Join-Path $Dist "Seclus_Data.exe"
    $WorkerExe = Join-Path $Dist "Seclus_Data_Worker.exe"
    foreach ($p in @($Exe, $WorkerExe)) {
        if (-not (Test-Path $p)) { throw "缺少产物：$p" }
    }
    $Internal = Join-Path $Dist "_internal"
    $WebDir = Join-Path $Internal "app\web"
    if (-not (Test-Path $WebDir)) { throw "缺少 web 目录：$WebDir" }
    $webFiles = (Get-ChildItem $WebDir -Recurse -File).Count
    $backups = (Get-ChildItem $WebDir -Recurse -Directory -Filter "_backup_*" -ErrorAction SilentlyContinue).Count
    $downloads = Test-Path (Join-Path $WebDir "downloads")
    Write-Host "web 文件数=$webFiles  _backup_=$backups  downloads=$downloads"
    if ($webFiles -lt 100) { throw "web 文件过少：$webFiles" }
    if ($backups -ne 0) { throw "包内出现 _backup_* 目录" }
    $rules = (Get-ChildItem (Join-Path $Internal "zy_v3\rules") -File -ErrorAction SilentlyContinue).Count
    Write-Host "规则文件数=$rules"
    if ($rules -lt 10) { throw "规则包不完整：$rules" }
    if (-not (Test-Path (Join-Path $Internal "zy_v3\models\ocr\chinese_cht"))) {
        throw "缺少繁体 OCR 模型"
    }
    $exeSize = [math]::Round((Get-ChildItem $Dist -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
    Write-Host "onedir 体积 = $exeSize MB"

    # ── 5. 解压实跑自检 ────────────────────────────────────
    Write-Step "5/8 解压实跑自检（health + E2E 脱敏）"
    # 注意：本机 DSH 沙箱下，位于工作区内的新 exe 只能写工作区路径，
    # 所以 probe 目录必须放仓库内（out\desktop\_probe），不能用 %TEMP%。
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
    try {
        $proc = Start-Hidden $Exe "--serve-only --port $ProbePort --data-dir `"$ProbeData`"" $Dist
        Write-Host "probe pid=$($proc.Id) port=$ProbePort"
        $health = Wait-Health $ProbePort 240
        if ($null -eq $health) {
            throw "自检失败：/api/health 无响应（见 $ProbeData\logs\desktop.log）"
        }
        Write-Host ("health: " + ($health | ConvertTo-Json -Compress))
        if ($health.version -ne $Version) { throw "health.version=$($health.version) 期望 $Version" }
        if (-not $health.ocr) { throw "health.ocr=false（OCR 不可用）" }
        if (-not $SkipE2E) {
            & $Python (Join-Path $Root "desktop\smoke_check.py") --port $ProbePort --expect-version $Version --e2e
            if ($LASTEXITCODE -ne 0) { throw "冒烟/E2E 失败" }
        }
    } finally {
        if ($proc) { Stop-Tree $proc.Id }
        Start-Sleep -Seconds 1
    }
    Remove-Item $ProbeDir -Recurse -Force -ErrorAction SilentlyContinue

    # ── 6. 绿色版 ZIP ─────────────────────────────────────
    Write-Step "6/8 绿色版 ZIP"
    $Zip = Join-Path $LogDir "Seclus_Data-$Version-win64-portable.zip"
    Remove-Item $Zip -Force -ErrorAction SilentlyContinue
    $SevenZip = "C:\Program Files\7-Zip\7z.exe"
    if (Test-Path $SevenZip) {
        & $SevenZip a -tzip -mx=5 -bso0 -bsp0 $Zip (Join-Path $Dist "*") | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "7z 压缩失败" }
    } else {
        Compress-Archive -Path (Join-Path $Dist "*") -DestinationPath $Zip -CompressionLevel Optimal -Force
    }
    $zipMB = [math]::Round((Get-Item $Zip).Length / 1MB, 1)
    Write-Host "绿色版：$Zip ($zipMB MB)"

    # ── 7. Inno 安装包 ────────────────────────────────────
    Write-Step "7/8 Inno Setup 安装包"
    $Setup = $null
    if (-not $SkipInstaller) {
        $Iscc = $null
        foreach ($candidate in @("C:\Program Files\Inno Setup 7\ISCC.exe",
                                 "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
                                 "C:\Program Files\Inno Setup 6\ISCC.exe")) {
            if (Test-Path $candidate) { $Iscc = $candidate; break }
        }
        if (-not $Iscc) {
            Write-Warning "未找到 ISCC.exe，跳过安装包（仍产出绿色版）"
        } else {
            $OutDir = Join-Path $Root "dist_installer"
            New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
            & $Iscc "/DMyAppVersion=$Version" "desktop\installer.iss" | Out-Host
            if ($LASTEXITCODE -ne 0) { throw "Inno Setup 编译失败" }
            $Setup = Join-Path $OutDir "Seclus_Data_Setup_${Version}_x64.exe"
            if (-not (Test-Path $Setup)) { throw "缺少安装包：$Setup" }
            $setupMB = [math]::Round((Get-Item $Setup).Length / 1MB, 1)
            Write-Host "安装包：$Setup ($setupMB MB)"
        }
    }

    # ── 8. 哈希 ───────────────────────────────────────────
    Write-Step "8/8 SHA256 清单"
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
        Write-Host "清单：$SumFile"
    }

    # ── 可选：安装包端到端 ────────────────────────────────
    if ($TestInstaller -and $Setup) {
        Write-Step "附加：安装包 E2E（装→跑→卸）"
        $work = Join-Path $env:TEMP "seclus_setup_probe"
        Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Force -Path $work | Out-Null
        $localSetup = Join-Path $work "setup.exe"
        Copy-Item $Setup $localSetup
        $installDir = Join-Path $work "installed"
        $installData = Join-Path $work "data"
        $args = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /DIR=`"$installDir`""
        $p = Start-Hidden $localSetup $args $work
        if (-not $p.WaitForExit(600000)) { throw "安装超时" }
        if ($p.ExitCode -ne 0) { throw "安装退出码 $($p.ExitCode)" }
        $installedExe = Join-Path $installDir "Seclus_Data.exe"
        if (-not (Test-Path $installedExe)) { throw "安装后缺少 exe：$installedExe" }
        $instPort = 18772
        $proc2 = Start-Hidden $installedExe "--serve-only --port $instPort --data-dir `"$installData`"" $installDir
        try {
            $h2 = Wait-Health $instPort 240
            if ($null -eq $h2) { throw "已安装程序健康检查失败" }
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
            Write-Host "卸载后残留文件数=$left"
        }
        Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
    }

    Write-Host ""
    Write-Host "BUILD OK · version $Version" -ForegroundColor Green
    Write-Host "  portable : $Zip"
    if ($Setup) { Write-Host "  installer: $Setup" }
    Write-Host "  log      : $LogFile"
}
finally {
    Stop-Transcript | Out-Null
}
