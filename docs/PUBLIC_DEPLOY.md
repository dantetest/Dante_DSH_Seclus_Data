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

## v3.1.3 上线清单（2026-12-14，自动更新 + macOS 首次打开）

> 当前线上仍是 v1.5.5；本次为手动部署。完整命令、验收与回滚见交付目录
> `V3_安装包_v3.1.3_2026-12-14/部署清单_v3.1.3.md`；构建与验证记录见 `docs/PACKAGING.md` §14。
> 自动更新设计见 `docs/ops/auto-update.md`。

必须同步：

1. `app/web/`（新下载页 `#mac-first-open`、latest.json 渐进增强、FAQ Q11/Q12、docs、changelog、
   3.1.3 哈希，以及 **`app/web/updates/latest.json`**）；
2. `app/server.py`（`/dl/*` 映射 3.1.3；`/api/update/*` 新更新逻辑；`/updates/latest.json` no-store）；
3. 4 个包放入 `/srv/seclus/V3_APP/dl/`：
   - `Seclus_Data_Setup_3.1.3_x64.exe`
   - `Seclus_Data-3.1.3-win64-portable.zip`
   - `Seclus_Data-3.1.3-arm64.dmg`
   - `Seclus_Data-3.1.3-x64.dmg`
4. `sudo systemctl restart seclus-v3`，再按清单做线上验证：
   - `/updates/latest.json` 返回 3.1.3 且 `Cache-Control: no-store`；
   - `/en/download`、`/download` 含 `updates/latest.json` 与 4 个包哈希；
   - `/dl/*` 206；`/api/update/check`（POST）在服务器本机/桌面端可用；
   - 用上一版客户端（3.1.2）升级到 3.1.3 后点「检查更新」验证。

macOS 首次打开原因、客户回复模板、Apple 签名/公证办理：`docs/ops/macos-gatekeeper-notarization.md`
与 `docs/ops/macos-signing-setup.md`。
