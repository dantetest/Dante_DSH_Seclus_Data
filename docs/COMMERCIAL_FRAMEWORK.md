# V3 试用 / 授权 / 商业服务基础框架

## 状态

当前 V3_APP 已完成**客户端侧**框架：

- 稳定机器码；
- 3 天一次性本地试用；
- 任务创建强制授权校验；
- 授权导入 + Ed25519 验签 + 机器码绑定；
- `commercial_url` 配置入口；
- 本地 mock 商业服务，用于端到端联调。

真实支付、服务端一次性试用、订单审计、退款和风控仍属于海外服务器阶段。

## 1. 机器码

首次启动生成并持久化：

```text
data/machine.json
```

格式：

```text
V3-B98A-4E98-4F0A-6690
```

来源：

- Windows `MachineGuid`；
- 不可用时用主机名 + MAC 地址；
- 只保存 SHA-256 截断哈希，不保存原始硬件标识。

后续所有状态、授权、订单共用同一机器码。

## 2. 3 天试用

```http
POST /api/trial/start
```

规则：

- 每个本机只能开始一次；
- 开始后写：
  ```json
  {
    "state": "trial",
    "trial_used": true,
    "expires": "...",
    "trial": {...},
    "machine": "V3-..."
  }
  ```
- 重复调用返回：
  ```json
  { "error": { "code": "trial_already_used" } }
  ```

本地试用是弱防，删 `data/license.json` 仍可重置；正式收费必须由服务端记录一次性试用。

## 3. 强制校验

`POST /api/jobs` 在创建任务前检查：

```text
trial 有效   -> 允许
paid 有效    -> 允许
free/过期    -> 402 license_required
```

测试：

```powershell
curl -X POST http://127.0.0.1:8771/api/jobs `
  -H "Content-Type: application/json" `
  -d '{"upload_id":"none"}'
```

未授权时返回 402，而不是继续处理文件。

内部测试可临时关闭：

```powershell
set V3_PAYWALL=0
```

## 4. 授权导入

支持三种字段名：

```json
{ "content": "V3...." }
{ "key": "V3...." }
{ "license": "V3...." }
```

校验：

- Ed25519 签名；
- `product == V3_APP`；
- 未过期；
- 机器码匹配（license 内 machine 非空时）。

授权写为：

```text
state = paid
license.machine = 本机机器码
```

## 5. commercial_url

`GET /api/license/status` 返回：

```json
{
  "state": "free",
  "machine_code": "V3-...",
  "commercial_url": "",
  "purchase_url": "",
  "paywall_enabled": true,
  "trial": {"used": false},
  "license": {}
}
```

配置：

```text
V3_COMMERCIAL_URL=https://buy.example.com
V3_PURCHASE_URL=https://buy.example.com
```

为空时：

- 授权页不显示“扫码升级”；
- 购买页显示“购买入口尚未配置”；
- 人工授权仍可用。

## 6. 本地 mock 商业服务

启动：

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python tools\mock_commercial.py
```

另一个窗口启动 V3：

```powershell
set V3_COMMERCIAL_URL=http://127.0.0.1:8787
start.bat
```

mock 实现：

```text
GET  /api/catalog
POST /api/orders
GET  /api/orders/{order_no}
POST /api/mock/pay
```

流程：

```text
授权页 -> 购买 -> mock 订单 -> mock 支付 -> 返回 Ed25519 license
  -> V3 自动导入 -> state=paid
```

mock 使用 `license/issuer_private.pem`，仅限本机开发；**不能**作为生产签名服务。

## 7. 海外服务器阶段

保持客户端 API 不变，替换商业服务：

```text
V3 -> commercial_url -> 海外服务
                       -> Stripe/Paddle/PayPal
                       -> webhook
                       -> 服务端签发 license
                       -> V3 自动导入
```

服务端需要补：

- 订单数据库；
- 支付 webhook 验签；
- 一次性试用记录；
- 生产 Ed25519 私钥；
- 退款/撤销；
- 机器码绑定；
- 速率限制与审计。

## 8. 安全边界

- 私钥不得进入安装包；
- 本地试用不能作为收费版唯一防绕过手段；
- `V3_PAYWALL=0` 只是内测；
- 真实收费前必须完成服务端试用/授权校验。
