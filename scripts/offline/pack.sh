#!/usr/bin/env bash
# 離線安裝包打包：在「有網路」的電腦（macOS 或 Linux）執行，產生可以帶去沒網路電腦的 zip。
#
#   scripts/offline/pack.sh                      # 打包給這台電腦的系統
#   scripts/offline/pack.sh windows-amd64        # 打包給 64 位元 Windows（在 Mac 上也能打包）
#   scripts/offline/pack.sh all                  # 四種一次打包
#
# 可用的目標：macos-arm64、macos-x86_64、windows-amd64、linux-x86_64
# 產出：dist/offline/paytick-<目標>.zip，解壓後是 paytick-<版本>-<目標>/ 資料夾，執行裡面的 install（見 INSTALL.txt）
# zip 檔名不含版本：網站與 README 可以固定連到 releases/latest/download/paytick-<目標>.zip
#
# 【為什麼要分系統】
# 相依套件 pydantic-core 含編譯好的程式，每種系統、每個 Python 版本各有一份；
# 其他套件（PayTick 本身、rich、typer……）是純 Python，哪裡都能用。
# 所以每個 zip 會同時放 Python 3.11–3.14 的版本（PYVERS），對方裝哪一版都能用。
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
PY="${PYTHON:-python3}"
# 相對路徑（例如 .venv/bin/python）轉成絕對路徑：下面壓縮時會切換資料夾
[[ "$PY" == */* && "$PY" != /* ]] && PY="$ROOT/$PY"
PYVERS="${PYVERS:-3.11 3.12 3.13 3.14}"
HERE=scripts/offline
OUT=dist/offline
VER=$("$PY" -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])")

platform_tag() {  # 目標名稱 → pip 的平台標籤
  case "$1" in
    macos-arm64) echo macosx_11_0_arm64 ;;
    macos-x86_64) echo macosx_10_12_x86_64 ;;
    windows-amd64) echo win_amd64 ;;
    linux-x86_64) echo manylinux_2_17_x86_64 ;;
    *) echo "不認識的目標：$1（可用 macos-arm64 macos-x86_64 windows-amd64 linux-x86_64 all）" >&2; exit 2 ;;
  esac
}

current_target() {
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) echo macos-arm64 ;;
    Darwin-x86_64) echo macos-x86_64 ;;
    Linux-x86_64) echo linux-x86_64 ;;
    *) echo "無法判斷這台電腦的目標，請指定，例如 scripts/offline/pack.sh windows-amd64" >&2; exit 2 ;;
  esac
}

targets=("$@")
[[ ${#targets[@]} -eq 0 ]] && targets=("$(current_target)")
[[ "${targets[0]}" == all ]] && targets=(macos-arm64 macos-x86_64 windows-amd64 linux-x86_64)

# 1. 先把 PayTick 本身打包成 wheel（純 Python，所有目標共用）
TMP=$(mktemp -d)
trap 'rm -rf "$TMP" "$ROOT/build"' EXIT  # build/ 是 pip wheel 留下的暫存資料夾
"$PY" -m pip wheel . --no-deps --quiet --wheel-dir "$TMP"
WHEEL=$(ls "$TMP"/paytick-*.whl)

for target in "${targets[@]}"; do
  tag=$(platform_tag "$target")
  name="paytick-$VER-$target"
  zip="paytick-$target.zip"
  stage="$OUT/$name"
  rm -rf "$stage" "$OUT/$zip"
  mkdir -p "$stage/wheelhouse"
  cp "$WHEEL" "$stage/wheelhouse/"

  # 2. 每個 Python 版本各下載一次相依套件（只要現成的 wheel，對方不需要編譯器）
  #
  # 注意：pip 判斷「只有某個系統才需要」的相依套件（例如 typer 在 Windows 才需要 colorama）時，
  # 看的是「執行 pip 的這台電腦」，不是 --platform 指定的目標。在 Mac／Linux 打包 Windows 版時
  # 就會漏掉，所以這些套件要另外列出來一起下載。
  extra=()
  [[ "$target" == windows-* ]] && extra=(colorama)
  # ${extra[@]+"${extra[@]}"}：陣列是空的時候展開成什麼都沒有（macOS 內建的 bash 3.2 搭配 set -u 會把空陣列當成錯誤）
  got=()
  for v in $PYVERS; do
    if "$PY" -m pip download "$WHEEL" ${extra[@]+"${extra[@]}"} --quiet --dest "$stage/wheelhouse" \
         --only-binary=:all: --platform "$tag" --python-version "$v"; then
      got+=("$v")
    else
      echo "⚠ $target：Python $v 沒有可用的相依套件，略過" >&2
    fi
  done
  [[ ${#got[@]} -gt 0 ]] || { echo "✘ $target：沒有任何 Python 版本可用" >&2; exit 1; }

  # 3. 安裝程式與說明
  cp "$HERE/INSTALL.txt" config.example.toml LICENSE "$stage/"
  if [[ "$target" == windows-* ]]; then
    cp "$HERE/install.ps1" "$HERE/install.bat" "$stage/"
  else
    cp "$HERE/install.sh" "$stage/"
    chmod +x "$stage/install.sh"
  fi
  echo "${got[*]}" > "$stage/PYTHON_VERSIONS.txt"

  # 4. 壓縮（用 Python 內建的 zipfile，不必另外安裝 zip 指令）
  (cd "$OUT" && "$PY" -m zipfile -c "$zip" "$name")
  size=$(du -h "$OUT/$zip" | cut -f1)
  echo "✔ $OUT/$zip（$size，Python ${got[*]}，版本 $VER）"
done
