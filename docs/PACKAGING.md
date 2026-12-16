# Seclus Data 桌面安装包 · 构建手册

> 版本单一真相源：仓库根 `VERSION`（当前 `3.0.55`）。
> 本文件记录 2026-12-09 首次建立 V3 桌面安装包的做法、产物位置与已知限制。
> 范围：本文件只讲**打包/发布**；产品与站点见 `README.md`、`docs/PUBLIC_DEPLOY.md`。

---

## 0. 目录与角色

| 路径 | 作用 |
|---|---|
| `VERSION` | 版本号（Windows 安装包、macOS `CFBundleShortVersionString`、CI 全读它） |
| `desktop/main.py` | 桌面启动器（单实例、pywebview 窗口、用户数据目录、`--serve-only`/`--diagnose`） |
| `desktop/worker_entry.py` | 打包版 worker console 入口（`--daemon` / `--watchdog` / `--once`） |
| `desktop/app.spec` | PyInstaller 配置（Windows onedir + macOS `.app`） |
| `desktop/requirements-desktop.txt` | 打包运行时依赖（许可干净集） |
| `desktop/build_win.ps1` | Windows 一键构建（绿色版 + Inno 安装包 + 自检） |
| `desktop/installer.iss` | Inno Setup 7 安装包脚本 |
| `desktop/build_mac.sh` | 真 Mac 上的手工构建（无 GitHub 时用） |
| `.github/workflows/build-macos.yml` | GitHub Actions 双架构 DMG（arm64 + x64） |
| `desktop/smoke_check.py` | 构建后冒烟 + E2E（上传→检测→导出） |
| `out/desktop/` | 构建日志、绿色版 ZIP（gitignored） |
| `dist_installer/` | 安装包与 SHA256 清单（gitignored） |

---

## 1. 产物与命名

| 平台 | 产物 | 命名 |
|---|---|---|
| Windows 安装包 | Inno Setup exe | `dist_installer/Seclus_Data_Setup_<ver>_x64.exe` |
| Windows 绿色版 | zip | `out/desktop/Seclus_Data-<ver>-win64-portable.zip` |
| Windows onedir | 目录 | `dist/Seclus_Data/`（`Seclus_Data.exe` + `Seclus_Data_Worker.exe`） |
| macOS arm64 | DMG | `Seclus_Data-<ver>-arm64.dmg`（CI artifact `macos-arm64`） |
| macOS x64 | DMG | `Seclus_Data-<ver>-x64.dmg`（CI artifact `macos-x64`） |
| 校验 | txt | `SHA256SUMS-<ver>.txt` / `SHA256SUMS-macos-<arch>.txt` |

安装落位（Windows）：`%LOCALAPPDATA%\Programs\Seclus_Data`；用户数据：
`%LOCALAPPDATA%\Seclus_Data\data`（卸载保留）。
macOS 用户数据：`~/Library/Application Support/Seclus_Data/data`。

---

## 2. 构建前的事实（本次确认）

1. **Windows 可以在本机构建**；**macOS 不能在 Windows 上出包**（PyInstaller 不跨平台，
   DMG 还要 `codesign` + `hdiutil`）→ 走 GitHub Actions。
2. **V3 不需要 PyMuPDF/AGPL，也不带 PyTorch 运行时**：PDF 用 pikepdf/pypdf/pypdfium2，
   OCR 用 rapidocr + onnxruntime；印章 YOLOS / 签名 RF-DETR 已 1:1 导出为 ONNX，
   运行时走包内 onnxruntime（`engine/zy_v3/models/visual/*/model.onnx`）；人脸用 MediaPipe
   （+ OpenCV Haar 兜底）。`torch/transformers/rfdetr` 只是开发期导出工具，不进包。
3. **OCR 模型**：简体走 `rapidocr` wheel 内置 PP-OCRv6；繁体模型
   `engine/zy_v3/models/ocr/chinese_cht`（LFS，约 11 MB）随包。`ppocrv5_server`
   两个大模型（165 MB）只有 `ZY_V3_OCR_PROFILE=v5` 才用，默认不进包（默认 v6）。
4. **frozen 模式三处适配**（已改）：
   - `app/server.py`：`ROOT` 取 `sys._MEIPASS`；新增 `create_server()`；
     `V3_DATA_DIR` 决定用户数据目录；`/api/health` 增加 `version/ocr/desktop`；
   - `app/daemon_pool.py`：打包版 spawn 同目录 `Seclus_Data_Worker --daemon`；
   - `app/worker.py` / `app/worker_daemon.py`：frozen 路径按 `_MEIPASS` 解析。
5. 桌面版默认 `ZY_V3_VISUAL_MODELS=1`（视觉模型随包，ONNX Runtime 后端），
   `ZY_V3_OCR_PROFILE=v6`，`ZY_V3_VERIFY_OCR_MAX_PAGES=12`、`ZY_V3_VISUAL_MAX_PAGES_LONG=2`
   与 `start.bat` 对齐；`--selftest-visual` 可自检视觉链路。

---

## 3. Windows：一条命令

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
powershell -NoProfile -ExecutionPolicy Bypass -File desktop\build_win.ps1
```

脚本 8 步（失败即停）：

1. 依赖检查 `desktop/check_deps.py`（缺则 pip 装 `desktop/requirements-desktop.txt`）；
2. 从 `desktop/assets/logo-source.png`（1024px，**深色卡 #101012**，由 `app/web/logo.svg`
   渲染而来）重生成 `desktop/assets/app.ico|icns|png`。
   注意：`app/web/assets/brand-final/logo-256.png` 是**浅米色**版本（给浅色页头用），
   **不能**拿来做应用/安装包图标，否则桌面和窗口图标会是米色。
3. `PyInstaller --clean --noconfirm desktop/app.spec`；
4. 布局断言：双 exe、web 文件数、`_backup_*`=0、规则包、繁体 OCR 模型；
5. **解压实跑自检**：`Seclus_Data.exe --serve-only` → `/api/health`（版本/OCR）
   → `desktop/smoke_check.py --e2e`（上传→检测→导出人类版）；
6. 绿色版 ZIP（有 7-Zip 用 7z，否则 Compress-Archive）；
7. Inno Setup 7 → `dist_installer\Seclus_Data_Setup_<ver>_x64.exe`；
8. SHA256 清单。

可选：`-SkipInstall`（跳过 pip）、`-SkipE2E`（跳过 E2E）、`-TestInstaller`（装→跑→卸
端到端；必须从 `%TEMP%` 跑安装包，工作区内直接跑会被 ACL 拦成 exit 1）。

日志：`out/desktop/build-win-<时间戳>.log`。

---

## 4. macOS：GitHub Actions

仓库：`https://github.com/dantetest/Dante_DSH_Seclus_Data`（public，默认分支 `main`）。

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
git push github HEAD:refs/heads/main        # 首次推送（含 LFS 模型）
```

触发（workflow 只在手动 dispatch / 打 tag 时跑）：GitHub → Actions →
`build-desktop-macos` → Run workflow（branch `main`）；或打 `v*` tag 自动挂 Release。

也可用 API（`gh` 未安装时）：

```powershell
$tok = "<GitHub token，Windows 凭据管理器 git:https://github.com>"
$h = @{ Authorization = "token $tok"; Accept = "application/vnd.github+json" }
Invoke-RestMethod -Method Post `
  -Uri "https://api.github.com/repos/dantetest/Dante_DSH_Seclus_Data/actions/workflows/build-macos.yml/dispatches" `
  -Headers $h -Body '{"ref":"main"}'
