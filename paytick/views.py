"""週檢視與年檢視：把「今天」放進更大的時間尺度裡看。

    w  週檢視：本週一到週日，每天賺了多少（今天即時更新），本週已賺與預期
    y  年檢視：今年 1–12 月，每月實領、上班日、請假，今年已賺與預期
    g  目標檢視：每個存錢目標的進度、預計達成日、還要工作幾小時（見 goals.py）

【為什麼有用】
盯著今天的數字容易覺得「怎麼才這樣」；拉遠一點看，一週已經過了一半、
今年已經累積了好幾十萬，會比較有成就感，也比較知道離週末、年底還有多遠。

【設計】
跟請假畫面一樣「狀態與畫面分開」：
    PeriodView.handle(key)  只改狀態（看哪一週、哪一年），回傳要做什麼
    PeriodView.render(s)    把狀態畫成面板；s 是儀表板同一幀的 Snapshot，用來顯示今天的即時數字
月份模型（PayModel）建一次就放在 self._models 快取，翻頁或每秒重畫都不必重算扣除額。

金額的規則（跟儀表板一致）：
    已過去的上班日：當天可拿的錢（日薪 − 請假扣薪）
    今天：今日累積（即時）
    未來的上班日：預估（灰色）
"""

from __future__ import annotations

import calendar as _cal
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .earnings import PayModel, Snapshot
from .goals import GoalBook, eta_text
from .leave import LEAVE_STYLE, Leave
from .ui import WIDTH, WEEKDAYS, bar_parts, money
from .workcal import WorkCalendar

CLOSE = "close"
REDRAW = "redraw"
BAR = 16  # 每列小進度條的寬度


KINDS = {"w": "week", "y": "year", "g": "goals"}
TITLES = {"week": "週檢視", "year": "年檢視", "goals": "存錢目標"}


