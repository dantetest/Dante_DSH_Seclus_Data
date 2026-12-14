# 首页 kinetic 动画修复（2026-12-14）

## 问题

线上首页 `The name stays. / Release the file.` 的动画：

- 横条 29% 高、缝隙小，遮罩把字遮死，缺少“意会”感；
- `name → ID` 时横条随短词宽度瞬间缩水，字落在横条外；
- `#kineticTarget` 由 220ms 轮询驱动，换词与 TARGET 不同步；
- 词露出停留 4.8s 过长，遮盖只有约 0.65s 过短。

## 修复后的节奏（按产品要求）

1. **词露出**：新词显示，停留约 1.8s 让人看清/意会；
2. **低遮盖**：3 条 20% 高横条依次盖上，暗缝约 20%，字仍可读；遮盖约 1.1s；
3. **换新词、不遮盖**：横条瞬间撤掉，新词以干净状态出现；TARGET 同 tick 更新；
4. **停一会再遮盖**：新词停留约 1.8s，再进入下一次遮盖。

遮罩不是真实遮盖，而是“低遮盖 + 大意会”的视觉标点。

## 文件

- `app/web/assets/v5.js`：重写 kinetic 节奏；移除 220ms 轮询和 min-width 锁宽；换词与 TARGET 同 tick；
- `app/web/assets/v5.css`：3 条 20% 高横条（大暗缝），`.is-resetting` 换词瞬间撤条；横条过渡 `.42s`，第 2/3 条延迟 `.18s/.36s`；
- `app/web/en/index.html`、`app/web/home.html`：`?v=20261214-kinetic2` 缓存戳。

## 验证

- 词与 TARGET 同一 tick；换词时横条为 0，新词无遮盖；
- 360/390/768/1440 无横向滚动；`/en/`、`/zh/` 无 pageerror；
- `prefers-reduced-motion` / `?static=1` 不启动循环。

## 部署

线上 `v5.js/css` 缓存 `max-age=86400`，首页已加 `?v=20261214-kinetic2`；部署后确认加载新 query，必要时清缓存/重启。

站点日期：本次首页/全站普通页页脚已同步到 `2026-12-14`（`SITE_DATE`；法务页跟随各自 Effective `2026-12-11`），
sitemap lastmod 已同步；规则与校验命令见 `docs/SITE_DATES.md`（`scripts/site_dates.py --check`）。

修复包：`D:\DSH_DESKTOP_WORKSPACE\V3_Homepage_Animation_Fix_20261214`。
