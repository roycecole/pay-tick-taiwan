"""薪資單對帳：paytick verify。"""

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from typer.testing import CliRunner

from paytick import cli
from paytick.earnings import build_model
from paytick.leave import Leave
from paytick.verify import diagnose


def _pay(cfg, cal, leaves=None, month=11):
    return build_model(cfg, cal, 2026, month, leaves or {}).expected.quantize(Decimal(1))


def _labels(v):
    return " | ".join(f.label for f in v.findings)


def test_match_within_one_yuan(cfg, cal):
    pay = _pay(cfg, cal)
    assert diagnose(cfg, cal, {}, 2026, 11, pay).matches
    assert diagnose(cfg, cal, {}, 2026, 11, pay + 1).matches
    assert not diagnose(cfg, cal, {}, 2026, 11, pay + 2).matches


def test_finds_company_not_deducting_labor(cfg, cal):
    actual = _pay(replace(cfg, labor_grade=-1), cal)
    v = diagnose(cfg, cal, {}, 2026, 11, actual)
    assert v.diff > 0 and "勞保沒有扣" in _labels(v)


def test_finds_different_grade_and_dependents(cfg, cal):
    grade = build_model(cfg, cal, 2026, 11).deductions.nhi_grade
    table_grades = [g for g in (40100, 42000, 43900, 45800) if g != grade]
    actual = _pay(replace(cfg, nhi_grade=table_grades[0]), cal)
    v = diagnose(cfg, cal, {}, 2026, 11, actual)
    assert f"健保投保金額申報 {table_grades[0]:,}" in _labels(v)
    v = diagnose(cfg, cal, {}, 2026, 11, _pay(replace(cfg, nhi_dependents=2), cal))
    assert "健保眷屬 2 人" in _labels(v)


def test_finds_leave_not_deducted(cfg, cal):
    leaves = {date(2026, 11, 10): Leave("事假", "全天"), date(2026, 11, 11): Leave("事假", "全天")}
    actual = _pay(cfg, cal)  # 薪資單完全沒扣請假
    v = diagnose(cfg, cal, leaves, 2026, 11, actual)
    assert "請假沒有扣薪" in _labels(v)
    one = _pay(cfg, cal, {date(2026, 11, 11): Leave("事假", "全天")})
    assert "11/10 的事假沒有扣薪" in _labels(diagnose(cfg, cal, leaves, 2026, 11, one))


def test_difference_of_whole_days(cfg, cal):
    actual = _pay(cfg, cal) - cfg.monthly_salary / 30 * 2  # 少兩天日薪，但沒有任何請假紀錄
    v = diagnose(cfg, cal, {}, 2026, 11, actual.quantize(Decimal(1)))
    assert "少約 2 天日薪" in _labels(v)


def test_no_explanation(cfg, cal):
    v = diagnose(cfg, cal, {}, 2026, 11, _pay(cfg, cal) + 123)
    assert not v.matches and v.findings == ()


def test_hourly_hours_off(tmp_path, cal):
    from paytick import config as cfgmod
    from test_hourly import HOURLY
    cfg = cfgmod.from_dict(HOURLY, tmp_path / "config.toml")
    m = build_model(cfg, cal, 2026, 12)
    actual = (m.expected + m.rate * m.factor * Decimal("1.5")).quantize(Decimal(1))
    assert "多約 1.5 小時" in _labels(diagnose(cfg, cal, {}, 2026, 12, actual))


def _run(cfg, *args):
    return CliRunner().invoke(cli.app, ["verify", *args, "-c", str(cfg.path), "--at", "2026-12-02 10:00"])


def test_cli_verify(cfg, cal):
    cfg.path.write_text(cli.cfgmod.render_toml(cfg))
    pay = _pay(cfg, cal)
    r = _run(cfg, f"{pay:,}")  # 預設上個月 = 11 月，千分位逗號也能讀
    assert r.exit_code == 0 and "相符" in r.output
    r = _run(cfg, str(pay + 500), "-m", "2026-11")
    assert "比工具多 NT$ 500" in r.output
    assert _run(cfg, "abc").exit_code != 0
    assert _run(cfg, "1", "-m", "2026-13").exit_code != 0
