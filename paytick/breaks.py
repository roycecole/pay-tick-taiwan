"""放假倒數與下個連假。

【為什麼有用】
有一個看得到的「期待」，會讓眼前的工作比較有動力。這裡提供兩個目標：
    放假倒數：到下一段放假前「最後一個上班日的下班時間」還剩多久（通常是週五下班）
    下個連假：下一段連續放 3 天以上的假還有幾天、叫什麼名字

【怎麼找放假】
把「不用上班的日子」連在一起看成一段假期（休假區段）：
    週末、國定假日、公司假日，以及你請了「全天」假的日子
例如週五請特休，加上週末就是 3 天的連假。

這些只跟日期有關，所以一天算一次（放在 DayPlan），每一幀只算倒數。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from .leave import Leave
from .workcal import WorkCalendar

LONG_BREAK_DAYS = 3  # 連續放幾天以上算「連假」
HORIZON_DAYS = 400  # 最多往後找多遠（約一年多）

# 國定假日名稱太長或太正式時，換成口語簡稱
SHORT_NAMES = {
    "開國紀念日": "元旦",
    "農曆除夕": "春節",
    "除夕前一日": "春節",
    "和平紀念日": "228",
    "國慶日": "國慶",
    "臺灣光復暨金門古寧頭大捷紀念日": "光復節",
}


@dataclass(frozen=True, slots=True)
class DayOff:
    """一段連續不用上班的日子。"""

    start: date
    end: date  # 含這一天
    name: str  # 例如「春節連假」、「週末」

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def is_long(self) -> bool:
        return self.days >= LONG_BREAK_DAYS


@dataclass(frozen=True, slots=True)
class BreakInfo:
    current: DayOff | None  # 今天就在放假的話，是哪一段
    next: DayOff | None  # 今天之後的下一段假（不含正在放的這段）
    next_long: DayOff | None  # 下一段連假（若正在放連假，則是之後的那段）


def _base_name(raw: str) -> str:
    """去掉「補假」字尾並換成簡稱：「國慶日補假」→「國慶」。"""
    name = raw.removesuffix("補假")
    return SHORT_NAMES.get(name, name)


def _name_run(cal: WorkCalendar, start: date, end: date, leaves: dict[date, Leave]) -> str:
    """幫一段假期取名字：出現最多次的節日名稱 +「連假」。"""
    names: list[str] = []
    has_leave = False
    d = start
    while d <= end:
        h = cal.holiday_name(d)
        if h:
            names.append(_base_name(h))
        elif d in leaves:
            has_leave = True
        d += timedelta(days=1)
    if names:
        # Counter 計算每個名稱出現幾次；most_common(1) 取最多的那個（同次數取先出現的）
        return Counter(names).most_common(1)[0][0] + ("連假" if end > start else "")
    if has_leave:
        return "請假連休"
    return "連假" if (end - start).days + 1 >= LONG_BREAK_DAYS else "週末"


def find_breaks(cal: WorkCalendar, today: date, leaves: dict[date, Leave] | None = None,
                start_date: date | None = None) -> BreakInfo:
    """從今天往後掃描，找出正在放的假、下一段假與下一段連假。"""
    leaves = leaves or {}

    def off(d: date) -> bool:
        lv = leaves.get(d)
        return not cal.is_workday(d) or (lv is not None and lv.is_full)

    def run_from(d: date) -> DayOff:
        """d 是放假日，往後延伸到最後一天，組成一段假期。"""
        s = d
        while off(d + timedelta(days=1)):
            d += timedelta(days=1)
        return DayOff(s, d, _name_run(cal, s, d, leaves))

    current = None
    d = today
    if off(today) and not (start_date and today < start_date):
        # 往前找這段假期的第一天（例如今天週日，起點是週六）
        s = today
        while off(s - timedelta(days=1)):
            s -= timedelta(days=1)
        current = run_from(s)
        d = current.end
    nxt = long_ = None
    limit = today + timedelta(days=HORIZON_DAYS)
    d += timedelta(days=1)
    while d <= limit and long_ is None:
        if off(d):
            run = run_from(d)
            nxt = nxt or run  # `a or b`：nxt 還是 None 才設定，只記第一段
            if run.is_long:
                long_ = run
            d = run.end
        d += timedelta(days=1)
    return BreakInfo(current, nxt, long_)
