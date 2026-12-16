# 公网部署（seclus.blctek.com）

## 入口

```text
/                  -> Seclus Data English 首页（/en/index.html）
/en/               -> Seclus Data English 首页
/zh/               -> 中文入口（当前为 home.html）
/demo              -> English demo
/demo/workspace    -> English read-only workbench demo
/en/demo           -> English demo
/en/demo/workspace -> English read-only workbench demo
/zh/demo           -> 中文 demo
/zh/demo/workspace -> 中文只读 workbench demo
/app               -> 仅本机 localhost；公网 404
/console           -> 仅本机 localhost；公网 404
/en/app/           -> 仅本机 localhost；公网 404
```

公网首页不包含真实工作台链接；demo workspace 是静态只读演示，不调用上传/处理 API。

## 0. 部署前：同步站点日期（强制）

任何 `app/web` 内容改动后、提交/部署前，先同步并校验页脚 `Last updated` / `最后更新` 与 `sitemap.xml`：

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python -X utf8 scripts\site_dates.py --set      # 默认今天（Asia/Shanghai）；或 --date YYYY-MM-DD
python -X utf8 scripts\site_dates.py --check    # 必须 PASS
python -m pytest -q tests\test_site_dates.py
```

- 普通页页脚 = `SITE_DATE`；法务页（`Effective` + `VERSION`）页脚跟随各自 Effective，不随站点日期变；
  `sitemap.xml` lastmod 自动跟随。
- 规则、法务页清单、无页脚独立页清单见 [SITE_DATES.md](SITE_DATES.md)。
- `--check` 未通过不要部署；线上验证时确认 `/` 的 `Last updated` 与 `/zh/` 的 `最后更新` 为 `SITE_DATE`。

## 依赖（Python 3.10+）

仓库根目录的 `requirements.txt` 是 server / MCP / engine 的运行时依赖（与 `desktop/requirements-desktop.txt` 同一集合）：

```bash
cd /srv/seclus/V3_APP
python3 -m pip install -r requirements.txt
```

- **至少要有 `cryptography`**：签发 / 校验授权（Creem 订单、`/api/license/import`）需要它；缺包时绑定接口会返回
  `licence_issue_failed: ModuleNotFoundError`。
- 如果服务用 venv，请装到那个解释器：`/path/to/venv/bin/python -m pip install -r requirements.txt`。
- Ubuntu 系统 Python 若提示 externally-managed-environment，可用 `python3-cryptography` 包（apt）或建 venv。

## 启动

```text
start-public.bat
```

设置：

```text
V3_APP_HOST=0.0.0.0
V3_PUBLIC_SITE=1
```

手动：

```powershell
$env:V3_APP_HOST="0.0.0.0"
$env:V3_PUBLIC_SITE="1"
python app\server.py
```

## 重要：整包更新并重启

`/`、`/zh/`、`/demo/workspace` 这些路径由 `app/server.py` 路由决定，不是纯静态文件。

部署必须：

1. 更新整个 `V3_APP` 包；
2. 重启 V3 server；
3. 再验证 `/` 是否已是 Seclus English 首页。

如果只同步 `app/web` 下的 pricing 静态文件，`/en/pricing` 可能更新，但：

- `/` 仍是旧首页；
- `/zh/` 仍是 404；
- `/demo/workspace` 仍是 404。

## 公网拒绝的接口

```text
/api/upload
/api/jobs...
/api/restore...
/api/entities...
/mcp
```

保留：

```text
/api/health
/api/license/status
/api/license/import
/api/update...
```

## 反向代理

如果 Nginx 把公网请求转到本机 `127.0.0.1:8771`，必须设置：

```text
V3_PUBLIC_SITE=1
```

否则服务端仍按本机模式暴露 `/app`。

Nginx 只应转发 `/`、`/api/license/*`、`/api/health`、`/api/update*` 等公开路径，不要把整个 `/app` 暴露出去。

## 本机工作台

```text
http://127.0.0.1:8771/app
```

或使用 `start.bat`。

## v3.1.3 上线清单（2026-12-14；2026-12-15 部署解耦修订）

> 线上基线：v3.1.3（2026-12-15 部署解耦后）；本次为手动部署。完整命令、验收与回滚见交付目录
> `V3_安装包_v3.1.3_2026-12-14/部署清单_v3.1.3.md`；构建与验证记录见 `docs/PACKAGING.md` §14/§15。
> 自动更新设计见 `docs/ops/auto-update.md`。

**目录约定（与国内版 sd 一致，2026-12-15 起）**：`latest.json` 与 4 个离线包放在服务器同一个
`/srv/seclus/V3_APP/updates/` 目录，**不进 git**（`.gitignore` 忽略 `updates/`；`app/web` 不再有
`latest.json`）。部署顺序：`git pull`（只更新代码/页面/文档）→ 先传 4 个包 → 最后传 `latest.json`
→ 重启 `seclus-v3`。`git pull` 不会再改动清单，因此不会出现「清单是新的、包没上传 → 下载 404」。

必须同步：

1. `git pull`：`app/web/`（新下载页 `#mac-first-open`、`/updates/<文件名>` 链接、FAQ Q11/Q12、
   docs、changelog、3.1.3 哈希）与 `app/server.py`（`/updates/latest.json` + `/updates/<文件名>`
   + 旧 `/dl/*` 兼容别名；`/api/update/*` 新逻辑；清单 `no-store`）；
2. 把交付目录 `V3_安装包_v3.1.3_2026-12-14/` 的内容上传到 `/srv/seclus/V3_APP/updates/`
   （**4 个包先传，`latest.json` 最后传**）：
   - `Seclus_Data_Setup_3.1.3_x64.exe`
   - `Seclus_Data-3.1.3-win64-portable.zip`
   - `Seclus_Data-3.1.3-arm64.dmg`
   - `Seclus_Data-3.1.3-x64.dmg`
   - `latest.json`（含 4 资产、体积、SHA-256；URL `/updates/<文件名>`）
3. `sudo systemctl restart seclus-v3`，再按清单做线上验证：
   - `/updates/latest.json` 返回 3.1.3 且 `Cache-Control: no-store`；
   - `/updates/<4 个文件名>` 均 206/200（总大小与清单一致）；
   - 旧 `/dl/installer|portable|mac-arm64|mac-x64` 兼容别名 206（按清单解析到 `updates/`）；
   - `/en/download`、`/download` 含 `updates/latest.json`、`/updates/<文件名>` 与 4 个包哈希（无 `/dl/` 链接）；
   - `/api/update/check`（POST）在服务器本机/桌面端可用；用上一版客户端升级后点「检查更新」验证。

## v3.1.4 上线清单（2026-12-16：Creem 自动解锁补齐 + Windows 隐藏后台进程）

> 线上基线：v3.1.3（`updates/` 同目录模型）。交付目录 `V3_安装包_v3.1.4_2026-12-16/`，
> 完整命令/验收见 `部署清单_v3.1.4.md` 与 `修复报告_v3.1.4_2026-12-16.md`。
> 构建与验证记录见 `docs/PACKAGING.md` §16；自动解锁设计见
> `V3_Creem预审_2026-12-09/Creem自动解锁_实现说明.md`（含 12-16 真实支付回归的修复说明）。

**本次包含（全部在 3.1.4）**
- Creem 付款自动解锁：应用内点购买 → `machine_code`+`claim` 随结账页/API checkout 传递 →
  回调或补单自动签发绑定本机授权 → 授权页自动导入解锁（无需复制机器码）。修复了 12-16
  真实支付测试中“订单已付但 claim 一直 pending、需手动复制机器码”的问题：
  webhook 缺 `metadata` 时按 `request_id`(=claim) + `/api/checkout` 记下的本机码反查；
  `/api/claim` / `/api/order` 可向 Creem 补查订单（missed webhook 自愈）；
  `/api/claim?machine_code=` 支持重开应用/丢失 localStorage 后按机器码找回。
- Windows：`Seclus_Data_Worker.exe` 后台进程改为隐藏窗口（`CREATE_NO_WINDOW`），启动后不再
  出现两个黑色命令框。
- 3.1.4 前置项：英文工作台可交互授权页 `/en/app/license`；中文站美元价 US$149/US$499 +
  Creem + 中文购买页 + 折扣码；英文授权页/中文站口径对齐。
- 站点/下载页/更新清单统一升到 **v3.1.4**；4 个平台包重新构建（Windows + macOS CI）。

**服务器前置配置（`/srv/seclus/V3_APP/creem.json`，不进 git）**
```json
{
  "checkout_urls": {
    "annual": "https://www.creem.io/payment/prod_252nxLgfi95cXw3pXzHPIu",
    "buyout": "https://www.creem.io/payment/prod_5jNO2LDdmb4Dccpz25Vz8j"
  },
  "product_ids": {
    "annual": "prod_252nxLgfi95cXw3pXzHPIu",
    "buyout": "prod_5jNO2LDdmb4Dccpz25Vz8j"
  },
  "api_key": "creem_...",
  "webhook_secret": "whsec_..."
}
```
- `api_key` 用于创建带 metadata 的 checkout **以及** `/api/claim` 补单查询；`webhook_secret`
  必须与 Creem Dashboard → Developers → Webhook 的签名密钥一致；Webhook URL 为
  `https://seclus.blctek.com/api/webhook`，事件至少勾选 `checkout.completed`（退款/争议也建议勾选）。
- **测试用 `discount_code` 请在正式上线前从服务器 `creem.json` 删除**（或不要配置）；折扣码仍可通过
  购买页 URL 的 `discount_code` 参数传入。
- 依赖：`cryptography`（`/api/products` 的 `crypto_available=true`）；`license/issuer_private.pem`
  必须在服务器上（`issuer_key_present=true`）。
- 重启前先备份 `data/creem_orders.json`。

**部署顺序**
1. `git pull`（至含 `cd0a6ff` 及之后的 `main`）：`app/server.py`（自动解锁加固/补单/机器码找回、
   webhook 诊断）、`app/web/`（3.1.4 页面、changelog、FAQ Q13、下载页 3.1.4 哈希）、`VERSION=3.1.4`、
   `docs/`；`updates/` 下的清单与包不受 `git pull` 影响。
2. 把交付目录 `V3_安装包_v3.1.4_2026-12-16/` 上传到 `/srv/seclus/V3_APP/updates/`
   （**4 个包先传，`latest.json` 最后传**；覆盖旧 3.1.3 文件前建议保留旧 3.1.3 包一版）：
   - `Seclus_Data_Setup_3.1.4_x64.exe`
   - `Seclus_Data-3.1.4-win64-portable.zip`
   - `Seclus_Data-3.1.4-arm64.dmg`
   - `Seclus_Data-3.1.4-x64.dmg`
   - `latest.json`（version 3.1.4；资产 URL `/updates/<文件名>`）
3. `sudo systemctl restart seclus-v3`。
4. 验证：
   - `GET /api/products`：`api_configured=true`、`issuer_key_present=true`、`crypto_available=true`；
   - `GET /updates/latest.json`：version `3.1.4` + `Cache-Control: no-store`；4 个 `/updates/<文件名>` 206；
   - 下载页 `/download`、`/en/download` 显示 v3.1.4、4 个新哈希、无 `/dl/` 链接；changelog/FAQ Q13 为 3.1.4；
   - **补回 12-16 已付测试单**：
     `curl -sS 'https://seclus.blctek.com/api/claim?token=2499b32820531dc2f7937fd3169f3196'`
     应返回 `{"status":"paid","licence_issued":true,"licence":"V3....","machine":"V3-B98A-4E98-4F0A-6690",...}`
     （该 token 对应 12-16 13:50 已付订单 `ch_7KPWXvdSlkUu4UuPnUp7V1`；补单会签发绑定
     `V3-B98A-4E98-4F0A-6690` 的年付授权并写回 `creem_orders.json`）。随后在测试机打开「授权」页，
     旧测试包（含 claim 轮询）会取到授权并自动解锁；若 localStorage 已清空，用新 3.1.4 包打开授权页
     即按机器码找回。也可只调用上面的 `GET /api/claim` 完成补单，不依赖应用在线。
   - 用新 3.1.4 包在应用「授权」页点购买并完成一笔测试付款：应自动绑定并解锁；若未解锁，查看
     `data/creem_webhook_log.jsonl`（记录每次回调的 `metadata_keys`、`claim_source`、`machine_source`）、
     `data/creem_orders.json` 与 Creem Dashboard 的 webhook 投递记录；手工兜底仍可在订单完成页粘贴机器码。
   - Windows 3.1.4 启动后任务管理器只应看到 `Seclus_Data.exe` + 2 个 `Seclus_Data_Worker.exe`（无窗口），
     不再弹出两个命令框；跑一单任务确认 worker 正常。

**上线后注意**
- `updates/latest.json` 升到 3.1.4 后，3.1.3 及更早客户端点“检查更新”会看到 3.1.4；3.1.3 及更早客户端
  没有自动解锁/隐藏窗口修复，需手动装一次 3.1.4（之后自动更新生效）。
- 旧 `dl/` 目录可保留（`/dl/*` 兼容别名优先按新清单解析到 `updates/`）；确认无回退需求后可清理。
- macOS 仍为 ad-hoc 签名（未公证），首次打开说明不变；Apple Developer ID 公证待 Secrets 配置。

**3.1.4 产物哈希（2026-12-16，与 `SHA256SUMS-3.1.4.txt` / `SHA256SUMS-macos*.txt` 一致）**

| 文件 | 字节 | SHA-256 |
| - | -: | - |
| `Seclus_Data_Setup_3.1.4_x64.exe` | 474,608,641 | `A93B6BCA1F15C73FC3182064C1862B2F6DAC019B9192D5C7B6D6CB02F2506C79` |
| `Seclus_Data-3.1.4-win64-portable.zip` | 525,352,452 | `1988191F1E17DAB200C168395BEF8A855A4E19007BD2B809A1C469F0E208142F` |
| `Seclus_Data-3.1.4-arm64.dmg` | 490,185,622 | `506EF83E66BEF4B1B1694082AB92B69A633A42C68B683B6015C9BECD3628674D` |
| `Seclus_Data-3.1.4-x64.dmg` | 546,103,419 | `E416D577895897758CFCCFC907A7886A3FECBA45F472AD221E052741443CCEEC` |

代码/测试修复提交：`cd0a6ff`（Windows 隐藏 worker + Creem 自动解锁加固）；macOS CI run `49736019589`。

macOS 首次打开原因、客户回复模板、Apple 签名/公证办理：`docs/ops/macos-gatekeeper-notarization.md`
与 `docs/ops/macos-signing-setup.md`。
