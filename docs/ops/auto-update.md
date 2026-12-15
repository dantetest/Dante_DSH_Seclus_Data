# V3 客户端自动更新（latest.json）· 设计与操作手册

- 日期：2026-12-14（v3.1.3 起）；**2026-12-15 部署解耦修订**：`latest.json` 与 4 个离线包同目录
  `updates/`（不进 git），不再放 `app/web/updates/`
- 相关：`app/updater.py`、`app/server.py`（`/api/update/*`、`/updates/*`）、`updates/latest.json`（部署目录）、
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
- **2026-12-15 部署解耦修订**（技术员反馈）：v3.1.3 初版把 `latest.json` 放进了 `app/web/updates/`（随 git），
  离线包放 `dl/`（单独上传）→ `git pull` 后清单先变新、包还没传，下载页/自动更新指向不存在的文件 → 404。
  现改为与国内版 `sd` 一致：**`latest.json` 与 4 个包放在同一个 `updates/` 目录**（gitignored，部署时
  先传包、最后传 `latest.json`）；`git pull` 不再改动清单；页面静态链接改为 `/updates/<文件名>`。

## 3. latest.json 规格与目录约定

目录（与 sd 一致）：

```text
V3_APP/
  updates/                      # 不进 git（.gitignore），部署时上传；git pull 不会改动
    latest.json                 # 更新清单（no-store）
    Seclus_Data_Setup_3.1.3_x64.exe
    Seclus_Data-3.1.3-win64-portable.zip
    Seclus_Data-3.1.3-arm64.dmg
    Seclus_Data-3.1.3-x64.dmg
```

- 线上：`https://seclus.blctek.com/updates/latest.json` 与 `https://seclus.blctek.com/updates/<文件名>`
  都由 `app/server.py` 从 `V3_APP/updates/` 目录提供（`latest.json` 为 `no-store`；包支持 Range）。
- `/updates/<文件名>` 优先放行当前 `latest.json` 列出的 4 个资产；清单缺失/尚未更新时，允许按当前
  `VERSION` 推导的 4 个包名（回退 `updates/`、旧 `dl/`），保证 `git pull` 后、新清单上传前静态兜底链接
  也能下载；其它文件名（含目录穿越）一律 404。
- 旧 `/dl/installer`、`/dl/portable`、`/dl/mac-arm64`、`/dl/mac-x64` 仍保留为**兼容别名**：按
  `latest.json` 的资产名解析到同一个 `updates/` 目录；无清单时退回 `dl/` 旧目录与按 `VERSION` 推导的文件名。
- 交付目录 `V3_安装包_v<ver>_<date>/` 的内容就是 `updates/` 的内容（4 包 + `latest.json` + SHA 清单）。

```json
{
  "version": "3.1.3",
  "tag": "v3.1.3",
  "published_at": "2026-12-14T23:50:00+08:00",
  "release_url": "https://seclus.blctek.com/en/download",
  "notes": "…更新弹窗展示的说明（建议 EN + 中文）…",
  "assets": {
    "windows_installer": {"name": "Seclus_Data_Setup_3.1.3_x64.exe", "url": "/updates/Seclus_Data_Setup_3.1.3_x64.exe", "size": 0, "sha256": "…"},
    "windows_portable":  {"name": "Seclus_Data-3.1.3-win64-portable.zip", "url": "/updates/Seclus_Data-3.1.3-win64-portable.zip", "size": 0, "sha256": "…"},
    "macos_arm64":       {"name": "Seclus_Data-3.1.3-arm64.dmg", "url": "/updates/Seclus_Data-3.1.3-arm64.dmg", "size": 0, "sha256": "…"},
    "macos_x64":         {"name": "Seclus_Data-3.1.3-x64.dmg", "url": "/updates/Seclus_Data-3.1.3-x64.dmg", "size": 0, "sha256": "…"}
  }
}
```

- `url` 与包同目录：`/updates/<文件名>`（客户端按 manifest URL `urljoin` 解析；也支持绝对 http(s) URL）。
- `sha256` 64 位十六进制；`size` 为字节；`name` 必须与实际文件同名（防指向旧包）。
- 生成：`python scripts/make_latest.py --artifacts-dir <交付目录> --notes "…" --copy-to <交付目录>`
  （默认写 `updates/latest.json`，不进 git）。
