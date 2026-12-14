# macOS Apple 签名 + 公证 · 办理与落地方案（V3 海外版 / Seclus Data）

> 目标：把 macOS DMG 从「ad-hoc 签名、未公证」升级为 **Developer ID 签名 + Apple 公证（notarized + stapled）**，
> 让客户从浏览器下载后**双击即开、不再出现「未打开 / 无法验证开发者」**。
> 费用：**Apple Developer Program ¥688/年**（中国大陆）；公证不额外收费。
> 相关：[macOS Gatekeeper 原因与处理](macos-gatekeeper-notarization.md)。

## 0. 总览：谁做什么

| 步骤 | 谁 | 大约耗时 |
|---|---|---|
| 1. 注册 Apple Developer Program（个人或组织） | 你（Apple ID、付款、身份/公司资料） | 个人 1–3 天；组织 1–2 周（D-U-N-S） |
| 2. 创建 `Developer ID Application` 证书并导出 `.p12` | 你（Mac，Xcode 或钥匙串） | 30–60 分钟 |
| 3. 创建 App Store Connect API Key（`.p8`） | 你（网页） | 10 分钟 |
| 4. 7 个值写入 GitHub Actions Secrets | 你（**不发聊天明文**） | 10 分钟 |
| 5. 跑签名 / 公证构建、验收、发布 | 我（CI 已准备好，见 §5） | 约 1–2 小时 |
| 6. 干净 Mac 验证（浏览器下载 → 双击） | 你 / 一台干净 Mac | 10 分钟 |

## 1. 注册 Apple Developer Program

入口：<https://developer.apple.com/programs/enroll/>（中国大陆也可用「Apple Developer」App 注册/续订，¥688/年）。

| | 个人 Individual | 组织 Organization |
|---|---|---|
| 速度 | **约 1–3 天** | 约 1–2 周（需 D-U-N-S） |
| 材料 | Apple ID（开 2FA）、实名、信用卡 | 营业执照、公司英文名/地址、D-U-N-S、公司网站、企业邮箱 |
| 签名显示 | `Developer ID Application: <姓名> (TeamID)` | `Developer ID Application: <公司英文名> (TeamID)` |
| 适合 | 快速解决 | 律所/医院/企业客户，主体更可信 |

- 公司英文名/地址建议与 D-U-N-S 一致；网站填 `https://seclus.blctek.com`；联系人邮箱建议 `contact@blctek.com`。
- 注册后记下 **Team ID**（10 位，Membership details）。

## 2. 创建 `Developer ID Application` 证书（导出 .p12）

**方式 A（Xcode）**：Xcode → Settings → Accounts → 登录 Apple ID → 选团队 → Manage Certificates… → `+` → **Developer ID Application**；然后在「钥匙串访问 → 我的证书」右键该证书 → 导出 `.p12`（设强密码）。

**方式 B（不装 Xcode）**：钥匙串访问 → 证书助理 → 从证书颁发机构请求证书（生成 CSR）→ <https://developer.apple.com/account/resources/certificates/list> → `+` → **Developer ID Application** → 上传 CSR → 下载 `.cer` → 双击导入 → 导出 `.p12`。

> 证书有效期约 1 年，到期前重签即可（Team ID 不变，已安装客户不受影响）。

## 3. 创建 App Store Connect API Key（给 `notarytool` 用）

<https://appstoreconnect.apple.com> → **Users and Access** → **Integrations** → **App Store Connect API** → Team Keys → `+`（权限 App Manager 或 Admin）→ 下载 `AuthKey_XXXXXXXXXX.p8`（只能下载一次）→ 记下 **Key ID** 与 **Issuer ID**。

## 4. 配置 GitHub Actions Secrets

仓库：`dantetest/Dante_DSH_Seclus_Data`（V3 海外版）→ Settings → Secrets and variables → Actions → New repository secret。

| Secret 名 | 值 | 说明 |
|---|---|---|
| `MACOS_CERT_P12_BASE64` | `developerID_application.p12` 的 Base64（单行） | 证书 + 私钥；**配置即启用签名/公证模式** |
| `MACOS_CERT_PASSWORD` | 导出 `.p12` 时设的密码 | |
| `MACOS_KEYCHAIN_PASSWORD` | 随机串（如 `openssl rand -base64 24`） | CI 临时 keychain 密码 |
| `MACOS_SIGN_IDENTITY` | `Developer ID Application: <名称> (TEAMID)` | 不填则 CI 自动找第一个 Developer ID Application |
| `ASC_KEY_ID` | API Key 的 Key ID | |
| `ASC_ISSUER_ID` | API Key 的 Issuer ID | |
| `ASC_KEY_P8_BASE64` | `AuthKey_XXXXXXXXXX.p8` 的 Base64（单行） | |

Base64 生成：

```powershell
# Windows PowerShell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\path\developerID_application.p12")) | Set-Clipboard
[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\path\AuthKey_XXXXXXXXXX.p8")) | Set-Clipboard
```

