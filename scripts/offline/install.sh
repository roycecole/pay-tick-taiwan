#!/usr/bin/env bash
# PayTick 離線安裝（macOS／Linux）：只用同資料夾 wheelhouse/ 裡的檔案，完全不連網。
#   bash install.sh                       # 安裝到這個資料夾的 venv/
#   PYTHON=python3.12 bash install.sh     # 指定要用哪個 Python（3.11 以上）
# 用 bash 執行：有些解壓縮工具不會保留「可執行」權限，直接 ./install.sh 會出現 Permission denied。
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"

if ! command -v "$PY" >/dev/null 2>&1; then
  echo "找不到 $PY。請先安裝 Python 3.11 以上（或用 PYTHON=... 指定）。" >&2
  exit 1
fi
if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  echo "需要 Python 3.11 以上，目前是 $("$PY" -V 2>&1)。" >&2
  exit 1
fi

[[ -x venv/bin/python ]] || "$PY" -m venv venv   # venv 與 pip 都是 Python 內建的，不需要網路
# --no-index：不去網路找；--find-links：只從 wheelhouse/ 安裝
venv/bin/python -m pip install --no-index --find-links wheelhouse --upgrade --quiet paytick

# 啟動檔：之後在這個資料夾執行 ./paytick 即可
cat > paytick <<'LAUNCH'
#!/usr/bin/env bash
exec "$(cd "$(dirname "$0")" && pwd)/venv/bin/paytick" "$@"
LAUNCH
chmod +x paytick

echo
echo "✔ 安裝完成。執行：$(pwd)/paytick"
echo "  第一次執行會以問答方式建立設定檔。"