- 校验：`python scripts/check_latest.py --manifest <交付目录>/latest.json --artifacts-dir <交付目录>`
  （版本、命名、平台隔离、`/updates/<文件名>` URL、体积、SHA-256、两份下载页静态兜底、无旧 `/dl/` 链接）。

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
| GET | `/updates/latest.json` | 更新清单（读 `updates/latest.json`，`no-store`；不在 git） |
| GET | `/updates/<文件名>` | 当前清单列出的 4 个包（Range；与清单同目录 `updates/`） |
| GET | `/dl/<installer|portable|mac-arm64|mac-x64>` | 旧链接兼容别名：按清单解析到 `updates/` 同名文件 |

公共站点（`V3_PUBLIC_SITE=1`）不拦截 `/api/update/*`；桌面端/本地模式均可用。

## 5. 发版流程（每次）

1. 改 `VERSION`（例如 3.1.4）并同步全站版本号/下载页静态兜底/`changelog`、`/api/update` 文案；
   （`app/server.py` 不再需要改 `/dl/*` 映射；`/updates/*` 由 `updates/latest.json` 决定）
2. Windows：`desktop\build_win.ps1` → `dist_installer\Seclus_Data_Setup_<ver>_x64.exe` + `out\desktop\Seclus_Data-<ver>-win64-portable.zip`；
3. macOS：CI（`build-macos.yml`）→ arm64/x64 DMG + `SHA256SUMS-macos-*`；CI 内已跑 `desktop/update_selftest.py`；
4. 汇总 4 个包到交付目录（或直接指定路径）：
   ```powershell
   python scripts\make_latest.py --artifacts-dir ..\V3_安装包_v<ver>_<date> --copy-to ..\V3_安装包_v<ver>_<date>
   python scripts\check_latest.py --manifest ..\V3_安装包_v<ver>_<date>\latest.json --artifacts-dir ..\V3_安装包_v<ver>_<date>
   ```
   并回填下载页 4 个包的版本/名称/体积/SHA-256（`scripts/check_latest.py` 会校验静态兜底与
   `/updates/<文件名>` 链接；不再写 `/dl/`）；
5. 跑 `python scripts\site_dates.py --check`、`python -m pytest -q tests`；提交并推送：
   **提交里只有代码/页面/文档/脚本，不包含 `updates/`**（`.gitignore` 已忽略）；
6. 部署（服务器 `git pull` 后）：
   - `app/web/` + `app/server.py` 随 `git pull` 更新（**不含 latest.json**）；
   - 把交付目录里的 **4 个包先传** 到 `/srv/seclus/V3_APP/updates/`，**最后传 `latest.json`**（原子发布点）；
   - 例：
     ```bash
     ssh user@server 'mkdir -p /srv/seclus/V3_APP/updates'
     rsync -av --exclude='latest.json' V3_安装包_v<ver>_<date>/ user@server:/srv/seclus/V3_APP/updates/
     scp V3_安装包_v<ver>_<date>/latest.json user@server:/srv/seclus/V3_APP/updates/latest.json
     ssh user@server 'sudo systemctl restart seclus-v3'
     ```
     （只改包/清单时无需重启，服务每次请求实时读 `updates/latest.json`；改了 `server.py`/`app/web` 才需重启）
7. 线上验收：
   ```bash
   curl -s https://seclus.blctek.com/updates/latest.json | python -m json.tool | head -30
   curl -sI https://seclus.blctek.com/updates/latest.json | grep -i cache-control   # no-store
   curl -s -o /dev/null -w '%{http_code}\n' -r 0-1023 https://seclus.blctek.com/updates/Seclus_Data-3.1.4-arm64.dmg
   curl -s https://seclus.blctek.com/en/download | grep -c 'updates/latest.json'
   ```
8. 发版后用**上一版**打包客户端点「检查更新」实测一次（Windows 绿色版应能自动更新并重启；macOS 应出 DMG 下载链接）。

> 首版注意：v3.1.2 及更早的客户端还没有新更新逻辑，**需要手动安装一次 v3.1.3** 才能获得自动更新能力；
> 之后 3.1.4+ 可直接在应用内更新（Windows 绿色版）/ 下载 DMG（macOS）。

## 6. 验证（v3.1.3）

- 单元测试：`tests/test_updater.py`（版本比较、平台隔离、URL 解析、清单错误、下载大小/SHA 校验、
  手动包拒绝下载、安装门禁、helper 内容）；`tests/test_latest.py`（清单生成/校验、页面兜底、坏清单/坏产物、
  **旧 `/dl/` 清单被拒、latest.json 不进 git/不在 app/web 的回归守卫**）。
