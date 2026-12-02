"""儀表板與明細渲染（Rich）。

【渲染優化的三個做法】

1. 版面只建立一次，之後「原地修改」文字
   Rich 的 Panel、Table、Text 都是物件。舊寫法每一幀都重建整個面板，
   每秒產生上千個短命物件，垃圾回收（GC）也得一直清。現在由 Dashboard 在
   建構時把表格排好，表格的每個格子放一個 Text 物件並保留參照；
   每一幀只改這些 Text 的內容與樣式，表格本身不動。

2. 畫面沒變就不重畫
   每一幀先把「要顯示的字串」組成一個 tuple（key），跟上一幀比較。
   完全相同就略過，不輸出任何東西到終端機。非上班時段只顯示到秒，
   一秒內的 30 幀幾乎都會被略過。

3. 減少樣式片段（span）
   每段不同顏色的文字，輸出時都要附上 ANSI 色碼。把連續同色的字合成一段
   （例如進度條、跑馬燈），終端機要接收的位元組數就變少。

【動態效果】
全部由「時間相位 phase（秒）」推算：同一時間永遠畫出同一畫面，不需要額外狀態。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import HOMEPAGE
from .earnings import PayModel, Snapshot
from .leave import LEAVE_STYLE
from . import marquee as mq
from .eggs import SECRET_TEXT, EggBox
from .goals import GoalBook, current, eta_text
from .move import MoveCoach
from .treats import TreatLadder, fmt_duration

WEEKDAYS = "一二三四五六日"
STATUS_STYLE = {
    "上班中・上午": "bold green",
    "上班中・下午": "bold green",
    "上班中・夜班": "bold green",
    "休息時間": "bold yellow",
    "上班前": "cyan",
    "已下班": "magenta",
}
BLOCK_FILL = "▁▂▃▄▅▆▇█"  # 正在進行的那一段，用高度表示進度（像電池充電）
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"  # 點字符號組成的轉動動畫
PULSE = ("#2e8b57", "#3cb371", "#50c878", "#66ff99", "#a0ffc0", "#66ff99", "#50c878", "#3cb371")
EIGHTHS = " ▏▎▍▌▋▊▉"  # 1/8 格寬的方塊，讓進度條可以畫出比一格更細的長度
WIDTH = 64  # 面板總寬
INNER = WIDTH - 4  # 扣掉左右框線與內距
LABEL_W, VALUE_W = 10, 20  # 標籤欄、數值欄寬度
BAR_W = INNER - 19  # 進度條寬度
TREAT_BAR_W = 12  # 戰利品小進度條寬度
UNLOCK_SECONDS = 3.0  # 解鎖橫幅顯示幾秒
# 狀態切換時的提示橫幅（第一幀只記錄，不顯示）
STATUS_BANNER = {
    "上班中・上午": "💪 開工！先專心完成第一段",
    "休息時間": "🍱 午休時間到！離開座位，好好吃飯",
    "上班中・下午": "☕ 下午開工，再撐一下就下班",
    "上班中・夜班": "🌙 夜班開工！記得補充水分，注意安全",
    "已下班": "🎉 下班了！今天辛苦了",
}


def money(x: Decimal, places: int = 2) -> str:
    """四捨五入後加千分位，例如 33507.7712 → '33,507.77'。"""
    q = Decimal(1).scaleb(-places)  # places=2 → Decimal('0.01')
    return f"{x.quantize(q, rounding=ROUND_HALF_UP):,.{places}f}"


def money_down(x: Decimal, places: int) -> str:
    """無條件捨去，避免累積金額在畫面上「先進位、下一幀又退回」。"""
    q = Decimal(1).scaleb(-places)
    return f"{x.quantize(q, rounding=ROUND_DOWN):,.{places}f}"


def _hms(total: float, ms: bool) -> str:
    """秒數 → 'HH:MM:SS' 或 'HH:MM:SS.mmm'。"""
    whole = int(total)
    h, rem = divmod(whole, 3600)  # divmod 一次取得商與餘數
    m, s = divmod(rem, 60)
    out = f"{h:02d}:{m:02d}:{s:02d}"
    if ms:
        out += f".{int((total - whole) * 1000):03d}"
    return out


def _set(t: Text, plain: str, style: str = "") -> None:
    """原地改寫一個 Text 的內容與整體樣式，並清掉舊的樣式片段。"""
    t.plain = plain
    t.spans = []
    t.style = style


def _fill(t: Text, parts: list[tuple[str, str]]) -> None:
    """原地改寫成多段不同樣式的文字。parts = [(文字, 樣式), ...]"""
    _set(t, "")
    for s, style in parts:
        if s:
            t.append(s, style)


def bar_parts(frac: float, width: int, color: str, glint: int | None = None) -> list[tuple[str, str]]:
    """進度條分段：已完成 █、尾端 1/8 格、未完成 ░。

    glint 是掃光位置；掃光寬 3 格、用白色。整條只分成最多 5 段，
    而不是每格一段，可以大幅減少輸出的色碼。
    """
    frac = min(max(frac, 0.0), 1.0)
    cells = frac * width
    full = int(cells)
    part = EIGHTHS[int((cells - full) * 8)] if full < width else ""
    part = part.strip()
    empty = "░" * (width - full - len(part))
    if glint is None or full <= 2:
        return [("█" * full, color), (part, color), (empty, "grey30")]
    g0, g1 = max(0, glint - 1), min(full, glint + 2)  # 掃光範圍 [g0, g1)
    if g0 >= g1:
        return [("█" * full, color), (part, color), (empty, "grey30")]
    return [
        ("█" * g0, color),
        ("█" * (g1 - g0), "bold white"),
        ("█" * (full - g1), color),
        (part, color),
        (empty, "grey30"),
    ]


# slots=True 減少記憶體；這個物件每幀都會被讀取，但只建立一次、之後原地修改。
@dataclass(slots=True)
class Fx:
    """動態效果參數。"""

    phase: float = 0.0  # 秒，驅動所有動畫
    animate: bool = True
    ding: int = 0  # >0：剛多賺到的整數元數，顯示叮！提示
    ms: bool = True  # 是否顯示毫秒


def _grid(*widths: int, right: int = 1) -> Table:
    """建立無框線的表格；第 right 欄靠右對齊。"""
    g = Table.grid(padding=(0, 1))
    for i, w in enumerate(widths):
        g.add_column(width=w, justify="right" if i == right else "left", style="bold" if i == 0 else "")
    return g


class Dashboard:
    """可重複使用的儀表板：建構時排版一次，update() 每幀只改文字。

    換月時（扣除額、上班日、警告可能改變）由呼叫端建立新的 Dashboard。
    """

    def __init__(self, model: PayModel, ladder: TreatLadder | None = None, mini: bool = False,
                 marquee: str = "coin", marquee_text: str = mq.DEFAULT_TEXT, eggs: bool = True,
                 goals: GoalBook | None = None, move: MoveCoach | None = None,
                 last: PayModel | None = None):
        self.model = model
        # 上個月的模型：顯示「上月實領」，讓使用者對照實際入帳金額；上月還沒到職就不顯示
        self.last = last if last is not None and last.workday_count and last.expected > 0 else None
        self.mini = mini  # True：顯示迷你面板（只有幾行），False：完整儀表板
        self.marquee = marquee  # 跑馬燈樣式
        self.marquee_text = marquee_text
        self.ladder = ladder if ladder else None  # 空清單視同關閉
        self._key: tuple | None = None  # 上一幀顯示內容的指紋
        # 解鎖動畫的狀態：上一幀已解鎖幾級、橫幅文字、橫幅顯示到什麼時候（fx.phase 秒數）
        self._tier: int | None = None
        self._banner = ""
        self._banner_until = 0.0
        self._banner_style = "bold black on gold1"
        self.eggs = EggBox() if eggs else None  # 隨機彩蛋；設定檔 [display] easter_eggs = false 可關閉
        self._done: int | None = None  # 上一幀完成了幾段工作區塊
        self._status: str | None = None  # 上一幀的狀態
        self.goals = goals if goals else None  # 存錢目標；沒有目標視同關閉
        self._goal_marks: tuple[int, ...] | None = None  # 上一幀每個目標到了第幾個 10%
        self.move = move  # 久坐提醒；None = 關閉
        self.ring = False  # 這一幀要不要嗶一聲（由呼叫端讀取後清掉，畫面本身不會發出聲音）

        # 每個會變動的文字都先建立一個 Text 物件，保留參照以便之後修改
        T = Text
        self.clock, self.status = T(style="bold"), T()
        self.stream = T(no_wrap=True, overflow="ellipsis")  # 橫幅太長時截成「…」，不換行撐高面板
        self.ps, self.ps_note = T(), T(style="dim")
        self.today, self.today_note = T(), T()
        self.month, self.month_note = T(style="bold"), T(style="dim")
        self.expected, self.expected_note = T(), T(style="dim")
        self.last_val, self.last_note = T(), T(style="dim")
        self.checkin, self.emp = T(), T(style="dim")
        self.day_bar, self.day_pct = T(), T()
        self.pay_days, self.pay_date = T(), T(style="dim")
        self.countdown = T()
        self.cycle_bar, self.cycle_pct = T(), T()
        self.treat_got, self.treat_got_note = T(), T(style="dim")
        self.treat_bar, self.treat_next = T(), T()
        self.off_val, self.off_note = T(), T(style="dim")
        self.long_val, self.long_note = T(), T(style="dim")
        self.block_bar, self.block_note = T(), T(style="dim")
        self.lunch_val, self.lunch_note = T(), T(style="dim")
        self.move_val, self.move_note = T(), T(style="dim", no_wrap=True, overflow="ellipsis")
        self.goal_name = T(no_wrap=True, overflow="ellipsis")
        self.goal_eta = T(style="dim", no_wrap=True, overflow="ellipsis")
        self.goal_bar, self.goal_amt = T(), T()
        scheds = model.shifts.values() if model.hourly_mode else (model.schedule,)
        self.has_lunch = any(sc.break_start is not None for sc in scheds)
        self.mini_off = T()  # 迷你模式右下角：下班倒數／午休剩餘／發薪天數
        self.sched = T(style="dim")  # 右上角的班表；時薪制每天不同，所以每幀依日期填

        # ---- 以下排版只在建構時執行一次 ----
        head = Table.grid(expand=True)
        head.add_column()
        head.add_column(justify="right")
        head.add_row(Text("💰 PayTick 薪秒跳", style="bold"), self.clock)
        head.add_row(self.status, self.sched)

        body = _grid(LABEL_W, VALUE_W, INNER - LABEL_W - VALUE_W - 2)
        body.add_row("每秒賺", self.ps, self.ps_note)
        body.add_row("今日累積", self.today, self.today_note)
        body.add_row("目前累積", self.month, self.month_note)
        body.add_row("本月預期", self.expected, self.expected_note)
        if self.last:
            body.add_row("上月實領", self.last_val, self.last_note)
        body.add_row("累計簽到日", self.checkin, self.emp)

        day = _grid(LABEL_W, BAR_W, 7, right=2)
        day.add_row("今日進度", self.day_bar, self.day_pct)

        pay = _grid(LABEL_W, VALUE_W, INNER - LABEL_W - VALUE_W - 2)
        pay.add_row("距離發薪日", self.pay_days, self.pay_date)
        pay.add_row("發薪日倒數", self.countdown, Text(""))

        cycle = _grid(LABEL_W, BAR_W, 7, right=2)
        cycle.add_row("發薪週期", self.cycle_bar, self.cycle_pct)

        # 工作區塊與午休：放在今日進度下面，一眼看到「這一段」還剩多久
        focus = _grid(LABEL_W, VALUE_W, INNER - LABEL_W - VALUE_W - 2, right=-1)
        focus.add_row("工作區塊", self.block_bar, self.block_note)
        if self.has_lunch:
            focus.add_row("午休", self.lunch_val, self.lunch_note)
        if self.move:
            focus.add_row("久坐提醒", self.move_val, self.move_note)

        parts = [head, self.stream, body, day, focus]
        if self.ladder:
            treats = _grid(LABEL_W, VALUE_W, INNER - LABEL_W - VALUE_W - 2, right=-1)
            treats.add_row("今日戰利品", self.treat_got, self.treat_got_note)
            nxt = _grid(LABEL_W, TREAT_BAR_W, INNER - LABEL_W - TREAT_BAR_W - 2, right=-1)
            nxt.add_row("下一個", self.treat_bar, self.treat_next)
            parts += [treats, nxt]
        if self.goals:
            g1 = _grid(LABEL_W, VALUE_W, INNER - LABEL_W - VALUE_W - 2, right=-1)
            g1.add_row("存錢目標", self.goal_name, self.goal_eta)
            g2 = _grid(LABEL_W, TREAT_BAR_W, INNER - LABEL_W - TREAT_BAR_W - 2, right=-1)
            g2.add_row("已存", self.goal_bar, self.goal_amt)
            parts += [g1, g2]
        rest = _grid(LABEL_W, VALUE_W, INNER - LABEL_W - VALUE_W - 2)
        rest.add_row("放假倒數", self.off_val, self.off_note)
        rest.add_row("下個連假", self.long_val, self.long_note)
        parts += [Text("─" * INNER, style="grey35"), pay, cycle, rest]
        # 作品網址：支援超連結的終端機可以直接點；其他終端機也看得到文字，選取後即可複製
        parts.append(Text(HOMEPAGE.removeprefix("https://").rstrip("/"), style=f"dim link {HOMEPAGE}",
                          justify="right", no_wrap=True))
        parts += [Text(f"⚠ {w}", style="yellow") for w in model.warnings]
        self.full_panel = Panel(Group(*parts), subtitle="l 請假·w 週·y 年·g 目標·m 迷你·s 跑馬燈·空白 動過·q 離開",
                                border_style="blue", width=WIDTH)

        # ---- 迷你面板：共用上面同一批 Text 物件，所以兩種模式的數字永遠一致，也不必各算一次 ----
        # 一個 Text 可以同時放在兩個版面裡；Live 一次只顯示其中一個面板。
        mini_head = Table.grid(expand=True)
        mini_head.add_column()
        mini_head.add_column(justify="right")
        mini_head.add_row(self.status, self.clock)
        mini_money = Table.grid(expand=True, padding=(0, 1))
        # expand=True 會把多出來的寬度分給各欄；固定前兩欄寬度、最後一欄 ratio=1 吃掉剩下的
        mini_money.add_column(width=4, style="bold")
        mini_money.add_column(width=22, no_wrap=True)
        mini_money.add_column(justify="right", no_wrap=True, ratio=1)
        mini_money.add_row("今日", self.today, self.ps)
        mini_work = Table.grid(expand=True, padding=(0, 1))
        mini_work.add_column(width=4, style="bold")
        mini_work.add_column(width=14, no_wrap=True, overflow="crop")  # 區塊太多時截掉，不換行
        mini_work.add_column(width=20, no_wrap=True, overflow="crop")
        mini_work.add_column(justify="right", no_wrap=True, ratio=1)
        mini_work.add_row("工作", self.block_bar, self.block_note, self.mini_off)
        self.mini_panel = Panel(Group(mini_head, mini_money, self.stream, mini_work),
                                title="💰 PayTick", title_align="left",
                                subtitle="m 完整 · s 跑馬燈 · q 離開", border_style="blue", width=WIDTH)

        # 「本月預期」只跟月份模型（含請假）有關，建構時填一次即可，不必每幀更新
        # 本月預期有零頭時（時薪制）顯示到分，不四捨五入到元：
        # 否則 21,641.30 會顯示成 21,641，月底目前累積 21,641.3000 看起來就超過了本月預期
        _set(self.expected, f"NT$ {_whole_or_cents(model.expected)}", "bold magenta")
        if model.leaves:
            days = f"{model.leave_days.normalize():f}"  # normalize 去掉多餘的 0：1.0 → 1、1.50 → 1.5
            _set(self.expected_note, f"請假 {days} 天，扣 {money(model.leave_deduction, 0)}", "dim")
        elif model.hourly_mode:
            hours = sum(model.schedule_on(d).work_seconds for d in model.workdays) / 3600
            _set(self.expected_note, f"時薪 {money(model.rate, 0)} × 排班 {hours:g} 小時", "dim")
        else:
            _set(self.expected_note, "實質月薪，未請假", "dim")
        if self.last:
            _set(self.last_val, f"NT$ {_whole_or_cents(self.last.expected)}", "green")
            _set(self.last_note, _last_note(self.last), "dim")

    @property
    def panel(self) -> Panel:
        """目前要顯示的面板。property 讓呼叫端照舊寫 dash.panel，不必知道有兩種模式。"""
        return self.mini_panel if self.mini else self.full_panel

    def toggle_mini(self) -> None:
        self.mini = not self.mini
        self._key = None  # 換版面後一定要重畫

    def cycle_marquee(self, fx: Fx) -> str:
        """切到下一個跑馬燈樣式，並用橫幅提示目前是哪一種。回傳新的樣式代號。"""
        self.marquee = mq.next_style(self.marquee)
        self._show(f"跑馬燈：{mq.STYLE_NAMES[self.marquee]}", fx, "bold black on gold1")
        self._key = None
        return self.marquee

    def update(self, s: Snapshot, fx: Fx) -> bool:
        """依 Snapshot 更新畫面文字。畫面與上一幀完全相同時回傳 False（不必重畫）。"""
        working = s.working
        live = fx.animate and working  # 只有上班中才播放動畫
        places = 4 if fx.ms else 2

        # ---- 1. 先算出所有要顯示的字串（純字串運算，很便宜）----
        clock = f"{s.now:%Y-%m-%d} ({WEEKDAYS[s.now.weekday()]}) {s.now:%H:%M:%S}"
        if fx.ms:
            clock += f".{s.now.microsecond // 1000:03d}"
        spin = SPINNER[int(fx.phase * 12) % len(SPINNER)] if live else ""
        pulse = PULSE[int(fx.phase * 8) % len(PULSE)] if live else ""
        shift = int(fx.phase * 8) if live else 0
        glint = int((fx.phase * 18) % (s.day_progress * BAR_W + 6)) - 3 if live else None
        today = money_down(s.today_earned, places)
        month = money_down(s.month_earned, places)
        if s.days_to_payday == 0:
            countdown = "🎉 今天發薪！"
            flash = fx.animate and s.now.second % 2 == 1  # 每秒切換一次亮暗
        else:
            d, rem = divmod(s.countdown.total_seconds(), 86400)
            countdown = f"{int(d)} 天 {_hms(rem, fx.ms)}"
            flash = False
        day_pct = f"{s.day_progress * 100:5.1f}%"
        cycle_pct = f"{s.pay_cycle_progress * 100:5.1f}%"

        # 戰利品：已解鎖的、下一個目標、還要多久（只到秒，不需要每幀都變）
        treat = None
        if self.ladder:
            st = self.ladder.status(s.today_earned)
            got = f"{st.got.label} ×{st.got_count}" if st.got else "還沒解鎖"
            target = st.next.label + (f" ×{st.next_count}" if st.next_count > 1 else "")
            gap = f"{st.remaining.quantize(Decimal(1), rounding=ROUND_CEILING):,}"  # 無條件進位到元
            # 今天最多還能賺多少：今天整天可拿的錢 − 已賺的。目標超過它就別讓人空等
            today_left = self.model.pay_on(s.day) - s.today_earned if s.is_workday else Decimal(0)
            if st.remaining > today_left:
                left = f"今天到不了（差 {gap}）"
            elif s.per_second_now > 0:
                left = f"再 {fmt_duration(float(st.remaining / s.per_second_now))}"
            else:
                left = f"還差 {gap} 元"
            # 解鎖偵測：等級比上一幀高 → 顯示 3 秒橫幅（第一幀只記錄，不慶祝）
            if self._tier is not None and st.tier > self._tier:
                extra = f"第 {st.got_count} 個" if st.got_count > 1 else ""
                self._show(f"🎉 解鎖{extra} {st.got.label}！今天的{st.got.name}錢賺到了", fx)
            self._tier = st.tier
            treat = (got, st.tier, st.total, target, left, int(st.progress * TREAT_BAR_W * 8))
        # 存錢目標：顯示第一個未達成的；每跨過 10% 或達成時記下來，下面決定要不要顯示橫幅
        goal = None
        goal_banner = None
        if self.goals:
            sts = self.goals.statuses(s)
            marks = tuple(10 if st.done else int(st.progress * 10) for st in sts)
            if self._goal_marks is not None:
                for st, old, new in zip(sts, self._goal_marks, marks):
                    if new > old:
                        goal_banner = (f"🏆 存錢目標達成：{st.goal.label}！" if st.done
                                       else f"🎯 {st.goal.label} 已存到 {new * 10}%，繼續加油")
                        break
            self._goal_marks = marks
            cur = current(sts)
            done_n = sum(1 for st in sts if st.done)
            if cur is None:
                goal = ("🏆 全部達成", f"{done_n}/{len(sts)} 個目標", 1.0, "辛苦了！", "bold gold1")
            else:
                gp = 4 if fx.ms else 2  # 進度百分比：上班中顯示到小數 4 位才看得到在動
                amt = f"{cur.progress * 100:.{gp}f}%  NT$ {money_down(cur.saved, 0)} / {money(cur.goal.amount, 0)}"
                note = eta_text(cur, s.day, short=True) if cur.started else f"{cur.goal.since:%m/%d} 開始存"
                goal = (cur.goal.label, note, cur.progress, amt, "bold")
        # 久坐提醒：坐滿時間就跳伸展建議；那一列顯示倒數或「該起來動了！」
        move_tip = self.move.check(s) if self.move else None
        if move_tip:
            self.ring = True
        move = _move_texts(self.move, s) if self.move else None
        # 工作區塊完成、午休開始、下午開工、下班：也用同一條橫幅提示
        # 彩蛋每一幀都要檢查（它要記住上一幀），但優先順序最低：同一幀有其他提示就讓位
        egg = self.eggs.check(s) if self.eggs else None
        if self._status is not None and s.status != self._status and s.status in STATUS_BANNER:
            self._show(STATUS_BANNER[s.status], fx)
        elif self._done is not None and s.blocks_done > self._done:
            self._show(f"✅ 完成第 {s.blocks_done}/{len(s.blocks)} 段！站起來動一動、喝口水", fx)
        elif move_tip:
            self._show(f"{move_tip}（空白鍵 = 我動過了）", fx, "bold black on dark_orange", 8.0)
        elif goal_banner:
            self._show(goal_banner, fx, "bold black on spring_green1", 4.0)
        elif egg and fx.phase >= self._banner_until:  # 不蓋掉還在顯示的其他橫幅
            self._show(egg.text, fx, egg.style, egg.seconds)
        self._status, self._done = s.status, s.blocks_done
        banner = self._banner if fx.phase < self._banner_until else ""
        blocks = _block_texts(s)
        lunch = _lunch_texts(s) if self.has_lunch else None
        mini_off = _mini_off_text(s) if self.mini else None
        stream = None if banner else mq.render(self.marquee, shift, INNER, live, self.marquee_text)

        # 放假倒數與下個連假
        off = _break_texts(s, fx.ms)

        sched = _sched_text(self.model, s)

        # ---- 2. 跟上一幀比較，沒變就直接結束 ----
        key = (clock, s.status, spin, pulse, shift, glint, today, month, fx.ding,
               s.checkin_days, countdown, flash, day_pct, cycle_pct, s.employed_day, treat, banner, off,
               blocks, lunch, self.mini, mini_off, self.marquee, goal, move, sched)
        if key == self._key:
            return False
        self._key = key

        # ---- 3. 有變化才改寫 Text 物件 ----
        _set(self.clock, clock, "bold")
        _set(self.sched, sched, "dim")
        st_style = f"bold {LEAVE_STYLE[s.leave_type]}" if s.leave_type else STATUS_STYLE.get(s.status, "bold blue")
        _fill(self.status, [("狀態：", ""), ((spin + " " if spin else "") + s.status, st_style)])
        if banner:  # 解鎖時，跑馬燈那一行換成慶祝橫幅
            _set(self.stream, f" {banner} ", self._banner_style)
        else:
            _fill(self.stream, stream)

        if working:
            _set(self.ps, f"+NT$ {money(s.per_second_now, 4)}", f"bold {pulse or 'green'}")
            if s.rate_note:  # 加班、休息日、國定假日：顯示目前的倍率
                _set(self.ps_note, f"⏫ {s.rate_note}", "bold dark_orange")
            else:
                _set(self.ps_note, f"每毫秒 {money(s.per_second_now / 1000, 6)}", "dim")
        else:
            _set(self.ps, "+NT$ 0.0000", "dim")
            _set(self.ps_note, f"秒薪 {money(s.per_second, 4)}", "dim")

        _set(self.today, f"NT$ {today}", "bold black on yellow" if fx.ding else "bold")
        if fx.ding:
            _set(self.today_note, f"🔔 叮！+{fx.ding} 元", "bold yellow")
        else:
            _set(self.today_note, " 預估" if self.model.warnings else "", "dim yellow")
        _set(self.month, f"NT$ {month}", "bold")
        _set(self.month_note, f"{s.now.month} 月計薪 {self.model.workday_count} 天", "dim")
        _set(self.checkin, f"{s.checkin_days} 天")
        _set(self.emp, f"到職第 {s.employed_day} 天" if s.employed_day else "", "dim")

        _fill(self.day_bar, bar_parts(s.day_progress, BAR_W, "green", glint))
        _set(self.day_pct, day_pct)

        _set(self.pay_days, f"{s.days_to_payday} 天")
        _set(self.pay_date, f"({s.payday})", "dim")
        if s.days_to_payday == 0:
            _set(self.countdown, countdown, "bold black on green" if flash else "bold green")
        else:
            _set(self.countdown, countdown, "bold cyan")
        _fill(self.cycle_bar, bar_parts(s.pay_cycle_progress, BAR_W, "cyan"))
        _set(self.cycle_pct, cycle_pct)

        (ov, os_, on), (lv, ls, ln) = off
        _set(self.off_val, ov, os_)
        _set(self.off_note, on, "dim")
        _set(self.long_val, lv, ls)
        _set(self.long_note, ln, "dim")

        _fill(self.block_bar, blocks[0])
        _set(self.block_note, blocks[1], "dim")
        if mini_off:
            _set(self.mini_off, mini_off[0], mini_off[1])
        if lunch:
            _set(self.lunch_val, lunch[0], lunch[1])
            _set(self.lunch_note, lunch[2], "dim")

        if treat:
            got, tier, total, target, left, _ = treat
            _set(self.treat_got, got, "bold gold1" if tier else "dim")
            _set(self.treat_got_note, f"已解鎖 {min(tier, total)}/{total}", "dim")
            _fill(self.treat_bar, bar_parts(st.progress, TREAT_BAR_W, "gold3"))
            _fill(self.treat_next, [(target, "bold"), (f"  {left}", "dim")])

        if move:
            _set(self.move_val, move[0], move[1])
            _set(self.move_note, move[2], "dim")

        if goal:
            name, note, frac, amt, name_style = goal
            _set(self.goal_name, name, name_style)
            _set(self.goal_eta, note, "dim")
            _fill(self.goal_bar, bar_parts(frac, TREAT_BAR_W, "spring_green3"))
            _set(self.goal_amt, amt)

        self.panel.border_style = PULSE[int(fx.phase * 4) % len(PULSE)] if live else "blue"
        return True

    def _show(self, text: str, fx: Fx, style: str = "bold black on gold1",
              seconds: float = UNLOCK_SECONDS) -> None:
        """在跑馬燈那一行顯示提示橫幅 seconds 秒。"""
        self._banner = text
        self._banner_style = style
        self._banner_until = fx.phase + seconds

    def moved(self, s: Snapshot, fx: Fx) -> None:
        """按空白鍵：久坐提醒從現在重新計時。"""
        if self.move and self.move.moved(s):
            self._show(f"👍 很好！{self.move.every // 60} 分鐘後再提醒你", fx, "bold black on spring_green1", 2.5)
            self._key = None

    def secret(self, fx: Fx) -> None:
        """秘技成功：換成隱藏跑馬燈（不寫回設定檔，按 s 就換回一般樣式）。"""
        self.marquee = "unicorn"
        self._show(SECRET_TEXT, fx, "bold white on purple", 5.0)
        self._key = None


def _whole_or_cents(x: Decimal) -> str:
    """整數金額顯示到元，有零頭（時薪制）就顯示到分。"""
    return money(x, 0 if x == x.to_integral_value() else 2)


def _last_note(m: PayModel) -> str:
    """「上月實領」右邊的說明：哪個月、計薪幾天、有沒有請假。"""
    span = "到職起" if m.deductions.prorate_days is not None else "全月"
    note = f"{m.month} 月{span} · 計薪 {m.workday_count} 天"
    if m.leaves:
        note += f" · 請假 {m.leave_days.normalize():f} 天"
    if m.warnings:
        note += " · 預估"
    return note


def _mmss(sec: float) -> str:
    """秒數 → 'MM:SS'，超過一小時 → 'H:MM:SS'。只到秒，不需要每幀重畫。"""
    whole = int(sec + 0.999)  # 無條件進位：剩 0.4 秒時顯示 00:01，而不是 00:00
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _clock(sec: int) -> str:
    """當天第幾秒 → 'HH:MM'。夜班隔天的時間（超過 86400）照樣顯示成 00:00–23:59。"""
    sec %= 86400
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}"


def _mini_off_text(s: Snapshot) -> tuple[str, str]:
    """迷你模式右下角只放一件最重要的事：午休中 → 午休剩餘；上班日 → 下班倒數；其他 → 發薪天數。"""
    if s.status == "休息時間" and s.lunch_left is not None:
        return f"午休剩 {_mmss(s.lunch_left)}", "bold yellow"
    if s.clock_off_left is not None:
        return f"下班 {_mmss(s.clock_off_left)}", "bold magenta"
    if s.days_to_payday == 0:
        return "🎉 今天發薪", "bold green"
    return f"發薪 {s.days_to_payday} 天", "bold cyan"


def _block_texts(s: Snapshot) -> tuple[tuple[tuple[str, str], ...], str]:
    """工作區塊列：（每一段的小方塊, 說明）。

    █ 已完成（綠）、▁▂…▇ 正在進行（黃，越高越接近完成）、░ 還沒開始（灰），
    上午和下午之間用 ┊ 隔開。連續同色的方塊合成一段，減少輸出的色碼。
    """
    if not s.blocks:
        return (("—", "dim"),), ""
    parts: list[tuple[str, str]] = []
    prev_half = s.blocks[0][2]
    for i, (_, _, half) in enumerate(s.blocks):
        if half != prev_half:
            parts.append(("┊", "grey50"))
            prev_half = half
        if i < s.blocks_done:
            cell = ("█", "green")
        elif i + 1 == s.block_no:
            cell = (BLOCK_FILL[min(int(s.block_frac * len(BLOCK_FILL)), len(BLOCK_FILL) - 1)], "bold yellow")
        else:
            cell = ("░", "grey30")
        if parts and parts[-1][1] == cell[1]:  # 跟前一段同色就接在一起
            parts[-1] = (parts[-1][0] + cell[0], cell[1])
        else:
            parts.append(cell)
    total = len(s.blocks)
    if s.block_no:
        note = f"第 {s.block_no}/{total} 段  剩 {_mmss(s.block_left)}"
    elif s.blocks_done >= total:
        note = f"{total} 段全部完成 ✓"
    else:
        nxt = s.blocks[s.blocks_done]
        note = f"第 {s.blocks_done + 1}/{total} 段 {_clock(nxt[0])} 開始"
    return tuple(parts), note


def _sched_text(m: PayModel, s: Snapshot) -> str:
    """右上角的班表文字，例如「09:00-18:00 休12:00-13:00」；時薪制沒排班的日子顯示「今天沒排班」。"""
    if m.hourly_mode and not s.is_workday:
        return "今天沒排班"
    sc = m.schedule_on(s.day)
    out = f"{sc.start:%H:%M}-{sc.end:%H:%M}"
    if sc.break_start:
        out += f" 休{sc.break_start:%H:%M}-{sc.break_end:%H:%M}"
    return f"時薪 {out}" if m.hourly_mode else out


def _move_texts(m: MoveCoach, s: Snapshot) -> tuple[str, str, str]:
    """久坐提醒那一列：(數值, 樣式, 說明)。只顯示到秒，所以一秒才變一次。"""
    if m.alerting(s):
        return "🧍 該起來動了！", "bold black on dark_orange", "動完按空白鍵重新計時"
    left = m.left(s)
    if left is None:
        return "—", "dim", "沒在上班，不計時"
    sat = int(m.sat(s) // 60)
    return f"再 {_mmss(max(left, 0))}", "bold" if left > 300 else "bold dark_orange", f"已坐 {sat} 分 · 空白鍵 = 動過了"


def _lunch_texts(s: Snapshot) -> tuple[str, str, str]:
    """午休列：（數值, 樣式, 說明）。"""
    if s.lunch is None:
        return "—", "dim", ""
    a, b = s.lunch
    span = f"{_clock(a)}–{_clock(b)}"
    if s.lunch_left is None:
        return "✓ 已休息", "dim green", span
    if s.status == "休息時間":
        return f"剩 {_mmss(s.lunch_left)}", "bold yellow", f"{_clock(b)} 下午上班"
    return f"{_mmss(s.lunch_left)} 後", "yellow", f"{span} 休 {(b - a) // 60} 分鐘"


def _md(d) -> str:
    """日期 → '1/3'（不補零，比 %m/%d 短，也不依賴各平台不同的 strftime 旗標）。"""
    return f"{d.month}/{d.day}"


def _break_texts(s: Snapshot, ms: bool) -> tuple[tuple[str, str, str], tuple[str, str, str]]:
    """產生「放假倒數」與「下個連假」兩列的（數值, 樣式, 說明）。"""
    b = s.breaks
    if b is None:
        return ("", "", ""), ("", "", "")
    today = s.day  # 夜班凌晨仍算前一天的班

    # ---- 放假倒數 ----
    if b.current:
        left = (b.current.end - today).days + 1  # 含今天還剩幾天
        back = b.current.end + timedelta(days=1)
        off = ("🌴 放假中", "bold green", f"還剩 {left} 天，{_md(back)} 上班")
    elif b.next and s.off_countdown is not None:
        n = b.next
        what = f"{_md(n.start)}（{WEEKDAYS[n.start.weekday()]}）起放 {n.days} 天"
        if s.off_countdown.total_seconds() <= 0:
            off = ("🎉 開始放假！", "bold green", what)
        else:
            d, rem = divmod(s.off_countdown.total_seconds(), 86400)
            off = (f"{int(d)} 天 {_hms(rem, ms)}", "bold green", what)
    else:
        off = ("—", "dim", "")

    # ---- 下個連假 ----
    if b.current and b.current.is_long:
        c = b.current
        long_ = ("連假中", "bold magenta", f"{c.name} 到 {_md(c.end)}，共 {c.days} 天")
    elif b.next_long and s.long_days is not None:
        n = b.next_long
        # 說明欄只有 28 格寬，用「起始日 + 天數」比「起訖日」短
        long_ = (f"{s.long_days} 天", "bold magenta", f"{n.name} {_md(n.start)} 起 {n.days} 天")
    else:
        long_ = ("一年內沒有", "dim", "")
    return off, long_


def dashboard(s: Snapshot, fx: Fx | None = None, ladder: TreatLadder | None = None, **opts) -> Panel:
    """一次性產生面板（--once 與測試用）。即時畫面請重複使用 Dashboard。

    **opts 是「其他具名參數」，原樣轉給 Dashboard（mini、marquee、marquee_text）。
    """
    d = Dashboard(s.model, ladder, **opts)  # opts 可帶 last=上月模型
    d.update(s, fx or Fx(animate=False, ms=False))
    return d.panel


def breakdown(m: PayModel) -> Table:
    """薪資明細表：月薪 → 各項扣除 → 實質月薪 → 日薪、時薪、秒薪。"""
    d = m.deductions
    t = Table(title=f"{m.year} 年 {m.month} 月 薪資明細", show_lines=False)
    t.add_column("項目")
    t.add_column("金額（元）", justify="right")
    t.add_column("說明", style="dim")
    prorate = f"到職當月，按 {d.prorate_days}/30 天折算" if d.prorate_days is not None else ""

    def grade(g: int, name: str) -> str:
        return "不在這份工作投保" if g < 0 else f"{name} {g:,}"

    if m.hourly_mode:
        hours = sum(m.schedule_on(x).work_seconds for x in m.workdays) / 3600
        t.add_row("計薪方式", "時薪制", f"時薪 {money(m.rate, 0)} 元")
        note = f"排班 {m.workday_count} 天、{hours:g} 小時"
        if m.double:
            note += f"；國定假日上班 {len(m.double)} 天（加倍）"
        if m.holiday_pay:
            note += f"；國定假日照給 {len(m.holiday_pay)} 天"
        t.add_row("本月排班工資", money(d.salary, 0), note)
    else:
        t.add_row("月薪", money(d.salary, 0), prorate)
    t.add_row("勞保自付", f"-{money(d.labor, 0)}", grade(d.labor_grade, "投保薪資"))
    t.add_row("就保自付", f"-{money(d.ei, 0)}", grade(d.labor_grade, "投保薪資"))
    nhi_note = grade(d.nhi_grade, "投保金額")
    if d.nhi_grade > 0:
        nhi_note += f"，眷屬計費 {d.dependents_billed} 人"
        if m.hourly_mode and d.salary < d.nhi_grade:
            nhi_note += "（健保沒有部分工時級距）"
        if d.prorate_days is not None:
            nhi_note += "；月底在保收全月"
    t.add_row("健保自付", f"-{money(d.nhi, 0)}", nhi_note)
    t.add_row("勞退自提", f"-{money(d.pension, 0)}", grade(d.pension_grade, "月提繳工資"))
    t.add_section()
    t.add_row(Text("實領（扣除後）" if m.hourly_mode else "實質月薪", style="bold"),
              Text(money(d.net, 0), style="bold"), "")
    if m.leaves:
        for day, lv in sorted(m.leaves.items()):
            t.add_row(f"請假 {day:%m/%d}", f"-{money(m.leave_deduction_on(day), 0)}",
                      f"{lv.label}，{lv.days.normalize():f} 天 × "
                      + (f"當天排班工資 {money(m.gross_on(day), 0)}" if m.hourly_mode
                         else f"一日工資 {money(m.salary_day, 0)}"))
        t.add_row(Text("本月預期實領", style="bold magenta"), Text(money(m.expected, 0), style="bold magenta"), "")
    t.add_row("計薪上班日", str(m.workday_count), "本月" + ("（到職日起）" if d.prorate_days is not None else ""))
    if m.hourly_mode:
        t.add_row("平均日薪", money(m.daily), "實領，依排班時數")
        t.add_row("時薪（實領）", money(m.hourly), f"稅前 {money(m.rate, 0)} × {money(m.factor * 100, 1)}%")
        t.add_row("秒薪", money(m.per_second, 4), "國定假日上班加倍" if m.double else "")
    else:
        t.add_row("每日工時", f"{m.hours_per_day.normalize()}", "小時")
        t.add_row("日薪", money(m.daily), "")
        t.add_row("時薪", money(m.hourly), "")
        t.add_row("秒薪", money(m.per_second, 4), "")
    return t
