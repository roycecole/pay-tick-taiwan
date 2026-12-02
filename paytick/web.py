"""網頁版的後端：在瀏覽器裡用 Pyodide 執行的就是這支程式，算出來的數字跟終端機版完全一樣。

網頁（JavaScript）只負責畫面：每一格呼叫 WebApp.frame()，拿到一包 JSON 文字，照著畫。
所有計算（勞健保扣除、時薪加班、請假、行事曆、存錢目標……）都是同一份 Python，沒有另外用 JavaScript 重寫，
所以終端機版修正的錯誤，網頁版也會一起好。

這個模組不依賴 typer 與終端機，也不讀寫任何檔案：設定、請假、簽到都由網頁存在瀏覽器裡，再用參數傳進來。
"""

from __future__ import annotations

import json
import time as _time
import tomllib
from datetime import date, datetime
from decimal import Decimal

from . import config as cfgmod
from .config import Config
from .earnings import TZ, build_model, calendar_for, count_checkin_days, plan_day, start_day
from .leave import LEAVE_TYPES, PARTS, Leave, _parse_item
from .move import MoveCoach
from .session import goal_book, last_month
from .treats import TreatLadder
from .ui import Dashboard, Fx
from .verify import diagnose
from .workcal import WorkCalendar

DING_SECONDS = 0.8


def _calendar(cfg: Config):
    # 時薪制換成「看班表」的行事曆（跟終端機版 cli._calendar 相同）
    return calendar_for(cfg, WorkCalendar(cfg.extra_holidays, cfg.extra_workdays, cfg.data_dir))


def parse_leaves(text: str) -> dict[date, Leave]:
    """leaves.json 的內容 → {日期: Leave}；格式不對的項目略過。"""
    try:
        raw = json.loads(text or "{}")
        out = {}
        for k, v in raw.items():
            lv = _parse_item(v)
            if lv:
                out[date.fromisoformat(k)] = lv
        return out
    except (ValueError, AttributeError):
        return {}


def dump_leaves(leaves: dict[date, Leave]) -> str:
    return json.dumps(
        {d.isoformat(): lv.kind if lv.is_full else {"type": lv.kind, "half": lv.part}
         for d, lv in sorted(leaves.items())},
        ensure_ascii=False,
    )


