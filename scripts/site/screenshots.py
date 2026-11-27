"""準備網站資源：終端機截圖（SVG），以及設定檔產生器「從範例開始」用的範例設定檔。

    python scripts/site/screenshots.py          # 輸出到 site/img/*.svg 與 site/config.example.toml

為什麼不用真的截圖：SVG 是文字，檔案小、放大不糊，而且每次部署網站時重跑一次，
畫面永遠跟目前的程式一致（GitHub Actions 的 pages.yml 會執行這個腳本）。
資料用 config.example.toml 與固定的時間點，不會用到任何人的真實薪資。
"""

from __future__ import annotations

import html
import io
import re
import shutil
import sys
import tempfile
from pathlib import Path

from rich.cells import cell_len
from rich.console import Console
from rich.terminal_theme import MONOKAI

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site" / "img"
EXAMPLE = ROOT / "config.example.toml"

# 時薪制範例：兼職、週六較長的班、週日休息日、聖誕夜加班
HOURLY = """\
[salary]
type = "hourly"
hourly = 200

[shifts]
mon = "10:00-15:00"
wed = "10:00-15:00"
fri = "18:00-23:00"
sat = ["09:00-12:00", "13:00-19:00"]
rest_day = "sun"

[shift_dates]
"2026-12-24" = "17:00-22:00"
"2026-12-27" = "10:00-14:00"
"""


def fix_cjk_width(svg: str) -> str:
    """修正中文字被擠在一起的問題。

    Rich 匯出 SVG 時，每段文字的 textLength 是用「字數」算的，但中文字在終端機佔 2 格，
    結果「每秒賺」被壓進 3 格寬，字疊在一起。每段文字的 x 座標本來就是用格數算的（正確），
    所以只要把 textLength 改成「格數 × 一格寬」就好。一格寬 = 原本的 textLength ÷ 字數。
    """
    def repl(m: re.Match) -> str:
        attrs, length, rest, body = m.group(1), float(m.group(2)), m.group(3), m.group(4)
        text = html.unescape(body)
        if not text or len(text) == cell_len(text):
            return m.group(0)
        cell = length / len(text)
        return f'{attrs}textLength="{cell * cell_len(text):g}"{rest}>{body}</text>'

    return re.sub(r'(<text [^>]*?)textLength="([\d.]+)"([^>]*)>([^<]*)</text>', repl, svg)


def shoot(name: str, args: list[str], title: str, width: int = 64) -> None:
    import paytick.cli as cli

    rec = Console(record=True, width=width, file=io.StringIO(), force_terminal=True, color_system="truecolor")
    cli.console = rec  # 把指令的輸出導到會錄影的 Console
    try:
        cli.app(args, standalone_mode=False)
    finally:
        cli.console = Console()
    OUT.mkdir(parents=True, exist_ok=True)
    svg = fix_cjk_width(rec.export_svg(title=title, theme=MONOKAI))
    (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
    print(f"✔ {OUT.relative_to(ROOT) / (name + '.svg')}")


def main() -> int:
    shutil.copyfile(EXAMPLE, ROOT / "site" / "config.example.toml")  # 只有一份範例：網站部署時才複製
    print("✔ site/config.example.toml")
    ex = ["-c", str(EXAMPLE)]
    shoot("dashboard", ["--at", "2026-11-27 14:30:00", "--once", "--full", *ex], "paytick")
    shoot("mini", ["--at", "2026-11-27 10:45:00", "--once", "--mini", "--marquee", "fish", *ex], "paytick --mini")
    shoot("week", ["week", "--at", "2026-11-27 10:45:00", *ex], "paytick week")
    shoot("goals", ["goals", "--at", "2026-11-27 14:30:00", *ex], "paytick goals")
    with tempfile.TemporaryDirectory() as tmp:
        h = Path(tmp) / "hourly.toml"
        h.write_text(HOURLY, encoding="utf-8")
        shoot("shift", ["shift", "--at", "2026-12-21", "--days", "7", "-c", str(h)], "paytick shift", width=80)
        shoot("hourly", ["--at", "2026-12-26 18:30:00", "--once", "--full", "-c", str(h)], "paytick（時薪制）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
