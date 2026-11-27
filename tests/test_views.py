"""週檢視與年檢視。"""

from datetime import date

from rich.cells import cell_len

from paytick.earnings import build_model, snapshot
from paytick.leave import Leave
from paytick.views import PeriodView, CLOSE as V_CLOSE, REDRAW as V_REDRAW

from helpers import _lines, at


def _view(cfg, cal, kind, ts, leaves=None):
    leaves = leaves or {}
    s = snapshot(cfg, cal, at(ts), set(), leaves=leaves)
    v = PeriodView(kind, s.now.date(), cal, leaves, cfg.start_date,
                   lambda y, m: build_model(cfg, cal, y, m, leaves))
    return v, s


def test_week_view_totals(cfg, cal):
    v, s = _view(cfg, cal, "week", "2026-11-27 14:30:00")
    days, rows, earned, planned, n_work, n_done = v.week_data(s)
    assert days[0] == date(2026, 11, 23) and days[-1] == date(2026, 11, 29)
    assert (n_work, n_done) == (5, 4)
    daily = s.model.daily
    assert earned == 4 * daily + s.today_earned and planned == 5 * daily
    assert rows[4][4] == "live" and rows[5][3] is None  # 今天即時、週六沒有金額


def test_week_view_holiday_and_leave(cfg, cal):
    lv = {date(2026, 12, 24): Leave("事假", "下午")}
    v, s = _view(cfg, cal, "week", "2026-12-22 10:00:00", lv)
    _, rows, _, planned, n_work, _ = v.week_data(s)
    assert rows[4][1] == "行憲紀念日" and rows[4][3] is None  # 12/25 國定假日
    assert rows[3][1] == "事假（下午）" and rows[3][4] == "plan"
    m = v.model(2026, 12)
    assert n_work == 4 and planned == 3 * m.daily + m.pay_on(date(2026, 12, 24))


def test_week_view_before_start_and_paging(cfg_started, cal):
    v, s = _view(cfg_started, cal, "week", "2026-11-18 10:00:00")
    _, rows, *_ = v.week_data(s)
    assert rows[0][1] == "上班"  # 11/16 週一到職
    v.anchor = date(2026, 11, 10)  # 前一週：還沒到職
    _, rows, earned, planned, n_work, _ = v.week_data(s)
    assert rows[0][1] == "未到職" and n_work == 0 and earned == planned == 0
    assert v.handle("right") == V_REDRAW and v.anchor == date(2026, 11, 17)
    assert v.handle("home") == V_REDRAW and v.anchor == v.today
    assert v.handle("y") == V_REDRAW and v.kind == "year"
    assert v.handle("y") == V_CLOSE
    assert v.handle("x") is None


def test_year_view(cfg_started, cal):
    v, s = _view(cfg_started, cal, "year", "2026-12-10 10:00:00")
    rows, earned, planned, wd_total, wd_done, _ = v.year_data(s)
    assert rows[9][3] == "未到職" and rows[10][3] == "done" and rows[11][3] == "live"
    nov, dec = v.model(2026, 11), v.model(2026, 12)
    assert earned == nov.expected + s.month_earned
    assert planned == nov.expected + dec.expected
    assert wd_total == nov.workday_count + dec.workday_count
    assert wd_done == nov.workday_count + sum(1 for d in dec.workdays if d < date(2026, 12, 10))
    v.handle("right")
    rows, earned, *_ = v.year_data(s)
    assert v.anchor.year == 2027 and earned == 0 and all(r[3] == "plan" for r in rows)


def test_views_render(cfg, cal):
    for kind, n in (("week", 14), ("year", 20)):
        v, s = _view(cfg, cal, kind, "2026-11-27 14:30:00")
        lines = _lines(v.render(s))
        assert len(lines) == n
        assert all(cell_len(line) <= 64 for line in lines)
        assert not any("…" in line for line in lines)  # 沒有被截斷的欄位
