"""請假：本月預期、請假畫面按鍵、半天請假。"""

from datetime import date
from decimal import Decimal

import pytest

from rich.console import Console

from paytick import config as cfgmod
from paytick.earnings import build_model, snapshot
from paytick.leave import Leave

from helpers import BASE, HALF_AM, at


LEAVES = {date(2026, 12, 2): Leave("事假"), date(2026, 12, 3): Leave("病假"), date(2026, 12, 4): Leave("特休"),
          date(2026, 12, 25): Leave("事假")}  # 12/25 是國定假日，應被忽略


def test_expected_without_leave(cfg, cal):
    m = build_model(cfg, cal, 2026, 12)
    assert m.workday_count == 22 and m.expected == m.deductions.net == 35970


def test_leave_deductions(cfg, cal):
    m = build_model(cfg, cal, 2026, 12, LEAVES)
    assert date(2026, 12, 25) not in m.leaves
    assert m.leave_deduction_on(date(2026, 12, 2)) == 1333  # 40000 ÷ 30，事假全扣
    assert m.leave_deduction_on(date(2026, 12, 3)) == 667  # 病假扣半
    assert m.leave_deduction_on(date(2026, 12, 4)) == 0  # 特休不扣
    assert m.expected == 35970 - 2000


def test_month_end_accumulation_equals_expected(cfg, cal):
    s = snapshot(cfg, cal, at("2026-12-31 23:00:00"), set(), leaves=LEAVES)
    assert round(s.month_earned, 6) == round(s.model.expected, 6)


def test_leave_day_status(cfg, cal):
    s = snapshot(cfg, cal, at("2026-12-03 10:00:00"), set(), leaves=LEAVES)
    assert s.status == "請假・病假" and s.leave_type == "病假"
    assert s.per_second_now == 0
    assert s.today_earned == s.model.daily - 667


def test_leave_excluded_from_checkin_backfill(cfg_started, cal):
    from paytick.earnings import count_checkin_days
    base = count_checkin_days(cfg_started, cal, set(), date(2026, 11, 27))
    assert count_checkin_days(cfg_started, cal, set(), date(2026, 11, 27), {date(2026, 11, 18): Leave("事假")}) == base - 1
    # 半天假那天仍有上班，照樣計入
    assert count_checkin_days(cfg_started, cal, set(), date(2026, 11, 27),
                              {date(2026, 11, 18): Leave("事假", "上午")}) == base


def test_leaves_file_roundtrip(tmp_path):
    from paytick.leave import load_leaves, save_leaves
    p = tmp_path / "config.toml"
    data = {date(2026, 12, 2): Leave("事假"), date(2026, 12, 3): Leave("病假", "下午")}
    save_leaves(p, data)
    assert load_leaves(p) == data
    assert '"half": "下午"' in (tmp_path / "leaves.json").read_text(encoding="utf-8")
    assert load_leaves(tmp_path / "none" / "config.toml") == {}


def test_leave_editor_keys(cal):
    from paytick.editor import CHANGED, CLOSE, LeaveEditor
    leaves = {}
    ed = LeaveEditor(cal, leaves, date(2026, 12, 1), None, lambda y, m: (Decimal(0), Decimal(0), 0))
    assert ed.handle("enter") == CHANGED and leaves == {date(2026, 12, 1): Leave("特休")}
    ed.handle("right"); ed.handle("2")
    assert ed.handle("enter") == CHANGED and leaves[date(2026, 12, 2)] == Leave("事假")
    ed.handle("h")  # 全天 → 上午
    ed.handle("enter")  # 12/2 從全天事假改為上午事假
    assert leaves[date(2026, 12, 2)] == Leave("事假", "上午")
    ed.handle("h"); ed.handle("h")  # 下午 → 全天
    ed.handle("left")
    ed.handle("enter")  # 12/1 從特休改為事假
    assert leaves[date(2026, 12, 1)] == Leave("事假")
    ed.handle("enter")  # 同假別再按一次 → 取消
    assert date(2026, 12, 1) not in leaves
    ed.handle("right"); ed.handle("delete")
    assert leaves == {}
    for _ in range(3):
        ed.handle("right")  # 12/5 週六
    assert ed.handle("enter") != CHANGED and "不是上班日" in ed.message
    ed.handle("]")
    assert ed.cursor == date(2027, 1, 5)
    ed.handle("t")
    assert ed.kind == "病假"
    assert ed.handle("x") is None
    assert ed.handle("esc") == CLOSE


