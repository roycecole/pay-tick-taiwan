"""存錢目標。"""

from datetime import date
from decimal import Decimal

import pytest

from rich.cells import cell_len

from paytick import config as cfgmod
from paytick.earnings import build_model, snapshot
from paytick.goals import Goal, GoalBook, current, eta_text
from paytick.leave import Leave
from paytick.ui import Dashboard, Fx, dashboard
from paytick.views import PeriodView, CLOSE as V_CLOSE, REDRAW as V_REDRAW

from helpers import BASE, _lines, at


def _book(cfg, cal, *goals, leaves=None):
    leaves = leaves or {}
    return GoalBook(goals, lambda y, m: build_model(cfg, cal, y, m, leaves))


def test_goal_config_parse_and_validate(tmp_path):
    d = dict(BASE, employment={"start_date": "2026-11-16"}, goals={"items": [
        {"name": "日本旅行", "amount": 50000, "percent": 20, "icon": "✈️"},
        {"name": "筆電", "amount": 42000, "since": "2026-12-01", "saved": 15000},
    ]})
    c = cfgmod.from_dict(d, tmp_path / "c.toml")
    trip, laptop = c.goals
    assert trip.since == date(2026, 11, 16)  # 沒寫 since 用到職日
    assert trip.rate == Decimal("0.2") and laptop.percent == 10 and laptop.saved == 15000
    for bad in ({"name": "x", "amount": 100, "percent": 0, "since": "2026-11-01"},
                {"name": "x", "amount": 0, "since": "2026-11-01"},
                {"name": "x", "amount": 100}):  # 沒有 since 也沒有到職日
        with pytest.raises(cfgmod.ConfigError):
            cfgmod.from_dict(dict(BASE, goals={"items": [bad]}))
    with pytest.raises(cfgmod.ConfigError):  # 名稱重複
        cfgmod.from_dict(dict(BASE, goals={"items": [{"name": "a", "amount": 1, "since": "2026-11-01"}] * 2}))


def test_goal_progress_is_live(cfg, cal):
    g = Goal("旅行", Decimal(50000), date(2026, 11, 2), Decimal(20), Decimal(1000))
    book = _book(cfg, cal, g)
    s = snapshot(cfg, cal, at("2026-11-27 14:30:00"), set())
    (st,) = book.statuses(s)
    m = s.model
    past = sum((m.pay_on(d) for d in m.workdays if date(2026, 11, 2) <= d < date(2026, 11, 27)), Decimal(0))
    assert abs(st.saved - (1000 + (past + s.today_earned) * Decimal("0.2"))) < Decimal("1e-9")
    later = book.statuses(snapshot(cfg, cal, at("2026-11-27 15:30:00"), set()))[0]
    assert later.saved > st.saved and later.eta == st.eta  # 預計日一天只算一次
    assert not st.done and current((st,)) is st


