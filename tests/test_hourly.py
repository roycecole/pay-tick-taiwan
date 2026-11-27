"""時薪制：班表、排班工資、國定假日照給／加倍、請假、扣除額攤到每一秒。"""

from datetime import date
from decimal import Decimal

import pytest

from paytick import config as cfgmod
from paytick.earnings import build_model, snapshot
from paytick.leave import Leave
from paytick.ui import breakdown, dashboard
from paytick.workcal import ShiftCalendar

from helpers import _lines, at

HOURLY = {
    "salary": {"type": "hourly", "hourly": 200},
    # 一三五 10:00–15:00（5 小時），週六 09:00–18:00 中午休一小時（8 小時）
    "shifts": {"mon": "10:00-15:00", "wed": "10:00-15:00", "fri": "10:00-15:00",
               "sat": ["09:00-12:00", "13:00-18:00"]},
    "brackets": {"labor": 11100, "nhi": -1},
}


@pytest.fixture
def hcfg(tmp_path):
    return cfgmod.from_dict(HOURLY, tmp_path / "config.toml")


def test_hourly_month_model(hcfg, cal):
    m = build_model(hcfg, cal, 2026, 12)
    # 12 月：一 4 天、三 5 天、五 4 天（12/25 行憲紀念日放假照給）、六 4 天
    assert m.workday_count == 16 and list(m.holiday_pay) == [date(2026, 12, 25)]
    assert m.deductions.salary == 200 * 92 + 200 * 5  # 排班 92 小時 + 照給 5 小時
    d = m.deductions
    assert (d.labor, d.ei, d.nhi, d.pension) == (255, 22, 0, 0)  # 健保 -1：不在這份工作投保
    assert abs(m.expected - d.net) < Decimal("0.01")  # 沒請假：預期實領 = 稅前 − 扣除
    assert m.factor == d.net / d.salary
    assert m.pay_on(date(2026, 12, 26)) == 8 * 200 * m.factor  # 週六 8 小時
    assert m.per_second_on(date(2026, 12, 26)) == 200 * m.factor / 3600


def test_hourly_ticks_only_during_shift(hcfg, cal):
    s = snapshot(hcfg, cal, at("2026-12-26 10:00:00"), set())  # 週六上午上班中
    assert s.working and s.status == "上班中・上午"
    assert abs(s.today_earned - s.per_second * 3600) < Decimal("0.001")  # 09:00 開工，已上 1 小時
    lunch = snapshot(hcfg, cal, at("2026-12-26 12:30:00"), set())
    assert lunch.status == "休息時間" and abs(lunch.today_earned - s.per_second * 3 * 3600) < Decimal("0.001")
    off = snapshot(hcfg, cal, at("2026-12-24 11:00:00"), set())  # 週四沒排班
    assert not off.is_workday and off.status == "休息日" and off.today_earned == 0


def test_hourly_paid_holiday_and_month_total(hcfg, cal):
    m = build_model(hcfg, cal, 2026, 12)
    s = snapshot(hcfg, cal, at("2026-12-25 11:00:00"), set())
    assert s.status == "行憲紀念日（工資照給）" and s.today_earned == m.holiday_pay[date(2026, 12, 25)]
    end = snapshot(hcfg, cal, at("2026-12-31 23:59:59"), set())  # 月底：目前累積 = 本月預期
    assert abs(end.month_earned - m.expected) < Decimal("0.01")


def test_hourly_holiday_work_doubles(tmp_path, cal):
    c = cfgmod.from_dict(dict(HOURLY, shifts=dict(HOURLY["shifts"], holiday_work=True)), tmp_path / "c.toml")
    m = build_model(c, cal, 2026, 12)
    xmas = date(2026, 12, 25)
    assert xmas in m.workdays and m.double == {xmas} and not m.holiday_pay
    assert m.gross_on(xmas) == 2 * 5 * 200 and m.per_second_on(xmas) == 2 * m.per_second
    s = snapshot(c, cal, at("2026-12-25 11:00:00"), set())
    assert s.working and s.per_second_now == 2 * m.per_second


