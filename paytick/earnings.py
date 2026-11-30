"""秒薪、累積金額與發薪倒數（不含畫面邏輯）。

【設計重點：把「每天才會變」和「每一幀都會變」的計算分開】

儀表板每秒更新約 30 次。如果每一幀都重新判斷上班日、找發薪日、數簽到天數，
大部分工作其實都在重複算同樣的答案。所以這裡分成三層：

    PayModel   一個月算一次：扣除額、實質月薪、上班日清單、日薪、秒薪
    DayPlan    一天算一次：今天是否上班、發薪日、本月已完成天數、簽到天數……
    Snapshot   每一幀算一次：只用「現在幾點」推算今日累積、倒數、進度

每一幀只做幾次加減乘除，其他都直接讀 DayPlan 裡預先算好的值。

【為什麼用 Decimal】
float（二進位浮點數）無法精確表示 0.1 這類十進位小數，金額累加後會出現
0.30000000000000004 這種誤差。Decimal 以十進位運算，適合處理錢。

【為什麼不累加，而是每次從時間重算】
如果每幀做「累積 += 秒薪 × 0.033」，電腦休眠或卡頓時會漏算，誤差也會越積越大。
直接用「現在時間 − 上班時間」重算，結果永遠正確，重新啟動也會得到同樣的數字。
"""

from __future__ import annotations

import bisect
import calendar as _cal
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from .breaks import BreakInfo, find_breaks
from .config import Config, shift_seconds
from .insurance import Deductions, compute_deductions, load_rates, round_yuan
from .leave import LEAVE_TYPES, Leave
from .workcal import ShiftCalendar, WorkCalendar

TZ = ZoneInfo("Asia/Taipei")  # 固定台灣時區，避免電腦時區設定不同造成誤差
MS = Decimal("0.001")  # 量化（quantize）到毫秒用的精度

# 時薪制的加班倍率（勞基法第 24 條：加給 1/3、2/3 以上；一般薪資計算取 1.34、1.67）
OT1, OT2, OT3 = Decimal("1.34"), Decimal("1.67"), Decimal("2.67")
H2, H8, H10 = 2 * 3600, 8 * 3600, 10 * 3600
NO_LIMIT = 10**9  # 「之後都是這個倍率」的上限秒數

# 一個「費率級距」：(從第幾秒, 到第幾秒, 倍率, 畫面說明)，秒數是「今天已上班幾秒」（不含休息）
Tier = tuple[int, int, Decimal, str]
NORMAL_TIERS: tuple[Tier, ...] = ((0, H8, Decimal(1), ""), (H8, H10, OT1, "加班 ×1.34"), (H10, NO_LIMIT, OT2, "加班 ×1.67"))
HOLIDAY_TIERS: tuple[Tier, ...] = ((0, H8, Decimal(2), "國定假日 ×2"), (H8, H10, OT1, "加班 ×1.34"),
                                   (H10, NO_LIMIT, OT2, "加班 ×1.67"))
REST_TIERS: tuple[Tier, ...] = ((0, H2, OT1, "休息日 ×1.34"), (H2, H8, OT2, "休息日 ×1.67"),
                                (H8, NO_LIMIT, OT3, "休息日 ×2.67"))
FLAT_TIERS: tuple[Tier, ...] = ((0, NO_LIMIT, Decimal(1), ""),)  # 月薪制：整天同一個秒薪


def tier_amount(tiers, seconds):
    """依級距算出「上班 seconds 秒」總共是幾倍的秒數，例如上 9 小時 = 8 + 1 × 1.34 小時。

    tiers 的第三個值可以是倍率，也可以直接是「每秒賺多少」：兩種用法都是逐段相乘再相加。
    """
    return sum((min(max(seconds - lo, 0), hi - lo) * m for lo, hi, m, _ in tiers), Decimal(0))


def tier_at(tiers, seconds):
    """目前（已上班 seconds 秒）落在哪一個級距：回傳（倍率或每秒賺, 說明）。"""
    for lo, hi, m, label in tiers:
        if seconds < hi:
            return m, label
    return tiers[-1][2], tiers[-1][3]


def _secs(t: time) -> int:
    """把 time 轉成「當天第幾秒」，方便用整數比較與相減。"""
    return t.hour * 3600 + t.minute * 60 + t.second