```

- `macos-15` = arm64；`macos-15-intel` = x64（2026-10 runner 口径；标签变了按报错换）。
- 模型：`checkout` 时 `lfs: false`，只 `git lfs pull` OCR `chinese_cht` 与视觉 ONNX
  （`engine/zy_v3/models/visual/**/*.onnx`），省 LFS 带宽。
- 每个 job：pip（`--only-binary`）→ PyInstaller → **签名 App**（有 `MACOS_CERT_P12_BASE64`
  → Developer ID Application + hardened runtime + 时间戳；无 → ad-hoc）→ `--serve-only` 冒烟 +
  E2E → 视觉/MCP 自检 → `hdiutil` 打 DMG（staging：`Seclus Data.app` + `Applications` 快捷方式 +
  `How to open on macOS.txt`，`Resource busy` 重试 3 次）→ 有证书则 `notarytool` 公证 + `stapler`
  + `spctl` → **挂载 DMG 验收**（快捷方式/说明/Info.plist 版本/从挂载卷启动健康检查）→
  `upload-artifact`。
- **首次打开（ad-hoc 时）**：用户按 DMG 内 `How to open on macOS.txt` 或下载页 `#mac-first-open`：
  macOS 15 Sequoia →「系统设置 → 隐私与安全性 → 仍要打开」；macOS 13/14 可右键 →「打开」；
  兜底 `xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"`。
- 详细原因、客户回复模板、Apple 签名/公证办理见 `docs/ops/macos-gatekeeper-notarization.md`
  与 `docs/ops/macos-signing-setup.md`。

真 Mac 手工构建：`bash desktop/build_mac.sh`（产物同命名，`<arch>` 取本机；同样生成
Applications 快捷方式 + `How to open on macOS.txt`；设置 `MACOS_SIGN_IDENTITY` 可启用本地
Developer ID 签名，公证仍走 CI）。

---

## 5. 发布前检查（每次）

- [ ] `VERSION` 与发布说明/下载页/`updates/latest.json` 一致（当前 3.1.3）；`app/server.py` 不再硬编码 `/dl/*` 文件名；
- [ ] Windows：安装包 E2E 通过（装→启动→`/api/health`→卸载 0 残留）；
- [ ] macOS：双 DMG 的 SHA256 与 `SHA256SUMS-macos.txt` 一致；挂载后顶层含
      `Seclus Data.app`、`Applications` 快捷方式、`How to open on macOS.txt`；`Info.plist` 版本一致；
- [ ] 更新目录：`updates/latest.json` + 4 个包**同目录**；`updates/` 在 `.gitignore` 中、`git ls-files updates` 为空；
      `app/web/updates/latest.json` 不存在（见 §15）；
- [ ] 上传到站点 `/srv/seclus/V3_APP/updates/`（**先 4 包、后 latest.json**）后，
      `/updates/<4 个文件名>` 与旧 `/dl/installer|portable|mac-arm64|mac-x64` 别名均 206/200，
      且下载页声明的文件名/体积/SHA 与实际一致；
- [ ] 更新清单：`python scripts\make_latest.py --artifacts-dir <交付目录> --copy-to <交付目录>` 生成
      `<交付目录>/latest.json`（默认同时写 `updates/latest.json`，不进 git）；
      `python scripts\check_latest.py --manifest <交付目录>\latest.json --artifacts-dir <交付目录>` PASS；
      `/updates/latest.json` 线上可访问且 `no-store`；
- [ ] 更新自检：`python desktop\update_selftest.py <app>`（macOS CI 已自动跑）+ 上一版客户端点「检查更新」实测；
- [ ] `python scripts/site_dates.py --check` PASS；`python -m pytest -q tests` PASS；
- [ ] 发布说明写清：Windows 未代码签名、macOS 是否 ad-hoc/已公证、是否含 v5 OCR 模型；
- [ ] macOS 首次打开指引三处齐全：DMG 内 `How to open on macOS.txt`、下载页 `#mac-first-open`、
      FAQ Q11（+ JSON-LD）；自动更新说明见 FAQ Q12 / `docs/ops/auto-update.md`。

## 6. 已知限制

1. **Windows 未代码签名**：SmartScreen「未知发布者」；正式分发前买 OV/EV 证书。
2. **macOS 当前 ad-hoc 签名、未公证**（除非已配置 Apple Secrets）：首次打开会被 Gatekeeper 拦截；
   按 DMG 内说明 / 下载页 / FAQ Q11 放行一次（macOS 15：系统设置 → 隐私与安全性 → 仍要打开；
   兜底 `xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"`）。根治见
   `docs/ops/macos-signing-setup.md`。
3. **ppocrv5_server 大模型不进包**：`ZY_V3_OCR_PROFILE=v5` 在包内会回退 v6（默认 v6 不受影响）。
4. 首启需解包/写用户目录/预热 OCR 与视觉模型，冷启动约 5–10 秒。
5. 包内 `app/web` 已剔除 `_backup_*` 与 `downloads/`（旧安装包），但营销页仍在（桌面窗口默认开 `/app/`）。
6. 客户机缺 WebView2 运行时：主程序自动回退默认浏览器打开工作台（生产包同策略）。

---

## 7. 2026-12-09 首次构建结果（v3.0.55）

### 7.1 Windows（本机，Windows 10 x64）

| 产物 | 大小 | SHA-256 |
|---|---|---|
| `dist_installer/Seclus_Data_Setup_3.0.55_x64.exe` | 186.99 MB | `FF0A4D861CDF61B3D9AA79AE321B417671E4C195AE272A372E720B7F1FCE10B2` |
| `out/desktop/Seclus_Data-3.0.55-win64-portable.zip` | 219.47 MB | `8B1757AE47CA8D3AD3844672035988A20454E710FEFC01A9EA5A3A07D245B49E` |

- onedir：399.9 MB / 1828 文件；web 177 文件、`_backup_`=0、`downloads`=0；规则 14 文件；繁体 OCR 模型在包内。
- 绿色版 ZIP：2150 条目，双 exe、`_internal/app/web/index.html`、13 个 YAML + 机构词典、cht 模型齐全。
- 无头自检（dist 内 exe `--serve-only`）：`/api/health` → `version=3.0.55 / ocr=true / net=blocked`；
  E2E：上传→建 job→`stage=ready`，检出 PERSON/ORG/CN_PHONE/EMAIL 4 个实体；导出人类版 `residual=0`。
- 安装包 E2E（安装包复制到 `%TEMP%` 执行）：安装 exit 0、落地 1831 文件 / 404.6 MB、
  已安装程序 `/api/health` OK + `smoke_check` exit 0、静默卸载 exit 0、**0 残留**。
- 安装包未签名：SmartScreen 会显示「未知发布者」。

### 7.2 macOS（GitHub Actions run `48326131853`，双 job 均 success）

| 产物 | 大小 | SHA-256 |
|---|---|---|
| `Seclus_Data-3.0.55-arm64.dmg` | 196.58 MB | `5148ba8963a7bc88f90cb7067c66eef092e8cb0578a1f05702fab5342a5d71da` |
| `Seclus_Data-3.0.55-x64.dmg` | 218.64 MB | `df8c43fa7524fb143d1e33f5bef8f31b145b014ee23f72301550ac515a167b5b` |

- runners：`macos-15`（arm64）/ `macos-15-intel`（x64）；LFS 只拉 `chinese_cht`（约 11 MB）。
- CI 内每架构都跑了 `--serve-only` 冒烟 + E2E：`health.version=3.0.55 / ocr=true`，
  上传→检测→导出通过（E2E 时 `V3_PAYWALL=0`）。
- ad-hoc 签名、未公证。DMG 已下载到 `out/desktop/macos-3.0.55/`，SHA-256 与 CI 清单一致，
  UDIF 尾部 `koly` 校验通过。

### 7.3 本次踩坑（下次直接照做）

1. `--only-binary=:all:` 会被 **extract-msg → red-black-tree-mod**、**pywebview → proxy_tools**
   两个「仅 sdist 的纯 Python 包」卡死 → 二进制依赖与这两个包分开装（已写进 workflow / build_mac.sh）。
