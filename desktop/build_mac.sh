#!/usr/bin/env bash
# Seclus Data · macOS 手工构建（没有 GitHub Actions 时用；需真 Mac）
#
#   bash desktop/build_mac.sh
#
# 前置：macOS 11+、Xcode Command Line Tools、Python 3.12、可联网装依赖。
# 产物：
#   dist/Seclus Data.app
#   Seclus_Data-<version>-<arch>.dmg
#   SHA256SUMS-macos-<arch>.txt
#
# 未做 Apple 公证（只有 ad-hoc 签名）：首次打开需右键「打开」或
#   xattr -dr com.apple.quarantine "/Applications/Seclus Data.app"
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

echo "== ad-hoc 签名（无 Apple 开发者账号）"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --verbose=2 "$APP" || true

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

echo "== 打包 DMG"
hdiutil create -volname "Seclus Data" \
  -srcfolder "$APP" \
  -ov -format UDZO "Seclus_Data-${VERSION}-${ARCH}.dmg"
shasum -a 256 "Seclus_Data-${VERSION}-${ARCH}.dmg" | tee "SHA256SUMS-macos-${ARCH}.txt"

echo "== 完成"
ls -lh "Seclus_Data-${VERSION}-${ARCH}.dmg" "$APP"
