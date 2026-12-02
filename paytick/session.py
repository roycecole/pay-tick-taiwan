"""終端機版與網頁版共用的小工具：不依賴 typer／終端機，Pyodide（瀏覽器裡的 Python）也能載入。"""

from __future__ import annotations

from .earnings import build_model
from .goals import GoalBook


def last_month(cfg, cal, model, leaves):
    """上個月的 PayModel（儀表板的「上月實領」用）。上個月還沒到職就回傳 None。"""
    y, m = (model.year, model.month - 1) if model.month > 1 else (model.year - 1, 12)
    if cfg.start_date and (cfg.start_date.year, cfg.start_date.month) > (y, m):
        return None
    try:
        return build_model(cfg, cal, y, m, leaves)
    except (RuntimeError, ValueError):  # 上個月的資料檔有問題：不顯示這一行就好，不影響儀表板
        return None


def goal_book(cfg, cal, leaves, force: bool = False) -> GoalBook | None:
    """建立存錢目標簿。設定關閉或沒有目標時回傳 None（force=True：目標檢視一律要有）。"""
    if not cfg.goals or not (cfg.goals_enabled or force):
        return None
    return GoalBook(cfg.goals, lambda y, m: build_model(cfg, cal, y, m, leaves))