2. GitHub Actions **artifact 下载**会 302 到 Azure blob；把 `Authorization` 头带到重定向会 403
   → 用 `requests`（跨域重定向自动去掉 Authorization）或自定义 redirect handler。
3. macOS CI 里 smoke 的环境变量要 `export` 给**被测 app 进程**（否则 paywall=1 → E2E 402），
   不能只写在 `python smoke_check.py` 前。
4. 本机 DSH 沙箱下，**工作区内新建的 exe 只能写工作区路径**（写 `%TEMP%` 会 WinError 5）
   → build 自检 probe 目录用 `out\desktop\_probe`；安装包 E2E 先把 setup 复制到 `%TEMP%` 再执行。
5. Windows PowerShell 5.1 读 **无 BOM 的 UTF-8 非 ASCII** 脚本会解析失败
   → `build_win.ps1` / `installer.iss` 保持纯 ASCII（本文件已注明）。
6. `.app` 内的双架构 exe 位置：`Contents/MacOS/Seclus_Data` 与 `Seclus_Data_Worker`；
   `sys._MEIPASS` 指向 `Contents/Frameworks`。
7. **窗口里出现「裸 HTML」不是打包问题，是路由问题**：`app/web/index.html` 用相对路径
   引用 `style.css` / `app.js` / `assets/...`；工作台若在 `/app/` 下打开，这些子资源全部
   404 → 窗口里只有无样式 HTML（巨大下载箭头）。已在 `app/server.py` 修复：
   `V3_DESKTOP=1` 时 `/` 直接服务工作台，且 `/app/...`、`/console/...` 前缀会剥掉。
   桌面壳现在打开 `http://127.0.0.1:<port>/`。
8. **WebView2 失败可能表现为「空白窗口」而不是抛异常**：pywebview 异步初始化失败时
   窗口已创建但内容空白。桌面壳加了 `V3_WEBVIEW_LOAD_TIMEOUT`（默认 35s）看门狗：
   超时未 `loaded` 就销毁窗口并回退系统浏览器，同时把过程写进
   `<data>/logs/webview.log`。排障时可先跑 `Seclus_Data.exe --selftest-webview`。

### 7.4 窗口化验证（2026-12-10，人工点开 + 截图）

| 平台 | 做法 | 结果 |
|---|---|---|
| Windows | 把 `dist/Seclus_Data` 复制到 `%TEMP%`（脱离 DSH 工作区沙箱）后直接启动 GUI；`EnumWindows` 找 `Seclus Data` 窗口，`CopyFromScreen` + `PrintWindow` 截图 | ✅ 窗口标题 `Seclus Data`，WebView2 `loaded` 事件触发，**完整渲染工作台 UI**（暗色工作台、拖拽上传区、文档语言、证件脱敏选项）；对运行中的打包版跑 `smoke_check --e2e` 全 PASS；重启后安装包 E2E 仍 OK |
| Windows（排障留档） | 在工作区内直接启动未安装的 onedir → pythonnet/WebView2 被沙箱令牌影响；用计划任务启动 → 窗口被最小化、WebView2 初始化中止 | 已用 `--selftest-webview` + `webview.log` 定位；产品在正常双击场景不受影响，且失败时会回退浏览器 |
| macOS | CI 里新增「GUI 窗口截图」步骤（`desktop/macos_window_id.py` 取 CGWindow ID → `screencapture -x -l`，best-effort artifact `gui-screenshot-macos-*`） | ✅ 双架构都截到完整 `.app` 窗口（run `48457457406`，`macos-15` / `macos-15-intel`） |

截图留档：`V3_APP/out/desktop/gui/win-gui-window.png`（Windows 打包版窗口）、
`out/desktop/gui/dev-window.png`（源码模式窗口）、
`out/desktop/macos-final/gui-macos-*-window.png`（macOS 双架构 .app 窗口）；
交付目录 `V3_安装包_2026-12-09/截图_*.png` 同名中文文件。

---

## 8. 界面语言跟随系统（v3.0.56 起）

**规则**（`desktop/main.py` 的 `_system_ui_language()` / `_workbench_url()`）：

| 系统 UI 语言 | 桌面窗口打开 |
|---|---|
| 英文（Windows LANG_ENGLISH / macOS `AppleLanguages[0]=en*` / Linux `LANG=en*`） | `http://127.0.0.1:<port>/en/app/`（英文工作台） |
| 中文（zh / zh-Hant） | `http://127.0.0.1:<port>/`（中文工作台） |
| 其它语言 | 中文工作台（当前只发行中/英两套 UI） |

- **文档语言**（OCR/规则/检测 locale）独立于界面语言：默认仍按
  `navigator.language` 推断（`en*`→English，`zh-TW/HK`→繁中，其它→简体），
  用户手动改过会记在 `localStorage.v3.docLocale`。所以「英文系统 + 英文界面」的文档语言
  默认也是 English；「中文系统但手动切英文界面」的文档语言仍是简体/繁体。
- 英文工作台 = 同一个 `app.js` + `console-en.js` 翻译层（`/en/app/index.html`，
  资源都是绝对路径）；页面右上「中文」切回 `/`（中文工作台），中文工作台「EN」切到 `/en/app/`。
- 覆盖/排障：`Seclus_Data.exe --ui-lang en|zh`，或环境变量 `V3_UI_LANG=en|zh`
  （优先级最高；`--serve-only` 模式不受影响）。
- 验证：`desktop.log` 会记录 `ui_lang=...` 与实际打开 URL；`--diagnose` 输出里也有
  `ui_lang` / `workbench` 两行。

---

## 9. v3.0.56 构建结果（2026-12-10，界面语言跟随系统）

| 产物 | 大小 | SHA-256 |
|---|---|---|
| `Seclus_Data_Setup_3.0.56_x64.exe` | 186.99 MB | `0940B167FF4B15353C04A18EB430D4C8B55D02F7DD65CEEC5B743D9CD3417800` |
| `Seclus_Data-3.0.56-win64-portable.zip` | 219.47 MB | `932607A90C912027A887F6A1632A1AEFFE4D6B8FC301FFF0C27E0F08AD4D995E` |
| `Seclus_Data-3.0.56-arm64.dmg` | 196.15 MB | `72e35a027863fa6bbdc0cb73300780568283f4021c111863ff36883d473bbe34` |
| `Seclus_Data-3.0.56-x64.dmg` | 218.04 MB | `6e9727206b888c6813f41cce34be50641d2c6399cd1b168540b699af9bf256ea` |

- macOS CI run `48463734511` 双 job success；arm64 GUI 截图自动显示**英文工作台**
  （runner 系统 en-US），Windows 冻结包在 zh-CN 下默认中文、`V3_UI_LANG=en` 下英文。
- Windows 安装包 E2E（v3.0.56）通过：1831 文件 / 404.6 MB / health+smoke OK / 卸载 0 残留。
- x64 这次 GUI 截图被 macOS「本地网络」权限弹窗挡住（窗口未创建完成），CI 截图步骤已加
  「等窗口最多 90s」重试；下次构建补齐。

---

## 10. v3.0.57 图标修复（2026-12-10）

**问题**：桌面安装包/应用图标是米色，品牌应为黑色卡。

**根因**：`make_icons.py` 之前从 `app/web/assets/brand-final/logo-256.png` 生成图标，
那是浅色页头用的米色版本；工作台顶栏实际用深色卡 `app/web/logo.svg`（`#101012`）。

**修复**：

1. headless Edge（Playwright）把 `app/web/logo.svg` 渲染成 1024×1024 透明 PNG →
   `desktop/assets/logo-source.png`（中心 `#101012`，圆角外透明）；
2. `make_icons.py` 改为从该源生成 `app.ico`（16–256）/`app.icns`/`app.png`，
   并校验源中心必须是深色卡；源缺失时可用 Edge 自动重渲染；
3. `VERSION` 3.0.56 → 3.0.57；重打四个包。

**结果**：

