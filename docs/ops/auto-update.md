# V3 客户端自动更新（latest.json）· 设计与操作手册

- 日期：2026-12-14（v3.1.3 起）
- 相关：`app/updater.py`、`app/server.py`（`/api/update/*`）、`app/web/updates/latest.json`、
  `scripts/make_latest.py`、`scripts/check_latest.py`、`desktop/update_selftest.py`、`docs/PUBLIC_DEPLOY.md`

## 1. 一句话

客户端（工作台）打开约 4 秒后 / 点击「检查更新」时，读取 **`https://seclus.blctek.com/updates/latest.json`**，
只挑**当前系统 + 架构**的包：Windows 绿色版可应用内下载 → 校验 SHA-256 → 自替换并重启；
Windows 安装包与 macOS DMG 给**手动下载链接**；绝不跨平台取包、绝不静默安装。

## 2. 为什么之前「没有 latest.json」

- V3 旧代码只有 `update_manifest.json`（本机 Ed25519 签名清单 `V3U.*`）+ 旧的 `/api/update/*` 桩
  （`/api/update/check` 把 current 写死 `3.0.0`，`/api/update/status` 返回 `{"state":"idle"}`），
  与工作台 `app.js` 里的更新弹窗（production 同款）**契约不一致** → 点「检查更新」实际不可用。
- 旧中文下载页曾 `fetch('/updates/latest.json')`，但站点/仓库里没有这个文件 → 之前那次修复把下载页改成了静态直链。
- 本次（v3.1.3）：补 `app/updater.py` + `/updates/latest.json` + 下载页渐进增强，并把更新逻辑打进新包。

## 3. latest.json 规格

位置：仓库 `app/web/updates/latest.json` → 线上 `https://seclus.blctek.com/updates/latest.json`
（`app/server.py` 的静态路由直接提供；`Cache-Control: no-store`；随 `app/web` 一起部署）。

```json
{
  "version": "3.1.3",
  "tag": "v3.1.3",
  "published_at": "2026-12-14T23:50:00+08:00",
  "release_url": "https://seclus.blctek.com/en/download",
  "notes": "…更新弹窗展示的说明（建议 EN + 中文）…",
  "assets": {
    "windows_installer": {"name": "Seclus_Data_Setup_3.1.3_x64.exe", "url": "/dl/installer", "size": 0, "sha256": "…"},
    "windows_portable":  {"name": "Seclus_Data-3.1.3-win64-portable.zip", "url": "/dl/portable", "size": 0, "sha256": "…"},
    "macos_arm64":       {"name": "Seclus_Data-3.1.3-arm64.dmg", "url": "/dl/mac-arm64", "size": 0, "sha256": "…"},
    "macos_x64":         {"name": "Seclus_Data-3.1.3-x64.dmg", "url": "/dl/mac-x64", "size": 0, "sha256": "…"}
  }
}
```

- `url` 用同源相对路径 `/dl/*`（客户端按 manifest URL `urljoin` 解析；也支持绝对 http(s) URL）；
  也可用 `/updates/<文件名>`（`check_latest.py` 接受这两种形态）。本次用 `/dl/*`，因为 4 个包已经在
  `dl/` 且下载页也用它。
- `sha256` 64 位十六进制；`size` 为字节；`name` 必须与实际文件同名（防指向旧包）。
- 生成：`python scripts/make_latest.py --artifacts-dir <4 个包的目录> --notes "…" --copy-to <交付目录>`；
  校验：`python scripts/check_latest.py --artifacts-dir <目录>`（版本、命名、平台隔离、体积、SHA-256、
  两份下载页静态兜底、`/updates/latest.json` 引用）。
- 生产端（Sanitized_Data）用的是 `/updates/<文件名>` 绝对 URL；V3 用 `/dl/*` 相对 URL，语义相同。

## 4. 客户端行为（`app/updater.py`）

清单地址：`V3_UPDATE_URL`（默认 `https://seclus.blctek.com/updates/latest.json`）；
关闭：`V3_UPDATE_DISABLED=1`；超时：`V3_UPDATE_TIMEOUT`（默认 8s）。

| 平台 | 优先资产 | 模式 | 行为 |
|---|---|---|---|
| Windows | `windows_portable`（zip） | auto | 应用内下载到 `%LOCALAPPDATA%\Seclus_Data\data\updates\<ver>\` → 校验大小 + SHA-256 → helper 等主进程退出、停掉同目录 Worker/MCP → robocopy 覆盖应用目录 → 重启 `Seclus_Data.exe`；数据目录不动 |
| Windows | `windows_installer`（exe，仅当无 portable 或 portable 不可用） | manual | 弹窗给「下载安装包」链接，不自动运行安装器 |
| macOS arm64 / x64 | `macos_arm64` / `macos_x64`（dmg） | manual | 弹窗给「下载 DMG 安装包」链接；打开 DMG 把 `Seclus Data.app` 拖进「应用程序」覆盖；不自动替换 .app |
| 其它 | — | — | 提示到下载页手动下载 |

- **平台隔离**：只读本平台/本架构键；扩展名（`.zip` / `.exe` / `.dmg`）、文件名、URL 做交叉校验；
  Windows 拒绝 `macos/darwin/.dmg/apple` 标记，macOS 拒绝 `windows/win32/win64/.exe/.zip/setup` 标记，
  macOS 还拒绝相反架构标记。绝不在缺失时回退到其它平台资产。
- **版本比较**：数字段比较（`3.1.10 > 3.1.9`）；仅当远端更新才提示；相同版本 → `no_update`。
- **不静默**：检查不下载；只有用户点「立即更新」才下载；只有点「安装并重启」才替换。
- **校验**：下载后大小必须等于 `size`，SHA-256 必须等于 `sha256`，否则报错并删除 `.part`；
  已存在且校验通过的包可复用（断点/重试）。
- **重启**：helper 为 `%LOCALAPPDATA%\Seclus_Data\data\updates\apply_update.ps1`（ASCII，日志
  `updates\update.log`）；先等目标进程退出，再停掉同一应用目录下的 `Seclus_Data_Worker/MCP`，
  `robocopy /E /IS /IT` 合并覆盖（失败重试 4 次），失败则重新拉起旧版。
- 状态机：`idle → checking → available | no_update | error → downloading → ready → installing`；
  `/api/update/status` 返回完整状态（`phase/available/version/current_version/asset/progress/...`）。

### API 契约（`app/server.py`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/update/status` | 当前更新状态（工作台轮询进度） |
| POST | `/api/update/check` | 拉取 latest.json 并选择资产 |
| POST | `/api/update/download` | 仅 Windows portable：开始后台下载；手动包返回提示 |
| POST | `/api/update/install` | 仅 Windows portable + ready + 打包版：启动自替换 helper |
| GET | `/api/update/manifest` | 兼容旧「本机签名离线清单」`update_manifest.json`（不用于在线更新） |
| GET | `/updates/latest.json` | 更新清单（静态文件，`no-store`） |

