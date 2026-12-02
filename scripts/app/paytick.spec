# PyInstaller 設定：把 Python、套件與資料檔包成一個不需要安裝 Python 的程式。
#   pyinstaller --noconfirm --distpath dist/app --workpath build/app scripts/app/paytick.spec
# Windows 打成單一檔案 PayTick.exe；macOS 打成資料夾（啟動比較快），再由 make_mac_app.sh 包成 PayTick.app。
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).parent.parent
onefile = sys.platform == "win32"

datas = [(str(root / "paytick" / "data"), "paytick/data")]  # 費率與行事曆（離線必備）
datas += collect_data_files("tzdata")  # zoneinfo 的時區資料（Windows 沒有系統內建的）
hidden = collect_submodules("rich")  # rich 的 Unicode 寬度表是動態載入的

a = Analysis(
    [str(root / "scripts" / "app" / "launcher.py")],
    pathex=[str(root)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "unittest", "pydoc"],
)
pyz = PYZ(a.pure)

if onefile:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="PayTick", console=True, upx=False)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PayTick", console=True, upx=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="PayTick", upx=False)
