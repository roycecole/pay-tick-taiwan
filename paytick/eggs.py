"""隨機彩蛋：上班時偶爾冒出來的小驚喜，出現在跑馬燈那一行。

【有哪些彩蛋】
    吉利數字  今日累積剛好跨過 520、666、888、1314、1688、今年年份……
    特別時刻  11:11、12:34:56、13:14、15:00 下午茶、週五 15:00 TGIF
    本月里程碑  目前累積每跨過一個「萬」
    隨機小語  上班中每 10 分鐘有約 3 成機會冒出一句（含當下秒薪換算的冷知識）
    幸運金幣  很少見（約 4%）的金色橫幅
    秘技      在儀表板輸入 ↑↑↓↓←→←→BA，解鎖隱藏跑馬燈（見 cli.py 與 marquee.py）

【「隨機」但可以重現】
彩蛋要讓人覺得隨機，但這個程式所有畫面都由時間推算（見 earnings.py），
所以這裡也不用真正的亂數，而是用「日期 + 第幾個 10 分鐘」當亂數種子：
    Random("2026-11-27:63")
同一個種子永遠產生同一串數字，所以：
    同一天同一時段的彩蛋固定，重新啟動也一樣（不會因為重開就多抽一次）
    測試可以預先算出彩蛋會在幾點出現
不同日期、不同時段的種子不同，對使用者來說就像隨機。

【只在「跨過」時觸發】
每一幀都跟上一幀比較：上一幀還沒到、這一幀到了，才觸發一次。
兩幀相差超過 2 秒（剛啟動、電腦睡醒、--at 跳時間）就只記錄不觸發，
避免一打開就連續跳出一堆過期的彩蛋。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from random import Random

from .earnings import Snapshot

SLOT = 600  # 隨機小語的時段長度（秒）：每 10 分鐘抽一次
CHANCE = 0.3  # 每個時段出現隨機小語的機率
GOLD_CHANCE = 0.04  # 其中變成「幸運金幣」的機率
MAX_GAP = 2.0  # 兩幀相差超過幾秒就不觸發

# 吉利數字：今日累積跨過這些金額時觸發（{year} 另外加入今年年份）
LUCKY = {
    520: "💕 今日累積 520 元，我愛上班（才怪）",
    666: "😈 今日累積 666 元，今天很順",
    888: "🍀 今日累積 888 元，發發發！",
    1314: "💍 今日累積 1314 元，一生一世……還房貸",
    1688: "💰 今日累積 1688 元，一路發發",
}

# 特別時刻：(時, 分, 秒) → 訊息；weekday 為 None 代表每天
MOMENTS: tuple[tuple[int, int, int, int | None, str], ...] = (
    (11, 11, 11, None, "🕚 11:11:11 快許個願：準時下班"),
    (12, 34, 56, None, "🔢 12:34:56 順順順，今天一定很順"),
    (13, 14, 0, None, "💍 13:14 一生一世，跟這份工作嗎？"),
    (15, 0, 0, 4, "🎉 TGIF！週五下午三點，週末在招手"),  # weekday() 4 = 週五，比下午茶優先
    (15, 0, 0, None, "🧋 下午三點，手搖飲時間到"),
)

# 隨機小語：{min5} 之類的欄位在觸發當下用秒薪換算填入
QUOTES = (
    "🚽 帶薪上廁所 5 分鐘 = NT$ {min5}",
    "🐟 摸魚 1 分鐘也有 NT$ {min1}，但被抓到就不划算了",
    "👀 每眨一次眼（0.3 秒）你就賺 NT$ {blink}",
    "🌍 地球自轉 1 度要 4 分鐘，這段時間你賺了 NT$ {min4}",
    "☕ 泡一杯咖啡 3 分鐘 = NT$ {min3}，值得",
    "📈 現在的你比早上的你多了 NT$ {today}",
    "🧘 深呼吸 10 秒，NT$ {sec10} 照樣進帳",
    "🎵 一首歌 4 分鐘 = NT$ {min4}，帶薪聽歌",
    "🧍 起來伸個懶腰吧，椅子不會跑掉，薪水也不會",
    "💧 該喝水了！喝一口水的時間值 NT$ {sec10}",
)
GOLD = "✨ 幸運金幣出現！這 10 分鐘閃閃發亮（心情加倍）"


@dataclass(frozen=True, slots=True)
class Egg:
    text: str
    style: str = "bold black on plum1"  # 橫幅樣式
    seconds: float = 5.0  # 顯示幾秒


def _sec(s: Snapshot) -> float:
    n = s.now
    return n.hour * 3600 + n.minute * 60 + n.second + n.microsecond / 1e6


def slot_egg(day: date, slot: int) -> tuple[float, str] | None:
    """某一天第 slot 個 10 分鐘有沒有隨機小語：有就回傳（觸發秒數, 訊息樣板）。"""
    rng = Random(f"{day.isoformat()}:{slot}")  # 字串種子：同一天同一時段永遠得到同樣結果
    if rng.random() >= CHANCE:
        return None
    at = slot * SLOT + rng.randrange(SLOT)  # 時段內隨機的一秒
    text = GOLD if rng.random() < GOLD_CHANCE else rng.choice(QUOTES)
    return at, text


def _money(x: Decimal) -> str:
    return f"{x:,.2f}"


class EggBox:
    """記住上一幀，每一幀呼叫 check(s)，有彩蛋就回傳 Egg。"""

    __slots__ = ("_prev",)

    def __init__(self) -> None:
        self._prev: Snapshot | None = None

    def check(self, s: Snapshot) -> Egg | None:
        prev, self._prev = self._prev, s
        if prev is None or prev.now.date() != s.now.date():
            return None
        a, b = _sec(prev), _sec(s)
        if not (0 < b - a <= MAX_GAP):  # 時間沒往前、或跳太多：只記錄
            return None

        def crossed(t: float) -> bool:
            return a < t <= b

        # 1. 特別時刻（同一時刻只取第一個符合的，所以 TGIF 排在下午茶前面）
        for h, m, sec, wd, text in MOMENTS:
            if crossed(h * 3600 + m * 60 + sec) and (wd is None or s.now.weekday() == wd):
                return Egg(text, "bold black on light_sky_blue1")

        # 2. 吉利數字（今日累積跨過）
        lucky = dict(LUCKY)
        lucky[s.now.year] = f"🎆 今日累積 {s.now.year} 元，跟今年一樣"
        for amount, text in lucky.items():
            if prev.today_earned < amount <= s.today_earned:
                return Egg(text, "bold black on gold1")

        # 3. 本月里程碑：目前累積跨過一個「萬」
        if int(prev.month_earned // 10000) < int(s.month_earned // 10000):
            w = int(s.month_earned // 10000)
            return Egg(f"🎊 本月累積突破 NT$ {w * 10000:,}！", "bold black on spring_green1")

        # 4. 隨機小語：只在上班中出現
        if s.working:
            got = slot_egg(s.now.date(), int(b // SLOT))
            if got and crossed(got[0]):
                at, text = got
                if text == GOLD:
                    return Egg(text, "bold black on gold1", 6.0)
                ps = s.per_second
                return Egg(text.format(
                    blink=f"{ps * Decimal('0.3'):.4f}",
                    sec10=_money(ps * 10),
                    min1=_money(ps * 60),
                    min3=_money(ps * 180),
                    min4=_money(ps * 240),
                    min5=_money(ps * 300),
                    today=_money(s.today_earned),
                ))
        return None


# 秘技：↑↑↓↓←→←→BA（經典遊戲秘技，按鍵名稱與 keys.py 一致）
KONAMI = ("up", "up", "down", "down", "left", "right", "left", "right", "b", "a")
SECRET_TEXT = "🎮 秘技成功！解鎖隱藏跑馬燈 🦄 獨角獸（按 s 換回一般樣式）"