# slots=True：讓物件不建立 __dict__，每個實例更省記憶體、屬性存取也稍快。
# frozen=True：建立後不可修改，可安全地重複使用與快取。
@dataclass(frozen=True, slots=True)
class Schedule:
    """一天的班表：上下班與休息時間。"""

    start: time
    end: time
    break_start: time | None = None
    break_end: time | None = None

    def intervals(self) -> tuple[tuple[int, int], ...]:
        """計薪時段，例如 09:00–12:00 與 13:00–18:00，以「當天第幾秒」表示。

        夜班跨過午夜時，隔天的時間會超過 86400，例如 22:00–06:00 → (79200, 108000)。
        """
        secs = shift_seconds((self.start, self.end, self.break_start, self.break_end))
        if len(secs) == 2:
            return ((secs[0], secs[1]),)
        return ((secs[0], secs[1]), (secs[2], secs[3]))

    @property
    def overnight(self) -> bool:
        """是否跨過午夜（夜班）。"""
        return self.intervals()[-1][1] > 86400

    @property
    def work_seconds(self) -> int:
        """每天計薪的總秒數（扣掉休息）。"""
        return sum(b - a for a, b in self.intervals())

    def halves(self) -> dict[str, tuple[tuple[int, int], ...]]:
        """把一天切成上午、下午兩段，給半天請假使用。

        有休息時間：以休息為界；沒有休息：以上下班的正中間切開。
        """
        ivs = self.intervals()
        if len(ivs) == 2:
            return {"上午": (ivs[0],), "下午": (ivs[1],)}
        s, e = ivs[0]
        mid = (s + e) // 2  # // 是整數除法
        return {"上午": ((s, mid),), "下午": ((mid, e),)}


def elapsed_in(intervals: tuple[tuple[int, int], ...], sec_of_day: float) -> float:
    """到 sec_of_day 為止，已經過的計薪秒數。

    每個時段取 min(現在, 時段結束) − 時段開始，負數代表還沒開始，以 0 計。
    """
    return sum(max(0.0, min(sec_of_day, b) - a) for a, b in intervals)


def split_blocks(intervals: tuple[tuple[int, int], ...], seconds: int) -> tuple[tuple[int, int, int], ...]:
    """把上班時段切成固定長度的工作區塊，回傳 ((開始, 結束, 第幾個時段), ...)。

    例如 08:30–12:00 切 60 分鐘 → 09:30、10:30、11:30 各一段，最後 30 分鐘自成一段。
    零頭「不到半段」時才併進前一段（例如 08:30–11:50 最後 20 分鐘併成 10:30–11:50），
    避免出現「只有 5 分鐘」的小區塊。第三個值是時段編號（0 上午、1 下午），
    畫面用它在上午和下午之間畫分隔線。
    """
    if seconds <= 0:
        return ()
    out: list[tuple[int, int, int]] = []
    for i, (a, b) in enumerate(intervals):
        t = a
        while t < b:
            end = min(t + seconds, b)
            if b - end < seconds / 2:  # 剩下的零頭太短，併進這一段
                end = b
            out.append((t, end, i))
            t = end
    return tuple(out)


def day_status(intervals: tuple[tuple[int, int], ...], lunch: tuple[int, int] | None,
               noon: int, sec_of_day: float) -> str:
    """依目前時間判斷上班狀態（請假時段由呼叫端先處理）。

    上班前 → 上班中・上午 → 休息時間 → 上班中・下午 → 已下班
    noon 是「下午」從第幾秒開始：有午休就是午休結束，沒有就是上下班的正中間。
    """
    if not intervals or sec_of_day >= intervals[-1][1]:
        return "已下班"
    if lunch and lunch[0] <= sec_of_day < lunch[1]:
        return "休息時間"
    if sec_of_day < intervals[0][0]:
        return "上班前"
    if any(a <= sec_of_day < b for a, b in intervals):
        return "上班中・上午" if sec_of_day < noon else "上班中・下午"
    return "休息時間"