| 产物 | SHA-256 |
|---|---|
| `Seclus_Data_Setup_3.0.57_x64.exe`（187.04 MB） | `8FE6BC30CBAD9013CE46297F323FB5A47B95B498DA4CA3DF3896384A4DB17623` |
| `Seclus_Data-3.0.57-win64-portable.zip`（219.49 MB） | `AE6BF55B065C41CC63CB8F597F83BA44F64C9D0D68707C755E1DE7F521D544A0` |
| `Seclus_Data-3.0.57-arm64.dmg`（196.61 MB） | `f6f914c4f4713af6b906c9ea486e60ce47adfbfa7dc78629ebd71ceda72681b0` |
| `Seclus_Data-3.0.57-x64.dmg`（217.81 MB） | `649ed18ee13a42569d84692b2c9a81e3ce126fc86edb523b4a2588e6d023f286` |

- 从**新安装包/新 exe 提取图标**核对：32px/256px 均为黑色卡；macOS x64 截图的 Dock 里也是黑色图标。
- Windows 安装包 E2E（v3.0.57）通过；macOS CI `48467739113` 双 job success。
- 提醒：若把新旧 exe **同名同路径**替换，Windows 资源管理器可能仍显示旧图标缓存；
  本次改了版本号/文件名，正常不会命中缓存。

---

## 11. v3.1.0 全功能包（2026-12-10）

此前 v3.0.x 的安装包为了体积把「PyTorch 视觉模型 + MediaPipe」裁掉了（印章/签名模型检测、
MediaPipe 人脸不可用），v3.1.0 起**安装包附带完整视觉链路**，且不再需要 PyTorch：

| 能力 | v3.0.x | v3.1.0 |
|---|---|---|
| 印章检测（Ooredoo YOLOS） | ❌（只有 CV 红章规则） | ✅ **ONNX Runtime 模型** |
| 签名检测（LegalDocuMan RF-DETR） | ❌（只有墨迹启发式） | ✅ **ONNX Runtime 模型** |
| 人脸（MediaPipe） | ❌（OpenCV Haar 兜底） | ✅ MediaPipe + Haar 兜底 |
| MCP stdio（Claude Desktop/Cursor/DSH） | ❌（只有 HTTP `/mcp`） | ✅ 随包 `Seclus_Data_MCP.exe` |
| 其它（OCR/格式/还原/审计/授权/3D/HTTP MCP） | ✅ | ✅ 不变 |

**做法**：两个 Apache-2.0 权重 1:1 导出 ONNX（`desktop/tools/export_visual_onnx.py`），
运行时用包内已有的 `onnxruntime`；Python 侧 pre/post 完全复刻 YolosImageProcessor 与
RF-DETR `predict()`（`engine/zy_v3/visual_models.py`），parity 验证框/分数与 PyTorch 一致。
PyTorch/transformers/rfdetr 只作为**开发期导出工具**，不进安装包（excludes 显式排除）。

- 桌面启动器默认 `ZY_V3_VISUAL_MODELS=1`（模型随包）；`--selftest-visual` 可自检。
- 视觉结果仍只进「待确认」，不自动承诺零漏检。
- 依赖钉版：`numpy<2`、`opencv-*<4.12`、`tifffile<2026`、`protobuf<5`（与 mediapipe 0.10.x 对齐）。
- 包体：onedir ~761 MB；Windows 安装包 452.6 MB / 绿色版 501.0 MB；
  macOS DMG 见 CI artifact（含同样的模型）。
- 未随包：`ppocrv5_server` 大 OCR 模型（165 MB）——默认 OCR profile 仍是 PP-OCRv6（rapidocr 内置），
  `ZY_V3_OCR_PROFILE=v5` 会回退 v6；如需 v5 可后续做成可选模型包。

验证（Windows 冻结包）：
- `Seclus_Data.exe --selftest-visual` → `{"ok":true,"backend":"onnxruntime","stamps":1,
  "mediapipe":true,...}`；
- MCP：`Seclus_Data_MCP.exe` stdio 握手 + 5 tools + `v3_detect_file` 返回实体；
- 合同 PDF E2E：8 实体（PERSON/ORG/ID_NUMBER/CN_PHONE）+ **2 个视觉待确认**（印章/签名模型命中）。

---

## 12. v3.1.1：打包完整性验证（dev vs 冻结包 25 项 0 差异）

v3.1.0 交付后按要求回答“客户机器上能不能像开发机一样用”。方法：同一批夹具、同一套 HTTP API，
分别打 **源码 dev（完全复刻 start.bat 环境）** 与 **冻结安装包（`--serve-only`，全新空数据目录）**，
逐项比对任务阶段/实体数/类型/OCR/页数/视觉待确认/预览渲染/导出字节/AI 还原/审计/MCP。

覆盖 25 项：文本/扫描/旋转/繁体 PDF、DOCX、XLSX、PPTX×2、TXT×2、CSV、MD、PNG、TIF、正射 TIF、
EML、二维码、合同（印章+签名视觉模型）、45 页长 PDF、OBJ/PLY/STL/GLB；以及首启付费门禁/试用、
非法授权、重复试用、框选/accept/reject/重导出、MCP HTTP + stdio。结果：**25/25 一致，0 功能差异**。

验证中发现并修复：

1. **AI 版文件下载接口忽略 `mode`**（真实功能缺陷）：`GET /api/jobs/{id}/file?mode=ai` 之前始终返回
   涂黑版，导致工作台“AI 版下载”拿到 █ 文件、回件还原 mapping 命中 0（本地/冻结包都中招）。
   修复为 `mode=ai` 时返回 `exports/{job}_ai.{ext}`。修复后：AI 版 108B 替身文本、回件还原 hits=1、
   还原结果 sha 与 dev 完全一致。
2. **桌面启动器默认值与 start.bat 不一致**：补齐 `ZY_V3_VERIFY_OCR_MAX_PAGES=12`、
   `ZY_V3_VISUAL_MAX_PAGES_LONG=2`；否则客户机长文档会走引擎默认 40/6 页，与本地行为不同。

其它检查：静默安装→启动→smoke→卸载（2418 文件/766 MB，残留 0）、窗口模式 WebView2 正常渲染
（中文工作台截图）、全程离线、首次试用流程与本地一致。已知非阻塞差异：PDF/DOCX/XLSX 涂黑导出
因创建时间戳导致 sha 不同（大小一致）；`ppocrv5_server` 大模型仍未随包（默认 v6 与本地一致）；
MSG 无夹具未做端到端对比（代码与 extract_msg 已随包）。

---

## 13. v3.1.2：macOS 首次打开体验修复（2026-12-14）

**触发**：客户下载 macOS 版双击出现「未打开 / Apple 无法验证开发者」（生产同名问题，见
`session-old` 2026-12-14 报告）。根因是 macOS Gatekeeper 对未公证应用的默认拦截，不是包损坏；
macOS 15 Sequoia 起右键「打开」不再直接绕过。V3 海外版同步整改（详见
`docs/ops/macos-gatekeeper-notarization.md`、`docs/ops/macos-signing-setup.md`）。

**改动**：
- DMG staging：`Seclus Data.app` + `Applications` 快捷方式 + `How to open on macOS.txt`
  （英/中：Sequoia 系统设置 → 隐私与安全性 → 仍要打开、13/14 右键、`xattr` 兜底、芯片选择、
  数据目录、试用指引）；`hdiutil` Resource busy 重试 3 次；上传前挂载 DMG 验收（快捷方式/说明/
  Info.plist 版本/从挂载卷启动 health）。
- CI 签名/公证预留：配置 `MACOS_CERT_P12_BASE64` 等 7 个 Secrets → Developer ID Application
  签名（嵌套 3 个 exe + `--deep --options runtime --timestamp`）→ `notarytool submit --wait` →
  `stapler staple/validate` → `spctl` 验证；未配置 → 自动回退 ad-hoc。
