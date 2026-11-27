"""戰利品里程碑：把今日累積換算成「賺到了什麼」。

【為什麼這樣能讓時間過得比較快】
「還要 8 小時才下班」是一個很遠、很抽象的目標；
「再 3 分鐘就賺到一杯珍奶」是一個很近、很具體的目標。
把一天切成很多個小目標，每達成一個就有一點成就感，注意力會放在「下一個」
而不是「還剩多久」，主觀上就會覺得時間過得比較快。

【規則】
戰利品依價格由低到高排成一個階梯：
    已解鎖：今日累積買得起的「最貴」那一個，並顯示買得起幾個
    下一個：還買不起的「最便宜」那一個，顯示還差多少錢、上班中還要多久
    全部解鎖後：下一個目標變成「再多一個」最貴的戰利品，永遠有下一個目標

每一幀都會呼叫，所以價格先排好放在 tuple，用 bisect 二分搜尋，不逐一比較。
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Treat:
    name: str
    price: Decimal
    icon: str = ""  # emoji，可留空（部分終端機 emoji 寬度不一致時可關掉）

    @property
    def label(self) -> str:
        return f"{self.icon} {self.name}" if self.icon else self.name


# 預設清單（價格為大約行情，可在設定檔 [treats] 自訂）
DEFAULT_TREATS: tuple[Treat, ...] = (
    Treat("珍奶", Decimal(65), "🧋"),
    Treat("便當", Decimal(110), "🍱"),
    Treat("拉麵", Decimal(300), "🍜"),
    Treat("電影票", Decimal(350), "🎬"),
    Treat("火鍋", Decimal(700), "🍲"),
    Treat("按摩", Decimal(1200), "💆"),
    Treat("遊戲片", Decimal(1800), "🎮"),
    Treat("一晚住宿", Decimal(3000), "🏨"),
)


@dataclass(frozen=True, slots=True)
class TreatStatus:
    got: Treat | None  # 已解鎖的最貴戰利品（還沒賺到最便宜的那個時為 None）
    got_count: int  # 買得起幾個 got
    next: Treat  # 下一個目標
    next_count: int  # 下一個目標是第幾個（全部解鎖後會大於 1）
    remaining: Decimal  # 還差多少錢
    progress: float  # 從上一個門檻到下一個門檻的進度 0–1
    tier: int  # 已解鎖幾個等級（給「解鎖動畫」判斷用）
    total: int  # 總共幾個等級


class TreatLadder:
    """排好序的戰利品階梯。建立一次，每幀呼叫 status()。"""

    __slots__ = ("treats", "prices")

    def __init__(self, treats: tuple[Treat, ...]):
        self.treats = tuple(sorted(treats, key=lambda t: t.price))  # 依價格由低到高
        self.prices = tuple(t.price for t in self.treats)

    def __bool__(self) -> bool:  # 沒有戰利品時 if ladder: 為 False
        return bool(self.treats)

    def status(self, earned: Decimal) -> TreatStatus:
        # bisect_right 回傳「價格 ≤ earned」的個數，也就是已解鎖的等級數
        tier = bisect.bisect_right(self.prices, earned)
        total = len(self.treats)
        top = self.treats[-1]
        if tier == 0:  # 連最便宜的都還沒賺到
            nxt, n, floor = self.treats[0], 1, Decimal(0)
            got, got_count = None, 0
        elif tier < total:  # 還有更貴的沒解鎖
            got = self.treats[tier - 1]
            got_count = int(earned // got.price)  # // 是整數除法：買得起幾個
            nxt, n, floor = self.treats[tier], 1, got.price
        else:  # 全部解鎖：目標改成「再多一個」最貴的
            got, got_count = top, int(earned // top.price)
            nxt, n = top, got_count + 1
            floor = top.price * got_count
        target = nxt.price * n
        span = target - floor
        progress = float((earned - floor) / span) if span > 0 else 1.0
        # tier 加上「最貴的買了幾個」，買到第 2、3 個最貴的時也會觸發解鎖動畫
        level = tier + (got_count - 1 if tier == total else 0)
        return TreatStatus(got, got_count, nxt, n, target - earned, min(max(progress, 0.0), 1.0),
                           level, total)


def fmt_duration(seconds: float) -> str:
    """把秒數換成口語：45 → '45秒'、192 → '3分12秒'、3720 → '1時02分'。"""
    s = int(seconds + 0.999)  # 無條件進位，避免顯示「再 0 秒」卻還沒解鎖
    if s < 60:
        return f"{s}秒"
    if s < 3600:
        return f"{s // 60}分{s % 60:02d}秒"
    return f"{s // 3600}時{s % 3600 // 60:02d}分"