@dataclass(slots=True)
class PayModel:
    """某月份的一次性計算結果（一個月只算一次）。"""

    year: int
    month: int
    deductions: Deductions
    workdays: list[date]  # 本月計薪的上班日（到職當月只含到職日起）
    schedule: Schedule
    warnings: list[str] = field(default_factory=list)
    salary_day: Decimal = Decimal(0)  # 一日工資 = 月薪 ÷ 30，用來算請假扣薪
    leaves: dict[date, Leave] = field(default_factory=dict)  # 本月「上班日」中的請假日
    # ---- 以下只有時薪制使用（月薪制維持預設值，所有計算跟以前一樣）----
    kind: str = "monthly"  # monthly 月薪制、hourly 時薪制
    rate: Decimal = Decimal(0)  # 時薪（稅前）
    shifts: dict[int, Schedule] = field(default_factory=dict)  # 每週班表（週一 = 0）
    factor: Decimal = Decimal(1)  # 實領 ÷ 稅前：把每月扣除額平均攤到每一秒
    holiday_pay: dict[date, Decimal] = field(default_factory=dict)  # 國定假日放假、工資照給的日子（實領）
    double: frozenset[date] = frozenset()  # 國定假日照常上班、工資加倍的日子
    date_shifts: dict[date, Schedule | None] = field(default_factory=dict)  # 指定日期的班表（None = 不上班）
    rest_day: int | None = None  # 休息日是星期幾；這天上班算休息日加班

    @property
    def workday_count(self) -> int:
        return len(self.workdays)

    @property
    def hourly_mode(self) -> bool:
        return self.kind == "hourly"

    # ---- 每一天的班表與薪水：月薪制每天都一樣，時薪制依星期與國定假日不同 ----

    def schedule_on(self, d: date) -> Schedule:
        """某天的班表。月薪制固定；時薪制看那天是星期幾（沒排班的日子回傳代表性的班表）。"""
        if self.hourly_mode:
            if self.date_shifts.get(d) is not None:  # 指定日期的班表優先
                return self.date_shifts[d]
            return self.shifts.get(d.weekday(), self.schedule)
        return self.schedule

    def tiers_on(self, d: date) -> tuple[Tier, ...]:
        """某天的費率級距（倍率）。

            一般排班日   前 8 小時 ×1，第 9–10 小時 ×1.34，之後 ×1.67
            國定假日上班 前 8 小時 ×2，之後同上
            休息日上班   前 2 小時 ×1.34，第 3–8 小時 ×1.67，之後 ×2.67
        月薪制只有一級（不計算加班）。
        """
        if not self.hourly_mode:
            return FLAT_TIERS
        if d in self.double:
            return HOLIDAY_TIERS
        if self.rest_day is not None and d.weekday() == self.rest_day:
            return REST_TIERS
        return NORMAL_TIERS

    def gross_on(self, d: date) -> Decimal:
        """時薪制某個排班日的稅前工資 = Σ 各級距時數 × 倍率 × 時薪。"""
        return tier_amount(self.tiers_on(d), self.schedule_on(d).work_seconds) * self.rate / 3600

    def daily_on(self, d: date) -> Decimal:
        """某個上班日整天的實領（還沒扣請假）。"""
        return self.gross_on(d) * self.factor if self.hourly_mode else self.daily

    def base_per_second(self) -> Decimal:
        """倍率 1 的每秒賺（實領）。"""
        return self.rate * self.factor / 3600 if self.hourly_mode else self.per_second

    def rate_tiers_on(self, d: date) -> tuple[Tier, ...]:
        """某天的級距，第三個值換成「每秒賺多少」（實領），給 DayPlan 每幀直接用。"""
        base = self.base_per_second()
        return tuple((lo, hi, base * m, label) for lo, hi, m, label in self.tiers_on(d))

    def per_second_on(self, d: date) -> Decimal:
        """某天一開始上班時每秒賺多少（實領）。"""
        return self.rate_tiers_on(d)[0][2]

    @property
    def paid_dates(self) -> list[date]:
        """本月有錢可拿的日子：上班日，加上時薪制「國定假日照給」的日子。"""
        return sorted([*self.workdays, *self.holiday_pay])

    def earned_on(self, d: date) -> Decimal:
        """paid_dates 裡某一天整天可拿的錢。"""
        return self.holiday_pay[d] if d in self.holiday_pay else self.pay_on(d)

    def leave_deduction_on(self, d: date) -> Decimal:
        """某天請假要扣多少（沒請假為 0）。

        扣薪 = 一日工資 × 請假天數（全天 1、半天 0.5）× 不給薪的比例，且不超過當天日薪。
        時薪制：一日工資改成「那天排班的工資」，例如請 5 小時班的事假就扣 5 小時。
        """
        lv = self.leaves.get(d)
        if lv is None:
            return Decimal(0)
        base = self.gross_on(d) if self.hourly_mode else self.salary_day
        return min(round_yuan(base * lv.days * (1 - LEAVE_TYPES[lv.kind])), self.daily_on(d))

    def pay_on(self, d: date) -> Decimal:
        """某個上班日整天可以拿到的錢：一般日為日薪，請假日為日薪 − 扣薪。"""
        return self.daily_on(d) - self.leave_deduction_on(d)

    @property
    def leave_days(self) -> Decimal:
        """本月請假天數合計（半天算 0.5）。"""
        return sum((lv.days for lv in self.leaves.values()), Decimal(0))

    @property
    def leave_deduction(self) -> Decimal:
        """本月請假扣薪合計。"""
        return sum((self.leave_deduction_on(d) for d in self.leaves), Decimal(0))

    @property
    def expected(self) -> Decimal:
        """本月預期實領 = 實質月薪 − 請假扣薪（時薪制：每天可拿的錢加總）。"""
        if self.hourly_mode:
            # 時薪制每天的錢有很多位小數（時薪 × 實領比例），加總後取到「分」：
            # 畫面顯示到分，月底的目前累積也會剛好停在這個數字（見 plan_day 最後一天的餘數）
            total = sum((self.earned_on(d) for d in self.paid_dates), Decimal(0))
            return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return self.deductions.net - self.leave_deduction

    @property
    def daily(self) -> Decimal:
        """日薪 = 實質月薪 ÷ 本月上班日（時薪制：本月排班日的平均）。"""
        if not self.workdays:
            return Decimal(0)
        if self.hourly_mode:
            return sum((self.daily_on(d) for d in self.workdays), Decimal(0)) / self.workday_count
        return self.deductions.net / self.workday_count

    @property
    def hours_per_day(self) -> Decimal:
        return Decimal(self.schedule.work_seconds) / 3600

    @property
    def hourly(self) -> Decimal:
        """時薪 = 日薪 ÷ 每日工時（時薪制：扣除後的時薪）。"""
        if self.hourly_mode:
            return self.rate * self.factor
        return self.daily / self.hours_per_day

    @property
    def per_second(self) -> Decimal:
        """秒薪 = 日薪 ÷ 每日計薪秒數（等同時薪 ÷ 3600）。"""
        if self.hourly_mode:
            return self.hourly / 3600
        return self.daily / self.schedule.work_seconds


