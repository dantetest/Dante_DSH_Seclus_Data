# macOS「未打开 / 无法验证开发者」原因与处理方案（V3 海外版 / Seclus Data）

- 日期：2026-12-14
- 触发：客户下载 macOS 版后双击，出现「未打开 “Sanitized_Data” — Apple 无法验证 … 是否包含可能危害 Mac 安全或泄漏隐私的恶意软件。」（生产同名问题；V3 海外版为 `Seclus Data.app` 同款 Gatekeeper 拦截）
- 结论：**不是安装包损坏、不是功能缺失、不是架构下错**，是 macOS Gatekeeper 对**未经过 Apple 公证**的第三方应用的默认拦截。按指引放行一次即可；根本解决需要 Apple Developer ID 签名 + 公证。

## 1. 根因

- V3 海外版 macOS DMG 由 GitHub Actions 构建，签名步骤为 `codesign --force --deep --sign -`，即 **ad-hoc 签名**：没有 Apple Developer ID，也没有 notarization（公证）票据。
- 从浏览器 / 微信下载的 DMG 会带 `com.apple.quarantine` 隔离属性；未公证的 App 首次双击会被 Gatekeeper 拦下：
  - **macOS 15 Sequoia** 文案为「未打开 “Seclus Data” / Apple 无法验证 “Seclus Data”…」，弹窗只有「完成」按钮；**右键 →「打开」不再能直接绕过**，需要「系统设置 → 隐私与安全性 → 仍要打开」，或终端移除隔离属性。
  - macOS 13/14 仍可右键 App →「打开」→「仍要打开」。
- 2026-12-14 之前：DMG 只有 `Seclus Data.app`（没有 Applications 快捷方式、没有首次打开说明），下载页只有一句过时的“右键打开”，FAQ 也没有对应条目 —— 客户很容易卡住。
- 这不是个例：**每个通过浏览器 / 微信下载的 Mac 客户首次都会遇到**。

## 2. 立即处理（给客户的回复，可直接复制）

### English (for overseas customers)

```text
This is not a damaged download. macOS Gatekeeper blocks apps that are not yet
notarised by Apple; allow it once:

1. Open the DMG and drag "Seclus Data.app" into the Applications folder.
2. Double-click the app; if it is blocked, click "Done".
3. Open System Settings -> Privacy & Security, scroll down to "Security", find the
   blocked "Seclus Data" notice and click "Open Anyway" -> Touch ID / password -> Open.
   (On macOS 13/14 you can also right-click the app -> Open -> Open.)
4. If no "Open Anyway" button appears, open Terminal and run:
     xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"
   then open the app again.
5. Chip: Apple silicon (M-series) uses the arm64 DMG; Intel uses x64 (check: uname -m).

The DMG also contains "How to open on macOS.txt" with the same steps.
After the first launch, macOS remembers the choice and later launches open normally.
We are preparing Apple Developer ID signing and notarisation so future builds
open with a double-click. Questions: contact@blctek.com
```

### 中文

```text
这个提示不是安装包损坏，是 macOS 对“尚未经过 Apple 公证”的第三方软件的默认拦截，放行一次即可：

1. 先把 Seclus Data.app 拖进「应用程序」文件夹。
2. 双击打开；弹窗点「完成」；打开「系统设置 → 隐私与安全性」，往下滚到「安全性」，
   找到 Seclus Data 被阻止的提示，点「仍要打开」→ 输入开机密码 / Touch ID → 再点「打开」。
3. 如果找不到「仍要打开」：打开「终端」，执行：
     xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"
   然后重新打开 App。（macOS 13/14 也可以右键 App →「打开」→「仍要打开」。）
4. 芯片：Apple 芯片（M 系列）下载 arm64，Intel 下载 x64（终端 uname -m 可看：arm64 / x86_64）。

DMG 内也带 How to open on macOS.txt 说明。首次放行后系统会记住，之后双击即可。
我们正在推进 Apple 正式签名与公证，后续版本不再需要这一步。
```

高级备选（不想点系统设置时；`curl` 下载不经过浏览器隔离，再清一次隔离属性）：

```bash
# Apple 芯片用 arm64；Intel 把文件名换成 x64
curl -L -o /tmp/Seclus_Data.dmg https://seclus.blctek.com/dl/mac-arm64
hdiutil attach /tmp/Seclus_Data.dmg
cp -R "/Volumes/Seclus Data/Seclus Data.app" /Applications/
hdiutil detach "/Volumes/Seclus Data"
xattr -dr com.apple.quarantine /Applications/Seclus\ Data.app
open "/Applications/Seclus Data.app"
```

注意 / 不要做：

- **不要**让客户执行 `sudo spctl --master-disable`（全局关闭 Gatekeeper，不安全，也不解决签名问题）。
- 受管 Mac（公司 MDM/安全策略）可能隐藏「仍要打开」：需要 IT 放行，或改用已公证版本。
- 若提示变成「已损坏，无法打开」：先重新下载并核对 DMG SHA-256，再执行 `xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"`；仍不行检查是否下错架构（arm64 / x64）。

