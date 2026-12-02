#!/usr/bin/env bash
# 準備網頁版需要的檔案，放進 site/py/（不進 git，部署時由 pages.yml 執行；要在本機預覽網頁版時自己執行一次）：
#   - Pyodide：瀏覽器裡的 Python（約 14 MB，之後由 service worker 快取，離線也能用）
#   - 純 Python 的相依套件（rich、tzdata……）與 paytick 本身的 wheel
#   - manifest.json：告訴網頁要載入哪些 wheel
# 用法：scripts/site/fetch_pyodide.sh [python 指令，預設 python3]
set -euo pipefail

PYODIDE_VERSION="0.28.3"
py="${1:-python3}"
cd "$(dirname "$0")/../.."
out="site/py"
rm -rf "$out"
mkdir -p "$out/wheels"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

echo "→ Pyodide $PYODIDE_VERSION"
(cd "$tmp" && npm pack "pyodide@$PYODIDE_VERSION" --silent >/dev/null && tar -xzf pyodide-*.tgz)
for f in pyodide.js pyodide.asm.js pyodide.asm.wasm python_stdlib.zip pyodide-lock.json; do
  cp "$tmp/package/$f" "$out/$f"
done

echo "→ 相依套件與 paytick 的 wheel"
"$py" -m pip download --quiet --only-binary=:all: --no-deps --dest "$out/wheels" \
  rich markdown-it-py mdurl pygments tzdata
"$py" -m pip wheel --quiet --no-deps --wheel-dir "$out/wheels" .

(cd "$out/wheels" && ls -1 *.whl) | "$py" -c "
import json, sys
print(json.dumps({'pyodide': '$PYODIDE_VERSION', 'wheels': sys.stdin.read().split()}))" > "$out/manifest.json"
du -sh "$out"
cat "$out/manifest.json"