公共站点（`V3_PUBLIC_SITE=1`）不拦截 `/api/update/*`；桌面端/本地模式均可用。

## 5. 发版流程（每次）

1. 改 `VERSION`（例如 3.1.4）并同步 `app/server.py` `DL_FILES`、全站版本号/下载页/`changelog`；
2. Windows：`desktop\build_win.ps1` → `dist_installer\Seclus_Data_Setup_<ver>_x64.exe` + `out\desktop\Seclus_Data-<ver>-win64-portable.zip`；
3. macOS：CI（`build-macos.yml`）→ arm64/x64 DMG + `SHA256SUMS-macos-*`；CI 内已跑 `desktop/update_selftest.py`；
4. 汇总 4 个包到交付目录（或直接指定路径）：
   ```powershell
   python scripts\make_latest.py --artifacts-dir ..\V3_安装包_v<ver>_<date> --copy-to ..\V3_安装包_v<ver>_<date>
   python scripts\check_latest.py --artifacts-dir ..\V3_安装包_v<ver>_<date>
   ```
   并回填下载页 4 个包的版本/名称/体积/SHA-256（`scripts/check_latest.py` 会校验静态兜底）；
5. 跑 `python scripts\site_dates.py --check`、`python -m pytest -q tests`、`git push`；
6. 部署：`app/web`（含 `updates/latest.json`）+ `app/server.py` + 4 个包到 `/dl/`，重启 `seclus-v3`；
7. 线上验收：
   ```bash
   curl -s https://seclus.blctek.com/updates/latest.json | python -m json.tool | head -30
   curl -s https://seclus.blctek.com/en/download | grep -c 'updates/latest.json'
   ```
8. 发版后用**上一版**打包客户端点「检查更新」实测一次（Windows 绿色版应能自动更新并重启；macOS 应出 DMG 下载链接）。

> 首版注意：v3.1.2 及更早的客户端还没有新更新逻辑，**需要手动安装一次 v3.1.3** 才能获得自动更新能力；
> 之后 3.1.4+ 可直接在应用内更新（Windows 绿色版）/ 下载 DMG（macOS）。

## 6. 验证（本次 v3.1.3）

- 单元测试：`tests/test_updater.py`（版本比较、平台隔离、URL 解析、清单错误、下载大小/SHA 校验、
  手动包拒绝下载、安装门禁、helper 内容）；`tests/test_latest.py`（清单生成/校验、页面兜底、坏清单/坏产物）。
- 打包自检：`desktop/update_selftest.py`（CI macOS 双架构 + Windows 本地）：真实 app 起服务，
  本地 latest.json 驱动 check/cross-platform/download/install/status 全链路。
- 端到端（Windows 本机）：把 3.1.3 打包版复制到临时目录并把副本 `VERSION` 改成 3.1.2，
  指向本地 latest.json（3.1.3 + portable zip），调 API 触发检查 → 下载 → 校验 → 安装 → 自动重启，
  重启后 `/api/health` 报 3.1.3（见 `docs/PACKAGING.md` §14）。
- macOS：CI 上验证 DMG 手动路径与平台隔离；真实 DMG 替换由用户按说明拖入「应用程序」。

## 7. 排障

- **检查更新失败**：先 `curl https://seclus.blctek.com/updates/latest.json`；404 → `app/web/updates/latest.json`
  没部署；JSON 错 → `python scripts/check_latest.py`；TLS/网络 → 客户端需能访问 `seclus.blctek.com`。
- **Windows 下载成功但安装失败**：看 `%LOCALAPPDATA%\Seclus_Data\data\updates\update.log`；
  常见为文件被占用（杀毒/未退出的 Worker），helper 已重试 4 次；仍失败会拉起旧版。
- **macOS 点更新只给下载链接**：设计如此（不自动替换 .app）；下载 DMG → 拖入 Applications 覆盖。
- **旧离线签名清单**：`update_manifest.json` + `license/issue_update.py` 仍保留在仓库，仅用于
  `V3_APP.zip`（非桌面安装包）的离线签名更新；与在线自动更新互不影响。
- **页面显示旧版本**：`latest.json` 与下载页静态兜底不一致 → 跑 `scripts/check_latest.py` 按提示回填。
