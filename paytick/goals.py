"""存錢目標：把薪水換算成「離想要的東西還有多遠」。

【規則】
每個目標有自己的設定（見設定檔 [goals]）：
    amount   目標金額
    percent  每天實領的幾 % 存進這個目標（1–100）
    since    從哪一天開始存
    saved    since 那天之前已經存了多少（例如原本就有的存款）

    已存 = saved + percent% × since 起到現在「已賺」的實領
已賺的算法跟儀表板一致：過去的上班日算整天可拿的錢（請假日較少），今天用今日累積（即時）。
所以上班中目標的進度也會一格一格往上跳。

多個目標彼此獨立，各自抽各自的 %（加起來不必等於 100）。

【預計達成日】
從今天開始，一個上班日一個上班日往後加「percent% × 當天可拿的錢」，加到夠為止。
這只需要每天算一次（GoalBook 會記住今天算好的結果），每一幀只加上「今日累積 × percent%」。
最多往後找 5 年，超過就顯示「5 年以上」。

【為什麼這樣有用】
「存 5 萬去日本」很遠；「再 178 個上班日」「今天又存了 412 元」就變得具體，
跟戰利品里程碑（treats.py）是同一個道理，只是時間尺度從「今天」拉長到「幾個月」。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # 只有型別檢查時才匯入，避免 config → goals → earnings → config 循環匯入
    from .earnings import PayModel, Snapshot

HORIZON_MONTHS = 60  # 預計達成日最多往後找幾個月（5 年）


@dataclass(frozen=True, slots=True)
class Goal:
    name: str
    amount: Decimal
    since: date
    percent: Decimal = Decimal(10)
    saved: Decimal = Decimal(0)
    icon: str = ""

    @property
    def label(self) -> str:
        return f"{self.icon} {self.name}" if self.icon else self.name

    @property
    def rate(self) -> Decimal:
        return self.percent / 100


@dataclass(frozen=True, slots=True)
class GoalStatus:
    goal: Goal
    saved: Decimal  # 目前已存（即時）
    progress: float  # 0–1
    remaining: Decimal  # 還差多少（達成後為 0）
    done: bool
    eta: date | None  # 預計達成的那個上班日；已達成或 5 年內到不了為 None
    workdays_left: int | None  # 還要幾個上班日（含今天）；同上
    started: bool  # since 是否已經到了


@dataclass(frozen=True, slots=True)
class _Plan:
    """某個目標「今天開始時」的狀態，一天算一次。"""

    base: Decimal  # 今天以前已存
    eta: date | None
    workdays_left: int | None
    started: bool  # since <= 今天：今天的收入要不要算進去


def _months(start: date, count: int):
    """從 start 那個月開始，依序產生 (年, 月)。"""
    y, m = start.year, start.month
    for _ in range(count):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


class GoalBook:
    """所有存錢目標。建立一次，每幀呼叫 statuses(s)。

    model_for(年, 月) 回傳該月的 PayModel（跟儀表板同一套設定與請假），算過的月份會快取。
    請假變動時呼叫端會建立新的 GoalBook，所以快取不會過期。
    """

    __slots__ = ("goals", "_model_for", "_models", "_day", "_plans")

    def __init__(self, goals: tuple[Goal, ...], model_for: Callable[[int, int], PayModel]):
        self.goals = goals
        self._model_for = model_for
        self._models: dict[tuple[int, int], PayModel] = {}
        self._day: date | None = None
        self._plans: tuple[_Plan, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.goals)

    def model(self, y: int, m: int) -> PayModel:
        k = (y, m)
        if k not in self._models:
            self._models[k] = self._model_for(y, m)
        return self._models[k]

    # ---------- 一天算一次 ----------

    def earned_between(self, start: date, end: date) -> Decimal:
        """start（含）到 end（不含）之間所有上班日整天可拿的錢。"""
        total = Decimal(0)
        if start >= end:
            return total
        n = (end.year - start.year) * 12 + end.month - start.month + 1
        for y, m in _months(start, n):
            mdl = self.model(y, m)
            total += sum((mdl.earned_on(d) for d in mdl.paid_dates if start <= d < end), Decimal(0))
        return total

    def _eta(self, goal: Goal, need: Decimal, day: date) -> tuple[date | None, int | None]:
        """從 day（含）開始，第幾個上班日能存到 need。"""
        if goal.rate <= 0:
            return None, None
        acc, count = Decimal(0), 0
        for y, m in _months(day, HORIZON_MONTHS):
            mdl = self.model(y, m)
            for d in mdl.paid_dates:
                if d < day:
                    continue
                acc += mdl.earned_on(d) * goal.rate
                count += 1
                if acc >= need:
                    return d, count
        return None, None

    def _prepare(self, day: date) -> None:
        plans = []
        for g in self.goals:
            started = g.since <= day
            base = g.saved + (self.earned_between(g.since, day) * g.rate if started else Decimal(0))
            need = g.amount - base
            if need <= 0:
                plans.append(_Plan(base, None, None, started))
                continue
            # 還沒開始存的目標，從 since 那天開始往後找
            eta, left = self._eta(g, need, max(day, g.since))
            plans.append(_Plan(base, eta, left, started))
        self._day, self._plans = day, tuple(plans)

    # ---------- 每幀 ----------

    def statuses(self, s: Snapshot) -> tuple[GoalStatus, ...]:
        day = s.day  # 夜班凌晨的收入算在前一天的班
        if day != self._day:  # 換日（或第一次）才重算
            self._prepare(day)
        out = []
        for g, p in zip(self.goals, self._plans):
            saved = p.base + (s.today_earned * g.rate if p.started else Decimal(0))
            done = saved >= g.amount
            progress = 1.0 if done else float(saved / g.amount)
            out.append(GoalStatus(g, saved, progress, max(g.amount - saved, Decimal(0)), done,
                                  None if done else p.eta, None if done else p.workdays_left, p.started))
        return tuple(out)

    def hours_for(self, goal: Goal, amount: Decimal, day: date) -> Decimal | None:
        """amount 元需要工作幾小時（以 day 那個月的時薪 × percent% 換算）。"""
        mdl = self.model(day.year, day.month)
        if not mdl.workdays or goal.rate <= 0:
            return None
        return amount / (mdl.hourly * goal.rate)


def current(sts: tuple[GoalStatus, ...]) -> GoalStatus | None:
    """儀表板要顯示的目標：清單中第一個還沒達成的；全部達成回傳 None。"""
    return next((st for st in sts if not st.done), None)


def eta_text(st: GoalStatus, today: date, short: bool = False) -> str:
    """預計達成日的口語說明。short=True 給儀表板用（欄位只有 28 格）。"""
    if st.done:
        return "已達成 🏆"
    if st.eta is None:
        return "5 年以上" if st.goal.rate > 0 else "未設定存錢比例"
    when = f"{st.eta.year}/{st.eta.month}/{st.eta.day}" if st.eta.year != today.year else f"{st.eta.month}/{st.eta.day}"
    if short:
        return f"還要 {st.workdays_left} 天 · {when}"
    return f"預計 {when}（再 {st.workdays_left} 個上班日）"

