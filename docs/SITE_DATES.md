# 站点日期（Last updated / 最后更新）同步规则

> 适用：`seclus.blctek.com`（`app/web` 静态页 + `sitemap.xml`）
> 工具：`scripts/site_dates.py`；测试：`tests/test_site_dates.py`
> 当前 `SITE_DATE`：**2026-12-14**

## 为什么要这个

页脚日期写死在 HTML 里，改页面时容易漏改（例如首页右下角仍显示 `Last updated 2026-12-01`）。
现在改为**单一来源 + 脚本批量同步 + 校验**，避免手工逐个改。

## 规则

| 页面类型 | 判定 | 页脚日期 |
|---|---|---|
| 普通页面（EN + ZH） | 无 `Effective` / `VERSION` 标记 | = `SITE_DATE`（站点内容更新日） |
| 法务页（当前 10 页） | 含 `Effective` 日期 + `LEGAL · VERSION` | = 该页自己的 **Effective 日期**（不随站点日期变） |
| `sitemap.xml` | 法务 URL → 法务 Effective；其余 → `SITE_DATE` | 自动跟随 |

- 单一来源：仓库根 `SITE_DATE`（`YYYY-MM-DD`，Asia/Shanghai）。
- 法务页：`en/terms`、`en/refund`、`en/privacy`、`en/eula`、`en/aup`、`en/company`、`en/dpa`、`en/cookies`、`en/export`、`en/security/vdp`；
  它们的 Effective 当前为 `2026-12-11`（v1.3）。只有法务正文/生效日改动时才更新这一日期，脚本会校验页脚与 Effective 一致。
- 无页脚日期的独立页（不参与同步）：`en/app/index.html`、`en/demo_workspace.html`、`en/purchase.html`、`en/order-complete.html`、
  `en/order-cancelled.html`、`demo_workspace.html`、`google6ad09676bb70d670.html`、`index.html`。

## 什么时候运行

**任何 `app/web` 内容改动（页面、文案、动画、法务页）后、提交/部署前**：

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python -X utf8 scripts\site_dates.py --set              # 默认今天（Asia/Shanghai）；也可 --date 2026-12-14
python -X utf8 scripts\site_dates.py --check            # 必须 PASS
python -m pytest -q tests\test_site_dates.py
```

- `--set` 会：写 `SITE_DATE`；把 49 个普通页页脚改成站点日期；把 10 个法务页页脚对齐各自 Effective；同步 36 条 sitemap lastmod。
- `--check` 会：逐页校验页脚日期、法务页 Effective 一致性、sitemap lastmod；不一致直接退出码 1。
- 部署前 `--check` 不过，不要部署。
- 只想确认当前状态、不改文件：只跑 `--check`。

## 新页面 / 新法务页

- 新普通页：加页脚 `<span>Last updated YYYY-MM-DD</span>`（EN）或 `<span>最后更新 YYYY-MM-DD</span>`（ZH），然后跑 `--set`。
- 新法务页：在页面加 `<div class="k mono">Effective</div><div class="v">YYYY-MM-DD</div>` 与 `LEGAL · VERSION …` 标记，
  页脚用同一日期；脚本会自动把它归为法务页并校验；如进 sitemap，lastmod 会自动用 Effective。
- 新独立页（不想要页脚日期）：不用加 span，脚本会跳过并在输出中列出。

## 部署联动（seclus.blctek.com）

V3 站点不是自动部署，部署前顺序：

1. `python scripts/site_dates.py --set` → `--check` → `pytest tests/test_site_dates.py`
2. 提交并推送 Gitea `main`（`https://gitea.blctek.com:8443/baoluo/V3_APP.git`）
3. 按 `docs/PUBLIC_DEPLOY.md` 把最新 `V3_APP`（至少 `app/web` + `app/server.py`）同步到 `/srv/seclus/V3_APP/`，重启 `seclus-v3`
4. 线上验证：`https://seclus.blctek.com/` 右下角 `Last updated`、`/zh/` 的 `最后更新` 应为 `SITE_DATE`；法务页为各自 Effective。

> 本次（2026-12-14）已把全站普通页与 sitemap 同步到 `2026-12-14`，法务页保持 `2026-12-11`。
> 线上是否已生效取决于部署步骤；`--check` 只校验仓库文件，不校验线上。
