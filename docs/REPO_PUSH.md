# V3_APP 独立仓库推送说明

## 结论：现在不能从 `V3_APP` 直接 push

`D:\DSH_DESKTOP_WORKSPACE\V3_APP` 只是**物理上的独立目录**，不是独立 Git 仓库。

当前事实：

```text
git -C D:\DSH_DESKTOP_WORKSPACE\V3_APP rev-parse --show-toplevel
=> D:/DSH_DESKTOP_WORKSPACE
```

也就是说：

- `V3_APP` 位于生产工作区的父 Git 仓库内；
- 父仓库已有公司 Gitea 与 GitHub remote；
- `V3_APP/` 目前是 untracked；
- 在父仓库执行 `git add -A` 会把 V3 和生产文件混在一起；
- 从 `V3_APP` 直接 `git push` 会使用父仓库 remote，不能保证只推 V3。

**不要在生产父仓库里直接提交 V3。**

## 推荐方式：把 V3_APP 复制到父仓库之外

推荐路径：

```text
D:\V3_APP_GITEA
```

复制时排除运行时、构建产物、模型缓存：

```powershell
robocopy D:\DSH_DESKTOP_WORKSPACE\V3_APP D:\V3_APP_GITEA /E `
  /XD data out logs .pytest_cache __pycache__ packaging\dist packaging\build app\web\downloads
```

或者继续使用当前路径，但在 `V3_APP` 内单独 `git init`，并在父仓库本地
`.git/info/exclude` 加入 `V3_APP/`。这不会改生产代码，但仍有嵌套仓库风险，
因此更推荐复制出去。

## 初始化独立仓库

```powershell
cd D:\V3_APP_GITEA
git init -b main
git lfs install
git add .gitignore .gitattributes
git add .
git status
```

## Gitea remote

在公司 Gitea 新建独立仓库，例如：

```text
https://git.blctek.com:8443/baoluo/V3_APP.git
```

不要推到现有的：

```text
baoluo/DSH_DESKTOP_WORKSPACE.git
```

配置：

```powershell
git remote add origin https://git.blctek.com:8443/baoluo/V3_APP.git
git push -u origin main
```

## 必须排除

已在 `.gitignore` 中排除：

| 内容 | 原因 |
|---|---|
| `data/` | 运行时 job/上传/导出/审计，约 3GB，可能含 PII |
| `packaging/dist/` | 安装包/zip，约 900MB |
| `out/` | 测试截图/报告，约 300MB |
| `logs/` | 运行日志 |
| `license/issuer_private.pem` | **私钥，绝对不能入库** |
| `license/*private*` / `*.key` / `*.pfx` | 私钥材料 |
| `app/web/downloads/` | 生产版安装包，不是 V3 源码 |
| `eval/prod_corpus_*` | 指向生产 fixtures 的本地评估清单 |
| `*.zip` / `*.exe` / `*.msi` | 发布包应走 Gitea Releases |

如果私钥曾经进入任何提交，必须立即轮换签名密钥。

## 模型权重

`engine/zy_v3/models/` 约 **434MB**，不适合普通 Git。

当前 `.gitattributes` 已按 LFS 标记：

```text
engine/zy_v3/models/**/*.onnx
engine/zy_v3/models/**/*.safetensors
engine/zy_v3/models/**/*.pth
engine/zy_v3/models/**/*.pt
engine/zy_v3/models/**/*.bin
```

前提：

1. 公司 Gitea 已启用 Git LFS；
2. 仓库配额足够（至少预留 1GB）。

如果不能启用 LFS，则不要提交模型，改为：

- 模型放 Gitea Releases；
- 仓库内只保留 `manifest.json` + `fetch_models.ps1`；
- 首次运行前下载模型。

## 发布包

`packaging/dist/V3_APP.zip` 约 457MB，不能进 Git。

正确做法：

```text
Gitea Releases -> 上传 zip -> 仓库 tag 引用
```

## 许可证/资产注意

- `engine/zy_v3/models` 有 Apache-2.0 模型，但 stamp 仍为
  `upstream-limited`；
- `app/web` 是从生产 UI 复制来的页面/字体/资产，内部 Gitea 可放；
  对外分发前要确认字体和 UI 资产的授权；
- 不要把生产 `Sanitized_Data` 的源码或 release 二进制放进 V3 仓库。

## 推送前检查

```powershell
cd D:\V3_APP_GITEA
python tools\repo_preflight.py
git status --short
git ls-files | Select-String "data/|packaging/dist|issuer_private"
```

期望：

```text
RESULT: OK
没有 data/、dist/、私钥
模型走 LFS
```

## 当前结论

- **V3_APP 代码是独立的，但 Git 上不是独立仓库；**
- **现在直接 push 不安全；**
- 先复制到父仓库外或初始化独立仓库；
- 启用 Gitea LFS；
- 私钥/运行数据/发布包绝不入库；
- 推到新仓库 `V3_APP.git`，不要推到生产仓库。