def employed_days_in_month(start: date | None, year: int, month: int) -> int | None:
    """到職當月的在職日曆天數（上限 30）；全月在職回傳 None，尚未到職回傳 0。"""
    if start is None or (year, month) > (start.year, start.month):
        return None
    if (year, month) < (start.year, start.month):
        return 0
    if start.day == 1:
        return None
    last = _cal.monthrange(year, month)[1]  # 該月最後一天是幾號
    return min(last - start.day + 1, 30)


def calendar_for(cfg: Config, cal):
    """時薪制把行事曆換成「看班表」的版本（見 workcal.ShiftCalendar）；月薪制原樣回傳。"""
    if cfg.hourly and not isinstance(cal, ShiftCalendar):
        overrides = {d: sh is not None for d, sh in cfg.shift_dates.items()}
        return ShiftCalendar(cal, frozenset(cfg.shifts), cfg.holiday_work, overrides)
    return cal


def start_day(cfg: Config, cal, now: datetime, leaves: dict[date, Leave] | None = None) -> date:
    """now 這一刻屬於哪一天的班。

    通常就是今天；但夜班跨過午夜時，凌晨 03:00 還在「昨天那一班」裡，要沿用昨天的 DayPlan，
    今日累積、進度、下班倒數才會接得起來。
    """
    today = now.date()
    if not cfg.hourly:
        return today
    y = today - timedelta(days=1)
    cal = calendar_for(cfg, cal)
    if not cal.is_workday(y) or (cfg.start_date and y < cfg.start_date):
        return today
    if leaves and y in leaves and leaves[y].is_full:
        return today
    end = build_model(cfg, cal, y.year, y.month, leaves).schedule_on(y).intervals()[-1][1]
    since_y = 86400 + now.hour * 3600 + now.minute * 60 + now.second
    return y if since_y < end else today


def _build_hourly(cfg: Config, cal: ShiftCalendar, year: int, month: int,
                  leaves: dict[date, Leave] | None, table, warnings: list[str]) -> PayModel:
    """時薪制的月份模型。

    1. 列出本月排班日（到職日起；國定假日依 holiday_work 放假照給或上班加倍）
    2. 稅前工資 = 排班時數 × 時薪（含國定假日照給、加倍）
    3. 用這個金額算勞健保與勞退自提（也可在 [brackets] 填公司申報的級距）
    4. factor = 實領 ÷ 稅前，攤到每一秒：每秒賺 = 時薪 × factor ÷ 3600
    """
    shifts = {wd: Schedule(*sh) for wd, sh in cfg.shifts.items()}
    date_shifts = {d: (Schedule(*sh) if sh else None) for d, sh in cfg.shift_dates.items()}
    any_shift = [*shifts.values(), *(x for x in date_shifts.values() if x)]
    first = shifts[min(shifts)] if shifts else any_shift[0]
    n = _cal.monthrange(year, month)[1]
    days = [date(year, month, i) for i in range(1, n + 1)]
    started = [d for d in days if not (cfg.start_date and d < cfg.start_date)]
    workdays = [d for d in started if cal.is_workday(d)]
    # 國定假日上班加倍：班表設定國定假日照上（holiday_work），或那天是你特地指定的班
    double = frozenset(d for d in workdays if cal.gov_holiday(d) and (cfg.holiday_work or d in date_shifts))
    # 國定假日放假照給：原本每週班表有排、沒有另外指定那天的班
    paid_off = [] if cfg.holiday_work else [
        d for d in started
        if d.weekday() in shifts and d not in date_shifts and cal.gov_holiday(d)
        and d not in cal.base.extra_holidays]
    wd = set(workdays)
    # 先用 factor = 1（不扣除）建立模型，算出本月稅前工資，再回填 factor 與照給的金額
    m = PayModel(
        year, month, None, workdays, first, warnings, salary_day=Decimal(0),
        leaves={d: k for d, k in (leaves or {}).items() if d in wd},
        kind="hourly", rate=cfg.hourly_rate, shifts=shifts, double=double,
        date_shifts=date_shifts, rest_day=cfg.rest_day,
    )
    # 放假照給：只給約定時數的一般工資（沒有真的上班，所以不含加班倍率）
    holiday_gross = {d: Decimal(m.schedule_on(d).work_seconds) / 3600 * cfg.hourly_rate for d in paid_off}
    total = sum((m.gross_on(d) for d in workdays), Decimal(0)) + sum(holiday_gross.values(), Decimal(0))
    ded = compute_deductions(
        table, total, cfg.pension_rate, cfg.nhi_dependents,
        cfg.labor_grade, cfg.nhi_grade, cfg.pension_grade,
        prorate_days=employed_days_in_month(cfg.start_date, year, month), prorate_salary=False,
        part_time=True,  # 時薪制通常是部分工時：勞保可用較低的級距
    )
    m.deductions = ded
    m.factor = ded.net / total if total > 0 else Decimal(1)
    m.holiday_pay = {d: g * m.factor for d, g in holiday_gross.items()}
    if any(s.work_seconds > 12 * 3600 for s in any_shift):
        warnings.append("班表有超過 12 小時的日子：超過勞基法每日工時上限（含加班）")
    return m


