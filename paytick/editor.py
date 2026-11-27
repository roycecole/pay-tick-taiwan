"""儀表板裡的請假設定畫面（月曆）。

按 l 開啟後，在儀表板下方顯示月曆：
    ← → ↑ ↓   移動游標（↑↓ 一次一週）
    [ ]  PgUp PgDn   上個月／下個月
    t  或 1–4  切換假別
    h  切換全天、上午、下午
    Enter / 空白  新增請假；同假別同時段再按一次取消，否則改成目前的選擇
    Del / Backspace  刪除請假
    Esc / l / q  回到儀表板

【設計：狀態與畫面分開】
LeaveEditor.handle(key) 只改資料（游標、假別、請假清單），回傳發生了什麼事；
render() 才把目前狀態畫成 Rich 物件。這樣不需要真的終端機也能寫測試：
送一串按鍵給 handle()，再檢查 leaves 的內容。
畫面只在按鍵後重畫一次並存在 self.panel，平常每一幀直接重用。
"""

from __future__ import annotations

import calendar as _cal
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from rich.panel import Panel
from rich.text import Text

from .leave import LEAVE_STYLE, LEAVE_TYPES, PARTS, Leave
from .workcal import WorkCalendar

KINDS = list(LEAVE_TYPES)  # ["特休", "事假", "病假", "公假"]
CELL = 5  # 每個日期格的寬度

# 回傳值：handle() 告訴呼叫端要做什麼
CHANGED = "changed"  # 請假清單變了，要重算薪資並存檔
CLOSE = "close"  # 關閉請假畫面
REDRAW = "redraw"  # 只要重畫（例如游標移動）


