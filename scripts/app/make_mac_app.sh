#!/usr/bin/env bash
# 把 PyInstaller 打出來的資料夾（dist/app/PayTick/）包成可以雙擊的 PayTick.app，再壓成 zip。
#   用法：scripts/app/make_mac_app.sh <arm64|x86_64>
# PayTick.app 本身只是一個小啟動器：雙擊後用「終端機」開啟裡面的 PayTick 程式
# （終端機程式沒有視窗，一定要有終端機才看得到儀表板）。
set -euo pipefail

arch="${1:?用法：make_mac_app.sh <arm64|x86_64>}"
cd "$(dirname "$0")/../.."
version="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml | head -1)"
src="dist/app/PayTick"
[ -x "$src/PayTick" ] || { echo "找不到 $src/PayTick，請先執行 pyinstaller" >&2; exit 1; }

out="dist/app/PayTick.app"
rm -rf "$out"
mkdir -p "$out/Contents/MacOS" "$out/Contents/Resources"
cp -R "$src" "$out/Contents/Resources/PayTick"

cat > "$out/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>PayTick</string>
  <key>CFBundleDisplayName</key><string>PayTick 薪秒跳</string>
  <key>CFBundleIdentifier</key><string>com.shyetech.paytick</string>
  <key>CFBundleExecutable</key><string>PayTick</string>
  <key>CFBundleVersion</key><string>${version}</string>
  <key>CFBundleShortVersionString</key><string>${version}</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST

cat > "$out/Contents/MacOS/PayTick" <<'LAUNCH'
#!/bin/bash
# 雙擊 PayTick.app 時執行：移除「從網路下載」的標記後，用終端機開啟真正的程式。
here="$(cd "$(dirname "$0")/.." && pwd)"
app="$(cd "$here/.." && pwd)"
xattr -dr com.apple.quarantine "$app" 2>/dev/null
exec open -a Terminal "$here/Resources/PayTick/PayTick"
LAUNCH
chmod +x "$out/Contents/MacOS/PayTick"

# 沒有開發者帳號時用「臨時簽章」：Apple Silicon 的 Mac 要求每個程式都有簽章才能執行
codesign --force --deep --sign - "$out" 2>/dev/null || echo "（codesign 失敗，略過）"

# 檔名不能跟離線安裝包（paytick-macos-*.zip）只差大小寫：GitHub 的附件檔名不分大小寫，會互相衝突
case "$arch" in arm64) label="apple-silicon" ;; *) label="intel" ;; esac
zip="dist/app/PayTick-mac-${label}.zip"
rm -f "$zip"
ditto -c -k --keepParent "$out" "$zip"  # ditto 會保留執行權限，一般 zip 不會
echo "完成：$zip"
