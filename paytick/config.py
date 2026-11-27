"""設定檔（TOML）與簽到紀錄（JSON）讀寫。

設定檔位置依序：--config 參數 → 環境變數 PAYTICK_CONFIG → 目前資料夾 paytick.toml
→ 使用者設定資料夾（macOS/Linux：~/.config/paytick/config.toml；Windows：%APPDATA%\\paytick\\config.toml）。
簽到紀錄 checkins.json 與自訂資料 data/ 放在設定檔同一資料夾。

【為什麼用 TOML】
TOML 可以寫註解、格式直觀，適合給人手動編輯。Python 3.11 起內建 tomllib 可讀取，
但沒有內建寫入功能，所以寫入時用 render_toml() 自己組字串（順便保留註解）。
"""

from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal
from pathlib import Path

from .goals import Goal
from .treats import DEFAULT_TREATS, Treat
from .workcal import HOLIDAY_RULES


class ConfigError(ValueError):
    """設定內容不合法。繼承 ValueError，呼叫端可以只攔截這種錯誤並顯示友善訊息。"""


def default_config_path() -> Path:
    """各作業系統慣用的設定檔位置。"""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "paytick" / "config.toml"


def resolve_config_path(explicit: Path | None = None) -> Path:
    """依優先順序決定要讀哪個設定檔（越前面越優先）。"""
    if explicit:
        return explicit.expanduser()
    env = os.environ.get("PAYTICK_CONFIG")
    if env:
        return Path(env).expanduser()
    local = Path.cwd() / "paytick.toml"
    if local.is_file():
        return local
    return default_config_path()


def _parse_time(s: str, name: str) -> time:
    """'09:00' → time(9, 0)。格式錯誤時拋出 ConfigError，並保留原始錯誤（from e）方便除錯。"""
    try:
        h, m = s.strip().split(":")
        return time(int(h), int(m))
    except Exception as e:  # noqa: BLE001
        raise ConfigError(f"{name} 格式須為 HH:MM，收到 {s!r}") from e


def _parse_dates(items, name: str) -> set[date]:
    try:
        return {date.fromisoformat(str(x)) for x in items or []}
    except ValueError as e:
        raise ConfigError(f"{name} 日期格式須為 YYYY-MM-DD") from e


def _parse_treats(items) -> tuple[Treat, ...]:
    """[treats] items = [{ name = "珍奶", price = 65, icon = "🧋" }, ...]；沒寫就用預設清單。"""
    if items is None:
        return DEFAULT_TREATS
    try:
        return tuple(Treat(str(i["name"]), Decimal(str(i["price"])), str(i.get("icon", ""))) for i in items)
    except (KeyError, TypeError, ArithmeticError) as e:
        raise ConfigError("[treats] items 每一項需有 name 與 price，例如 { name = \"珍奶\", price = 65 }") from e


def _parse_goals(items, start: date | None) -> tuple[Goal, ...]:
    """[goals] items = [{ name = "日本旅行", amount = 50000, percent = 20, since = "2026-11-01" }, ...]

    since 沒寫時用到職日；兩個都沒有就報錯（起算日一定要固定，否則每天打開都會從頭算）。
    """
    out = []
    for i in items or []:
        try:
            raw_since = i.get("since") or (start.isoformat() if start else "")
            if not raw_since:
                raise ConfigError(f"[goals] {i.get('name', '')!r} 需要 since（開始存的日期 YYYY-MM-DD）")
            out.append(Goal(
                name=str(i["name"]),
                amount=Decimal(str(i["amount"])),
                since=date.fromisoformat(str(raw_since)),
                percent=Decimal(str(i.get("percent", 10))),
                saved=Decimal(str(i.get("saved", 0))),
                icon=str(i.get("icon", "")),
            ))
        except (KeyError, TypeError, ArithmeticError, ValueError) as e:
            if isinstance(e, ConfigError):
                raise
            raise ConfigError("[goals] items 每一項需有 name、amount，since 須為 YYYY-MM-DD，"
                              "例如 { name = \"日本旅行\", amount = 50000, percent = 20, since = \"2026-11-01\" }") from e
    return tuple(out)


WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PAY_TYPES = ("monthly", "hourly")

# 一個班：(上班, 下班, 休息開始, 休息結束)，沒有休息時後兩個為 None
Shift = tuple[time, time, time | None, time | None]


def shift_seconds(sh: Shift) -> list[int]:
    """把班表的時間換成「當天第幾秒」，而且一定越來越大：
    跨過午夜的時間加一天（86400 秒），例如 22:00-06:00 → [79200, 108000]。
    回傳 [上班, 休息開始, 休息結束, 下班]（沒有休息時只有 [上班, 下班]）。
    """
    times = [t for t in (sh[0], sh[2], sh[3], sh[1]) if t is not None]
    out, day = [], 0
    for t in times:
        sec = t.hour * 3600 + t.minute * 60 + day
        if out and sec < out[-1]:  # 比前一個時間早：跨過午夜了（相同時間不算，例如休息結束 = 下班）
            day += 86400
            sec += 86400
        out.append(sec)
    return out


def _parse_shift(v, key: str) -> Shift | None:
    """班表的一天：
        "10:00-15:00"                      一段
        ["09:00-12:00", "13:00-18:00"]     兩段，中間是休息（不計薪）
        "22:00-06:00"                      夜班：下班時間比上班早，代表隔天早上下班
        "" 或 []                           這天不上班
    班算在「上班那一天」：週五 22:00-06:00 是週五的班。
    """
    parts = [v] if isinstance(v, str) else list(v or [])
    parts = [p for p in (str(x).strip() for x in parts) if p]
    if not parts:
        return None
    if len(parts) > 2:
        raise ConfigError(f"[shifts] {key} 最多兩段（中間一段休息）")
    spans = []
    for p in parts:
        try:
            a, b = p.split("-")
        except ValueError as e:
            raise ConfigError(f"[shifts] {key} 格式須為 \"HH:MM-HH:MM\"，收到 {p!r}") from e
        spans.append((_parse_time(a, f"[shifts] {key}"), _parse_time(b, f"[shifts] {key}")))
    if len(spans) == 2:
        (a1, b1), (a2, b2) = spans
        sh = (a1, b2, b1, a2)
    else:
        sh = (spans[0][0], spans[0][1], None, None)
    secs = shift_seconds(sh)
    if any(a == b for a, b in spans):
        raise ConfigError(f"[shifts] {key} 上下班時間不可相同")
    if secs[-1] - secs[0] >= 86400:
        raise ConfigError(f"[shifts] {key} 一個班不可超過 24 小時（兩段的順序要對）")
    return sh


def _parse_shifts(sec: dict) -> dict[int, Shift]:
    out = {}
    for i, key in enumerate(WEEKDAY_KEYS):
        sh = _parse_shift(sec.get(key), key)
        if sh:
            out[i] = sh
    return out


def _parse_shift_dates(sec: dict) -> dict[date, Shift | None]:
    """[shift_dates] 指定日期的班表，蓋過每週班表。"" = 那天不上班。

    TOML 的鍵含有 - 要加引號："2026-12-24" = "17:00-22:00"
    """
    out: dict[date, Shift | None] = {}
    for k, v in (sec or {}).items():
        try:
            d = date.fromisoformat(str(k))
        except ValueError as e:
            raise ConfigError(f"[shift_dates] 日期格式須為 \"YYYY-MM-DD\"，收到 {k!r}") from e
        out[d] = _parse_shift(v, str(k))
    return out


def _parse_rest_day(v) -> int | None:
    v = str(v or "").strip().lower()
    if not v:
        return None
    if v not in WEEKDAY_KEYS:
        raise ConfigError(f"[shifts] rest_day 須為 {'、'.join(WEEKDAY_KEYS)} 其中之一，或留空")
    return WEEKDAY_KEYS.index(v)


def _parse_start(v) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v))
    except ValueError as e:
        raise ConfigError("start_date 格式須為 YYYY-MM-DD") from e