- `desktop/build_mac.sh`：同步 DMG 布局；支持 `MACOS_SIGN_IDENTITY` 本地签名。
- 站点：`/en/download`、`/download` 新增 `#mac-first-open` 说明；中文下载页改为静态直链
  （不再依赖不存在的 `/updates/latest.json`，无 JS 也能下载）；`/en/faq`、`/faq` 新增 Q11
  （+ EN FAQPage JSON-LD，数量 10→11）；`/en/docs`、`/docs` 安装章节加 macOS 首次打开说明；
  changelog 重写当前版本为 3.1.2；全站版本号/日期（2026-12-14）/平台（Windows + macOS）与
  `operatingSystem` 元数据同步；下载页 4 个包哈希/体积更新。
- 版本：Windows + macOS 统一 **3.1.2**（功能同 3.1.1）。

**产物（v3.1.2）**：

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `Seclus_Data_Setup_3.1.2_x64.exe` | 452.6 MB | `7989F1A25EFE90E13FB2E1332A59C1C5F6160C651CF626F06E1CD1506D938C39` |
| `Seclus_Data-3.1.2-win64-portable.zip` | 500.9 MB | `4B17A3C1107AF9C8A90BF63E01284E4821EB2A48FE22DC559CE589BFDFEF0B7D` |
| `Seclus_Data-3.1.2-arm64.dmg` | 471.6 MB | `721AEF2AB08EBE6C03491198A9DE4B95DF1F0E52583BC849CE4C81187BCF13FE` |
| `Seclus_Data-3.1.2-x64.dmg` | 523.6 MB | `87933D3BE71054FA85D08946B8C83574D8D9F7ADBF2256300B4F79DEDC4F9FBC` |

**验证**：
- Windows 本机构建：PyInstaller + smoke/E2E + Inno + SHA256 全部 PASS（安装包 452.6 MB）；
- macOS CI run `49308100686`（commit `7680f7c`）双架构 **success**：
  签名→冒烟/E2E→视觉+MCP 自检→DMG 打包→**挂载 DMG 验收**（`Applications` 快捷方式 =
  `/Applications`、`How to open on macOS.txt` 2755B、Info.plist `3.1.2`、挂载卷启动 health
  `3.1.2`）全部通过；DMG 本地复核 SHA 与 CI 清单一致；7z 复核 DMG 顶层含
  `Seclus Data.app`、`Applications`、`How to open on macOS.txt`。
- 站点：`scripts/site_dates.py --check` PASS（SITE_DATE 2026-12-14，普通页 49/法务页 10/sitemap 36）；
  `pytest -q tests` 21 passed；两份下载页哈希/体积/说明文案已对齐产物。
- 首轮 CI（`49305693262`）在挂载验收失败：`/api/health` 是带空格的 `"version": "3.1.2"`，
  grep 用了紧凑模式；已改为容错匹配并加 120s 等待 + 失败日志（`7680f7c`）后通过。

**状态 / 待办**：
- 当前仍为 **ad-hoc 签名**（未配 Apple Secrets）；Gatekeeper 提示仍在，但 DMG 内说明 +
  下载页 + FAQ + docs 四层指引已就绪。
- Apple Developer ID 签名 + 公证：CI 已就绪；按 `docs/ops/macos-signing-setup.md` 注册
  Apple Developer Program（¥688/年）并配置 7 个 Secrets 后即可出「双击即开」公证版
  （建议下一版 3.1.3）。
- **站点未部署**：`seclus.blctek.com` 当前线上仍是旧版（v1.5.5）；需按 `docs/PUBLIC_DEPLOY.md`
  同步 `/srv/seclus/V3_APP/` 并把 4 个 3.1.2 包放进 `/srv/seclus/V3_APP/dl/`，重启 `seclus-v3` 后生效。

---

## 14. v3.1.3：自动更新打通（latest.json，2026-12-14）

**触发**：用户指出「没有 latest.json」，要求补自动更新。核查发现：
- 工作台 `app.js` 的更新弹窗是 production 契约（`phase/available/asset/manual/...`），但 V3
  `app/server.py` 仍是旧桩：`/api/update/check` 把 current 写死 `3.0.0`、`/api/update/status` 返回
  `{"state":"idle"}`，且没有 `/updates/latest.json` → 点「检查更新」实际不可用。
- 旧离线签名清单 `update_manifest.json`（`V3U.*`）与 `license/issue_update.py` 保留，但只适用于
  `V3_APP.zip` 离线更新，不是在线自动更新。

**改动**：
- `app/updater.py`（新）：拉取 `V3_UPDATE_URL`（默认 `https://seclus.blctek.com/updates/latest.json`）→
  版本比较 → 按平台/架构选资产（Windows portable 自动；installer / macOS arm64/x64 DMG 手动）→
  平台隔离交叉校验（Windows 拒 dmg、macOS 拒 exe/zip、macOS 拒错架构）→ 后台下载（进度）→
  大小 + SHA-256 校验 → Windows 自替换 helper（等主进程退出、停同目录 Worker/MCP、robocopy 覆盖、
  重启、失败回滚重启旧版）→ 状态机；`V3_UPDATE_DISABLED` 可关。
- `app/server.py`：`/api/update/{status,check,download,install}` 接到 `UpdateManager`；保留旧
  `/api/update/manifest`、GET `/api/update/download` 兼容；`/updates/latest.json` 由静态路由提供并设
  `Cache-Control: no-store`。
- `app/web/updates/latest.json`（新）：v3.1.3 清单（4 资产、体积、SHA-256、相对 URL `/dl/*`）；
  `scripts/make_latest.py` 生成、`scripts/check_latest.py` 校验（清单 + 产物 + 两份下载页静态兜底）。
- 下载页（EN/ZH）：静态兜底不变，新增 `data-dl-*` 钩子与 `/updates/latest.json` 渐进增强
  （JS 失败/被禁用时仍可下载）。
- 站点：FAQ 新增 **Q12**（自动更新；EN FAQPage JSON-LD 同步，11→12）；`/en/docs`、`/docs` 加
  AUTO-UPDATE callout；changelog 当前版本 3.1.3 + 3.1.2 历史行；全站 3.1.3、`/dl/*` 映射 3.1.3。
- CI：`desktop/update_selftest.py` 步骤（真实 app + 本地 latest.json：平台隔离、跨平台拒绝、
  macOS 手动 DMG 路径、no_update、status 契约）。
- 文档：`docs/ops/auto-update.md`、README、PUBLIC_DEPLOY；测试 `tests/test_updater.py`（11）+
  `tests/test_latest.py`（6）。
- 版本：**3.1.3**（Windows + macOS；功能同 3.1.2 + 自动更新）。

**产物（v3.1.3）**：

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `Seclus_Data_Setup_3.1.3_x64.exe` | 452.6 MB | `50C631C4F590016856C780049801AF498CE76840252CA0DCFB9AF684C7AF7135` |
| `Seclus_Data-3.1.3-win64-portable.zip` | 501.0 MB | `EFCBBD8BEC3EC8AF016C008C43E466511E13F808986C5B9F7105470DD7659EEF` |
| `Seclus_Data-3.1.3-arm64.dmg` | 471.8 MB | `871B0CC7B6AB9D3F1031034E0A8BA6A0A1C24A6679DBEF850CCD41F09E68EE1C` |
| `Seclus_Data-3.1.3-x64.dmg` | 523.9 MB | `F8B6926DEC24FD438CD8F8CFC213566D8EDF5B4E0010D8177116EE6FBA63D1E3` |

**验证**：
- 单元/回归：`pytest -q tests` **37 passed**（含 updater 11、latest 6、既有 20）；
  `scripts/check_latest.py --artifacts-dir <交付目录>` **PASS**（4 资产 + 产物 + 两页兜底）；