def test_hourly_leave_and_start_date(tmp_path, cal):
    c = cfgmod.from_dict(dict(HOURLY, employment={"start_date": "2026-12-10"}), tmp_path / "c.toml")
    lv = {date(2026, 12, 14): Leave("事假"), date(2026, 12, 19): Leave("病假", "下午")}
    m = build_model(c, cal, 2026, 12, lv)
    assert m.workdays[0] == date(2026, 12, 11)  # 到職日起（12/10 週四沒排班）
    # 事假扣整個 5 小時班（稅前 1,000），但最多扣到當天實領為止：那天拿 0 元
    assert m.leave_deduction_on(date(2026, 12, 14)) == m.daily_on(date(2026, 12, 14)) and m.pay_on(date(2026, 12, 14)) == 0
    assert m.leave_deduction_on(date(2026, 12, 19)) == 400  # 病假半天 × 一半 = 8 小時 × 200 × 0.5 × 0.5
    # 到職後：一三五 8 個 5 小時班、週六 3 個 8 小時班、12/25 照給 5 小時；排班工資不再按天數折算
    assert m.deductions.salary == 200 * 5 * 8 + 200 * 8 * 3 + 200 * 5
    assert m.deductions.labor == round(Decimal(11100) * Decimal("0.115") * Decimal("0.2") * 22 / 30)  # 保費按天數折算


def test_hourly_config_validation_and_render(tmp_path):
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict({"salary": {"type": "hourly", "hourly": 200}})  # 沒有班表
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict({"salary": {"type": "hourly"}, "shifts": {"mon": "10:00-15:00"}})  # 沒有時薪
    # "15:00-10:00" 現在是合法的夜班（隔天 10:00 下班），所以不在這裡
    for bad in ("10:00-10:00", "10-15", ["09:00-12:00", "11:00-18:00"], ["9:00-10:00"] * 3):
        with pytest.raises(cfgmod.ConfigError):
            cfgmod.from_dict(dict(HOURLY, shifts={"mon": bad}))
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict({"salary": {"type": "weekly", "monthly": 1}})
    c = cfgmod.from_dict(HOURLY)
    p = tmp_path / "c.toml"
    cfgmod.save_config(c, p)
    back = cfgmod.load_config(p)
    assert (back.pay_type, back.hourly_rate, back.shifts, back.nhi_grade) == ("hourly", 200, c.shifts, -1)


def test_hourly_screens(hcfg, cal):
    s = snapshot(hcfg, cal, at("2026-12-26 10:00:00"), set())
    lines = _lines(dashboard(s))
    assert any("時薪 09:00-18:00 休12:00-13:00" in x for x in lines)
    assert any("時薪 200 × 排班 92 小時" in x for x in lines)
    text = "\n".join(_lines(breakdown(s.model)))
    assert "時薪制" in text and "國定假日照給" in text and "不在這份工作投保" in text
    off = _lines(dashboard(snapshot(hcfg, cal, at("2026-12-24 11:00:00"), set())))
    assert any("今天沒排班" in x for x in off)


def test_hourly_week_view_and_calendar(hcfg, cal):
    from paytick.views import PeriodView

    sc = ShiftCalendar(cal, frozenset(hcfg.shifts))
    assert sc.is_workday(date(2026, 12, 26)) and not sc.is_workday(date(2026, 12, 25))
    assert sc.payday(2026, 12, 5, "before") == cal.payday(2026, 12, 5, "before")  # 發薪日仍看政府行事曆
    s = snapshot(hcfg, cal, at("2026-12-25 11:00:00"), set())
    v = PeriodView("week", s.now.date(), sc, {}, None, lambda y, m: build_model(hcfg, cal, y, m))
    _, rows, earned, planned, n_work, n_done = v.week_data(s)
    assert [r[1] for r in rows] == ["上班", "沒排班", "上班", "沒排班", "行憲紀念日", "上班", "沒排班"]
    assert (n_work, n_done) == (3, 2) and rows[4][4] == "live"
    m = v.model(2026, 12)
    assert abs(planned - (2 * m.pay_on(date(2026, 12, 21)) + m.holiday_pay[date(2026, 12, 25)]
                          + m.pay_on(date(2026, 12, 26)))) < Decimal("0.0001")


def test_hourly_goals_count_paid_holidays(hcfg, cal):
    from paytick.goals import Goal, GoalBook

    book = GoalBook((Goal("x", Decimal(10**6), date(2026, 12, 1), Decimal(100)),),
                    lambda y, m: build_model(hcfg, cal, y, m))
    m = build_model(hcfg, cal, 2026, 12)
    assert abs(book.earned_between(date(2026, 12, 1), date(2027, 1, 1)) - m.expected) < Decimal("0.01")