# @dataclass 依欄位自動產生 __init__、__repr__ 等方法，不用自己寫一大串 self.x = x。
# 預設值是可變物件（set）時要用 field(default_factory=set)，
# 否則所有 Config 會共用同一個 set。
@dataclass
class Config:
    """所有使用者設定。"""

    monthly_salary: Decimal  # 時薪制時不使用（填 0）
    work_start: time = time(9, 0)
    work_end: time = time(18, 0)
    break_start: time | None = time(12, 0)
    break_end: time | None = time(13, 0)
    pension_rate_percent: Decimal = Decimal(0)  # 0–6
    nhi_dependents: int = 0
    labor_grade: int | None = None
    nhi_grade: int | None = None
    pension_grade: int | None = None
    payday: int = 5
    payday_holiday_rule: str = "before"
    extra_holidays: set[date] = field(default_factory=set)
    extra_workdays: set[date] = field(default_factory=set)
    auto_checkin: bool = True
    initial_checkin_days: int = 0
    start_date: date | None = None  # 到職日
    treats_enabled: bool = True  # 是否顯示戰利品里程碑
    treats: tuple[Treat, ...] = DEFAULT_TREATS  # tuple 不可變，可以安全地當預設值
    block_minutes: int = 60  # 工作區塊長度（分鐘），0 = 不顯示
    mini: bool = False  # 啟動時使用迷你模式
    marquee: str = "coin"  # 跑馬燈樣式（見 marquee.STYLES）
    marquee_text: str = "準時下班！"  # marquee = "text" 時捲動的文字
    easter_eggs: bool = True  # 隨機彩蛋
    move_enabled: bool = True  # 久坐提醒
    move_minutes: int = 50  # 坐多久提醒一次（分鐘）
    move_bell: bool = False  # 提醒時讓終端機嗶一聲
    goals_enabled: bool = True  # 是否顯示存錢目標
    goals: tuple[Goal, ...] = ()  # 存錢目標（依清單順序，儀表板顯示第一個未達成的）
    pay_type: str = "monthly"  # monthly 月薪制、hourly 時薪制
    hourly_rate: Decimal = Decimal(0)  # 時薪（稅前）
    shifts: dict[int, Shift] = field(default_factory=dict)  # 時薪制每週班表（週一 = 0）
    holiday_work: bool = False  # 時薪制：國定假日照班表上班（工資加倍）
    shift_dates: dict[date, Shift | None] = field(default_factory=dict)  # 指定日期的班表（None = 不上班）
    rest_day: int | None = None  # 休息日是星期幾（週一 = 0）；這天上班算休息日加班
    path: Path | None = None

    @property
    def hourly(self) -> bool:
        return self.pay_type == "hourly"

    @property
    def pension_rate(self) -> Decimal:
        return self.pension_rate_percent / 100

    @property
    def data_dir(self) -> Path | None:
        return self.path.parent / "data" if self.path else None

    def validate(self) -> None:
        """檢查設定是否合理，第一個不合理處就拋出 ConfigError。"""
        if self.pay_type not in PAY_TYPES:
            raise ConfigError("[salary] type 須為 monthly（月薪）或 hourly（時薪）")
        if self.hourly:
            if self.hourly_rate <= 0:
                raise ConfigError("時薪制需要 [salary] hourly（時薪）且大於 0")
            if not self.shifts and not any(self.shift_dates.values()):
                raise ConfigError("時薪制需要 [shifts] 班表，例如 mon = \"10:00-15:00\"")
        elif self.monthly_salary <= 0:
            raise ConfigError("月薪必須大於 0")
        if self.work_end <= self.work_start:
            raise ConfigError("下班時間必須晚於上班時間（不支援跨日班）")
        if (self.break_start is None) != (self.break_end is None):
            raise ConfigError("休息起訖需同時設定或同時留空")
        if self.break_start is not None:
            if not (self.work_start <= self.break_start < self.break_end <= self.work_end):
                raise ConfigError("休息時間必須落在上下班時間內，且開始早於結束")
        if not (0 <= self.pension_rate_percent <= 6):
            raise ConfigError("勞退自提率須在 0–6% 之間")
        if self.nhi_dependents < 0:
            raise ConfigError("健保眷屬人數不可為負數")
        if not (1 <= self.payday <= 31):
            raise ConfigError("發薪日須在 1–31 之間")
        if self.payday_holiday_rule not in HOLIDAY_RULES:
            raise ConfigError(f"發薪日遇假日規則須為 {', '.join(HOLIDAY_RULES)} 其中之一")
        if self.initial_checkin_days < 0:
            raise ConfigError("過去簽到天數不可為負數")
        if self.block_minutes and not (10 <= self.block_minutes <= 240):
            raise ConfigError("[blocks] minutes 須為 0（關閉）或 10–240 分鐘")
        from .marquee import STYLE_NAMES  # 函式內匯入：只有檢查時才需要

        if self.marquee not in STYLE_NAMES:
            raise ConfigError(f"[display] marquee 須為 {', '.join(STYLE_NAMES)} 其中之一")
        if not (10 <= self.move_minutes <= 180):
            raise ConfigError("[move] minutes 須在 10–180 分鐘之間")
        names = [g.name for g in self.goals]
        if len(set(names)) != len(names):
            raise ConfigError("[goals] 目標名稱不可重複")
        for g in self.goals:
            if not g.name or g.amount <= 0:
                raise ConfigError("[goals] 每個目標都要有名稱，且金額大於 0")
            if not (0 < g.percent <= 100):
                raise ConfigError(f"[goals] {g.name} 的 percent 須在 1–100 之間（可有小數）")
            if g.saved < 0:
                raise ConfigError(f"[goals] {g.name} 的 saved 不可為負數")
        for t in self.treats:
            if not t.name or t.price <= 0:
                raise ConfigError("[treats] 每個戰利品都要有名稱，且價格大於 0")