class LeaveEditor:
    def __init__(
        self,
        cal: WorkCalendar,
        leaves: dict[date, Leave],
        today: date,
        start_date: date | None,
        summary: Callable[[int, int], tuple[Decimal, Decimal, int]],
    ):
        """summary(年, 月) 回傳（扣薪合計, 預期實領, 請假天數），由呼叫端提供計算方式。"""
        self.part = PARTS[0]  # 全天
        self.cal = cal
        self.leaves = leaves  # 與呼叫端共用同一個 dict，修改會直接反映
        self.today = today
        self.start_date = start_date
        self.summary = summary
        self.cursor = today
        self.kind = KINDS[0]
        self.message = ""
        self.panel = self.render()

    # ---------- 按鍵處理（只改資料） ----------

    def handle(self, key: str) -> str | None:
        self.message = ""
        result: str | None = REDRAW
        move = {"left": -1, "right": 1, "up": -7, "down": 7}
        if key in move:
            self.cursor += timedelta(days=move[key])
        elif key in ("[", "pgup"):
            self.cursor = _shift_month(self.cursor, -1)
        elif key in ("]", "pgdn"):
            self.cursor = _shift_month(self.cursor, 1)
        elif key == "home":
            self.cursor = self.today
        elif key == "t":
            self.kind = KINDS[(KINDS.index(self.kind) + 1) % len(KINDS)]
        elif key in ("1", "2", "3", "4"):
            self.kind = KINDS[int(key) - 1]
        elif key == "h":
            self.part = PARTS[(PARTS.index(self.part) + 1) % len(PARTS)]
        elif key in ("enter", "space"):
            result = self._toggle()
        elif key in ("delete", "backspace", "d"):
            result = self._remove()
        elif key in ("esc", "l", "q"):
            return CLOSE
        else:
            return None  # 不認得的按鍵：什麼都不做，也不必重畫
        self.panel = self.render()
        return result

    def _toggle(self) -> str:
        d = self.cursor
        if not self.cal.is_workday(d):
            self.message = f"{d:%m/%d} 不是上班日，不需要請假"
            return REDRAW
        if self.start_date and d < self.start_date:
            self.message = "到職日之前不能請假"
            return REDRAW
        new = Leave(self.kind, self.part)
        old = self.leaves.get(d)
        if old == new:  # Leave 是 frozen dataclass，== 會逐欄比較
            del self.leaves[d]
            self.message = f"已取消 {d:%m/%d} {old.label}"
        else:
            self.leaves[d] = new
            self.message = f"已設定 {d:%m/%d} {new.label}" + (f"（原為 {old.label}）" if old else "")
        return CHANGED

    def _remove(self) -> str:
        d = self.cursor
        if d in self.leaves:
            old = self.leaves.pop(d)
            self.message = f"已刪除 {d:%m/%d} {old.label}"
            return CHANGED
        self.message = f"{d:%m/%d} 沒有請假"
        return REDRAW

    # ---------- 畫面（只讀資料） ----------

    def render(self) -> Panel:
        y, m = self.cursor.year, self.cursor.month
        t = Text()
        t.append(f"{y} 年 {m} 月".center(CELL * 7) + "\n", style="bold")
        for w in "一二三四五六日":
            t.append(f"{w:^{CELL - 1}}", style="dim")  # 中文字佔 2 格寬，所以少補 1 格
        t.append("\n")

        # monthcalendar 回傳每週一列、週一開頭的二維清單，不屬於本月的格子是 0
        for week in _cal.monthcalendar(y, m):
            for day in week:
                if day == 0:
                    t.append(" " * CELL)
                    continue
                d = date(y, m, day)
                lv = self.leaves.get(d)
                if lv:
                    style = f"bold {LEAVE_STYLE[lv.kind]}"
                elif not self.cal.is_workday(d):
                    style = "grey42"
                else:
                    style = ""
                if d == self.today:
                    style += " underline"
                if d == self.cursor:
                    style += " reverse"
                # 日期 2 格 + 標記，補到 CELL 寬：
                #   全天 → 假別第一個字（中文佔 2 格）+ 1 空白，例如「26事 」
                #   半天 → 假別第一個字 + ½，例如「26事½」
                #   沒請假 → 3 個空白
                if lv:
                    cell = f"{day:>2}{lv.kind[0]}" + (" " if lv.is_full else "½")
                else:
                    cell = f"{day:>2}   "
                t.append(cell, style=style.strip())
            t.append("\n")

        t.append("\n假別：")
        for i, k in enumerate(KINDS, 1):
            pay = LEAVE_TYPES[k]
            label = f" {i}.{k}{'' if pay == 1 else ('半薪' if pay == Decimal('0.5') else '無薪')} "
            t.append(label, style=f"reverse {LEAVE_STYLE[k]}" if k == self.kind else LEAVE_STYLE[k])
        t.append("\n時段：")
        for p in PARTS:
            t.append(f" {p} ", style="reverse bold" if p == self.part else "grey62")
        t.append("  （h 切換，½ 代表半天）", style="grey50")
        ded, expected, n = self.summary(y, m)
        t.append(f"\n本月請假 {Decimal(n).normalize():f} 天，扣薪 {ded:,.0f}，預期實領 ", style="")
        t.append(f"NT$ {expected:,.0f}", style="bold magenta")
        cur = self.leaves.get(self.cursor)
        t.append(f"\n游標：{self.cursor:%m/%d}" + (f"（{cur.label}）" if cur else ""), style="dim")
        if self.message:
            t.append(f"\n{self.message}", style="yellow")
        # 說明放在面板內分兩行；放在框線上太長會被截掉
        t.append("\n←→↑↓ 移動   [ ] 換月   t / 1–4 假別   h 全天/半天", style="grey50")
        t.append("\nEnter 設定或取消   Del 刪除   Esc 返回儀表板", style="grey50")
        return Panel(t, title="請假設定", border_style="magenta", width=64)


def _shift_month(d: date, delta: int) -> date:
    """往前或往後移幾個月，日期超過該月天數時取月底（例如 1/31 → 2/28）。"""
    y, m = divmod(d.year * 12 + d.month - 1 + delta, 12)
    m += 1
    return date(y, m, min(d.day, _cal.monthrange(y, m)[1]))