def test_hourly_interactive_setup(tmp_path):
    from typer.testing import CliRunner

    from paytick.cli import app

    p = tmp_path / "c.toml"
    answers = ["", "hourly", "190",  # 到職日、計薪方式、時薪
               "10:00-15:00", "", "", "", "", "09:00-12:00,13:00-18:00", "",  # 週一到週日
               "n", "0", "0", "0", "0", "0", "5", "before", "y", "0"]
    r = CliRunner().invoke(app, ["config", "-c", str(p)], input="\n".join(answers) + "\n")
    assert r.exit_code == 0, r.output
    c = cfgmod.load_config(p)
    assert c.hourly and c.hourly_rate == 190 and sorted(c.shifts) == [0, 5]
    assert c.shifts[5][2:] == (cfgmod._parse_time("12:00", ""), cfgmod._parse_time("13:00", ""))


# ---- 第二階段：加班、休息日、指定日期、夜班、部分工時級距 ----

from paytick.earnings import H8, plan_day, start_day, tier_amount, NORMAL_TIERS, REST_TIERS
from paytick.insurance import compute_deductions, load_rates
from paytick.move import MoveCoach


def _h(tmp_path, **kw):
    """以 HOURLY 為底，換掉部分設定。"""
    d = {k: dict(v) for k, v in HOURLY.items()}
    for k, v in kw.items():
        d.setdefault(k, {}).update(v)
    return cfgmod.from_dict(d, tmp_path / "c.toml")


def test_tier_amount():
    assert tier_amount(NORMAL_TIERS, 9 * 3600) == 8 * 3600 + Decimal("1.34") * 3600
    assert tier_amount(NORMAL_TIERS, 11 * 3600) == (8 + 2 * Decimal("1.34") + Decimal("1.67")) * 3600
    assert tier_amount(REST_TIERS, 9 * 3600) == (2 * Decimal("1.34") + 6 * Decimal("1.67") + Decimal("2.67")) * 3600


def test_overtime_ticks_faster_after_eight_hours(tmp_path, cal):
    c = _h(tmp_path, shifts={"sat": "08:00-19:00"})  # 11 小時不休息
    m = build_model(c, cal, 2026, 12)
    sat = date(2026, 12, 26)
    assert m.gross_on(sat) == 200 * (8 + 2 * Decimal("1.34") + Decimal("1.67"))
    base = snapshot(c, cal, at("2026-12-26 15:00:00"), set())
    ot1 = snapshot(c, cal, at("2026-12-26 16:30:00"), set())  # 第 9 小時
    ot2 = snapshot(c, cal, at("2026-12-26 18:30:00"), set())  # 第 11 小時
    assert base.rate_note == "" and ot1.rate_note == "加班 ×1.34" and ot2.rate_note == "加班 ×1.67"
    assert ot1.per_second_now == base.per_second_now * Decimal("1.34")
    end = snapshot(c, cal, at("2026-12-26 19:00:00"), set())
    assert abs(end.today_earned - m.pay_on(sat)) < Decimal("0.001")
    assert any("⏫ 加班 ×1.34" in x for x in _lines(dashboard(ot1)))


def test_rest_day_and_holiday_rates(tmp_path, cal):
    c = _h(tmp_path, shifts={"sun": "09:00-18:00", "rest_day": "sun", "holiday_work": True})
    m = build_model(c, cal, 2026, 12)
    sun = date(2026, 12, 27)
    assert m.tiers_on(sun) == REST_TIERS and m.gross_on(sun) == 200 * (2 * Decimal("1.34") + 6 * Decimal("1.67") + Decimal("2.67"))
    assert snapshot(c, cal, at("2026-12-27 10:00:00"), set()).rate_note == "休息日 ×1.34"
    xmas = date(2026, 12, 25)  # 週五 5 小時班，holiday_work：國定假日照上 → ×2
    assert m.gross_on(xmas) == 200 * 5 * 2
    long = _h(tmp_path, shifts={"fri": "09:00-18:00", "holiday_work": True})  # 9 小時：前 8 小時 ×2，第 9 小時 ×1.34
    assert build_model(long, cal, 2026, 12).gross_on(xmas) == 200 * (16 + Decimal("1.34"))