- 打包自检：`desktop/update_selftest.py`（CI macOS 双架构 + Windows 本地）：真实 app 起服务，
  本地 latest.json 驱动 check/cross-platform/download/install/status 全链路。
- 端到端（Windows 本机）：把 3.1.3 打包版复制到临时目录并把副本 `VERSION` 改成 3.1.2，
  指向本地 latest.json（3.1.3 + portable zip），调 API 触发检查 → 下载 → 校验 → 安装 → 自动重启，
  重启后 `/api/health` 报 3.1.3（见 `docs/PACKAGING.md` §14）。
- macOS：CI 上验证 DMG 手动路径与平台隔离；真实 DMG 替换由用户按说明拖入「应用程序」。
- 部署解耦（2026-12-15）：本地公网模式验证 `git ls-files updates` 为空、`updates/` 被忽略、
  `/updates/latest.json` 与 4 包同目录 206、旧 `/dl/*` 别名 206、清单缺失时 `/updates/*` 404 而
  旧 `/dl/*` 按 VERSION 兜底、页面仍 200（见 `docs/PACKAGING.md` §15）。

## 7. 排障

- **检查更新失败**：先 `curl https://seclus.blctek.com/updates/latest.json`；404 → 服务器
  `/srv/seclus/V3_APP/updates/latest.json` 没上传（或清单被误删）；JSON 错 → `python scripts/check_latest.py`；
  TLS/网络 → 客户端需能访问 `seclus.blctek.com`。
- **下载 404**：`curl -I https://seclus.blctek.com/updates/<文件名>`；404 → 4 个包没传到
  `/srv/seclus/V3_APP/updates/`（或与 `latest.json` 的 `name` 不一致）；`/updates/<文件名>` 只放行
  当前清单列出的资产，清单与包必须同一批上传。
- **`git pull` 后担心 404**：`latest.json` 与包都在 `updates/`（不进 git），`git pull` 不会改它们；
  页面 JS 以线上 `latest.json` 为准覆盖链接；先传包、后传 `latest.json` 即可避免“清单已新、包未到”。
- **Windows 下载成功但安装失败**：看 `%LOCALAPPDATA%\Seclus_Data\data\updates\update.log`；
  常见为文件被占用（杀毒/未退出的 Worker），helper 已重试 4 次；仍失败会拉起旧版。
- **macOS 点更新只给下载链接**：设计如此（不自动替换 .app）；下载 DMG → 拖入 Applications 覆盖。
- **旧离线签名清单**：`update_manifest.json` + `license/issue_update.py` 仍保留在仓库，仅用于
  `V3_APP.zip`（非桌面安装包）的离线签名更新；与在线自动更新互不影响。
- **页面显示旧版本**：`latest.json` 与下载页静态兜底不一致 → 跑 `scripts/check_latest.py` 按提示回填；
  JS 正常时页面始终显示线上 `latest.json` 的版本/哈希。

## 8. 部署解耦说明（2026-12-15，技术员反馈）

- **问题**：v3.1.3 初版 `latest.json` 放在 `app/web/updates/`（进 git），4 个包在 `dl/`（单独上传）。
  服务器 `git pull` 后清单先变新、包没传 → 下载页/自动更新 404；同时 `latest.json` 与包分处两个目录。
- **修复**：与国内版 `sd` 对齐 —— `latest.json` + 4 个包同放 `V3_APP/updates/`（`.gitignore` 忽略 `updates/`），
  部署时整目录上传（**先包后清单**）；`app/web` 不再包含 `latest.json`；页面静态链接与清单 URL 统一为
  `/updates/<文件名>`；旧 `/dl/*` 保留为兼容别名（按清单解析到 `updates/`）。
- **效果**：`git pull` 只更新代码/页面/文档，不再改清单或包；清单、包、SHA-256 始终是一批；
  即使 `git pull` 到新版本而包还没上传，线上仍按上一批 `latest.json` 提供旧包下载，不会 404。
- **迁移**：把交付目录 `V3_安装包_v3.1.3_2026-12-14/` 的 4 包 + `latest.json` 上传到
  `/srv/seclus/V3_APP/updates/`；旧 `/srv/seclus/V3_APP/dl/` 可保留（`/dl/*` 别名会优先按清单走
  `updates/`，找不到才回退旧 `dl/`）或清理。
