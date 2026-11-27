"""網站的設定檔產生器（site/paytick-config.js）要跟 Python 的 config.py 完全一致。

用 Node 執行網頁的 JS：讀設定檔 → 正規化 → 重新輸出，再讓 Python 讀「原本的檔案」與
「網頁輸出的檔案」，兩者必須得到一模一樣的 Config；不合法的設定兩邊都要擋下來。
沒有安裝 Node 時略過。
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from paytick import config as cfgmod

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="需要 Node.js 才能執行網頁的 JS")


def js(mode: str, text: str) -> str:
    r = subprocess.run([NODE, str(ROOT / "tests" / "site_config_cli.mjs"), mode], input=text,
                       capture_output=True, text=True, encoding="utf-8", check=False)
    assert r.returncode in (0, 2), r.stderr
    return r.stdout


def load(text: str, tmp_path: Path, name: str) -> cfgmod.Config:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    c = cfgmod.load_config(p)
    c.path = None
    return c


HOURLY = '''
[salary]
type = "hourly"
hourly = 200.5
voluntary_pension_percent = 2.5

[employment]
start_date = "2026-11-16"

[shifts]
mon = "10:00-15:00"
fri = "22:00-06:00"
sat = ["09:00-12:00", "13:00-19:00"]
holiday_work = true
rest_day = "sun"

[shift_dates]
"2026-12-24" = "17:00-22:00"
"2026-12-28" = ""

[brackets]
labor = 11100
nhi = -1

[calendar]
extra_holidays = ["2026-12-31"]

[display]
marquee = "text"
marquee_text = "引號 \\" 與反斜線 \\\\ 都要跳脫"

[treats]
items = [
  { name = "珍奶", price = 65, icon = "🧋" },
  { name = "說\\"好\\"的", price = 99.5 },
]

[goals]
items = [{ name = "日本旅行", amount = 50000, percent = 20 }]
'''

MINIMAL = '''
[salary]
monthly = 40000
[schedule]
break_start = ""
break_end = ""
'''


@pytest.mark.parametrize("name", ["example", "hourly", "minimal"])
def test_roundtrip_matches_python(name, tmp_path):
    src = {"example": (ROOT / "config.example.toml").read_text(encoding="utf-8"),
           "hourly": HOURLY, "minimal": MINIMAL}[name]
    original = load(src, tmp_path, "a.toml")
    rendered = js("roundtrip", src)
    assert js("validate", src) == '{"errors":[]}'
    again = load(rendered, tmp_path, "b.toml")
    assert again == original
    assert js("roundtrip", rendered) == rendered  # 再轉一次也不變


def test_python_output_reads_back_in_js(tmp_path):
    """paytick 自己寫的設定檔（含註解與對齊），網頁也要讀得懂。"""
    c = cfgmod.from_dict(cfgmod.tomllib.loads(HOURLY))
    text = cfgmod.render_toml(c)
    assert load(js("roundtrip", text), tmp_path, "c.toml") == c


@pytest.mark.parametrize("bad, path", [
    ('[salary]\nmonthly = 0', "salary.monthly"),
    ('[salary]\nmonthly = 1\n[schedule]\nstart = "18:00"\nend = "09:00"', "schedule.end"),
    ('[salary]\nmonthly = 1\n[salary2]', None),  # 不認識的表格：不算錯，只是會被略過
    ('[salary]\ntype = "hourly"\nhourly = 200', "shifts"),
    ('[salary]\ntype = "hourly"\nhourly = 200\n[shifts]\nmon = "10:00-10:00"', "shifts.mon"),
    ('[salary]\nmonthly = 1\nvoluntary_pension_percent = 7', "salary.voluntary_pension_percent"),
    ('[salary]\nmonthly = 1\n[blocks]\nminutes = 5', "blocks.minutes"),
    ('[salary]\nmonthly = 1\n[display]\nmarquee = "nope"', "display.marquee"),
    ('[salary]\nmonthly = 1\n[move]\nminutes = 500', "move.minutes"),
    ('[salary]\nmonthly = 1\n[goals]\nitems = [{ name = "x", amount = 10 }]', "goals.items.0"),
    ('[salary]\nmonthly = 1\n[treats]\nitems = [{ name = "x", price = 0 }]', "treats.items.0"),
])
def test_validation_matches_python(bad, path, tmp_path):
    errors = json.loads(js("validate", bad))["errors"]
    if path is None:
        assert errors == []
        load(bad, tmp_path, "ok.toml")
        return
    assert path in {e["path"] for e in errors}
    with pytest.raises(cfgmod.ConfigError):
        load(bad, tmp_path, "bad.toml")


def test_parse_errors_have_line_numbers():
    out = json.loads(js("validate", '[salary]\nmonthly = 40000\nstart = 09:00\n'))
    assert "第 3 行" in out["parse_error"] and "加引號" in out["parse_error"]
