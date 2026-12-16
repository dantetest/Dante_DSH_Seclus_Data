# V3_APP — 独立 V3 工作台

这是一个**独立于 Sanitized_Data 生产环境**的 V3 产品实例：

- 独立目录：`D:\DSH_DESKTOP_WORKSPACE\V3_APP`
- 独立端口：`8771`（生产占用 8760/8761，不能共用）
- 独立引擎副本：`engine/zy_v3`
- 独立数据：`data/uploads`、`data/exports`、`data/cache`
- 独立 UI：`app/web`（从生产工作台复制，内部产品层）
- 不 import `Sanitized_Data`

启动：

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
.\start.bat
```

打开：

```text
http://127.0.0.1:8771/
```

已实现 API：

- POST /api/upload
- POST /api/jobs
- GET /api/jobs/{id}
- GET /api/jobs/{id}/entities
- GET /api/jobs/{id}/preview/{page}?mode=orig|out
- GET /api/jobs/{id}/render/{page}?mode=orig|out
- POST /api/jobs/{id}/mark
- POST /api/jobs/{id}/entities/{eid}  # reject/restore
- POST /api/jobs/{id}/accept-all
- POST /api/jobs/{id}/export
- GET /api/jobs/{id}/file?mode=human|ai

说明：

- 工作台 UI 已支持框选补漏、双击取消、待确认、导出；
- V3 引擎已支持 `exclude_values`，reject 后重新导出；
- 人工 mark 会叠加到导出（PDF 用 pikepdf，图片用 Pillow）；
- 长文档/OCR/视觉仍按 V3 的 review 规则。

## Worker / audit / packaging

- 每个 job 通过独立 `app/worker.py` 子进程处理；
- `app/watchdog_run.py` 负责超时和 Job Object 回收；
- 主 HTTP 服务不再直接跑 V3 引擎；
- 审计日志：`data/audit.jsonl`，哈希链可校验；
  - GET `/api/audit`
  - POST `/api/audit/verify`
- 便携包：
  - `packaging\build.ps1` → `packaging\dist\V3_APP.zip`
  - `packaging\install.ps1` 安装到本地目录
- 桌面安装包（Windows exe / 绿色版 / macOS DMG）：见 `docs/PACKAGING.md`
  - `desktop\build_win.ps1` → `dist_installer\Seclus_Data_Setup_<ver>_x64.exe` + 绿色版 ZIP
  - `.github/workflows/build-macos.yml` → macOS arm64/x64 DMG（GitHub Actions）
  - `desktop/build_mac.sh` → 真 Mac 手工构建（同一套 DMG 布局）
  - 版本单一来源：仓库根 `VERSION`（当前 3.1.4）

## 授权与付款（v3.1.4 起：Creem 付款自动解锁）

- 应用「授权」页点「查看价格 / 购买」→ 生成 32 位一次性认领码（claim）→ 打开购买页时带
  `machine_code` + `claim` → 购买页把 Creem 结账按钮改到 `/api/checkout?...&machine=...&claim=...`
  → 服务端用 Creem API 创建 checkout（`metadata={claim, machine, product}`）。
- Creem 付款回调 `checkout.completed`：优先读 `metadata`；真实回调缺失 metadata 时按
  **`request_id`（= claim）+ `/api/checkout` 记下的 pending claim（含本机机器码）** 反查，
  自动签发绑定该机器的 Ed25519 授权并把 claim 置为 paid。
- 授权页每 3 秒轮询 `GET /api/claim?token=`（CORS），拿到 `paid + licence` 后自动
  `POST /api/license/import` 完成解锁；**无需复制机器码、无需粘贴 key**。
- 兜底（防漏单 / 重开应用 / 本地存储丢失）：
  - `GET /api/claim` 对 pending claim 向 Creem 补查订单（`GET /v1/checkouts?checkout_id=`），
    已付则补签授权（限频 3s→8s→30s）；
  - `GET /api/claim?machine_code=V3-...` 按机器码找最近一笔已付/待付 claim（重开应用、网页购买页
    自己生成 claim 也能找回）；授权页每 5 秒做一次机器码找回；
  - `GET /api/order?checkout_id=` 发现已付未绑定且有对应 claim 时也会触发补单；
  - 手动流程仍保留：网页直购 → 订单完成页粘贴一次机器码 → 绑定并显示 key。
- 诊断：`/api/products` 返回 `api_configured / discount_configured / issuer_key_present /
  crypto_available`；`data/creem_webhook_log.jsonl` 记录每次回调的字段形状（不含 PII 值）；
  `data/creem_orders.json` 存订单/claim/授权。配置见 `docs/PUBLIC_DEPLOY.md` 与
  `V3_Creem预审_2026-12-09/Creem自动解锁_实现说明.md`。
- 测试：`tests/test_creem_autounlock.py`（webhook 无 metadata / 嵌套 metadata / 幂等 / 重发恢复 /
  签名失败重试 / 补单 / 机器码找回 / 限频）；浏览器 E2E 与真实已完成测试订单验证补单+自动导入。

## Windows 后台进程（v3.1.4 起：隐藏命令框）

- `Seclus_Data_Worker.exe` 仍是 console 程序（daemon 通过 stdin/stdout 管交换 JSON），但
  所有启动点（`app/daemon_pool.py`、`app/server.py` watchdog、`app/watchdog_run.py`）统一走
  `app/proc_util.py::hidden_process_kwargs()`：Windows 下加 `CREATE_NO_WINDOW` +
  隐藏 `STARTUPINFO(SW_HIDE)`。
- 效果：启动应用后不再出现两个 `Seclus_Data_Worker.exe` 黑色命令框；任务执行、超时、Job Object
  回收与并发不变。`tests/test_worker_hidden.py` 覆盖；构建 smoke/E2E 验证后台任务仍正常。

## 自动更新（v3.1.3 起；2026-12-15 部署解耦）

- 更新清单：`updates/latest.json` → 线上 `https://seclus.blctek.com/updates/latest.json`。
  **`updates/` 与 4 个离线包同目录、不进 git**（`.gitignore`；交付目录 `V3_安装包_v*` 即其内容）；
  部署时先传 4 包、最后传 `latest.json`。`git pull` 不会改清单/包，避免“清单新、包没传 → 404”。
  资产 URL 为同目录 `/updates/<文件名>`；旧 `/dl/<kind>` 保留为兼容别名（按清单解析）。