- 打包更新自检：Windows 本地 `update_selftest.py dist\Seclus_Data` **16/16 PASS**；
  macOS CI run `49317968536`（commit `6a5ae82`）双架构 success，`update_selftest` **arm64 12/12 /
  x64 12/12**（macos/arm64 → `macos_arm64` dmg manual；macos/x64 → `macos_x64` dmg manual；
  跨平台清单被拒；DMG 挂载验收 health=3.1.3）；
- **Windows 端到端自动更新 PASS**（`_e2e_update.py`）：把 3.1.3 打包版复制到临时目录、副本
  `_internal/VERSION` 改为 3.1.2 → 本地 latest.json 指向真实 3.1.3 portable zip →
  check(available 3.1.3 portable) → download（501 MB，进度 100%）→ SHA-256 通过 → install →
  helper 停进程/解压/robocopy/重启 → 新进程 `/api/health` = **3.1.3**；`update.log` 记录
  `extracting → files copied → restarted app → done`（约 27s）；`desktop.log` 记录
  3.1.2 → 3.1.3 启动；
- 站点本地公网模式：`/updates/latest.json` 200 + `no-store` + 4 资产；`POST /api/update/check`
  同版本 → `no_update`；`/dl/*` 4 个 206 且总大小与清单一致；9 个页面（下载/FAQ/docs/changelog
  中英）含 3.1.3、Q12/AUTO-UPDATE、`updates/latest.json` 与新哈希；
- DMG 复核：`Applications`（14B → `/Applications`）、`How to open on macOS.txt`（2755B）、
  `Info.plist` 3.1.3、`LSMinimumSystemVersion` 11.0、`_CodeSignature` 存在。

**使用注意**：
- **v3.1.2 及更早客户端没有新更新逻辑**：需手动安装一次 v3.1.3；之后 3.1.4+ 才可在应用内更新
  （Windows 绿色版）/ 弹窗下载 DMG（macOS）。
- 当前 macOS 仍为 ad-hoc（Gatekeeper 首次放行）；Apple 公证待 Secrets。
- 站点未部署：需把 `app/web`（含 `updates/latest.json`）+ `app/server.py` + 4 包（`/dl/`）同步到
  `/srv/seclus/V3_APP/` 并重启；上线后先用上一版客户端点「检查更新」实测一次。
- 包内 `app/web` 是构建快照（latest.json 在打包后才回填），线上以 `https://seclus.blctek.com/updates/latest.json` 为准。
- **部署目录已于 2026-12-15 解耦：`latest.json` 与 4 个包同放 `updates/`（不进 git），见 §15。**

---

## 15. 部署解耦：latest.json 与离线包同目录 `updates/`（2026-12-15，技术员反馈）

**反馈**：
- `app/web/updates/latest.json` 进了 git：服务器 `git pull` 后清单已是新版本，但新包还没上传 →
  下载页/自动更新指向不存在的文件 → **404**。
- `latest.json` 与离线包分处 `app/web/updates/` 和 `dl/` 两个目录，不符合国内版 `sd` 的
  「清单 + 包在同一 `/updates/` 目录」模型。

**修复**（与 `sd` 对齐；**二进制不变**，不发新包）：
- 删除 `app/web/updates/latest.json`（不再进 git）；`.gitignore` 增加 `/updates/`；
  `updates/` 目录存放 `latest.json` + 4 个包（交付目录 `V3_安装包_v3.1.3_2026-12-14/` 即其内容）。
- `app/server.py`：
  - `GET /updates/latest.json` → 实时读 `updates/latest.json`（`no-store`；不在 git）；
  - `GET /updates/<文件名>` → 只放行当前清单列出的 4 个资产（Range；与清单同目录）；
  - 旧 `/dl/installer|portable|mac-arm64|mac-x64` 保留为兼容别名：按清单解析到 `updates/` 同目录文件；
    无清单时退回旧 `dl/` 与按 `VERSION` 推导的文件名；
  - 移除 `DL_FILES` 硬编码 3.1.3 文件名，`git pull` 升 `VERSION` 不再影响下载映射。
- 清单/URL：`scripts/make_latest.py` 默认写 `updates/latest.json`；资产 URL 改为与包同目录的
  `/updates/<文件名>`；`scripts/check_latest.py` 强制校验 `/updates/<文件名>`、拒绝旧 `/dl/*` 清单与页面链接。
- 下载页（EN/ZH）：静态兜底链接改为 `/updates/<文件名>`（`href="/dl/` 清零）；JS 仍以线上
  `latest.json` 为准覆盖版本/文件名/体积/SHA/链接（git pull 后旧清单仍指向旧包 → 不 404）。
- 测试/文档：`test_latest.py` 新增「旧 `/dl/` 被拒」与「latest.json 不进 git/不在 app/web、`updates/` 被忽略」
  回归守卫；`test_updater.py` 示例 URL 改 `/updates/`；`docs/ops/auto-update.md`、`PUBLIC_DEPLOY.md`、
  README、交付目录 `部署清单_v3.1.3.md` 全部改为「先传包、后传 latest.json；`git pull` 安全」。

**部署顺序（新）**：
1. `git pull`（只更新代码/页面/文档；`updates/` 不受影响）；
2. 先传 4 个包到 `/srv/seclus/V3_APP/updates/`，最后传 `latest.json`；
3. `sudo systemctl restart seclus-v3`（仅改包/清单无需重启；服务按请求实时读清单）；
4. 验收：`/updates/latest.json` 200+`no-store`；`/updates/<4 文件>` 206；旧 `/dl/*` 别名 206；
   `/en/download`、`/download` 含 `/updates/<文件名>`（无 `/dl/` 链接）；`/api/update/check` 正常。

**验证（2026-12-15）**：
- `pytest -q tests` **38 passed**；`check_latest --manifest <交付目录>/latest.json --artifacts-dir <交付目录>` **PASS**；
- 本地公网模式（`_v313_verify_site.py`）全 PASS：`git ls-files updates` 为空、`updates/` 被忽略、
  `app/web/updates/latest.json` 不存在、`updates/` 同时含 latest.json + 4 包、`/updates/latest.json` 200+`no-store`、
  `/updates/<4 文件>` 206 且总大小匹配、`/updates/nope.bin`、`/updates/..%2FVERSION`、`/updates/latest.json.bak` 均 404、
  旧 `/dl/*` 4 别名 206、`POST /api/update/check` → `no_update`；
- **模拟“清单未发布/刚 git pull”**：移走 `updates/latest.json` → `/updates/latest.json` 404；当前 `VERSION`
  的 4 个包名仍可按 `updates/`→`dl/` 回退 206（静态兜底链接不 404）；其它/旧版本文件名 404；旧 `/dl/portable`
  仍 206；下载页仍 200；恢复清单后 `/updates/*` 恢复 200。
- 结论：`git pull` 不再改动清单/包；清单与包同一批上传，下载页与自动更新不会因 pull 而 404。


## 15. v3.1.4（2026-12-16）：Creem 付款自动解锁 + 英文授权页

**触发**：compliance 之后要「app 里点购买 → Creem 付款 → 回 app 自动解锁」；同时发现英文工作台
（`/en/app/`）的 Licence 指向展示页 `/en/license`，英文用户无法开始试用/导入授权。

**代码改动**
- `app/server.py`：`creem.json` 新增 `api_key`；`/api/checkout?product&machine&claim` 用 Creem API
  `POST /v1/checkouts` 创建 checkout，`metadata={claim,machine,product}`，`success_url=/en/order-complete`；
  新增 `GET /api/claim?token=`（CORS，pending/paid+licence/unknown）；webhook `checkout.completed` 读取
  `object.metadata` 后直接签发绑定该机器码的 Ed25519 授权并回写 claim；无参数 checkout 保持静态链接回退。
  桌面模式 `purchase_url` 默认 `https://seclus.blctek.com/en/purchase`；Creem API 调用带 User-Agent
  （默认 python-urllib 会被 Cloudflare 403）。
