# 公网部署：只上线首页，不暴露在线工作台

## 入口

```text
/            首页（home.html）
/en/         English landing page
/app         仅本机 localhost 可用；公网返回 404
/console     仅本机 localhost 可用；公网返回 404
/en/app/     仅本机 localhost 可用；公网返回 404
```

首页不再包含“工作台 / Workbench / 打开工作台”链接。

## 公网启动

推荐使用：

```text
start-public.bat
```

它设置：

```text
V3_APP_HOST=0.0.0.0
V3_PUBLIC_SITE=1
```

也可以手动：

```powershell
$env:V3_APP_HOST="0.0.0.0"
$env:V3_PUBLIC_SITE="1"
python app\server.py
```

默认规则：

- `V3_APP_HOST` 是 `127.0.0.1` / `localhost` / `::1` 时，允许本机工作台；
- 绑定到其他地址时自动视为公网站点；
- 显式 `V3_PUBLIC_SITE=1` 强制公网站点；
- 显式 `V3_PUBLIC_SITE=0` 强制本机模式。

## 公网会拒绝的接口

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

因此公网只能看首页、下载、价格、授权页，不能上传文件或创建任务。

## 反向代理

如果 Nginx 把公网请求转发到本机 `127.0.0.1:8771`，必须在服务进程设置：

```text
V3_PUBLIC_SITE=1
```

否则服务端会按本机模式继续暴露 `/app`。

Nginx 仍建议只把 `/`、`/api/license/*`、`/api/health` 等公开路径转发出去，不要把整个 `/app` 暴露。

## 本机工作台

本机开发/使用仍用：

```text
http://127.0.0.1:8771/app
```

或 `start.bat`。