def test_leave_editor_renders(cal):
    from rich.console import Console
    from paytick.editor import LeaveEditor
    ed = LeaveEditor(cal, {date(2026, 12, 2): Leave("事假"), date(2026, 12, 3): Leave("病假", "上午")},
                     date(2026, 12, 1), None,
                     lambda y, m: (Decimal(1333), Decimal(34637), 1))
    con = Console(width=80, record=True)
    con.print(ed.panel)
    out = con.export_text()
    assert "2026 年 12 月" in out and " 2事 " in out and " 3病½" in out and "34,637" in out


def test_key_parsing():
    from paytick.keys import parse
    assert parse("\x1b[A") == ("up", "")
    assert parse("\x1b[Cl") == ("right", "l")
    assert parse("\x1b") == ("esc", "")
    assert parse("\x1b[3~") == ("delete", "")
    assert parse("\r") == ("enter", "")
    assert parse(" q") == ("space", "q")


def test_half_day_deduction(cfg, cal):
    m = build_model(cfg, cal, 2026, 12, HALF_AM)
    assert m.leave_deduction_on(date(2026, 12, 3)) == 333  # 1333.33 × 0.5 天 × 50%
    assert m.leave_days == Decimal("0.5")
    assert m.expected == 35970 - 333


def test_half_day_am_leave_flow(cfg, cal):
    def snap(ts):
        return snapshot(cfg, cal, at(f"2026-12-03 {ts}"), set(), leaves=HALF_AM)

    m = snap("08:00:00").model
    afternoon = m.per_second * 5 * 3600  # 下午 5 小時照常逐秒賺
    lump = m.pay_on(date(2026, 12, 3)) - afternoon  # 上午請假那段一開始就計入
    s = snap("10:00:00")
    assert s.status == "請假・病假（上午）" and s.per_second_now == 0
    assert s.today_earned == lump
    s = snap("12:30:00")
    assert s.status == "休息時間" and s.today_earned == lump  # 請完上午假接著午休
    s = snap("14:00:00")
    assert s.status == "上班中・下午"
    assert round(s.today_earned, 6) == round(lump + m.per_second * 3600, 6)
    assert s.day_progress == pytest.approx(1 / 5)
    s = snap("18:00:00")
    assert s.status == "已下班" and s.today_earned == m.pay_on(date(2026, 12, 3))


def test_half_day_pm_leave(cfg, cal):
    lv = {date(2026, 12, 3): Leave("事假", "下午")}
    s = snapshot(cfg, cal, at("2026-12-03 10:00:00"), set(), leaves=lv)
    assert s.status == "上班中・上午"
    s = snapshot(cfg, cal, at("2026-12-03 15:00:00"), set(), leaves=lv)
    assert s.status == "請假・事假（下午）" and s.per_second_now == 0
    s = snapshot(cfg, cal, at("2026-12-03 19:00:00"), set(), leaves=lv)
    assert s.today_earned == s.model.daily - 667  # 1333.33 × 0.5 天，事假全扣


def test_half_day_without_break_splits_midpoint(tmp_path, cal):
    d = dict(BASE, schedule={"start": "09:00", "end": "17:00", "break_start": "", "break_end": ""})
    c = cfgmod.from_dict(d, tmp_path / "c.toml")
    s = snapshot(c, cal, at("2026-12-03 12:59:00"), set(), leaves={date(2026, 12, 3): Leave("特休", "下午")})
    assert s.status == "上班中・上午"
    s = snapshot(c, cal, at("2026-12-03 13:00:00"), set(), leaves={date(2026, 12, 3): Leave("特休", "下午")})
    assert s.status == "請假・特休（下午）"


def test_month_end_with_half_days(cfg, cal):
    lv = {date(2026, 12, 3): Leave("病假", "上午"), date(2026, 12, 9): Leave("事假", "下午"),
          date(2026, 12, 10): Leave("事假")}
    s = snapshot(cfg, cal, at("2026-12-31 23:00:00"), set(), leaves=lv)
    assert round(s.month_earned, 6) == round(s.model.expected, 6)


def test_old_leaves_format_still_loads(tmp_path):
    from paytick.leave import load_leaves
    (tmp_path / "leaves.json").write_text('{"2026-12-02": "事假", "2026-12-03": {"type": "病假", "half": "上午"},'
                                          ' "2026-12-04": "亂寫"}', encoding="utf-8")
    assert load_leaves(tmp_path / "config.toml") == {date(2026, 12, 2): Leave("事假"),
                                                      date(2026, 12, 3): Leave("病假", "上午")}