def from_dict(d: dict, path: Path | None = None) -> Config:
    """把 TOML 讀出來的巢狀字典轉成 Config。缺少的欄位使用預設值。"""
    salary = d.get("salary", {})
    sched = d.get("schedule", {})
    br = d.get("brackets", {})
    pay = d.get("payday", {})
    cal = d.get("calendar", {})
    chk = d.get("checkin", {})
    emp = d.get("employment", {})
    tr = d.get("treats", {})
    blk = d.get("blocks", {})
    disp = d.get("display", {})
    gl = d.get("goals", {})
    mv = d.get("move", {})
    pay_type = str(salary.get("type", "monthly"))
    if pay_type != "hourly" and "monthly" not in salary:
        raise ConfigError("缺少 [salary] monthly（月薪）")
    sh = d.get("shifts", {})

    def opt_time(key):
        v = sched.get(key, "")
        return _parse_time(v, key) if v else None

    def opt_int(key):
        """級距：0 = 依薪資自動對應（None）；-1 = 不在這份工作投保；其他 = 公司申報的金額。"""
        v = br.get(key, 0)
        return int(v) if v else None

    cfg = Config(
        monthly_salary=Decimal(str(salary.get("monthly", 0))),
        work_start=_parse_time(sched.get("start", "09:00"), "start"),
        work_end=_parse_time(sched.get("end", "18:00"), "end"),
        break_start=opt_time("break_start") if "break_start" in sched else time(12, 0),
        break_end=opt_time("break_end") if "break_end" in sched else time(13, 0),
        pension_rate_percent=Decimal(str(salary.get("voluntary_pension_percent", 0))),
        nhi_dependents=int(salary.get("nhi_dependents", 0)),
        labor_grade=opt_int("labor"),
        nhi_grade=opt_int("nhi"),
        pension_grade=opt_int("pension"),
        payday=int(pay.get("day", 5)),
        payday_holiday_rule=str(pay.get("holiday_rule", "before")),
        extra_holidays=_parse_dates(cal.get("extra_holidays"), "extra_holidays"),
        extra_workdays=_parse_dates(cal.get("extra_workdays"), "extra_workdays"),
        auto_checkin=bool(chk.get("auto", True)),
        initial_checkin_days=int(chk.get("initial_days", 0)),
        start_date=_parse_start(emp.get("start_date", "")),
        treats_enabled=bool(tr.get("enabled", True)),
        treats=_parse_treats(tr.get("items")),
        block_minutes=int(blk.get("minutes", 60)),
        mini=bool(disp.get("mini", False)),
        marquee=str(disp.get("marquee", "coin")),
        marquee_text=str(disp.get("marquee_text", "準時下班！")),
        easter_eggs=bool(disp.get("easter_eggs", True)),
        move_enabled=bool(mv.get("enabled", True)),
        move_minutes=int(mv.get("minutes", 50)),
        move_bell=bool(mv.get("bell", False)),
        pay_type=pay_type,
        hourly_rate=Decimal(str(salary.get("hourly", 0))),
        shifts=_parse_shifts(sh),
        holiday_work=bool(sh.get("holiday_work", False)),
        shift_dates=_parse_shift_dates(d.get("shift_dates", {})),
        rest_day=_parse_rest_day(sh.get("rest_day", "")),
        goals_enabled=bool(gl.get("enabled", True)),
        goals=_parse_goals(gl.get("items"), _parse_start(emp.get("start_date", ""))),
        path=path,
    )
    cfg.validate()
    return cfg


