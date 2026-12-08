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