## 3. v3.1.2 已做的修复（免签名阶段的客户体验）

1. **DMG 内容**（CI 与 `desktop/build_mac.sh` 同步改）：
   - `Seclus Data.app`
   - `Applications` 快捷方式（`ln -s /Applications`，拖入即安装）
   - `How to open on macOS.txt`（英文 + 中文首次打开说明：Sequoia 路径、13/14 右键、`xattr` 命令、芯片选择、数据目录、试用指引）
2. **站点指引**：
   - `/en/download`、`/download`：新增 macOS 首次打开说明块（`#mac-first-open`），按 macOS 15 Sequoia 写清「系统设置 → 隐私与安全性 → 仍要打开」，并保留 13/14 右键与终端 `xattr` 兜底；中文下载页改为静态直链（不依赖 `/updates/latest.json`，JS 关闭/配置缺失也能下载）。
   - `/en/faq`、`/faq`：新增 **Q11**（含 FAQ JSON-LD），并同步数量 10→11。
   - `/en/docs`、`/docs`：安装章节新增 macOS 首次打开说明。
3. **CI 预留 Apple 签名 / 公证**（详见 `macos-signing-setup.md`）：
   - 配置 `MACOS_CERT_P12_BASE64` 等 Secrets 后，自动 Developer ID 签名 + `notarytool` 公证 + `stapler` 装订 + `spctl` 验证；
   - 未配置时自动回退 ad-hoc（测试构建不阻塞）。
   - DMG 制作加入 `hdiutil` 「Resource busy」3 次重试；上传前挂载 DMG 验收（Applications 快捷方式、说明文件、`Info.plist` 版本、从挂载卷启动健康检查）。
4. **版本**：Windows + macOS 统一为 **3.1.2**（功能同 3.1.1；本次仅 macOS 首次打开体验与构建可靠性改动）。

## 4. 方案对比

| 方案 | 成本/周期 | 用户体验 | 建议 |
|---|---|---|---|
| A. 维持 ad-hoc + DMG 内说明 / Applications 快捷方式 + 下载页与 FAQ 指引（现状 + v3.1.2） | 0 元 / 已完成 | 首次需按步骤放行；受管 Mac 可能过不了 IT | 已做；先止血 |
| B. Apple Developer Program + Developer ID 签名 + 公证 | **¥688/年**；个人 1–3 天 / 组织 1–2 周（D-U-N-S） | **双击即开、无警告**，系统显示已验证开发者 | **推荐**；CI 已就绪，拿到 Secrets 即可出公证版 |
| C. Mac App Store | 需审核/上架改造 | 无警告，但周期与合规要求高 | 暂不推荐 |

> 参考：Apple 官方 [在 Mac 上安全地打开 App](https://support.apple.com/zh-cn/102445)、
> [分发前对 macOS 软件进行公证](https://developer.apple.com/cn/documentation/Security/notarizing-macos-software-before-distribution)。

## 5. 若走方案 B：落地清单

1. 注册 Apple Developer Program（个人或组织）；记下 **Team ID**。
2. 创建 `Developer ID Application` 证书并导出 `.p12`；在 App Store Connect 创建 API Key（`.p8`，记 Key ID / Issuer ID）。
3. 在仓库 `dantetest/Dante_DSH_Seclus_Data` → Settings → Secrets and variables → Actions 配置：
   `MACOS_CERT_P12_BASE64`、`MACOS_CERT_PASSWORD`、`MACOS_KEYCHAIN_PASSWORD`、`MACOS_SIGN_IDENTITY`、`ASC_KEY_ID`、`ASC_ISSUER_ID`、`ASC_KEY_P8_BASE64`。
4. 触发 `build-desktop-macos`（或打 tag）：CI 自动签名 → 公证 → staple → 验证；若公证被拒会自动拉 `notarytool log`。
5. 用一台干净 Mac 从浏览器下载 DMG → 拖入 Applications → 双击：应无警告；`spctl -a -vv` 显示 `accepted / Notarized Developer ID`。
6. 更新下载页/FAQ 文案为“已公证，双击即开”，保留旧版 `xattr` 指引作为老 DMG 兜底。

## 6. 当前状态（2026-12-14）

- 仓库 / 站点源文件已是 **v3.1.2**：DMG staging（Applications + `How to open on macOS.txt`）、CI 签名/公证预留、下载页/FAQ/文档指引已就绪。
- 未配置 Apple 证书 → 当前构建仍走 **ad-hoc**（Gatekeeper 提示仍会出现，但有 DMG 内说明 + 下载页/FAQ 指引）。
- 生产站点 `seclus.blctek.com` 当前线上仍是旧版（v1.5.5）；v3.1.2 需按 `docs/PUBLIC_DEPLOY.md` 同步到服务器并重启后生效。
- 待决策：是否申请 Apple Developer Program 并配置 Secrets（方案 B），出“双击即开”的公证版。