def load_config(path: Path) -> Config:
    if not path.is_file():
        raise FileNotFoundError(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"設定檔格式錯誤：{e}") from e
    return from_dict(data, path)


def _t(t: time | None) -> str:
    return t.strftime("%H:%M") if t else ""


def _dates(ds: set[date]) -> str:
    return "[" + ", ".join(f'"{d.isoformat()}"' for d in sorted(ds)) + "]"


def render_toml(c: Config) -> str:
    return f"""# PayTick 薪秒跳 設定檔
# 修改後重新執行 paytick 即生效。也可用 `paytick config` 以問答方式修改。

[salary]
type = "{c.pay_type}"              # monthly 月薪制／hourly 時薪制（時薪制請填 hourly 與下方 [shifts]）
monthly = {c.monthly_salary}                 # 月薪（稅前經常性薪資，元）
hourly = {c.hourly_rate}                    # 時薪（稅前，元；時薪制使用）
voluntary_pension_percent = {c.pension_rate_percent}  # 勞退自願提繳率 0–6（%）
nhi_dependents = {c.nhi_dependents}              # 健保眷屬人數（計費最多 3 人）

[employment]
start_date = "{c.start_date.isoformat() if c.start_date else ""}"     # 到職日 YYYY-MM-DD，留空代表全月在職

{render_shifts(c)}
[schedule]
# 月薪制的上下班時間（時薪制改看上面的 [shifts]）
start = "{_t(c.work_start)}"                 # 上班時間 HH:MM
end = "{_t(c.work_end)}"                   # 下班時間 HH:MM（不支援跨日班）
break_start = "{_t(c.break_start)}"           # 休息開始，不休息請留空 ""
break_end = "{_t(c.break_end)}"             # 休息結束，不休息請留空 ""

[brackets]
# 公司實際申報的級距（元）。0 = 依月薪自動對應分級表；-1 = 不在這份工作投保（例如健保依附家人）。
# 時薪制會自動使用勞保的部分工時級距；健保沒有部分工時級距（最低一級為最低工資）。
labor = {c.labor_grade or 0}                      # 勞保投保薪資
nhi = {c.nhi_grade or 0}                        # 健保投保金額
pension = {c.pension_grade or 0}                    # 勞退月提繳工資

[payday]
day = {c.payday}                          # 每月發薪日 1–31，當月無此日取月底
holiday_rule = "{c.payday_holiday_rule}"           # 遇假日：before 提前 / after 順延 / none 不調整

[calendar]
# 公司自訂放假日或上班日，格式 YYYY-MM-DD；會覆蓋政府行事曆。
extra_holidays = {_dates(c.extra_holidays)}
extra_workdays = {_dates(c.extra_workdays)}

[checkin]
auto = {"true" if c.auto_checkin else "false"}                      # 上班日開啟儀表板時自動簽到
initial_days = {c.initial_checkin_days}               # 到職日前或另外要加計的簽到天數

[blocks]
# 工作區塊：把上午、下午各切成幾段，一次只要專心完成「這一段」。
minutes = {c.block_minutes}                    # 每段幾分鐘（10–240），0 = 不顯示

{render_display(c)}
{render_move(c)}
{render_treats(c)}
{render_goals(c)}"""