def build_model(
    cfg: Config, cal: WorkCalendar, year: int, month: int, leaves: dict[date, Leave] | None = None
) -> PayModel:
    """算出一個月份的薪資模型：載入年度費率 → 算扣除額 → 列出上班日 → 套用請假。"""
    cal = calendar_for(cfg, cal)
    table, warnings = load_rates(year, cfg.data_dir)
    if cfg.hourly:
        if cal.warning(year):
            warnings.append(cal.warning(year))
        return _build_hourly(cfg, cal, year, month, leaves, table, warnings)
    days = employed_days_in_month(cfg.start_date, year, month)
    ded = compute_deductions(
        table,
        cfg.monthly_salary,
        cfg.pension_rate,
        cfg.nhi_dependents,
        cfg.labor_grade,
        cfg.nhi_grade,
        cfg.pension_grade,
        prorate_days=days,
    )
    if cal.warning(year):
        warnings.append(cal.warning(year))
    sched = Schedule(cfg.work_start, cfg.work_end, cfg.break_start, cfg.break_end)
    workdays = cal.workdays_in_month(year, month)
    if cfg.start_date:
        workdays = [d for d in workdays if d >= cfg.start_date]
    # 只保留落在本月上班日的請假（假日請假沒有意義）
    wd = set(workdays)
    month_leaves = {d: k for d, k in (leaves or {}).items() if d in wd}
    return PayModel(year, month, ded, workdays, sched, warnings,
                    salary_day=cfg.monthly_salary / 30, leaves=month_leaves)


def count_checkin_days(
    cfg: Config, cal: WorkCalendar, checkins: set[date], today: date, leaves: dict[date, Leave] | None = None
) -> int:
    """累計簽到日 = 加計天數 + （簽到紀錄 ∪ 到職日起至昨天的上班日，扣掉全天請假日）。

    請半天假那天仍有上班，所以照樣計入。時薪制只算有排班的日子。

    用集合（set）合併，同一天不論手動簽到或自動計入都只算一次。
    """
    cal = calendar_for(cfg, cal)
    leaves = leaves or {}
    dates = {d for d in checkins if d <= today}
    if cfg.start_date and cfg.start_date < today:
        d = cfg.start_date
        while d < today:
            if cal.is_workday(d) and not (d in leaves and leaves[d].is_full):
                dates.add(d)
            d += timedelta(days=1)
    return cfg.initial_checkin_days + len(dates)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """某一瞬間的所有顯示數值。"""

    now: datetime
    is_workday: bool
    status: str
    per_second_now: Decimal  # 目前每秒賺（非計薪時段為 0）
    per_second: Decimal  # 秒薪
    today_earned: Decimal
    month_earned: Decimal
    day_progress: float  # 今日工時進度 0–1
    checkin_days: int
    payday: date
    days_to_payday: int
    countdown: timedelta
    pay_cycle_progress: float  # 上次發薪（或到職）到下次發薪的進度 0–1
    employed_day: int | None  # 到職第幾天（日曆天）
    model: PayModel
    leave_type: str | None = None  # 今天請的假別
    breaks: BreakInfo | None = None  # 正在放的假、下一段假、下一段連假
    off_countdown: timedelta | None = None  # 到下一段假前最後一天下班還剩多久（放假中為 None）
    long_days: int | None = None  # 距離下一段連假開始還有幾天
    working: bool = False  # 正在計薪（上班中・上午／下午）
    blocks: tuple[tuple[int, int, int], ...] = ()  # 今天的工作區塊（見 split_blocks）
    blocks_done: int = 0  # 已完成幾段
    block_no: int = 0  # 正在進行第幾段（從 1 開始，不在任何一段裡為 0）
    block_frac: float = 0.0  # 這一段的進度 0–1
    block_left: float = 0.0  # 這一段還剩幾秒
    lunch: tuple[int, int] | None = None  # 今天的午休時段（當天第幾秒），沒有為 None
    lunch_left: float | None = None  # 午休前：幾秒後開始；午休中：幾秒後結束；之後為 None
    clock_off_left: float | None = None  # 今天還要幾秒下班（已下班或不用上班為 None）
    work_since: int | None = None  # 上班中：這一段（上午或下午）從第幾秒開始；其他時候為 None
    day: date | None = None  # 這一刻屬於哪一天的班（夜班凌晨是前一天）
    sec: float = 0.0  # 從 day 的 00:00 起過了幾秒（夜班凌晨會超過 86400）
    rate_note: str = ""  # 目前的加班倍率說明，例如「加班 ×1.34」；一般時段為空字串


