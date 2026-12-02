"""網頁版後端（paytick.web）：跟終端機版算出同樣的數字，且不碰檔案系統。"""

import json
from datetime import datetime
from pathlib import Path

import pytest

from paytick.earnings import TZ
from paytick.web import WebApp

EXAMPLE = Path(__file__).parent.parent / "config.example.toml"


def ms(s: str) -> float:
    return datetime.fromisoformat(s).replace(tzinfo=TZ).timestamp() * 1000


@pytest.fixture
def app():
    return WebApp(EXAMPLE.read_text(encoding="utf-8"))


def rows(frame):
    return {r["k"]: r for g in frame["groups"] for r in g["rows"]}


def test_frame_matches_terminal_dashboard(app):
    f = json.loads(app.frame(ms("2026-11-27 14:30:00")))
    r = rows(f)
    assert r["今日累積"]["v"] == "NT$ 1,027.9285"  # 與 README 的終端機畫面相同
    assert r["目前累積"]["v"] == "NT$ 35,749.0714" and r["本月預期"]["v"] == "NT$ 38,376"
    assert "paytick" not in f["clock"] and "14:30:00" in f["clock"] and f["working"]


def test_checkin_and_dirty_flag(app):
    f = json.loads(app.frame(ms("2026-11-27 10:00:00")))
    assert f["checkins"] == ["2026-11-27"] and f["dirty"]
    assert not json.loads(app.frame(ms("2026-11-27 10:00:01")))["dirty"]


def test_leave_changes_expected(app):
    before = rows(json.loads(app.frame(ms("2026-11-27 10:00:00"))))["本月預期"]["v"]
    leaves = json.loads(app.set_leave("2026-11-30", "事假", "全天"))
    assert leaves == {"2026-11-30": "事假"}
    after = rows(json.loads(app.frame(ms("2026-11-27 10:00:01"))))["本月預期"]
    assert after["v"] != before and "請假 1 天" in after["n"]
    assert json.loads(app.set_leave("2026-11-30", "", "全天")) == {}
    with pytest.raises(ValueError):
        app.set_leave("2026-11-30", "亂寫", "全天")


def test_verify_and_breakdown(app):
    v = json.loads(app.verify(ms("2026-12-02 10:00:00"), "38376"))
    assert v["matches"] and (v["year"], v["month"]) == (2026, 11)
    v = json.loads(app.verify(ms("2026-12-02 10:00:00"), "38476"))
    assert not v["matches"] and v["diff"] == "100"
    b = json.loads(app.breakdown(ms("2026-11-27 10:00:00")))
    assert ["本月預期實領", "38,376"] in b["rows"]


def test_bad_config_is_reported():
    from paytick.config import ConfigError
    with pytest.raises(ConfigError):
        WebApp("this is = = not toml")


def test_web_module_has_no_terminal_dependencies():
    import subprocess, sys
    code = "import sys, paytick.web; bad=[m for m in ('typer','click') if m in sys.modules]; print(bad)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