- 客户端：`app/updater.py`（`/api/update/{status,check,download,install}`）——工作台启动约 4 秒后与点
  「检查更新」时拉清单；**只取当前平台/架构的包**；Windows 绿色版应用内下载 → 大小 + SHA-256 校验 →
  自替换并重启；Windows 安装包与 macOS DMG 给手动下载链接；不静默安装、不动数据目录。
- 发版：`python scripts\make_latest.py --artifacts-dir <交付目录> --copy-to <交付目录>` +
  `python scripts\check_latest.py --manifest <交付目录>\latest.json --artifacts-dir <交付目录>`；
  CI 与本地跑 `desktop/update_selftest.py`。
- 文档：`docs/ops/auto-update.md`；FAQ Q12；`docs/ops/macos-gatekeeper-notarization.md`（macOS 首次打开）。

## macOS 首次打开（v3.1.2 起）

macOS 包目前是 **ad-hoc 签名、未 Apple 公证**，首次双击会被 Gatekeeper 拦截
（「未打开 / Apple 无法验证」）——不是安装包损坏，按下面放行一次：

1. 打开 DMG，把 `Seclus Data.app` 拖进「应用程序」；DMG 内也带 `How to open on macOS.txt`。
2. 双击打开 → 弹窗点「完成」→「系统设置 → 隐私与安全性」→ 往下滚到「安全性」→
   点「仍要打开」→ 输入开机密码 / Touch ID → 再点「打开」。
3. macOS 13/14 也可以右键 App →「打开」→「仍要打开」；找不到按钮时终端执行：
   `xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"` 再打开。
4. 芯片：Apple 芯片用 arm64，Intel 用 x64（`uname -m`）。

站点侧：`/en/download`、`/download`、FAQ Q11、`/en/docs`、`/docs` 均已写明步骤。
CI 已预留 Developer ID 签名 + Apple 公证流程（配好 Secrets 自动启用，未配则回退 ad-hoc）：
见 `docs/ops/macos-gatekeeper-notarization.md` 与 `docs/ops/macos-signing-setup.md`。

## 端口

生产安装版占用 8760/8761，所以 V3_APP 使用 **8771**。

## AI 回件还原

- 工作台导出「换名版」时，V3 worker 生成 `fake -> orig` 映射；
- 映射保存在 `data/mappings/<job_id>.json`；
- `/api/restore/mappings`、`/api/restore/upload`、`/api/restore/run`、`/api/restore/file` 已接入；
- 已支持 text/csv/txt/md/docx/xlsx；
- PDF restore 使用 license-clean 的 pypdfium2 + Pillow + reportlab 实现；
  - 输出为栅格化 PDF：可见 fake 文本被抹除、原值写回；
  - 代价是失去可选文本层；不再依赖 AGPL PyMuPDF。

