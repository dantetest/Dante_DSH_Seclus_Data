# V3_APP 独立仓库说明

## 已完成

`V3_APP` 已在原路径初始化为独立 Git 仓库，并推送到公司 Gitea：

```text
本地仓库：D:\DSH_DESKTOP_WORKSPACE\V3_APP
远端：    https://gitea.blctek.com:8443/baoluo/V3_APP.git
分支：    main
首次提交：248e5b6 V3_APP standalone baseline: locale selector, visual gates, restore, tests
```

当前仓库状态：

```text
git rev-parse --show-toplevel
=> D:/DSH_DESKTOP_WORKSPACE/V3_APP

git status --short
=> clean
```

没有复制到其他目录。现有 DSH 会话、原路径、8771 服务都不变。

## 生产父仓库保护

父仓库：

```text
D:\DSH_DESKTOP_WORKSPACE
```

已在其本地 `.git/info/exclude` 加入：

```text
V3_APP/
```

- 只影响本地父仓库，不会进入生产提交；
- 父仓库 `git status -- V3_APP` 为空；
- 生产 remote 未改动；
- 不要在生产父仓库执行 `git add -A`。

## 已排除内容

`.gitignore` 已排除：

| 内容 | 原因 |
|---|---|
| `data/` | 运行时 job/上传/导出/审计，约 3GB，可能含 PII |
| `out/` | 测试截图/报告，约 300MB |
| `packaging/dist/` | 安装包/zip，约 900MB |
| `packaging/build/` | 构建中间件 |
| `logs/` | 运行日志 |
| `license/issuer_private.pem` | 私钥，绝不能入库 |
| `app/web/downloads/` | 生产版安装包，不是 V3 源码 |
| `app/web/_backup_*/` | UI 编辑备份 |
| `eval/prod_corpus_*` | 指向生产 fixtures 的本地评估清单 |
| `update_manifest.json` | 本机签名更新清单 |
| `*.zip` / `*.exe` / `*.msi` | 发布包应走 Gitea Releases |

## 模型 LFS

`engine/zy_v3/models/` 已按 Git LFS 推送：

```text
5 个模型文件，约 434 MB
```

远端已启用 LFS。当前 LFS 对象在 Gitea 上可拉取。

## 推送前检查

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python tools\repo_preflight.py
git status --short
```

期望：

```text
RESULT: OK (no private runtime/secret files outside ignored paths)
git status => clean
```

## 日常提交

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
git add <files>
git commit -m "message"
git push
```

## 发布包

`packaging/dist/V3_APP.zip` 不进 Git。正确做法：

```text
Gitea Releases -> 上传 zip -> tag 引用
```

## 许可证/资产注意

- `engine/zy_v3/models` 有 Apache-2.0 模型，但 stamp 仍为
  `upstream-limited`；
- `app/web` 是从生产 UI 复制来的页面/字体/资产，内部 Gitea 可放；
  对外分发前要确认字体和 UI 资产的授权；
- 不要把生产 `Sanitized_Data` 源码或 release 二进制放进 V3 仓库。

## 当前结论

- V3_APP 已经是独立 Git 仓库；
- 已推送 Gitea `baoluo/V3_APP`；
- 现有 DSH 会话与 8771 服务不受影响；
- 生产父仓库未被污染；
- 私钥、运行数据、发布包未入库；
- 模型通过 LFS 管理。
