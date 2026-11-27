"""測試共用的設定與小工具（各測試檔 from helpers import ...）。"""

from datetime import date, datetime

from rich.console import Console

from paytick.earnings import TZ
from paytick.leave import Leave



BASE = {
    "salary": {"monthly": 40000, "voluntary_pension_percent": 6, "nhi_dependents": 0},
    "schedule": {"start": "09:00", "end": "18:00", "break_start": "12:00", "break_end": "13:00"},
    "payday": {"day": 5, "holiday_rule": "before"},
}


def at(s):
    return datetime.fromisoformat(s).replace(tzinfo=TZ)


HALF_AM = {date(2026, 12, 3): Leave("病假", "上午")}


def _lines(panel):
    con = Console(width=70, record=True, color_system=None)
    con.print(panel)
    return con.export_text().splitlines()
