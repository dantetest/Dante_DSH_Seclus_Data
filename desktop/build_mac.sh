#!/usr/bin/env bash
# Seclus Data · macOS 手工构建（没有 GitHub Actions 时用；需要 Mac）
#
#   bash desktop/build_mac.sh
#
# 前置：macOS 11+、Xcode Command Line Tools、Python 3.12、可联网装依赖。
# 产物：
#   dist/Seclus Data.app
#   Seclus_Data-<version>-<arch>.dmg   （含 Applications 快捷方式 + How to open on macOS.txt）
#   SHA256SUMS-macos-<arch>.txt
#
# 签名：默认 ad-hoc（未公证）——首次打开需按 DMG 内说明在「系统设置 → 隐私与安全性 → 仍要打开」放行，
#   或执行：xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"
#   如本机已装 Developer ID Application 证书，可设置环境变量启用正式签名：
#     MACOS_SIGN_IDENTITY="Developer ID Application: <名称> (TEAMID)" bash desktop/build_mac.sh
#   （公证/装订由 GitHub Actions 完成，见 docs/ops/macos-signing-setup.md）
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "!! 该脚本只能在 macOS 上运行（PyInstaller 不能跨平台打 macOS 包）" >&2
  exit 1
fi

PY="${PYTHON:-python3}"
VERSION="$(tr -d '[:space:]' < VERSION)"
ARCH="$(uname -m)"
PORT="${V3_APP_PORT:-18771}"
DATA_DIR="${TMPDIR:-/tmp}/seclus_build_data"
APP="dist/Seclus Data.app"

echo "== Seclus Data desktop · version $VERSION · arch $ARCH"

echo "== 安装依赖"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install --only-binary=:all: --timeout 60 --retries 3 \
  -r desktop/requirements-desktop.txt pyinstaller
# extract-msg / pywebview 依赖链含仅 sdist 的纯 Python 包（red-black-tree-mod /
# proxy_tools），单独装，避免 --only-binary 把整次解析判死。
"$PY" -m pip install --timeout 60 --retries 3 "extract-msg>=0.48" "pywebview>=5.0"

echo "== 图标"
"$PY" desktop/assets/make_icons.py

echo "== PyInstaller 打包"
"$PY" -m PyInstaller --clean --noconfirm desktop/app.spec

if [[ -n "${MACOS_SIGN_IDENTITY:-}" ]]; then
  echo "== Developer ID 签名：$MACOS_SIGN_IDENTITY"
  for exe in "Seclus_Data_Worker" "Seclus_Data_MCP" "Seclus_Data"; do
    if [[ -f "$APP/Contents/MacOS/$exe" ]]; then
      codesign --force --options runtime --timestamp --sign "$MACOS_SIGN_IDENTITY" \
        "$APP/Contents/MacOS/$exe"
    fi
  done
  codesign --force --deep --options runtime --timestamp --sign "$MACOS_SIGN_IDENTITY" "$APP"
  codesign --verify --deep --strict --verbose=2 "$APP"
else
  echo "== ad-hoc 签名（未公证；首次打开按 DMG 内说明放行）"
  codesign --force --deep --sign - "$APP"
  codesign --verify --deep --verbose=2 "$APP" || true
fi

echo "== 冒烟 + E2E（--serve-only，不开窗口）"
rm -rf "$DATA_DIR"
V3_APP_PORT="$PORT" V3_APP_HOST=127.0.0.1 V3_DATA_DIR="$DATA_DIR" \
  V3_PAYWALL=0 V3_WORKER_DAEMON=1 ZY_V3_VISUAL_MODELS=0 \
  "$APP/Contents/MacOS/Seclus_Data" --serve-only --port "$PORT" --data-dir "$DATA_DIR" &
APP_PID=$!
trap 'kill "$APP_PID" 2>/dev/null || true' EXIT
"$PY" desktop/smoke_check.py --port "$PORT" --expect-version "$VERSION" --e2e

