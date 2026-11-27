"""跑馬燈樣式：儀表板標題下方那一行會動的裝飾。

【8 種樣式】
    coin     金幣    $  ·  ¢  ·    （預設）
    fish     魚群    ><(((*>   ><>  往右游
    spiral   螺旋    |/-\\|/-\\    每一格都在轉，看起來像旋轉的螺絲
    rainbow  彩虹    ━━━━━━  顏色往右流動
    wave     波浪    ▁▂▃▄▅▆▇█▇▆   往右推進
    ecg      心電圖  ───╱╲╱╲───   心跳往右跑
    stars    星空    ·  +  *     原地閃爍，不移動
    text     自訂文字  設定檔 [marquee] text 的文字往右捲動

【怎麼動】
跟其他動畫一樣，全部由 shift（時間相位換算的整數）推算：
同一個 shift 永遠畫出同一個畫面，不需要記住上一幀。
回傳 [(文字, 樣式), ...]，連續同色的字合成一段，減少輸出的色碼。

【中文字寬度】
中文字在終端機佔 2 格，所以「切成剛好 width 格」要用 cell_len 計算格數，
不能直接用 len()。自訂文字含中文時靠 _cut() 處理。
"""

from __future__ import annotations

from random import Random

from rich.cells import cell_len

# (代號, 中文名稱)；順序就是按 s 切換的順序
STYLES: tuple[tuple[str, str], ...] = (
    ("coin", "💰 金幣"),
    ("fish", "🐟 魚群"),
    ("spiral", "🌀 螺旋"),
    ("rainbow", "🌈 彩虹"),
    ("wave", "🌊 波浪"),
    ("ecg", "💓 心電圖"),
    ("stars", "✨ 星空"),
    ("text", "💬 自訂文字"),
)
STYLE_NAMES = dict(STYLES)
DEFAULT_TEXT = "準時下班！"

RAINBOW = ("#ff5f5f", "#ffaf5f", "#ffff5f", "#5fff5f", "#5fd7ff", "#5f87ff", "#af5fff")
SPIN = "|/-\\"
# 星星的位置：用固定種子的亂數挑出來，每次啟動都一樣，看起來不規則又不會亂跳
STAR_SPOTS = frozenset(Random(7).sample(range(200), 44))
Parts = list[tuple[str, str]]


def _cut(s: str, width: int) -> str:
    """從 s 開頭取剛好 width 格寬（中文算 2 格）；最後放不下一個中文字時補空白。"""
    out, used = [], 0
    for ch in s:
        w = cell_len(ch)
        if used + w > width:
            break
        out.append(ch)
        used += w
    return "".join(out) + " " * (width - used)


def _scroll(pattern: str, shift: int, width: int) -> str:
    """把圖樣往右平移 shift 個字，重複到夠長後切成 width 格。"""
    n = len(pattern)
    k = shift % n
    rotated = pattern[n - k:] + pattern[: n - k]  # 最後 k 個字移到最前面 = 往右移
    reps = width // max(cell_len(pattern), 1) + 2
    return _cut(rotated * reps, width)


def _merge(cells: list[tuple[str, str]]) -> Parts:
    """把逐字的 (字, 樣式) 合併成連續同色的段落。"""
    out: Parts = []
    for ch, st in cells:
        if out and out[-1][1] == st:
            out[-1] = (out[-1][0] + ch, st)
        else:
            out.append((ch, st))
    return out


def render(style: str, shift: int, width: int, live: bool, text: str = DEFAULT_TEXT) -> Parts:
    """產生一行跑馬燈。live=False（非上班中或關閉動畫）時靜止、整行灰色。"""
    if not live:
        shift = 0
    if style == "fish":
        parts = [(_scroll("  ><(((*>      ><>    ~   ><((('>        ><>   ", shift, width), "deep_sky_blue1")]
    elif style == "spiral":
        # 每一格的字依「位置 + 時間」決定，相鄰格差一個相位，整行看起來像在旋轉
        parts = [("".join(SPIN[(i + shift) % 4] for i in range(width)), "magenta")]
    elif style == "rainbow":
        # 每 3 格一個顏色，顏色索引隨時間往右流動；整行只有約 width/3 段色碼
        parts = _merge([("━", RAINBOW[(i // 3 - shift) % len(RAINBOW)]) for i in range(width)])
    elif style == "wave":
        parts = [(_scroll("▁▂▃▄▅▆▇█▇▆▅▄▃▂", shift, width), "dodger_blue1")]
    elif style == "ecg":
        parts = [(_scroll("────────╱╲╱╲──╲╱──────", shift, width), "red1")]
    elif style == "stars":
        # 星星位置固定（用乘法打散），只有字形與亮度隨時間變化 → 原地閃爍
        cells = []
        for i in range(width):
            if i in STAR_SPOTS:
                phase = (i * 3 + shift // 2) % 6
                ch = "·+*+··"[phase]
                cells.append((ch, "bold white" if ch == "*" else "grey62"))
            else:
                cells.append((" ", "grey62"))
        parts = _merge(cells)
    elif style == "unicorn":  # 隱藏樣式：秘技 ↑↑↓↓←→←→BA 才會出現，不在 s 的切換順序裡
        parts = _merge([(ch, RAINBOW[(i // 2 - shift) % len(RAINBOW)])
                        for i, ch in enumerate(_scroll("🦄 ✨ 💰 🌈 ★ ", shift, width))])
    elif style == "text":
        parts = [(_scroll(f"{text or DEFAULT_TEXT}   ·   ", shift, width), "bold gold1")]
    else:  # coin（預設），也接住設定檔裡打錯的名稱
        parts = [(_scroll("$  ·  ¢  ·  ", shift, width), "gold3")]
    if not live:
        return [("".join(p for p, _ in parts), "grey35")]
    return parts


def next_style(style: str) -> str:
    """按 s 時切到下一個樣式（最後一個之後回到第一個）。"""
    keys = [k for k, _ in STYLES]
    i = keys.index(style) if style in keys else -1
    return keys[(i + 1) % len(keys)]
