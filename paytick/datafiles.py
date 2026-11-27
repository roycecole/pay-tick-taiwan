"""年度資料檔（費率、行事曆）載入。

查找順序：使用者資料夾（設定檔旁的 data/）→ 套件內建 data/。
使用者可把新公告的 rates_<年>.json / calendar_<年>.json 放進自己的 data/ 覆蓋內建值。
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path


def _builtin_dir():
    """套件內建 data/ 資料夾。importlib.resources 在 pip 安裝後也找得到，比寫死路徑可靠。"""
    return resources.files("paytick") / "data"


def _candidates(kind: str, year: int, user_dir: Path | None):
    """依序產生可能的檔案路徑。用 yield（產生器）一次給一個，找到就停，不用先建好整個清單。"""
    name = f"{kind}_{year}.json"
    if user_dir is not None:
        yield user_dir / name
    yield _builtin_dir() / name


def load(kind: str, year: int, user_dir: Path | None = None) -> dict | None:
    """讀取 <kind>_<year>.json；都找不到時回傳 None，由呼叫端決定如何警告。"""
    for path in _candidates(kind, year, user_dir):
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    return None


def available_years(kind: str, user_dir: Path | None = None) -> list[int]:
    """列出有資料檔的年份（缺少某年時用來找替代年份）。"""
    years: set[int] = set()
    dirs = [_builtin_dir()]
    if user_dir is not None and user_dir.is_dir():
        dirs.append(user_dir)
    for d in dirs:
        for entry in d.iterdir():
            n = entry.name
            if n.startswith(f"{kind}_") and n.endswith(".json"):
                try:
                    years.add(int(n[len(kind) + 1 : -5]))
                except ValueError:
                    pass
    return sorted(years)