kill "$APP_PID" 2>/dev/null || true
wait "$APP_PID" 2>/dev/null || true
trap - EXIT

echo "== 打包 DMG（含 Applications 快捷方式 + 首次打开说明）"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/seclus-dmg-stage.XXXXXX")"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cat > "$STAGE/How to open on macOS.txt" <<'EOF'
Seclus Data for macOS — First Launch Guide
==========================================

This build is signed ad-hoc and NOT yet notarised by Apple, so macOS
Gatekeeper will block the first launch with one of these messages:
  "Seclus Data" cannot be opened because Apple cannot check it for malicious software.
  "Seclus Data" cannot be opened because the developer cannot be verified.
This is NOT a damaged download. Allow it once:

1. Open the DMG and drag "Seclus Data.app" into the Applications folder.
2. Double-click the app. If it is blocked, click "Done".
3. Open System Settings -> Privacy & Security, scroll down to "Security",
   find the blocked "Seclus Data" notice and click "Open Anyway",
   then enter your password / Touch ID and click "Open".
   - On macOS 13/14 you can also right-click the app -> Open -> Open.
4. If no "Open Anyway" button appears, open Terminal and run:
     xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"
   then open the app again.
5. Pick the right build: Apple silicon (M-series) uses arm64; Intel uses x64
   (check with: uname -m).
6. Data folder: ~/Library/Application Support/Seclus_Data
7. First run: open the Licence page and start the 3-day full trial, or
   import a licence file you already have.
8. Download page: https://seclus.blctek.com/en/download

After the first launch, macOS remembers the choice and later launches open normally.
We are preparing Apple Developer ID signing and notarisation so future builds
open with a double-click. Questions: contact@blctek.com

----------------------------------------------------------------
中文说明（macOS 首次打开）
----------------------------------------------------------------
当前版本为 ad-hoc 签名、尚未经 Apple 公证，首次双击会被 Gatekeeper 拦截：
「未打开 / 无法验证开发者」。这不是安装包损坏，放行一次即可：

1. 把 Seclus Data.app 拖进「应用程序」文件夹。
2. 双击打开；若被拦截，点「完成」。
3. 打开「系统设置 → 隐私与安全性」，往下滚到「安全性」，找到被阻止的
   Seclus Data，点「仍要打开」→ 输入开机密码 / Touch ID → 再点「打开」。
   （macOS 13/14 也可以右键 App →「打开」→「仍要打开」。）
4. 找不到「仍要打开」时，打开「终端」执行：
     xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"
   然后再打开 App。
5. 芯片：Apple 芯片（M 系列）用 arm64；Intel 用 x64（终端 uname -m 查看）。
6. 数据目录：~/Library/Application Support/Seclus_Data
7. 首次使用请在「授权」页开始 3 天全功能试用，或导入已有授权文件。
8. 下载页：https://seclus.blctek.com/en/download
EOF
DMG="Seclus_Data-${VERSION}-${ARCH}.dmg"
ok=0
for attempt in 1 2 3; do
  rm -f "$DMG"
  hdiutil detach "/Volumes/Seclus Data" -force 2>/dev/null || true
  if hdiutil create -volname "Seclus Data" -srcfolder "$STAGE" -ov -format UDZO "$DMG"; then
    ok=1
    break
  fi
  echo "hdiutil create 失败（第 $attempt 次），5 秒后重试…"
  sleep 5
done
if [[ "$ok" != "1" ]]; then
  echo "DMG 创建失败（重试 3 次）" >&2
  exit 1
fi
if [[ -n "${MACOS_SIGN_IDENTITY:-}" ]]; then
  codesign --force --timestamp --sign "$MACOS_SIGN_IDENTITY" "$DMG"
  codesign --verify --verbose=2 "$DMG"
fi
rm -rf "$STAGE"
shasum -a 256 "$DMG" | tee "SHA256SUMS-macos-${ARCH}.txt"

echo "== 完成"
ls -lh "$DMG" "$APP"
