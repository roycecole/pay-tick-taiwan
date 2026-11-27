"""上班日與發薪日判定。

上班日的判斷優先順序（越前面越優先）：
    1. 設定檔的 extra_workdays（公司指定上班）
    2. 設定檔的 extra_holidays（公司指定放假）
    3. 政府行事曆的補班日
    4. 政府行事曆的國定假日
    5. 其餘：週一到週五上班、週末放假
"""

from __future__ import annotations

import calendar as _cal
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from . import datafiles

HOLIDAY_RULES = ("before", "after", "none")  # 發薪日遇假日：提前、順延、不調整


class WorkCalendar:
    # __slots__ 限定物件只能有這些屬性，不建立 __dict__，比較省記憶體
    __slots__ = ("extra_holidays", "extra_workdays", "user_dir", "_years", "is_workday")

    def __init__(
        self,
        extra_holidays: set[date] | None = None,
        extra_workdays: set[date] | None = None,
        user_dir: Path | None = None,
    ):
        self.extra_holidays = extra_holidays or set()
        self.extra_workdays = extra_workdays or set()
        self.user_dir = user_dir
        # 每個年度的行事曆只從 JSON 讀一次，之後放在這個字典裡重複使用（快取）
        self._years: dict[int, tuple[dict[date, str], set[date], str | None]] = {}
        # lru_cache 記住「某天是否上班」的答案。maxsize 限制最多記幾筆，避免無限增長。
        # 寫在 __init__ 裡（包住綁定方法），快取會跟著這個物件一起被釋放。
        self.is_workday = lru_cache(maxsize=800)(self._is_workday)

    def _year(self, y: int):
        """取得某年的（假日名稱表, 補班日集合, 警告訊息），第一次用到才載入。"""
        if y not in self._years:
            data = datafiles.load("calendar", y, self.user_dir)
            if data is None:
                self._years[y] = ({}, set(), f"缺少 {y} 年行事曆，僅以週一至週五判斷上班日")
            else:
                hol = {date.fromisoformat(h["date"]): h["name"] for h in data["holidays"]}
                mk = {date.fromisoformat(d) for d in data.get("makeup_workdays", [])}
                warn = None
                if data.get("status") != "official":
                    warn = f"{y} 年行事曆尚未公告，國定假日為推估"
                self._years[y] = (hol, mk, warn)
        return self._years[y]

    def warning(self, y: int) -> str | None:
        return self._year(y)[2]

    def holiday_name(self, d: date) -> str | None:
        if d in self.extra_holidays:
            return "公司假日"
        return self._year(d.year)[0].get(d)

    def _is_workday(self, d: date) -> bool:
        if d in self.extra_workdays:
            return True
        if d in self.extra_holidays:
            return False
        hol, makeup, _ = self._year(d.year)
        if d in makeup:
            return True
        if d in hol:
            return False
        return d.weekday() < 5  # weekday()：週一=0 … 週日=6

    def workdays_in_month(self, y: int, m: int) -> list[date]:
        n = _cal.monthrange(y, m)[1]  # monthrange 回傳（該月 1 號星期幾, 該月天數）
        return [date(y, m, i) for i in range(1, n + 1) if self.is_workday(date(y, m, i))]

    def payday(self, y: int, m: int, day: int, rule: str) -> date:
        """該月實際發薪日：當月無此日取月底，遇非上班日依規則提前、順延或不調整。"""
        d = date(y, m, min(day, _cal.monthrange(y, m)[1]))  # 例：31 號遇到 2 月 → 28 號
        if rule == "none":
            return d
        step = timedelta(days=-1 if rule == "before" else 1)
        for _ in range(31):  # 設上限，避免資料異常時無窮迴圈
            if self.is_workday(d):
                return d
            d += step
        return d

    def next_payday(self, today: date, day: int, rule: str) -> date:
        """今天或之後最近的一次實際發薪日。

        「提前」規則可能讓下個月的發薪日落在本月底，所以要逐月往後找。
        """
        y, m = today.year, today.month
        for _ in range(3):
            p = self.payday(y, m, day, rule)
            if p >= today:
                return p
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        return p


class ShiftCalendar:
    """時薪制用的行事曆：「哪天上班」由每週班表決定，其他（國定假日、發薪日）沿用政府行事曆。

    為什麼用「包一層」而不是改 WorkCalendar：
    發薪日遇假日提前／順延要看的是「銀行有沒有上班」，跟你有沒有排班無關，
    所以 payday() 仍交給原本的行事曆；只有 is_workday() 換成看班表。
    儀表板、請假畫面、放假倒數、週檢視都只呼叫 is_workday()，不必各自知道計薪方式。

    國定假日（政府行事曆上的假日）剛好是排班日時：
        holiday_work = False  這天放假、工資照給（PayModel.holiday_pay）
        holiday_work = True   照常上班、工資加倍（PayModel.double）
    公司自訂假日（[calendar] extra_holidays）：不上班、沒有工資。
    指定日期的班表（[shift_dates]）蓋過以上所有規則。
    """

    __slots__ = ("base", "weekdays", "holiday_work", "overrides", "is_workday")

    def __init__(self, base: WorkCalendar, weekdays: frozenset[int], holiday_work: bool = False,
                 overrides: dict[date, bool] | None = None):
        self.base = base
        self.weekdays = weekdays  # 有排班的星期（週一 = 0）
        self.holiday_work = holiday_work
        self.overrides = overrides or {}  # 指定日期：True 這天有班、False 這天不上班（蓋過每週班表）
        self.is_workday = lru_cache(maxsize=800)(self._is_workday)

    def gov_holiday(self, d: date) -> str | None:
        """政府行事曆上的國定假日名稱（不含公司自訂假日與一般週末）。"""
        return self.base._year(d.year)[0].get(d)

    def _is_workday(self, d: date) -> bool:
        if d in self.overrides:  # 指定日期的班表優先（國定假日特地排班就是要上班）
            return self.overrides[d]
        if d.weekday() not in self.weekdays or d in self.base.extra_holidays:
            return False
        return self.holiday_work or self.gov_holiday(d) is None

    def workdays_in_month(self, y: int, m: int) -> list[date]:
        n = _cal.monthrange(y, m)[1]
        return [date(y, m, i) for i in range(1, n + 1) if self.is_workday(date(y, m, i))]

    def holiday_name(self, d: date) -> str | None:
        return self.base.holiday_name(d)

    def warning(self, y: int) -> str | None:
        return self.base.warning(y)

    def payday(self, y: int, m: int, day: int, rule: str) -> date:
        return self.base.payday(y, m, day, rule)

    def next_payday(self, today: date, day: int, rule: str) -> date:
        return self.base.next_payday(today, day, rule)