```bash
# macOS / Linux
base64 -i developerID_application.p12 | tr -d '\n' | pbcopy
base64 -i AuthKey_XXXXXXXXXX.p8 | tr -d '\n' | pbcopy
```

安全要求：证书/密码/Key 只放 GitHub Secrets 或密码管理器；**不进仓库、不发微信/聊天明文**；定期轮换 API Key，证书丢失可在 Apple 后台吊销重签。

## 5. CI 已准备的内容（`.github/workflows/build-macos.yml`）

- 有 `MACOS_CERT_P12_BASE64` → 导入临时 keychain → 用 Developer ID Application 签嵌套可执行（`Seclus_Data_Worker` / `Seclus_Data_MCP` / `Seclus_Data`）再 `--deep` 签整包（`--options runtime --timestamp`）→ `codesign --verify --deep --strict`。
- 无证书 → 自动回退 ad-hoc（测试包不阻塞）。
- DMG：staging = `Seclus Data.app` + `Applications` 快捷方式 + `How to open on macOS.txt`；有证书时对 DMG 签名。
- 公证：`xcrun notarytool submit --key AuthKey.p8 --key-id --issuer --wait`；失败自动拉 `notarytool log`；成功后 `xcrun stapler staple` + `validate`。
- 验证：`spctl -a -vv`（DMG 与挂载后的 App 应 `accepted` / `Notarized Developer ID`）、`codesign -dv` 打印 Authority/Runtime；挂载 DMG 再跑一次启动健康检查。
- 清理临时 keychain。

> 说明：目前只实测了 ad-hoc 回退路径（CI 双架构 success）；Developer ID 路径要等 Secrets 配好才能实际跑通，若公证被拒按 `notarytool log` 修嵌套签名（常见：`--deep` 未覆盖的 dylib/framework，需要显式补签）。

## 6. 时间与费用

| 项 | 费用 | 时间 |
|---|---|---|
| Apple Developer Program（个人或组织） | **¥688/年** | 个人 1–3 天；组织 1–2 周 |
| Developer ID 证书 + API Key | 0 | 约 1 小时 |
| 首次签名/公证构建 | 0 | CI 15–25 分钟 + 公证 2–15 分钟 |
| 每次发版公证 | 0 | CI 自动（每架构 2–15 分钟） |

## 7. 常见问题

- **D-U-N-S 查不到/要等**：Apple 注册流程可提交申请（D&B 5–14 天）；赶时间先个人账号。
- **公证会不会被拒**：常见原因是嵌套可执行/dylib 未签、缺 hardened runtime、时间戳失败；CI 会拉 `notarytool log`，逐项修。
- **公证成功但仍有警告**：确认 DMG 已 `stapler staple`，且用户下载的是新 DMG（新文件名/新 SHA-256）；老 DMG 仍按旧指引。
- **证书/账号过期**：新版本不能签名，旧版本已装用户不受影响；提前续费重签。
- **能不能不买账号？** 可以继续 ad-hoc + DMG 内说明 + 下载页/FAQ 指引（v3.1.2 已做）；但每个 Mac 客户首次都会被拦，受管 Mac 可能过不了 IT。

## 8. 参考（Apple 官方）

- [Apple：在 Mac 上安全地打开 App](https://support.apple.com/zh-cn/102445)
- [Apple：分发前对 macOS 软件进行公证](https://developer.apple.com/cn/documentation/Security/notarizing-macos-software-before-distribution)
- [Apple Developer Program 注册](https://developer.apple.com/programs/enroll/)
- [App Store Connect API Keys](https://appstoreconnect.apple.com/access/integrations/api)

## 9. 待办（你）

1. 决定主体：**个人**（快）或 **组织**（需 D-U-N-S，显示公司名）。
2. 注册 Apple Developer Program（¥688/年）。
3. 按 §2、§3 生成 `.p12` 与 `.p8`，按 §4 填好 7 个 GitHub Secrets。
4. 告诉我“Secrets 已就绪” → 我触发签名/公证构建、验收并更新发布（建议下一版 3.1.3，Windows + macOS 统一）。

## 10. 当前状态（2026-12-14）

- CI 已完成：签名/公证预留（自动判断 Secrets）、DMG staging（Applications + 首次打开说明）、hdiutil 重试、挂载 DMG 验收。
- ad-hoc 路径已跑通（v3.1.2 双架构 DMG；Gatekeeper 提示仍在，但 DMG 内说明 + 下载页/FAQ 指引已生效）。
- 尚未执行：Developer ID 签名 + 公证（等 7 个 Secrets）。
- 站点发布：`seclus.blctek.com` 不是自动部署，需按 `docs/PUBLIC_DEPLOY.md` 同步 `/srv/seclus/V3_APP/`（含 `dl/` 里 4 个包）并重启 `seclus-v3`。