class PeriodView:
    """週／年／目標檢視。kind 是 "week"、"year" 或 "goals"。"""

    def __init__(
        self,
        kind: str,
        today: date,
        cal: WorkCalendar,
        leaves: dict[date, Leave],
        start_date: date | None,
        model_for: Callable[[int, int], PayModel],
        goals: GoalBook | None = None,
    ):
        """model_for(年, 月) 回傳該月的 PayModel（由呼叫端提供，跟儀表板用同一套設定）。"""
        self.kind = kind
        self.today = today
        self.cal = cal
        self.leaves = leaves
        self.start_date = start_date
        self._model_for = model_for
        self._models: dict[tuple[int, int], PayModel] = {}
        self.anchor = today  # 目前看的那一週（任一天）或那一年
        self.goals = goals

    # ---------- 按鍵（只改狀態） ----------

    def handle(self, key: str) -> str | None:
        if key in ("esc", "q"):
            return CLOSE
        if KINDS.get(key) == self.kind:  # 在週檢視再按 w（年檢視再按 y、目標檢視再按 g）也是返回
            return CLOSE
        if key in KINDS:  # 週、年、目標互相切換
            self.kind = KINDS[key]
            self.anchor = self.today
            return REDRAW
        if self.kind == "goals":  # 目標檢視沒有上一頁、下一頁
            return None
        step = {"left": -1, "[": -1, "pgup": -1, "right": 1, "]": 1, "pgdn": 1}.get(key)
        if step is not None:
            if self.kind == "week":
                self.anchor += timedelta(weeks=step)
            else:
                self.anchor = date(self.anchor.year + step, 1, 1)
            return REDRAW
        if key == "home":
            self.anchor = self.today
            return REDRAW
        return None

    # ---------- 資料 ----------

    def model(self, y: int, m: int) -> PayModel:
        """取某月的模型；第一次才計算，之後從快取拿。"""
        k = (y, m)
        if k not in self._models:
            self._models[k] = self._model_for(y, m)
        return self._models[k]

    def not_started(self, d: date) -> bool:
        return self.start_date is not None and d < self.start_date

    def day_row(self, d: date, s: Snapshot) -> tuple[str, str, Decimal | None, str]:
        """某一天的（狀態文字, 狀態樣式, 金額, 金額種類）。金額種類：done 已賺、live 今天、plan 預估。"""
        if self.not_started(d):
            return "未到職", "grey42", None, ""
        if not self.cal.is_workday(d):
            m = self.model(d.year, d.month)
            if d in m.holiday_pay:  # 時薪制：國定假日放假、工資照給
                amount = m.holiday_pay[d]
                kind = "done" if d < self.today else ("live" if d == self.today else "plan")
                # 名稱只放假日名稱（欄寬有限）；有金額就代表工資照給
                return self.cal.holiday_name(d), "grey62", (s.today_earned if kind == "live" else amount), kind
            return self.cal.holiday_name(d) or ("沒排班" if m.hourly_mode else "假日"), "grey50", None, ""
        m = self.model(d.year, d.month)
        lv = m.leaves.get(d)
        label, style = (lv.label, LEAVE_STYLE[lv.kind]) if lv else ("上班", "")
        if d < self.today:
            return label, style, m.pay_on(d), "done"
        if d == self.today:
            return label, style, s.today_earned, "live"
        return label, style, m.pay_on(d), "plan"

    def week_data(self, s: Snapshot):
        """本週（週一到週日）每一天的資料與合計。"""
        monday = self.anchor - timedelta(days=self.anchor.weekday())  # weekday()：週一 = 0
        days = [monday + timedelta(days=i) for i in range(7)]
        rows = [(d, *self.day_row(d, s)) for d in days]
        earned = sum((a for *_, a, k in rows if a is not None and k in ("done", "live")), Decimal(0))
        planned = sum((a for *_, a, k in rows if a is not None and k != "live"), Decimal(0))
        # 預期 = 過去 + 未來的整天金額 + 今天整天可拿的錢
        if self.today in days and not self.not_started(self.today):
            m = self.model(self.today.year, self.today.month)
            if self.cal.is_workday(self.today) or self.today in m.holiday_pay:
                planned += m.earned_on(self.today)
        # r = (日期, 狀態, 樣式, 金額, 種類)；上班日才算進「上班幾天」（工資照給的國定假日不算）
        work = [r for r in rows if r[3] is not None and self.cal.is_workday(r[0])]
        done = sum(1 for r in work if r[0] < self.today)
        return days, rows, earned, planned, len(work), done

    def year_data(self, s: Snapshot):
        """某一年每個月的資料與合計。"""
        y = self.anchor.year
        rows = []
        earned = planned = Decimal(0)
        wd_total = wd_done = 0
        leave_days = Decimal(0)
        for mth in range(1, 13):
            last = date(y, mth, _cal.monthrange(y, mth)[1])
            if self.not_started(last):  # 整個月都還沒到職
                rows.append((mth, None, None, "未到職"))
                continue
            m = self.model(y, mth)
            planned += m.expected
            wd_total += m.workday_count
            leave_days += m.leave_days
            if (y, mth) < (self.today.year, self.today.month):
                got, kind = m.expected, "done"
                wd_done += m.workday_count
            elif (y, mth) == (self.today.year, self.today.month):
                got, kind = s.month_earned, "live"
                wd_done += sum(1 for d in m.workdays if d < self.today)
            else:
                got, kind = None, "plan"
            if got is not None:
                earned += got
            rows.append((mth, m, got, kind))
        return rows, earned, planned, wd_total, wd_done, leave_days

    # ---------- 畫面 ----------

    def render(self, s: Snapshot) -> Panel:
        others = " · ".join(f"{k} {TITLES[v]}" for k, v in KINDS.items() if v != self.kind)
        if self.kind == "goals":
            body = self._goals(s)
            help_ = f"{others} · Esc 返回"
        else:
            body = self._week(s) if self.kind == "week" else self._year(s)
            help_ = "←→ 換" + ("週" if self.kind == "week" else "年") + f" · Home 回到現在 · {others} · Esc 返回"
        return Panel(body, title=TITLES[self.kind], subtitle=help_, border_style="cyan", width=WIDTH)

    def _goals(self, s: Snapshot) -> Group:
        if not self.goals:
            return Group(
                Text("還沒有存錢目標。", style="bold"),
                Text(""),
                Text("新增一個試試：", style="grey62"),
                Text('  paytick goals add 日本旅行 50000 --percent 20 --icon ✈️', style="cyan"),
                Text(""),
                Text("意思是：每天實領的 20% 存進「日本旅行」，從今天開始算。", style="grey62"),
                Text("也可以直接編輯設定檔的 [goals] 區塊。", style="grey62"),
            )
        today = s.day
        sts = self.goals.statuses(s)
        lines: list = []
        for i, st in enumerate(sts):
            g = st.goal
            if i:
                lines.append(Text(""))
            head = Table.grid(expand=True)
            head.add_column(no_wrap=True)
            head.add_column(justify="right", no_wrap=True)
            pct = f"{st.progress * 100:.2f}%"
            head.add_row(Text(g.label, style="bold gold1" if st.done else "bold"),
                         Text("🏆 達成" if st.done else pct, style="bold green" if st.done else "bold"))
            lines.append(head)
            bar = Text()
            for part, style in bar_parts(st.progress, 30, "gold1" if st.done else "spring_green3"):
                bar.append(part, style)
            bar.append(f"  NT$ {money(st.saved, 0)} / {money(g.amount, 0)}")
            lines.append(bar)
            # 每個目標 4 行：名稱、進度條、預計達成、規則；每行都控制在面板寬度內，不換行
            if not st.done:
                left = eta_text(st, today) if st.started else f"{g.since.year}/{g.since.month}/{g.since.day} 開始存"
                lines.append(Text(f"{left} · 還差 NT$ {money(st.remaining, 0)}", style="cyan"))
            info = f"每天存 {g.percent.normalize():f}% · {g.since.month}/{g.since.day} 起"
            if g.saved:
                info += f" · 原有 {money(g.saved, 0)}"
            hours = None if st.done else self.goals.hours_for(g, st.remaining, today)
            if hours is not None:
                info += f" · 還要工作 {hours:,.0f} 小時"
            lines.append(Text(info, style="grey62"))

        today_saved = sum((s.today_earned * st.goal.rate for st in sts if st.started), Decimal(0))
        total = sum((st.saved for st in sts), Decimal(0))
        summary = Text()
        summary.append("今天已存 ", style="bold")
        summary.append(f"NT$ {money(today_saved, 2)}", style="bold green")
        summary.append(f"　目標合計已存 NT$ {money(total, 0)}", style="grey62")
        done_n = sum(1 for st in sts if st.done)
        return Group(*lines, Text(""), summary,
                     Text(f"達成 {done_n}/{len(sts)} 個目標　過去的上班日以整天計，請假日依扣薪減少", style="grey62"))

    def _week(self, s: Snapshot) -> Group:
        days, rows, earned, planned, n_work, n_done = self.week_data(s)
        mon, sun = days[0], days[-1]
        iso = mon.isocalendar()  # (ISO 年, 第幾週, 星期幾)
        head = Text(f"{iso[0]} 年第 {iso[1]} 週　{mon.month}/{mon.day} – {sun.month}/{sun.day}", style="bold")

        t = Table.grid(padding=(0, 1))
        for w in (1, 5, 2, 12, 15, BAR):
            t.add_column(width=w, no_wrap=True)
        t.columns[4].justify = "right"
        top = max((a for *_, a, _k in rows if a is not None), default=Decimal(0))
        for d, label, style, amount, kind in rows:
            mark = Text("▶", style="bold yellow") if d == self.today else Text("")
            wd = Text(WEEKDAYS[d.weekday()], style="grey50" if d.weekday() >= 5 else "")
            if amount is None:
                amt, bar = Text("—", style="grey42"), Text("")
            else:
                amt_style = {"done": "", "live": "bold green", "plan": "grey50"}[kind]
                amt = Text(f"NT$ {money(amount, 0 if kind != 'live' else 2)}", style=amt_style)
                frac = float(amount / top) if top else 0.0
                bar = Text()
                for part, st in bar_parts(frac, BAR, "green" if kind == "live" else ("cyan" if kind == "done" else "grey42")):
                    bar.append(part, st)
            t.add_row(mark, Text(f"{d.month:>2}/{d.day:<2}", style="bold" if d == self.today else ""),
                      wd, Text(label, style=style), amt, bar)

        summary = Text()
        summary.append("本週已賺 ", style="bold")
        summary.append(f"NT$ {money(earned, 2)}", style="bold green")
        summary.append(f"　預期 NT$ {money(planned, 0)}", style="grey62")
        frac = float(earned / planned) if planned else 0.0
        prog = Text()
        prog.append("本週進度 ", style="bold")
        for part, st in bar_parts(frac, 30, "green"):
            prog.append(part, st)
        prog.append(f" {frac * 100:5.1f}%　上班 {n_done}/{n_work} 天", style="")
        return Group(head, Text(""), t, Text(""), summary, prog)

    def _year(self, s: Snapshot) -> Group:
        rows, earned, planned, wd_total, wd_done, leave_days = self.year_data(s)
        y = self.anchor.year
        head = Text(f"{y} 年", style="bold")

        t = Table.grid(padding=(0, 1))
        for w in (6, 10, 8, 12, BAR):
            t.add_column(width=w, no_wrap=True)
        t.columns[3].justify = "right"
        top = max((m.expected for _, m, _, _ in rows if m is not None), default=Decimal(0))
        for mth, m, got, kind in rows:
            cur = (y, mth) == (self.today.year, self.today.month)
            name = Text(f"{'▶' if cur else ' '}{mth:>2} 月", style="bold yellow" if cur else "")
            if m is None:
                t.add_row(name, Text(kind, style="grey42"), Text(""), Text("—", style="grey42"), Text(""))
                continue
            leave = f"請假 {m.leave_days.normalize():f}" if m.leaves else ""
            if kind == "done":
                amt = Text(f"NT$ {money(got, 0)}")
                frac, color = float(got / top) if top else 0.0, "cyan"
            elif kind == "live":
                amt = Text(f"NT$ {money(got, 0)}", style="bold green")
                frac, color = float(got / top) if top else 0.0, "green"
            else:
                amt = Text(f"NT$ {money(m.expected, 0)}", style="grey50")
                frac, color = float(m.expected / top) if top else 0.0, "grey42"
            bar = Text()
            for part, st in bar_parts(frac, BAR, color):
                bar.append(part, st)
            t.add_row(name, Text(f"上班 {m.workday_count:>2} 天", style="" if kind != "plan" else "grey50"),
                      Text(leave, style="magenta"), amt, bar)

        summary = Text()
        summary.append("今年已賺 ", style="bold")
        summary.append(f"NT$ {money(earned, 0)}", style="bold green")
        summary.append(f"　預期 NT$ {money(planned, 0)}", style="grey62")
        frac = float(earned / planned) if planned else 0.0
        prog = Text()
        prog.append("今年進度 ", style="bold")
        for part, st in bar_parts(frac, 30, "green"):
            prog.append(part, st)
        prog.append(f" {frac * 100:5.1f}%")
        days = Text(f"上班日 {wd_done}/{wd_total} 天　請假 {leave_days.normalize():f} 天　灰色為預估",
                    style="grey62")
        return Group(head, Text(""), t, Text(""), summary, prog, days)