def test_goal_eta_and_done(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 08:00:00"), set())  # 上班前，今天還沒賺
    daily = s.model.daily
    # 剛好要 3 個上班日：11/27（五）、11/30（一）、12/1（二）；12 月日薪不同，所以留一點餘裕
    g = Goal("小目標", round(daily * 2 + 100, 0), date(2026, 11, 27), Decimal(100))
    (st,) = _book(cfg, cal, g).statuses(s)
    assert st.eta == date(2026, 12, 1) and st.workdays_left == 3
    assert "再 3 個上班日" in eta_text(st, date(2026, 11, 27))
    # 原有存款已經夠了 → 達成
    done = Goal("已達成", Decimal(100), date(2026, 11, 27), Decimal(10), Decimal(500))
    (st2,) = _book(cfg, cal, done).statuses(s)
    assert st2.done and st2.progress == 1.0 and st2.eta is None and current((st2,)) is None
    # 太遠：5 年內存不到
    far = Goal("房子", Decimal(10_000_000), date(2026, 11, 27), Decimal(1))
    (st3,) = _book(cfg, cal, far).statuses(s)
    assert st3.eta is None and eta_text(st3, date(2026, 11, 27)) == "5 年以上"


def test_goal_not_started_and_leave(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 14:30:00"), set())
    g = Goal("明年", Decimal(10000), date(2027, 1, 4), Decimal(50), Decimal(200))
    (st,) = _book(cfg, cal, g).statuses(s)
    assert not st.started and st.saved == 200 and st.eta >= date(2027, 1, 4)
    # 請假日存得比較少
    lv = {date(2026, 11, 26): Leave("事假", "全天")}
    g2 = Goal("x", Decimal(99999), date(2026, 11, 2), Decimal(10))
    a = _book(cfg, cal, g2).statuses(s)[0].saved
    b = _book(cfg, cal, g2, leaves=lv).statuses(snapshot(cfg, cal, at("2026-11-27 14:30:00"), set(), leaves=lv))[0].saved
    assert b < a


def test_goal_dashboard_row_and_banner(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 09:00:00"), set())
    # 目標設成「今天 10:30 左右剛好跨過 10%」：已存 = 今日累積 × 100%
    # （避開 10:00，那時工作區塊剛好完成，區塊橫幅優先）
    per_hour = s.model.hourly
    g = Goal("咖啡機", round(per_hour * 15, 0), date(2026, 11, 27), Decimal(100))
    d = Dashboard(s.model, goals=_book(cfg, cal, g))
    fx = Fx(animate=True, ms=False)
    d.update(s, fx)
    assert d.goal_name.plain == "咖啡機" and "還要" in d.goal_eta.plain
    lines = _lines(d.panel)
    assert any("存錢目標" in line for line in lines) and all(cell_len(x) <= 64 for x in lines)
    fx.phase = 1
    d.update(snapshot(cfg, cal, at("2026-11-27 10:29:50"), set()), fx)
    fx.phase = 10  # 區塊橫幅已經消失
    d.update(snapshot(cfg, cal, at("2026-11-27 10:30:10"), set()), fx)
    assert "已存到 10%" in d.stream.plain
    # 沒有目標就不顯示那兩行
    assert not any("存錢目標" in line for line in _lines(dashboard(s)))


def test_goal_view_and_keys(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 14:30:00"), set())
    goals = (Goal("日本旅行", Decimal(50000), date(2026, 11, 2), Decimal(20), icon="✈️"),
             Goal("預備金", Decimal(1000), date(2026, 11, 2), Decimal(30)))
    v = PeriodView("goals", s.now.date(), cal, {}, None, lambda y, m: build_model(cfg, cal, y, m, {}),
                   _book(cfg, cal, *goals))
    lines = _lines(v.render(s))
    assert all(cell_len(x) <= 64 for x in lines) and not any("…" in x for x in lines)
    text = "\n".join(lines)
    assert "日本旅行" in text and "🏆 達成" in text and "達成 1/2 個目標" in text
    assert v.handle("left") is None  # 目標檢視不翻頁
    assert v.handle("w") == V_REDRAW and v.kind == "week"
    assert v.handle("g") == V_REDRAW and v.handle("g") == V_CLOSE
    empty = PeriodView("goals", s.now.date(), cal, {}, None, lambda y, m: build_model(cfg, cal, y, m, {}))
    assert "還沒有存錢目標" in "\n".join(_lines(empty.render(s)))


def test_goals_cli_add_remove_keeps_rest(tmp_path):
    from typer.testing import CliRunner

    from paytick.cli import app

    p = tmp_path / "config.toml"
    cfgmod.save_config(cfgmod.from_dict(BASE), p)
    p.write_text(p.read_text(encoding="utf-8").replace("[display]", "# 我的註解\n[display]"), encoding="utf-8")
    r = CliRunner().invoke(app, ["goals", "add", "日本旅行", "50000", "-p", "20", "--icon", "✈️",
                                 "--since", "2026-11-02", "-c", str(p)])
    assert r.exit_code == 0, r.output
    r = CliRunner().invoke(app, ["goals", "add", "筆電", "42000", "-c", str(p)])
    assert r.exit_code == 0, r.output
    c = cfgmod.load_config(p)
    assert [g.name for g in c.goals] == ["日本旅行", "筆電"] and c.goals[0].percent == 20
    assert "# 我的註解" in p.read_text(encoding="utf-8")
    assert CliRunner().invoke(app, ["goals", "add", "筆電", "1", "-c", str(p)]).exit_code == 1  # 重複
    assert CliRunner().invoke(app, ["goals", "remove", "沒有這個", "-c", str(p)]).exit_code == 1
    assert CliRunner().invoke(app, ["goals", "remove", "日本旅行", "-c", str(p)]).exit_code == 0
    assert [g.name for g in cfgmod.load_config(p).goals] == ["筆電"]
    assert "# 我的註解" in p.read_text(encoding="utf-8") and p.read_text(encoding="utf-8").count("[goals]") == 1