def _shift_text(sh) -> str:
    if sh is None:
        return '""'
    a, b, bs, be = sh
    if bs is None:
        return f'"{a:%H:%M}-{b:%H:%M}"'
    return f'["{a:%H:%M}-{bs:%H:%M}", "{be:%H:%M}-{b:%H:%M}"]'


def render_shifts(c: Config) -> str:
    """產生 [shifts] 區塊（時薪制的每週班表）。"""
    off = '""'  # 不上班（先放進變數：Python 3.11 的 f-string 大括號裡不能有反斜線）
    lines = "\n".join(f"{k} = {_shift_text(c.shifts[i]) if i in c.shifts else off}"
                      for i, k in enumerate(WEEKDAY_KEYS))
    return f"""[shifts]
# 時薪制的每週班表（[salary] type = "hourly" 時使用）。"" = 不上班；
# 中間有休息就寫兩段，例如 ["09:00-12:00", "13:00-18:00"]（休息不計薪）。
{lines}
holiday_work = {"true" if c.holiday_work else "false"}            # 國定假日照班表上班（工資加倍）；false = 放假、工資照給
rest_day = "{WEEKDAY_KEYS[c.rest_day] if c.rest_day is not None else ""}"                   # 休息日（例如 "sat"）：這天上班算休息日加班（1.34／1.67／2.67 倍）

{render_shift_dates(c)}"""


def render_shift_dates(c: Config) -> str:
    """產生 [shift_dates] 區塊。`paytick shift set/off/clear` 會改寫這一段。"""
    lines = "\n".join(f'"{d.isoformat()}" = {_shift_text(c.shift_dates[d])}' for d in sorted(c.shift_dates))
    return f"""[shift_dates]
# 指定日期的班表，蓋過上面的每週班表；"" = 那天不上班。例如加班、換班、臨時請別人代班。
# 也可用 `paytick shift set 2026-12-24 17:00-22:00`、`paytick shift off 日期`、`paytick shift clear 日期`。
{lines}
"""


def render_display(c: Config) -> str:
    """產生 [display] 區塊。儀表板按 m、s 時也會改寫這裡（見 set_display）。"""
    text = c.marquee_text.replace("\\", "\\\\").replace('"', '\\"')  # TOML 字串要跳脫 \ 與 "
    return f"""[display]
mini = {"true" if c.mini else "false"}                    # 啟動時使用迷你模式（儀表板按 m 切換）
# 跑馬燈樣式（儀表板按 s 切換）：coin 金幣、fish 魚群、spiral 螺旋、rainbow 彩虹、
# wave 波浪、ecg 心電圖、stars 星空、text 自訂文字
marquee = "{c.marquee}"
marquee_text = "{text}"     # marquee = "text" 時捲動的文字
easter_eggs = {"true" if c.easter_eggs else "false"}             # 隨機彩蛋（吉利數字、特別時刻、隨機小語）
"""


def render_move(c: Config) -> str:
    return f"""[move]
# 久坐提醒：連續上班幾分鐘就提醒起來動一動；午休、下班自動歸零，儀表板按空白鍵表示「我動過了」。
enabled = {"true" if c.move_enabled else "false"}
minutes = {c.move_minutes}                    # 坐多久提醒一次（10–180 分鐘）
bell = {"true" if c.move_bell else "false"}                     # 提醒時終端機嗶一聲
"""


def render_treats(c: Config) -> str:
    """產生 [treats] 區塊。TOML 的 { ... } 是「行內表格」，一行一個戰利品。"""
    lines = "\n".join(
        f'  {{ name = "{_q(t.name)}", price = {t.price}, icon = "{_q(t.icon)}" }},' for t in c.treats
    )
    return f"""[treats]
# 戰利品里程碑：把今日累積換算成「賺到了什麼」。順序不拘，會自動依價格排序。
# icon 可留空 ""（若終端機的 emoji 對不齊）。
enabled = {"true" if c.treats_enabled else "false"}
items = [
{lines}
]
"""


def _q(s: str) -> str:
    """TOML 字串要跳脫 \\ 與 \"。"""
    return s.replace("\\", "\\\\").replace('"', '\\"')