- `app/web/assets/purchase-v2.js`：带 `machine_code`+`claim` 时把 `data-checkout` 按钮改到带参 `/api/checkout`。
- `app/web/assets/functional/license.js`（页面实际加载的脚本，与根 `license.js` 同步）：点购买时生成 16 字节
  claim 并附到购买 URL，localStorage 记录 pending，每 3 秒轮询 `/api/claim`；paid 自动 `POST /api/license/import`
  并提示；中英双语（按 `<html lang>`）。原先只改了根 `license.js`，页面加载的是 `assets/functional/license.js`——已同步。
- 新增 `app/web/en/app/license.html`（英文可交互授权页，USD 149/499，无支付宝扫码入口）；
  `en/app/index.html` 的 3 处 Licence 链接改到 `/en/app/license`。
- 测试：`pytest -q tests` 38 passed；本地 API 创建 checkout 302 到 `www.creem.io/checkout/prod_…/ch_…`、
  模拟已付 webhook → `/api/claim` paid + 机器绑定授权、`/api/order` bound；无头 Chrome 验证 `/en/purchase`
  带参改写与 `/en/app/license` 英文渲染；Node 模拟授权页点击→pending→paid→自动导入。

**构建（Windows，2026-12-16，`build_win.ps1 -SkipInstall`）**
- VERSION 3.1.4；PyInstaller onedir + smoke/E2E + Inno 全部 PASS。
- `Seclus_Data_Setup_3.1.4_x64.exe` 452.6 MB，SHA-256 `22F4438D47E7F90E862A144EA2AFC0EA4AFFE473BE431B71A84B18A3BBAF0C90`
- `Seclus_Data-3.1.4-win64-portable.zip`，SHA-256 `22414D1CDF4F12E87E57CD1C803B88C07B57D7CC5A156B75AF5793D7C852F2CB`
- 站点仍是 3.1.3（版本号/页脚/下载页/`updates/latest.json` 未随本次改）：**尚未发布 3.1.4**，
  待实测通过后再统一升站点版本、更新下载页与清单（macOS DMG 需 GitHub Actions 构建）。
- 部署：服务器 `git pull` 至 `c144948`/`5b129cd` 并补 `creem.json` 的 `api_key`，重启 `seclus-v3`；
  新安装包给测试机。服务器配置包见 `V3_Creem预审_2026-12-09`。


### 15.1 v3.1.4 中文站对齐 + 重建（2026-12-16 下午，提交 `ef12144`）

**规则**：V3 以英文站为主；中文页与 SD 国内生产完全隔离（无 ¥ / 支付宝 / 国内发票与退款口径）。

**改动**
- 中文页价格统一为美元：年付 US$149（12 个月，不自动续费）/ 买断 US$499（永久，含 12 个月更新），1 台设备；
  涉及 `home.html`、`pricing.html`、`license.html`、`faq.html`、`for_geo/for_lawyers/for_medical.html`、
  `what_is_*.html`（5 个）、`support_matrix.html`、`demo.html`（JSON-LD Offer）。
- 中文 `purchase.html` 重做为中文版 Creem 购买页（复用 `assets/purchase-v2.js`，额度链接 `/api/checkout`、
  可带 `machine_code`+`claim`）；中文授权页去掉支付宝扫码按钮；授权页脚本对中文环境把购买 URL 指向 `/purchase`
  （英文 `/en/purchase`）。
- 中文站移除「7 天无理由退款 / 增值税发票」等国内口径：`pricing.html` FAQ 改为 all-sales-final + 法定救济；
  `privacy.html` / `eula.html` 是法务审阅稿（含占位/内部备注），改为跳转英文定稿（服务端 301 + 页面 meta refresh）。
- 删除未再引用的国内支付脚本 `pricing.js` / `purchase.js`（根与 `assets/functional/`），删除 web 下未跟踪的
  `_backup_*` 目录（这些备份目录在服务器上是可被访问的）。
- `en/license.html` 的「¥50/次」改为「support 安排（可能收费）」。
- 中文/英文 pricing 页的购买按钮改为绝对地址 `https://seclus.blctek.com/purchase` / `/en/purchase`（在桌面 app 的本地页面里点击也会去公网结账，而不是本地未配置的 /api/checkout）。
- 站点日期 `SITE_DATE` 升到 2026-12-16（`site_dates.py --set`）。

**验证**
- 本地公网模式：`/pricing` 出现 US$149/US$499、无「支付宝」；`/purchase` 中文购买页 + claim 参数改写（无头 Chrome）；
  `/privacy`、`/eula` → 301 `/en/privacy`、`/en/eula`；`/zh/` 首页 US$149。
- `pytest -q tests` **38 passed**（本机 `updates/latest.json` 为 3.1.3 旧清单，已改名为 `latest.3.1.3.json` 并保留，
  避免与 VERSION 3.1.4 冲突；正式 3.1.4 清单待 macOS 产物后生成）。
- 重建（2026-12-16 13:01–13:05，`-SkipInstall`）smoke/E2E + Inno 全部 PASS：
  - `Seclus_Data_Setup_3.1.4_x64.exe` 452.6 MB，SHA-256 `A6D4FE838B6760D98ADCDE45F334ACC8188D42558BFC846857595FEC44018C89`
  - `Seclus_Data-3.1.4-win64-portable.zip`，SHA-256 `425812CD271FBAF089717A28FB62614508F88CD888F78BB51B87D762A502E884`

**仍未发布**：站点版本号/页脚仍 v3.1.3；`download` 页静态兜底与 `updates/latest.json` 仍是 3.1.3；
macOS DMG 需 GitHub Actions。等实测通过后一起发 3.1.4。


### 15.2 折扣码支持（2026-12-16，提交 `5aeb163`）

- `creem.json` 可加 `"discount_code": "..."`（或环境变量 `V3_CREEM_DISCOUNT_CODE`）；`/api/checkout` 也可带 `?discount_code=...`。
- API 创建的 checkout（app 自动解锁流程）会把 `discount_code` 传给 Creem；若折扣码对当前产品无效（如仅限年付却买断），自动**去掉折扣重试**，不阻断购买。
- 无 machine/claim 的普通网页购买：把 `discount_code` 拼到静态 payment link 上（Creem 支持 `?discount_code=` 预填）。
- 购买页 `purchase-v2.js` 会把页面 URL 的 `discount_code` 参数透传到 `/api/checkout`。
- 测试用：折扣码 `SECLUSDATAANNUALLICENCE`（100% off，once，仅年付产品 `prod_252nxLgfi95cXw3pXzHPIu`）。
  仅测试时在服务器 `creem.json` 加 `discount_code`，测完务必删除；正式环境不要常驻。


### 15.3 服务器运行依赖（2026-12-16）

- 仓库根目录新增 **`requirements.txt`**（server / MCP / engine 运行时依赖，与 `desktop/requirements-desktop.txt` 同集合）。
- 服务器进程签发 Ed25519 授权需要 **`cryptography`**（`app/server.py` 里 `_issue_licence_key` / `_verify_license_key` 用到）。
  缺包会导致绑定接口报 `licence_issue_failed: ModuleNotFoundError`。
- 安装到服务实际用的 Python：`systemctl cat seclus-v3 | grep ExecStart` → apt 装 `python3-cryptography`，
  或 venv 里 `pip install cryptography`；然后重启。
- `/api/products` 顶层增加诊断：`api_configured` / `discount_configured` / `issuer_key_present` / `crypto_available`（提交 `c0b33ee`）。
- 另外：绑定成功会同步 claim 为 paid（app 可自动取授权）；自动流程 webhook 签发失败时返回 500 让 Creem 重试；
  已存在“已付无授权”的订单在重发 webhook 时可恢复（提交 `862a874`）。

## 16. v3.1.4 正式发布：Windows 隐藏后台命令框 + Creem 自动解锁真实回归修复（2026-12-16）