class WebApp:
    """一個使用者的設定＋請假＋簽到，以及目前的儀表板狀態。"""

    def __init__(self, toml_text: str, leaves_json: str = "{}", checkins_json: str = "[]"):
        try:
            data = tomllib.loads(toml_text)
        except tomllib.TOMLDecodeError as e:
            raise cfgmod.ConfigError(f"設定檔格式錯誤：{e}") from e
        self.cfg: Config = cfgmod.from_dict(data, None)  # path=None：不讀寫任何檔案
        self.cal = _calendar(self.cfg)
        self.leaves = parse_leaves(leaves_json)
        try:
            self.checkins: set[date] = {date.fromisoformat(s) for s in json.loads(checkins_json)}
        except (ValueError, TypeError):
            self.checkins = set()
        self.ladder = TreatLadder(self.cfg.treats) if self.cfg.treats_enabled and self.cfg.treats else None
        self.coach = MoveCoach(self.cfg.move_minutes) if self.cfg.move_enabled else None
        self.fx = Fx(animate=True)
        self.plan = None
        self.dash: Dashboard | None = None
        self.dirty = False  # 簽到有變動，網頁要存回瀏覽器
        self._t0 = _time.monotonic()
        self._last_yuan = 0
        self._ding_until = 0.0

    # ---- 建立當天與儀表板 ----

    def _new_day(self, day: date, model=None):
        full_leave = day in self.leaves and self.leaves[day].is_full  # 請整天假就不自動簽到
        if (self.cfg.auto_checkin and self.cal.is_workday(day) and not full_leave
                and not (self.cfg.start_date and day < self.cfg.start_date) and day not in self.checkins):
            self.checkins.add(day)
            self.dirty = True
        count = count_checkin_days(self.cfg, self.cal, self.checkins, day, self.leaves)
        return plan_day(self.cfg, self.cal, day, set(), model, checkin_count=count, leaves=self.leaves)

    def _make_dash(self, model) -> Dashboard:
        c = self.cfg
        return Dashboard(model, self.ladder, mini=False, marquee=c.marquee, marquee_text=c.marquee_text,
                         eggs=c.easter_eggs, goals=goal_book(c, self.cal, self.leaves), move=self.coach,
                         last=last_month(c, self.cal, model, self.leaves))

    def _ensure(self, now: datetime) -> None:
        """跨日或請假變動後重建當天的計畫；換月時連儀表板一起重建。"""
        if self.plan is None:
            self.plan = self._new_day(start_day(self.cfg, self.cal, now, self.leaves))
        elif now.date() != self.plan.day and not self.plan.covers(now):
            self.plan = self._new_day(now.date(), self.plan.model)
            self._last_yuan = 0
        if self.dash is None or self.plan.model is not self.dash.model:
            self.dash = self._make_dash(self.plan.model)

    # ---- 每一格呼叫一次 ----

    def frame(self, ms: float) -> str:
        """ms：網頁的目前時間（毫秒，Unix 時間）。回傳 JSON 文字。"""
        now = datetime.fromtimestamp(ms / 1000, TZ)
        self._ensure(now)
        snap = self.plan.at(now)
        fx = self.fx
        fx.ms = snap.working
        mono = _time.monotonic()
        yuan = int(snap.today_earned)
        if yuan > self._last_yuan:
            fx.ding = (fx.ding if mono < self._ding_until else 0) + yuan - self._last_yuan
            self._ding_until = mono + DING_SECONDS
            self._last_yuan = yuan
        elif fx.ding and mono >= self._ding_until:
            fx.ding = 0
        fx.phase = mono - self._t0
        d = self.dash
        d.update(snap, fx)
        out = {
            "clock": d.clock.plain, "status": d.status.plain, "sched": d.sched.plain,
            "stream": d.stream.plain, "working": snap.working, "ding": fx.ding,
            "ring": d.ring, "groups": self._groups(d),
            "warnings": list(d.model.warnings), "checkins": sorted(x.isoformat() for x in self.checkins),
            "dirty": self.dirty,
        }
        d.ring = False
        self.dirty = False
        return json.dumps(out, ensure_ascii=False)

    @staticmethod
    def _groups(d: Dashboard) -> list[dict]:
        def row(label, v, n=""):
            return {"k": label, "v": v.plain, "n": n.plain if hasattr(n, "plain") else n}

        money = [row("每秒賺", d.ps, d.ps_note), row("今日累積", d.today, d.today_note),
                 row("目前累積", d.month, d.month_note), row("本月預期", d.expected, d.expected_note)]
        if d.last:
            money.append(row("上月實領", d.last_val, d.last_note))
        money.append(row("累計簽到日", d.checkin, d.emp))
        prog = [row("今日進度", d.day_bar, d.day_pct), row("工作區塊", d.block_bar, d.block_note)]
        if d.has_lunch:
            prog.append(row("午休", d.lunch_val, d.lunch_note))
        if d.move:
            prog.append(row("久坐提醒", d.move_val, d.move_note))
        groups = [{"title": "賺多少", "rows": money, "kind": "money"}, {"title": "今天", "rows": prog, "kind": "day"}]
        if d.ladder:
            groups.append({"title": "戰利品", "rows": [row("今日戰利品", d.treat_got, d.treat_got_note),
                                                   row("下一個", d.treat_bar, d.treat_next)], "kind": "treat"})
        if d.goals:
            groups.append({"title": "存錢目標", "rows": [row("存錢目標", d.goal_name, d.goal_eta),
                                                     row("已存", d.goal_bar, d.goal_amt)], "kind": "goal"})
        groups.append({"title": "發薪與放假", "kind": "pay", "rows": [
            row("距離發薪日", d.pay_days, d.pay_date), row("發薪日倒數", d.countdown, ""),
            row("發薪週期", d.cycle_bar, d.cycle_pct), row("放假倒數", d.off_val, d.off_note),
            row("下個連假", d.long_val, d.long_note)]})
        return groups

    # ---- 操作 ----

    def moved(self, ms: float) -> None:
        """「我動過了」：久坐提醒重新計時。"""
        if self.dash is not None and self.plan is not None:
            self.dash.moved(self.plan.at(datetime.fromtimestamp(ms / 1000, TZ)), self.fx)

    def set_leave(self, day: str, kind: str, part: str) -> str:
        """請假：kind 空字串代表取消這一天的請假。回傳新的 leaves.json 文字。"""
        d = date.fromisoformat(day)
        if kind:
            if kind not in LEAVE_TYPES or part not in PARTS:
                raise ValueError("假別或時段不正確")
            self.leaves[d] = Leave(kind, part)
        else:
            self.leaves.pop(d, None)
        self.plan = None  # 請假變了：整天的計畫、月模型、存錢目標簿都要重算
        self.dash = None
        return dump_leaves(self.leaves)

    def breakdown(self, ms: float) -> str:
        now = datetime.fromtimestamp(ms / 1000, TZ)
        m = build_model(self.cfg, self.cal, now.year, now.month, self.leaves)
        dd = m.deductions
        rows = [["月薪" if not m.hourly_mode else "本月排班工資", f"{dd.salary:,.0f}"],
                ["勞保自付", f"-{dd.labor:,.0f}"], ["就保自付", f"-{dd.ei:,.0f}"],
                ["健保自付", f"-{dd.nhi:,.0f}"], ["勞退自提", f"-{dd.pension:,.0f}"]]
        if m.leave_deduction:
            rows.append(["請假扣薪", f"-{m.leave_deduction:,.0f}"])
        rows.append(["本月預期實領", f"{m.expected.quantize(Decimal('0.01')):,.2f}".removesuffix(".00")])
        rows.append(["計薪上班日", str(m.workday_count)])
        rows.append(["秒薪", f"{m.per_second:,.4f}"])
        return json.dumps({"rows": rows, "warnings": m.warnings}, ensure_ascii=False)

    def verify(self, ms: float, amount: str, month: str = "") -> str:
        """薪資單對帳。month 空字串 = 上個月。"""
        now = datetime.fromtimestamp(ms / 1000, TZ)
        y, mo = ((now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12))
        if month:
            y, mo = (int(x) for x in month.split("-"))
        v = diagnose(self.cfg, self.cal, self.leaves, y, mo, Decimal(amount))
        return json.dumps({
            "year": y, "month": mo, "actual": str(v.actual), "expected": str(v.expected),
            "diff": str(v.diff), "matches": v.matches, "empty": not v.model.workday_count,
            "findings": [{"label": f.label, "amount": str(f.amount)} for f in v.findings],
        }, ensure_ascii=False)