## 已知生产级差距

- PDF restore 是栅格化版本，不是文本层编辑；
- flow 格式的人工 mark 只在导出时替换文字，未做版式级重排；
- 长文档 worker 仍受 Windows 进程回收限制；
- V3 引擎是副本，需从 ZY_V3 同步。

## 本轮新增

- AI PDF restore 栅格化（pypdfium2/reportlab；扫描件同样通过 OCR 定位）；
- trial/license/update 本机 stub（`data/license.json`）；
- 视觉 review：印章/人脸/签名/二维码进入 pending，可 accept/reject；
- `app/mcp_server.py` 最小 stdio MCP（v3_redact_file / v3_detect_file）；
- `V3_WORKER_CONCURRENCY` 子进程池，默认 2；`V3_WORKER_TIMEOUT` 默认 600s；
- 生产功能对照：`docs/PRODUCTION_PARITY.md`。

## 本轮补充

- PPTX 支持：ingest + text redact + flow preview/export；
- flow 输出预览按实体 span 屏蔽文字；
- 离线 Ed25519 license：`license/issue.py` 签名，`/api/license/import` 验签；
- PDF/图片 restore 增加 OCR；
- EML/MSG 支持；
- 仍缺：真实视觉模型、3D、支付、签名升级包。

## 视觉模型

- MediaPipe Face Detection；
- Ooredoo stamp YOLOS（Apache-2.0）；
- LegalDocuMan RF-DETR signature（Apache-2.0）；
- PP-OCRv5 手写 OCR；
- 通过 `ZY_V3_VISUAL_MODELS=1` 启用；
- 模型 manifest 通过 gate：5 models audited。

## 本轮补充

- Ooredoo 印章 + RF-DETR 签名已接入视觉管线；
- 视觉模型按路由门控；
- 视觉模型在 V3 服务主进程缓存，worker 不再每次加载；
- MCP：stdio + HTTP `/mcp`，tools/resources/prompts；
- GLB POSITION accessor recenter；
- 生产对照更新：功能覆盖约 90%，生产质量约 82%。

## 双语界面

- 中文工作台：`/`
- 英文工作台：`/en/app/`
- 英文站点：`/en/`、`/en/pricing`、`/en/restore`、`/en/download`、`/en/mcp`、`/en/license` 等；
- 中文页头新增 EN 切换；英文工作台页头新增 中文 切换；
- 英文工作台 UI 来自 `22-site-en` 设计：
  - `en/app/index.html`
  - `en/app/console-en.js`
  - `en/app/console-en.css`
- 翻译层只翻译界面字符串，不翻译文档正文、文件名、实体值。

## 站点日期（Last updated / 最后更新）

- 改任何 `app/web` 页面后，运行 `python -X utf8 scripts\site_dates.py --set` 同步页脚日期与 `sitemap.xml`，
  再用 `python -X utf8 scripts\site_dates.py --check` 与 `pytest -q tests\test_site_dates.py` 校验；
  部署前必须 PASS。规则与法务页例外见 [docs/SITE_DATES.md](docs/SITE_DATES.md)。
- `SITE_DATE`（仓库根）是站点更新日单一来源；普通页页脚跟随它，法务页跟随各自 `Effective`。
- 线上部署步骤见 [docs/PUBLIC_DEPLOY.md](docs/PUBLIC_DEPLOY.md)；该站点不是自动部署，推 Gitea 后仍需同步到服务器并重启。

## 模板字段

- `/api/jobs/{id}` 返回 `template_fields`；
- 空白合同模板：ready + 0 entity + field schema，不误涂黑。

## 文档语言 / Document language

- 投放页和对照页都有「文档语言」选择：
  - 简体中文 `zh-Hans`
  - 繁體中文 `zh-Hant`
  - English `en-US`
- 选择会随 `POST /api/jobs` 的 `locale` 发送；服务端也接受
  `zh-TW` / `zh-HK` / `zh-CN` / `en` 等别名并归一化。
- 语言影响 OCR、规则和检测 locale；只影响下一次投放。
- 默认值优先读 `localStorage.v3.docLocale`，否则按浏览器语言推断。
- 繁体测试：同一份文本 `zh-Hans` 2 个实体，`zh-Hant` 5 个实体。

## 入口路由 / Entry routes

- `/`、`/index.html`、`/home` -> 首页（`home.html`，营销/下载/在线工作台入口）
- `/app`、`/app/`、`/console`、`/console/` -> 在线工作台（`index.html`）
- `/en/` -> English landing page
- `/en/app/` -> English workbench