@dataclass(slots=True)
class DayPlan:
    """一天只算一次的資料；at(now) 每一幀呼叫，只做最少量的運算。"""

    day: date
    model: PayModel
    is_workday: bool
    off_status: str  # 非上班日的狀態文字（假日名稱、尚未到職）
    intervals: tuple[tuple[int, int], ...]  # 今天「實際要上班」的時段（請半天假就只剩一半）
    work_seconds: int  # 上面時段的總秒數，用來算今日進度
    per_second: Decimal
    daily: Decimal
    month_base: Decimal  # 本月「今天以前」已賺的金額（逐日加總，請假日較少）
    checkin_days: int
    payday: date
    pay_at: datetime  # 發薪日 00:00
    cycle_span: float  # 發薪週期總秒數
    employed_day: int | None
    leave: Leave | None = None  # 今天的請假（全天或半天）
    leave_span: tuple[int, int] | None = None  # 請假那段時間（當天第幾秒），全天為 None
    lump: Decimal = Decimal(0)  # 請假那段可拿的錢，一開始就計入
    day_cap: Decimal = Decimal(0)  # 今天最多能拿的錢 = 日薪 − 請假扣薪
    month_cap: Decimal = Decimal(0)  # 本月預期實領：目前累積永遠不超過它
    breaks: BreakInfo | None = None
    off_at: datetime | None = None  # 下一段假開始前，最後一個上班日的下班時間
    blocks: tuple[tuple[int, int, int], ...] = ()  # 工作區塊
    block_ends: tuple[int, ...] = ()  # 每一段的結束秒數，給 bisect 二分搜尋
    lunch: tuple[int, int] | None = None  # 午休時段；下午請假或全天請假時為 None
    noon: int = 12 * 3600  # 「下午」從第幾秒開始
    tiers: tuple[Tier, ...] = ()  # 費率級距：(已上班秒數起, 迄, 每秒賺, 說明)
    overnight: bool = False  # 今天的班跨過午夜
    shift_end: int = 86400  # 這個 DayPlan 涵蓋到第幾秒（夜班會超過 86400）

    def covers(self, now: datetime) -> bool:
        """now 是否還在這個 DayPlan 的範圍內（夜班凌晨還沒下班也算）。"""
        return self._rel(now) < max(86400, self.shift_end)

    def _rel(self, now: datetime) -> float:
        """從 self.day 的 00:00 起過了幾秒；隔天凌晨會超過 86400。"""
        return ((now.date() - self.day).days * 86400 + now.hour * 3600 + now.minute * 60
                + now.second + now.microsecond / 1e6)

    def at(self, now: datetime) -> Snapshot:
        """推算 now 這一瞬間的數值。now 是 self.day 當天，或夜班還沒結束的隔天凌晨。"""
        # 從 self.day 的 00:00 起過了幾秒（含小數，精確到微秒）
        sec = self._rel(now)
        if self.is_workday:
            lv = self.leave
            if lv and (lv.is_full or self.leave_span[0] <= sec < self.leave_span[1]):
                status = f"請假・{lv.label}"  # 正在請假的時段
            else:
                status = day_status(self.intervals, self.lunch, self.noon, sec)
            # float 先轉成字串再給 Decimal，避免把 float 的二進位誤差帶進來；
            # 接著量化到毫秒，畫面上每毫秒的數字才會穩定。
            elapsed = Decimal(repr(elapsed_in(self.intervals, sec))).quantize(MS)
            # 今日累積 = 請假那段的錢（一開始就給）+ 有上班的時間依級距（加班倍率）換算，上限為今天最多能拿的錢
            today = min(self.lump + tier_amount(self.tiers, elapsed), self.day_cap)
            progress = min(float(elapsed) / self.work_seconds, 1.0) if self.work_seconds else 0.0
        else:
            # 不上班的日子通常是 0；時薪制「國定假日工資照給」那天，整天的錢一開始就計入
            status, today, progress = self.off_status, self.lump, 0.0

        working = status.startswith("上班中")
        if working and self.overnight:
            status = "上班中・夜班"  # 夜班不分上午下午
        rate_now, rate_note = tier_at(self.tiers, elapsed) if working else (Decimal(0), "")
        # 目前所在的計薪時段從幾點開始（久坐提醒用）；時段最多兩三段，直接逐一比較
        since = next((a for a, b in self.intervals if a <= sec < b), None) if working else None

        # ---- 工作區塊：bisect_right 找出「結束時間 ≤ 現在」的段數，就是已完成幾段 ----
        done = bisect.bisect_right(self.block_ends, sec) if self.is_workday else 0
        block_no, frac, left = 0, 0.0, 0.0
        if done < len(self.blocks):
            a, b, _ = self.blocks[done]
            if a <= sec:  # 正在這一段裡（否則是在上班前或午休，下一段還沒開始）
                block_no, frac, left = done + 1, (sec - a) / (b - a), b - sec

        # ---- 午休倒數 ----
        lunch_left = None
        if self.is_workday and self.lunch:
            if sec < self.lunch[0]:
                lunch_left = self.lunch[0] - sec
            elif sec < self.lunch[1]:
                lunch_left = self.lunch[1] - sec

        clock_off = None
        if self.is_workday and self.intervals and sec < self.intervals[-1][1]:
            clock_off = self.intervals[-1][1] - sec

        countdown = max(self.pay_at - now, timedelta(0))
        if self.cycle_span <= 0:
            cycle = 1.0
        else:
            cycle = min(1.0, max(0.0, 1 - countdown.total_seconds() / self.cycle_span))

        return Snapshot(
            now=now,
            is_workday=self.is_workday,
            status=status,
            per_second_now=rate_now,
            per_second=self.per_second,
            today_earned=today,
            month_earned=min(self.month_base + today, self.month_cap),
            day_progress=progress,
            checkin_days=self.checkin_days,
            payday=self.payday,
            days_to_payday=(self.payday - self.day).days,
            countdown=countdown,
            pay_cycle_progress=cycle,
            employed_day=self.employed_day,
            model=self.model,
            leave_type=self.leave.kind if self.leave else None,
            breaks=self.breaks,
            off_countdown=max(self.off_at - now, timedelta(0)) if self.off_at else None,
            long_days=(self.breaks.next_long.start - self.day).days
            if self.breaks and self.breaks.next_long else None,
            working=working,
            blocks=self.blocks,
            blocks_done=done,
            block_no=block_no,
            block_frac=frac,
            block_left=left,
            lunch=self.lunch if self.is_workday else None,
            lunch_left=lunch_left,
            clock_off_left=clock_off,
            work_since=since,
            day=self.day,
            sec=sec,
            rate_note=rate_note,
        )