def test_date_shifts_override_weekly(tmp_path, cal):
    c = _h(tmp_path, shift_dates={"2026-12-24": "17:00-22:00", "2026-12-21": "", "2026-12-25": "10:00-14:00"})
    m = build_model(c, cal, 2026, 12)
    thu, mon, xmas = date(2026, 12, 24), date(2026, 12, 21), date(2026, 12, 25)
    assert thu in m.workdays and m.gross_on(thu) == 1000  # 週四本來沒排班
    assert mon not in m.workdays  # 週一本來有班，指定不上
    # 國定假日特地排班：上班、工資加倍，而且不再另外「放假照給」
    assert xmas in m.workdays and xmas in m.double and xmas not in m.holiday_pay and m.gross_on(xmas) == 4 * 200 * 2
    c2 = _h(tmp_path, shifts={"fri": "22:00-07:00"})
    m2 = build_model(c2, cal, 2026, 12)
    assert m2.holiday_pay[xmas] == 9 * 200 * m2.factor  # 放假照給：一般工資，不含加班倍率


def test_night_shift_across_midnight(tmp_path, cal):
    c = _h(tmp_path, shifts={"fri": "22:00-06:00"})  # 週五晚上到週六早上
    fri = date(2026, 12, 18)
    assert start_day(c, cal, at("2026-12-19 03:00:00")) == fri  # 週六凌晨還在週五那一班
    assert start_day(c, cal, at("2026-12-19 06:00:00")) == date(2026, 12, 19)
    plan = plan_day(c, cal, fri, set())
    assert plan.covers(at("2026-12-19 05:59:59")) and not plan.covers(at("2026-12-19 06:00:00"))
    a = plan.at(at("2026-12-18 23:00:00"))
    b = plan.at(at("2026-12-19 03:00:00"))
    assert a.status == b.status == "上班中・夜班" and b.day == fri
    assert abs(b.today_earned - a.today_earned - a.per_second * 4 * 3600) < Decimal("0.001")
    done = snapshot(c, cal, at("2026-12-19 06:00:00"), set())
    assert done.day == date(2026, 12, 19) and done.today_earned == 0  # 週六沒班
    off = plan.at(at("2026-12-19 05:59:00"))
    assert off.clock_off_left == 60
    # 久坐提醒在午夜不會被歸零
    coach = MoveCoach(50)
    assert coach.check(plan.at(at("2026-12-18 23:40:00"))) is None
    assert coach.check(plan.at(at("2026-12-19 00:30:00"))) is not None  # 22:00 起第二個 50 分鐘：00:30


def test_part_time_labor_grades():
    t, _ = load_rates(2026)
    pt = lambda pay: compute_deductions(t, Decimal(pay), Decimal(0), 0, part_time=True)  # noqa: E731
    assert [pt(x).labor_grade for x in (9000, 12000, 20000, 28600)] == [11100, 12540, 20008, 29500]
    assert pt(9000).nhi_grade == 29500  # 健保沒有部分工時級距
    assert pt(9000).pension_grade == 9900  # 勞退的低級距所有人都適用
    full = compute_deductions(t, Decimal(9000), Decimal(0), 0)
    assert full.labor_grade == 29500  # 月薪制（全時）不會用到部分工時級距
    t27, warn = load_rates(2027)
    assert t27.labor_part_grades[-1] == 29500 and 30900 in t27.pension_grades
    assert not any("勞退" in w for w in warn)  # 2027 勞退分級表已公告


def test_shift_cli(tmp_path):
    from typer.testing import CliRunner

    from paytick.cli import app

    p = tmp_path / "c.toml"
    cfgmod.save_config(cfgmod.from_dict(HOURLY), p)
    run = lambda *a: CliRunner().invoke(app, [*a, "-c", str(p)])  # noqa: E731
    assert run("shift", "set", "2026-12-24", "17:00-22:00").exit_code == 0
    assert run("shift", "set", "2026-12-27", "09:00-12:00", "13:00-19:00").exit_code == 0
    assert run("shift", "off", "2026-12-21").exit_code == 0
    c = cfgmod.load_config(p)
    assert c.shift_dates[date(2026, 12, 21)] is None and c.shift_dates[date(2026, 12, 27)][2] is not None
    r = run("shift", "--at", "2026-12-21", "--days", "7")
    assert r.exit_code == 0 and "17:00-22:00" in r.output and "工資照給" in r.output
    assert run("shift", "clear", "2026-12-24").exit_code == 0
    assert run("shift", "clear", "2026-12-24").exit_code == 1
    assert date(2026, 12, 24) not in cfgmod.load_config(p).shift_dates
    assert run("shift", "set", "2026-12-24", "nope").exit_code == 1
    m = tmp_path / "m.toml"
    cfgmod.save_config(cfgmod.from_dict({"salary": {"monthly": 40000}}), m)
    assert CliRunner().invoke(app, ["shift", "-c", str(m)]).exit_code == 1  # 月薪制沒有班表