**触发（技术员/用户反馈，2026-12-16 14:21）**
1. 安装 3.1.4 本地测试包启动后，出现**两个 `Seclus_Data_Worker.exe` 黑色命令框**一直显示，用户不敢关。
2. 12-16 13:50 的**真实支付测试 #2 已付款成功**，但授权没有自动解锁，仍要手动复制机器码/绑定。

**根因**
1. 后台 worker 是 console 程序（daemon 通过 stdin/stdout 管交换 JSON），但 `daemon_pool.py` 启动
   2 个 `--daemon`、`server.py` watchdog `subprocess.run`、`watchdog_run.py` 子进程都没带
   `CREATE_NO_WINDOW`；从 GUI 父进程启动 console 子进程时每个都会新建一个黑色控制台窗口。
2. 真实 `checkout.completed` 投递**没有携带 `metadata`**（Creem API 的 checkout 上 metadata 完整、
   `request_id` = claim；线上订单 `ch_7KPWXvdSlkUu4UuPnUp7V1` 已付但 `licence_issued=false`、
   claim 一直 pending）。旧 handler 只读 `object.metadata`；没有补单/机器码找回；于是 webhook 只存了
   已付订单，授权未签发，授权页轮询永远 pending，只能回退手动绑定。

**修复（提交 `cd0a6ff`）**
- `app/proc_util.py`：`hidden_process_kwargs()` → Windows `CREATE_NO_WINDOW` + 隐藏 `STARTUPINFO`；
  `daemon_pool.py`（2 个 daemon）、`server.py` watchdog、`watchdog_run.py`（保留
  `CREATE_NEW_PROCESS_GROUP` 并合并 `CREATE_NO_WINDOW`）统一使用；`desktop/app.spec` 显式打包
  `proc_util`。worker 仍为 console 程序（管道工作正常）。
- `app/server.py`
  - `_creem_extract_claim_context`：metadata 从 `object`/`object.order`/`object.checkout`/
    `object.subscription`/`event` 收集；缺 claim 用 `request_id`（=claim）；缺 machine 用 pending
    claim 记录的本机码（冲突时以已记机器码为准）。`_creem_webhook_log` 把每次回调字段形状写入
    `data/creem_webhook_log.jsonl`（不含 PII 值）。
  - `_creem_fulfil_paid`：统一签发/复用授权、回写 claim/订单；幂等；签名失败返回 500 让 Creem 重试。
  - `_creem_reconcile_claim`：`GET /v1/checkouts?checkout_id=` 向 Creem 补查；已付则补签（限频
    3s→8s→30s）；触发点 `GET /api/claim?token=`、`GET /api/order?checkout_id=`。
  - `GET /api/claim?machine_code=V3-...`：按机器码找最近已付/待付 claim（重开应用、localStorage
    丢失、网页购买页自生成 claim 均可找回）。
- `app/web/assets/functional/license.js`（与根 `license.js` 同步）：授权页加载后与每 5 秒按机器码
  找回；轮询遇到 `unknown` 自动清理并回退机器码找回。
- `app/web/assets/purchase-v2.js`：URL 只有 `machine_code` 没有 `claim` 时浏览器端生成 32 位 claim。
- 页面：3.1.4 全站版本/changelog/FAQ Q13（付款后自动解锁，13 个问题）；下载页 3.1.4 文件名/体积/哈希。
- 测试：`tests/test_creem_autounlock.py`（17 项）、`tests/test_worker_hidden.py`（4 项）；合计 **59 passed**。

**验证**
- 真实数据补单 E2E（隔离 data 目录 + 真实 Creem API + 真实签发私钥，使用 12-16 已付测试单
  `ch_7KPWXvdSlkUu4UuPnUp7V1` / claim `2499b328...` / 机器码 `V3-B98A-4E98-4F0A-6690`）：
  pending claim → `GET /api/claim?token=` → `paid` + 年付授权（绑定该机器码，2027-12-16 到期）→
  `/api/order` bound → 机器码找回 → 无 metadata（仅 `request_id`）webhook 自动签发 → 诊断日志记录
  `metadata_keys:[] / claim_source:request_id / machine_source:stored`。
- Playwright 无头 Chromium 三轮 E2E：A 卡住的线上状态经机器码找回+补单自动解锁（已授权 +
  `license.json` paid）；B 授权页点购买 → 弹窗 URL 带 `machine_code`+`claim` → 购买页按钮改写
  `/api/checkout?...&machine=...&claim=...` → 付款后轮询自动导入；C 全新浏览器上下文按机器码找回。
- 隐藏命令框：旧安装 3.1.4 测试包基线 **2 个可见 `ConsoleWindowClass` 窗口**（worker 的
  `MainWindowHandle` 非 0）→ 重建 dist 3.1.4 启动后 **2 个 worker daemon 可见窗口 0、`MainWindowHandle=0`**，
  `smoke_check --e2e` PASS（daemon 池正常处理任务/导出）。
- 站点公网模式验证（`V3_PUBLIC_SITE=1`）：`updates/` 同目录模型的全部检查 PASS（`/updates/latest.json`
  3.1.4 + no-store、4 包 206、旧 `/dl/*` 别名、未知/旧版本 404、下载页与新哈希、changelog/FAQ Q13、
  `/api/claim` CORS + 机器码查询、`/api/update/check` no_update、清单缺失回退、git 不跟踪 updates）。
- `check_latest.py` PASS；`sha256`：见下表。

**构建产物（2026-12-16）**

| 平台 | 文件 | 字节 | SHA-256 |
| - | - | -: | - |
| Windows 安装包 | `Seclus_Data_Setup_3.1.4_x64.exe` | 474,608,641 | `A93B6BCA1F15C73FC3182064C1862B2F6DAC019B9192D5C7B6D6CB02F2506C79` |
| Windows 绿色版 | `Seclus_Data-3.1.4-win64-portable.zip` | 525,352,452 | `1988191F1E17DAB200C168395BEF8A855A4E19007BD2B809A1C469F0E208142F` |
| macOS arm64 | `Seclus_Data-3.1.4-arm64.dmg` | 490,185,622 | `506EF83E66BEF4B1B1694082AB92B69A633A42C68B683B6015C9BECD3628674D` |
| macOS x64 | `Seclus_Data-3.1.4-x64.dmg` | 546,103,419 | `E416D577895897758CFCCFC907A7886A3FECBA45F472AD221E052741443CCEEC` |

- Windows：`desktop/build_win.ps1 -SkipInstall`（14:34–14:39）→ PyInstaller + smoke/E2E + Inno **PASS**。
- macOS：GitHub Actions `build-desktop-macos` run **49736019589**（`main` @ `cd0a6ff`）arm64 / x64
  两个 job 均 **success**；DMG 哈希与 `SHA256SUMS-macos-*.txt` 一致；`visual-selftest.json` `ok=true`
  （onnxruntime）。仍为 ad-hoc 签名（未公证）。
- 交付：`V3_安装包_v3.1.4_2026-12-16/`（4 包 + `latest.json` + SHA256SUMS + 报告 + 部署清单 + 验证证据）；
  本地 `updates/` 同内容（不进 git），供站点验证；`latest.json` 资产 URL 为 `/updates/<文件名>`。

**部署（详见 `部署清单_v3.1.4.md` / `docs/PUBLIC_DEPLOY.md`）**
- 服务器 `git pull` → 确认 `creem.json`（api_key/webhook_secret；**删掉测试 discount_code**）→
  先传 4 个 3.1.4 包、最后传 `latest.json` 到 `updates/` → `systemctl restart seclus-v3`。
- 已付测试单补回：部署后 `GET /api/claim?token=2499b32820531dc2f7937fd3169f3196` 即补签授权；
  测试机打开授权页自动解锁（旧包凭 localStorage pending claim 轮询；新 3.1.4 包还可按机器码找回）。
- 3.1.3 及更早客户端仍需手动装一次 3.1.4；之后自动更新可用。