def plan_day(
    cfg: Config,
    cal: WorkCalendar,
    today: date,
    checkin_dates: set[date],
    model: PayModel | None = None,
    checkin_count: int | None = None,
    leaves: dict[date, Leave] | None = None,
) -> DayPlan:
    """建立某一天的 DayPlan。傳入同月份的 model 可省去重算整個月。

    請假有變動時要傳 model=None 並給新的 leaves，讓整個月重新計算。
    """
    cal = calendar_for(cfg, cal)
    if model is None or (model.year, model.month) != (today.year, today.month):
        model = build_model(cfg, cal, today.year, today.month, leaves)

    not_started = cfg.start_date is not None and today < cfg.start_date
    workday = cal.is_workday(today) and not not_started
    off = "尚未到職" if not_started else (cal.holiday_name(today) or ("休息日" if model.hourly_mode else "假日"))
    if today in model.holiday_pay:  # 時薪制：國定假日剛好是排班日，放假、工資照給
        off += "（工資照給）"

    # 今天以前有錢可拿的日子逐日加總（請假日拿的錢較少）
    month_base = sum((model.earned_on(d) for d in model.paid_dates if d < today), Decimal(0))
    leave = model.leaves.get(today) if workday else None
    sched = model.schedule_on(today)  # 時薪制每天的班表可能不同
    per_second = model.per_second_on(today)

    # 今天實際要上班的時段：沒請假 = 全天；半天假 = 另一半；全天假 = 沒有
    if leave is None:
        intervals, leave_span = sched.intervals(), None
    elif leave.is_full:
        intervals, leave_span = (), None
    else:
        halves = sched.halves()
        other = "下午" if leave.part == "上午" else "上午"
        intervals, leave_span = halves[other], halves[leave.part][0]
    worked = sum(b - a for a, b in intervals)
    day_cap = model.pay_on(today) if workday else model.holiday_pay.get(today, Decimal(0))
    # 本月最後一個有錢可拿的日子：拿「本月預期 − 之前已拿」剛好的餘數。
    # 日薪 = 實質月薪 ÷ 上班日數，除不盡會留下極小的誤差（例如 28,887 ÷ 11），
    # 每天加起來可能比本月預期多一點點或少一點點；最後一天把誤差吸收掉，月底的目前累積就剛好等於本月預期。
    if model.paid_dates and today == model.paid_dates[-1]:
        day_cap = max(model.expected - month_base, Decimal(0))
    # 請假那段可拿的錢 = 今天最多能拿的 − 有上班那段會賺的（不小於 0）
    # 不上班但工資照給的國定假日：整天的錢一開始就計入
    tiers = model.rate_tiers_on(today)
    if leave:
        lump = max(day_cap - tier_amount(tiers, worked), Decimal(0))
    else:
        lump = Decimal(0) if workday else day_cap
    pay = cal.next_payday(today, cfg.payday, cfg.payday_holiday_rule)
    pay_at = datetime.combine(pay, time(0), TZ)

    # 發薪週期起點：上一次發薪日（往前 40 天找到的第一個發薪日）或到職日，取較晚者
    prev = cal.next_payday(pay - timedelta(days=40), cfg.payday, cfg.payday_holiday_rule)
    if cfg.start_date and cfg.start_date > prev:
        prev = cfg.start_date
    span = (pay_at - datetime.combine(prev, time(0), TZ)).total_seconds()

    if checkin_count is None:
        checkin_count = count_checkin_days(cfg, cal, checkin_dates, today, leaves)

    # 放假倒數：一天只找一次。目標是「下一段假前最後一個上班日」的下班時間
    all_leaves = leaves if leaves is not None else model.leaves
    breaks = find_breaks(cal, today, all_leaves, cfg.start_date)
    off_at = None
    if breaks.current is None and breaks.next is not None:
        last = breaks.next.start - timedelta(days=1)
        last_sched = model.schedule_on(last)
        end_sec = last_sched.intervals()[-1][1]
        lv = all_leaves.get(last)
        if lv is not None and lv.part == "下午":  # 那天下午請假，中午就開始放
            end_sec = last_sched.halves()["上午"][-1][1]
        off_at = datetime.combine(last, time(0), TZ) + timedelta(seconds=end_sec)  # 夜班會到隔天

    # 工作區塊只切「實際要上班」的時段（請上午假就只有下午的區塊）
    blocks = split_blocks(intervals, cfg.block_minutes * 60)
    lunch = None
    if sched.break_start is not None and not (leave and (leave.is_full or leave.part == "下午")):
        lunch = (_secs(sched.break_start), _secs(sched.break_end))  # 下午請假就直接下班，沒有午休

    return DayPlan(
        day=today,
        model=model,
        is_workday=workday,
        off_status=off,
        intervals=intervals,
        work_seconds=worked,
        per_second=per_second,
        daily=model.daily_on(today),
        month_base=month_base,
        month_cap=model.expected,
        checkin_days=checkin_count,
        payday=pay,
        pay_at=pay_at,
        cycle_span=span,
        employed_day=(today - cfg.start_date).days + 1 if cfg.start_date and not not_started else None,
        leave=leave,
        leave_span=leave_span,
        lump=lump,
        day_cap=day_cap,
        breaks=breaks,
        off_at=off_at,
        blocks=blocks,
        block_ends=tuple(b for _, b, _ in blocks),
        lunch=lunch,
        noon=sched.halves()["下午"][0][0],
        tiers=tiers,
        overnight=workday and sched.overnight,
        shift_end=intervals[-1][1] if workday and intervals else 86400,
    )


def to_taipei(now: datetime) -> datetime:
    """沒有時區的時間視為台北時間；有時區的轉成台北時間。"""
    return now.astimezone(TZ) if now.tzinfo else now.replace(tzinfo=TZ)


def snapshot(
    cfg: Config,
    cal: WorkCalendar,
    now: datetime,
    checkin_dates: set[date],
    model: PayModel | None = None,
    checkin_count: int | None = None,
    leaves: dict[date, Leave] | None = None,
) -> Snapshot:
    """一次性取得某時間點的數值（測試與 --once 使用）。

    即時畫面不走這裡，而是建立一次 DayPlan 後每幀呼叫 plan.at(now)。
    """
    now = to_taipei(now)
    day = start_day(cfg, cal, now, leaves)
    return plan_day(cfg, cal, day, checkin_dates, model, checkin_count, leaves).at(now)
