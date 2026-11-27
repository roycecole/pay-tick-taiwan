"""久坐提醒：連續上班一段時間就提醒起來動一動。

【什麼時候提醒】
從「開始坐下」算起，每坐滿 [move] minutes 分鐘（預設 50）提醒一次。
「開始坐下」是：
    上午／下午開工的時間（午休、下班會自動歸零：離開座位了）
    或你按空白鍵表示「我動過了」的時間
程式中途才打開時，會對齊上午／下午開工的時間往後推，不會一打開就馬上提醒。
電腦睡著錯過的提醒只補一次，不會連跳好幾次。

【提醒長什麼樣子】
    跑馬燈那一行跳出伸展建議（例如「轉轉脖子，左右各 10 次」）
    「久坐提醒」那一列變成橘色「該起來動了！」，直到按空白鍵或 2 分鐘後
    設定 bell = true 時終端機會「嗶」一聲（有些終端機是閃一下畫面）

【為什麼要有狀態】
其他功能都由時間推算，同一時間永遠畫出同一畫面；但「我動過了」是使用者的動作，
時間推算不出來，所以這裡要記住「從什麼時候開始坐」（_anchor）。
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .earnings import Snapshot

ALERT_SECONDS = 120  # 提醒後「該起來動了！」顯示多久（沒按空白鍵就自動收起）

# 伸展建議：依今天第幾次提醒輪流出現（不用亂數，同一次提醒永遠是同一個建議）
TIPS = (
    "🧍 起來走一走，去裝杯水",
    "🙆 轉轉脖子，左右各 10 次",
    "🤸 雙手往上伸直，伸個懶腰 10 秒",
    "👀 看看 6 公尺外的地方 20 秒，讓眼睛休息",
    "🔄 轉轉肩膀，往前往後各 10 圈",
    "🦵 站起來踮腳尖 15 下",
    "🚶 去走廊或樓梯走一圈",
    "🧘 站著深呼吸 5 次，肩膀放鬆",
    "✋ 手腕繞圈、手指張開握拳各 10 次",
    "🪑 站起來、坐下 10 次（深蹲版）",
)


def _sec(s: Snapshot) -> float:
    """從這一班那天的 00:00 起過了幾秒（夜班凌晨會超過 86400，跟 work_since 同一把尺）。"""
    return s.sec


class MoveCoach:
    """每幀呼叫 check(s)；按空白鍵時呼叫 moved(s)。"""

    __slots__ = ("every", "_anchor", "_day", "_count", "_alert_at")

    def __init__(self, minutes: int = 50):
        self.every = minutes * 60
        self._anchor: float | None = None  # 從當天第幾秒開始坐；不在上班中為 None
        self._day: date | None = None
        self._count = 0  # 今天提醒了幾次（決定下一個伸展建議）
        self._alert_at: float | None = None  # 上一次提醒在第幾秒，用來顯示「該起來動了！」

    def check(self, s: Snapshot) -> str | None:
        """更新狀態；這一幀剛好要提醒就回傳伸展建議。"""
        sec = _sec(s)
        if s.day != self._day:  # 換到下一天的班：全部重來（夜班過午夜不算換日）
            self._day, self._anchor, self._count, self._alert_at = s.day, None, 0, None
        if not s.working or s.work_since is None:  # 午休、下班、請假：離開座位，歸零
            self._anchor = self._alert_at = None
            return None
        if self._anchor is None:
            # 剛開工或程式剛打開：從開工時間起，對齊到最近一個提醒點
            start = s.work_since
            self._anchor = start + (sec - start) // self.every * self.every
        if sec - self._anchor < self.every:
            return None
        # 坐滿了：下一輪從最近的提醒點開始算（睡醒時跳過錯過的那幾輪，只提醒一次）
        self._anchor += (sec - self._anchor) // self.every * self.every
        self._alert_at = sec
        tip = TIPS[self._count % len(TIPS)]
        self._count += 1
        return tip

    def moved(self, s: Snapshot) -> bool:
        """按空白鍵：從現在重新計時。不在上班中時回傳 False（本來就沒在計時）。"""
        if not s.working:
            return False
        self._anchor = _sec(s)
        self._alert_at = None
        return True

    def sat(self, s: Snapshot) -> float | None:
        """已經連續坐了幾秒；不在上班中為 None。"""
        return None if self._anchor is None else _sec(s) - self._anchor

    def left(self, s: Snapshot) -> float | None:
        """還有幾秒提醒；不在上班中為 None。"""
        return None if self._anchor is None else self._anchor + self.every - _sec(s)

    def alerting(self, s: Snapshot) -> bool:
        """是否正在顯示「該起來動了！」。"""
        return self._alert_at is not None and _sec(s) - self._alert_at < ALERT_SECONDS