def render_goals(c: Config) -> str:
    """產生 [goals] 區塊。`paytick goals add/remove` 會用它改寫設定檔裡的這一段。"""
    lines = "\n".join(
        f'  {{ name = "{_q(g.name)}", amount = {g.amount}, percent = {g.percent}, '
        f'since = "{g.since.isoformat()}", saved = {g.saved}, icon = "{_q(g.icon)}" }},'
        for g in c.goals
    )
    return f"""[goals]
# 存錢目標：每天實領的 percent% 存進這個目標，從 since 那天開始算；saved 是 since 之前已經存的。
# 多個目標各自獨立；儀表板顯示清單中第一個還沒達成的，按 g 看全部。
# 也可用 `paytick goals add 名稱 金額 --percent 20` 新增、`paytick goals remove 名稱` 刪除。
enabled = {"true" if c.goals_enabled else "false"}
items = [
{lines}
]
"""


def replace_section(path: Path, name: str, block: str) -> None:
    """把設定檔裡的 [name] 整段換成 block，其他內容與註解原封不動；沒有這一段就加在最後。"""
    text = path.read_text(encoding="utf-8")
    # 跟 set_display 同一個做法：從 [name] 那一行到下一個以 [ 開頭的行（或檔案結尾）
    m = re.search(rf"^\[{re.escape(name)}\].*\n(?:(?!\[).*\n?)*", text, flags=re.M)
    if m is None:
        text = text.rstrip("\n") + "\n\n" + block
    else:
        tail = text[m.end():]
        text = text[: m.start()] + block + ("\n" if tail else "") + tail
    path.write_text(text, encoding="utf-8")
    _restrict(path)


def _restrict(path: Path) -> None:
    """把檔案權限設成只有本人可讀寫（0o600）。薪資是隱私資料；Windows 不支援時略過。"""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def save_config(c: Config, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_toml(c), encoding="utf-8")
    _restrict(path)
    c.path = path


def set_display(path: Path, key: str, value: bool | str) -> None:
    """只改寫設定檔 [display] 裡的一個值，其他內容與註解原封不動。

    儀表板上按 m、s 切換時呼叫，讓下次啟動沿用同樣的選擇。
    找到 `key = ...` 那一行就替換；沒有 [display] 區塊就加在檔案最後。
    """
    v = ("true" if value else "false") if isinstance(value, bool) else f'"{value}"'
    text = path.read_text(encoding="utf-8")
    # 只在 [display] 區塊內找：從 [display] 那一行，到下一個以 [ 開頭的行或檔案結尾
    # (?!\[) 是「後面不是 [」的前瞻檢查，所以只吃掉不以 [ 開頭的行
    m = re.search(r"^\[display\].*\n(?:(?!\[).*\n?)*", text, flags=re.M)
    if m is None:
        text = text.rstrip("\n") + f"\n\n[display]\n{key} = {v}\n"
    else:
        block = m.group(0)
        # (?m)^key\s*=\s*值：值可能是 "..." 或 true/false，後面的註解保留
        pat = re.compile(rf'^({re.escape(key)}\s*=\s*)("[^"]*"|\w+)', flags=re.M)
        if pat.search(block):
            block = pat.sub(lambda mm: mm.group(1) + v, block, count=1)
        else:
            block = block.rstrip("\n") + f"\n{key} = {v}\n\n"
        text = text[: m.start()] + block + text[m.end():]
    path.write_text(text, encoding="utf-8")
    _restrict(path)


# ---- 簽到紀錄 ----

def checkins_path(config_path: Path) -> Path:
    return config_path.parent / "checkins.json"


def load_checkins(config_path: Path) -> set[date]:
    p = checkins_path(config_path)
    if not p.is_file():
        return set()
    try:
        return {date.fromisoformat(s) for s in json.loads(p.read_text(encoding="utf-8")).get("dates", [])}
    except (ValueError, AttributeError):
        return set()


def add_checkin(config_path: Path, d: date) -> bool:
    """寫入簽到；同日重複簽到回傳 False。"""
    dates = load_checkins(config_path)
    if d in dates:
        return False
    dates.add(d)
    p = checkins_path(config_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"dates": sorted(x.isoformat() for x in dates)}, indent=2), encoding="utf-8")
    _restrict(p)
    return True
