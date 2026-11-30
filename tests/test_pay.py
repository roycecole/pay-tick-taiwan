"""實質月薪、級距、秒薪、狀態與金額、發薪日、簽到、設定檔、到職日。"""

from datetime import date
from decimal import Decimal

import pytest

from rich.console import Console

from paytick import config as cfgmod
from paytick.earnings import build_model, snapshot
from paytick.insurance import compute_deductions, load_rates, lookup_grade
from paytick.ui import Fx, dashboard
from paytick.workcal import WorkCalendar

from helpers import at


def test_example_net_pay(cfg, cal):
    m = build_model(cfg, cal, 2026, 11)
    d = m.deductions
    assert (d.labor_grade, d.nhi_grade, d.pension_grade) == (40100, 40100, 40100)
    assert (d.labor, d.ei, d.nhi, d.pension) == (922, 80, 622, 2406)
    assert d.net == 35970
    assert m.workday_count == 21
    assert round(m.daily, 2) == Decimal("1712.86")
    assert round(m.hourly, 2) == Decimal("214.11")
    assert round(m.per_second, 4) == Decimal("0.0595")


def test_example_dashboard_values(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 14:30:00"), set())
    assert s.status == "上班中・下午"
    assert round(s.today_earned, 2) == Decimal("963.48")
    assert round(s.month_earned, 2) == Decimal("33507.77")
    assert s.payday == date(2026, 12, 4)  # 12/5 週六，提前
    assert s.days_to_payday == 7
    assert int(s.countdown.total_seconds()) == 6 * 86400 + 9 * 3600 + 30 * 60


def test_grade_boundaries():
    t, _ = load_rates(2026)
    assert lookup_grade(t.labor_grades, 40100) == 40100
    assert lookup_grade(t.labor_grades, 40101) == 42000
    assert lookup_grade(t.labor_grades, 10000) == 29500
    assert lookup_grade(t.labor_grades, 200000) == 45800  # 勞保上限
    assert lookup_grade(t.pension_grades, 200000) == 150000  # 勞退上限
    assert lookup_grade(t.nhi_grades, 400000) == 313000  # 健保上限


def test_dependents_capped_at_three():
    t, _ = load_rates(2026)
    one = compute_deductions(t, Decimal(40000), Decimal(0), 0).nhi
    assert compute_deductions(t, Decimal(40000), Decimal(0), 3).nhi == one * 4
    assert compute_deductions(t, Decimal(40000), Decimal(0), 5).nhi == one * 4


def test_manual_grade_override():
    t, _ = load_rates(2026)
    d = compute_deductions(t, Decimal(40000), Decimal(0), 0, labor_grade=45800)
    assert d.labor_grade == 45800 and d.nhi_grade == 40100


def test_pension_rate_limit():
    t, _ = load_rates(2026)
    with pytest.raises(ValueError):
        compute_deductions(t, Decimal(40000), Decimal("0.07"))


def test_2027_uses_new_table_with_estimate_warning():
    t, warns = load_rates(2027)
    assert t.labor_grades[0] == 30900 and len(t.labor_grades) == 10
    assert t.labor_rate == Decimal("0.12")
    assert any("預估" in w for w in warns)


def test_missing_year_warns():
    t, warns = load_rates(2031)
    assert t.year == 2027
    assert any("缺少 2031" in w for w in warns)


@pytest.mark.parametrize(
    "ts,status,today",
    [
        ("2026-11-27 08:59:59", "上班前", Decimal(0)),
        ("2026-11-27 12:00:00", "休息時間", None),
        ("2026-11-27 12:59:59", "休息時間", None),
        ("2026-11-27 13:00:00", "上班中・下午", None),
        ("2026-11-27 18:00:00", "已下班", "daily"),
        ("2026-11-27 23:00:00", "已下班", "daily"),
    ],
)
def test_status_and_today(cfg, cal, ts, status, today):
    s = snapshot(cfg, cal, at(ts), set())
    assert s.status == status
    if today == "daily":
        assert s.today_earned == s.model.daily
    elif today is not None:
        assert s.today_earned == today
    if not status.startswith("上班中"):
        assert s.per_second_now == 0


def test_lunch_freezes_today(cfg, cal):
    a = snapshot(cfg, cal, at("2026-11-27 12:00:00"), set()).today_earned
    b = snapshot(cfg, cal, at("2026-11-27 12:59:00"), set()).today_earned
    assert a == b == 3 * 3600 * snapshot(cfg, cal, at("2026-11-27 12:00:00"), set()).per_second


def test_weekend_and_holiday(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-28 10:00:00"), set())
    assert not s.is_workday and s.today_earned == 0 and s.status == "假日"
    h = snapshot(cfg, cal, at("2026-12-25 10:00:00"), set())
    assert not h.is_workday and h.status == "行憲紀念日"


def test_month_resets_on_first(cfg, cal):
    s = snapshot(cfg, cal, at("2026-12-01 09:00:00"), set())
    assert s.month_earned == 0


def test_extra_holiday_and_workday(cfg):
    cal = WorkCalendar({date(2026, 11, 27)}, {date(2026, 11, 28)})
    assert not cal.is_workday(date(2026, 11, 27))
    assert cal.is_workday(date(2026, 11, 28))


def test_payday_end_of_february(cal):
    assert cal.payday(2027, 2, 31, "none") == date(2027, 2, 28)


def test_payday_rules(cal):
    # 2026-12-05 週六
    assert cal.payday(2026, 12, 5, "before") == date(2026, 12, 4)
    assert cal.payday(2026, 12, 5, "after") == date(2026, 12, 7)
    assert cal.payday(2026, 12, 5, "none") == date(2026, 12, 5)


def test_payday_today_and_year_rollover(cfg, cal):
    s = snapshot(cfg, cal, at("2026-12-04 10:00:00"), set())
    assert s.days_to_payday == 0
    s = snapshot(cfg, cal, at("2026-12-20 10:00:00"), set())
    assert s.payday == date(2027, 1, 5)
    assert s.model.year == 2026
    s2 = snapshot(cfg, cal, at("2027-01-04 10:00:00"), set())
    assert s2.model.year == 2027 and s2.model.deductions.labor_grade == 40100


def test_checkin_once_per_day(tmp_path):
    p = tmp_path / "config.toml"
    assert cfgmod.add_checkin(p, date(2026, 11, 27))
    assert not cfgmod.add_checkin(p, date(2026, 11, 27))
    assert cfgmod.add_checkin(p, date(2026, 11, 30))
    assert len(cfgmod.load_checkins(p)) == 2


def test_checkin_days_include_initial(cfg, cal):
    cfg.initial_checkin_days = 126
    s = snapshot(cfg, cal, at("2026-11-27 14:30:00"), {date(2026, 11, 26), date(2026, 11, 27)})
    assert s.checkin_days == 128


def test_config_roundtrip(cfg, tmp_path):
    cfg.extra_holidays = {date(2026, 12, 31)}
    cfg.break_start = cfg.break_end = None
    p = tmp_path / "c.toml"
    cfgmod.save_config(cfg, p)
    back = cfgmod.load_config(p)
    assert back.monthly_salary == cfg.monthly_salary
    assert back.break_start is None and back.extra_holidays == {date(2026, 12, 31)}


def test_config_validation():
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict({"salary": {"monthly": 40000}, "schedule": {"start": "18:00", "end": "09:00"}})
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict({"salary": {"monthly": 40000, "voluntary_pension_percent": 7}})
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict({})


def test_start_month_prorated(cfg_started, cal):
    m = build_model(cfg_started, cal, 2026, 11)
    d = m.deductions
    assert d.prorate_days == 15
    assert (d.salary, d.labor, d.ei, d.nhi, d.pension) == (20000, 461, 40, 622, 1203)
    assert d.net == 17674
    assert m.workday_count == 11 and m.workdays[0] == date(2026, 11, 16)


def test_start_month_accumulation(cfg_started, cal):
    s = snapshot(cfg_started, cal, at("2026-11-27 14:30:00"), {date(2026, 11, 27)})
    assert round(s.month_earned, 6) == round(s.model.daily * 9 + s.today_earned, 6)  # 11/16–11/26 共 9 個上班日
    assert s.checkin_days == 10  # 到職起 9 天自動計入 + 今日簽到
    assert s.employed_day == 12
    assert s.pay_cycle_progress > 0


def test_next_month_full(cfg_started, cal):
    m = build_model(cfg_started, cal, 2026, 12)
    assert m.deductions.prorate_days is None and m.deductions.net == 35970


def test_before_start_date(cfg_started, cal):
    s = snapshot(cfg_started, cal, at("2026-11-13 10:00:00"), set())
    assert s.status == "尚未到職" and s.today_earned == 0 and s.employed_day is None


def test_millisecond_precision(cfg, cal):
    a = snapshot(cfg, cal, at("2026-11-27 14:30:00.000"), set()).today_earned
    b = snapshot(cfg, cal, at("2026-11-27 14:30:00.500"), set()).today_earned
    assert b > a
    assert round(b - a, 6) == round(a / 16200 / 2, 6)


def test_dashboard_renders(cfg, cal):
    from rich.console import Console
    from paytick.ui import Fx, dashboard
    con = Console(width=80, record=True)
    for ts in ("2026-11-27 14:30:00.123", "2026-11-28 10:00:00", "2026-12-04 10:00:00"):
        con.print(dashboard(snapshot(cfg, cal, at(ts), set()), Fx(phase=1.3, ding=1)))
    out = con.export_text()
    assert "963.4" in out and "今天發薪" in out


# ---- 目前累積不會超過本月預期 ----

from datetime import timedelta as _td

from paytick.leave import Leave as _Leave
from paytick.ui import dashboard as _dashboard


def _month_end_ok(c, cal, last_day, leaves=None, step_min=10):
    """整天每 step_min 分鐘檢查一次：目前累積 ≤ 本月預期，下班後剛好相等。"""
    exp = None
    t = at(f"{last_day} 00:00:00")
    for i in range(0, 24 * 60, step_min):
        s = snapshot(c, cal, t + _td(minutes=i), set(), leaves=leaves)
        exp = s.model.expected
        assert s.month_earned <= exp, (s.now, s.month_earned, exp)
    assert s.month_earned == exp  # 23:50：月底剛好等於，不多不少
    return s


def test_month_end_lands_exactly_on_expected(cal):
    # 跟問題回報的畫面同樣的設定：月薪 65,000、勞退 6%、11/16 到職、08:30–17:30
    c = cfgmod.from_dict({"salary": {"monthly": 65000, "voluntary_pension_percent": 6},
                          "schedule": {"start": "08:30", "end": "17:30"},
                          "employment": {"start_date": "2026-11-16"}, "payday": {"day": 5, "holiday_rule": "after"}})
    s = snapshot(c, cal, at("2026-11-30 15:30:20.301"), set())
    assert (s.model.expected, s.model.workday_count) == (28887, 11)
    assert f"{s.today_earned:.4f}"[:9] == "1971.4193" and f"{s.month_earned:.4f}"[:10] == "28232.3284"
    end = _month_end_ok(c, cal, "2026-11-30")
    assert end.month_earned == 28887  # 以前會是 28887.00000000000000000000001
    # 請假（含半天）也一樣
    lv = {date(2026, 11, 18): _Leave("事假"), date(2026, 11, 30): _Leave("病假", "下午")}
    _month_end_ok(c, cal, "2026-11-30", lv)


def test_hourly_expected_shows_cents_and_is_not_exceeded(cal):
    c = cfgmod.from_dict({"salary": {"type": "hourly", "hourly": 196.5},
                          "shifts": {"mon": "10:00-15:00", "fri": "18:00-23:00", "sat": ["09:00-12:00", "13:00-19:00"]}})
    s = _month_end_ok(c, cal, "2026-12-31")
    exp = s.model.expected
    assert exp == exp.quantize(Decimal("0.01"))
    lines = "\n".join(_lines_of(_dashboard(s)))
    shown_exp = Decimal(lines.split("本月預期")[1].split("NT$")[1].split()[0].replace(",", ""))
    shown_now = Decimal(lines.split("目前累積")[1].split("NT$")[1].split()[0].replace(",", ""))
    assert shown_exp == exp and shown_now <= shown_exp  # 畫面上也不會「看起來」超過


def _lines_of(panel):
    from rich.console import Console
    con = Console(width=70, record=True, color_system=None)
    con.print(panel)
    return con.export_text().splitlines()
