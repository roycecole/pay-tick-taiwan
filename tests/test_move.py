"""久坐提醒。"""

import pytest

from rich.cells import cell_len

from paytick import config as cfgmod
from paytick.earnings import snapshot
from paytick.move import MoveCoach, TIPS
from paytick.ui import Dashboard, Fx, dashboard

from helpers import BASE, _lines, at


def _run_coach(cfg, cal, coach, t0, t1, step=1):
    """從 t0 跑到 t1，回傳 [(時間, 建議), ...]。"""
    from datetime import timedelta as _td
    out, t, end = [], at(t0), at(t1)
    while t <= end:
        tip = coach.check(snapshot(cfg, cal, t, set()))
        if tip:
            out.append((t.strftime("%H:%M:%S"), tip))
        t += _td(seconds=step)
    return out


def test_move_reminds_every_interval_and_resets_at_lunch(cfg, cal):
    coach = MoveCoach(50)
    got = _run_coach(cfg, cal, coach, "2026-11-27 08:59:00", "2026-11-27 15:00:00", step=5)
    # 上午 09:00 開工 → 09:50、10:40、11:30；12:00 午休歸零；13:00 開工 → 13:50、14:40
    assert [t for t, _ in got] == ["09:50:00", "10:40:00", "11:30:00", "13:50:00", "14:40:00"]
    assert [tip for _, tip in got] == list(TIPS[:5])  # 輪流出現


def test_move_start_midway_and_moved(cfg, cal):
    coach = MoveCoach(50)
    s = snapshot(cfg, cal, at("2026-11-27 10:00:00"), set())
    assert coach.check(s) is None  # 程式中途打開：不會馬上提醒
    assert coach.left(s) == 40 * 60 and coach.sat(s) == 10 * 60  # 對齊 09:50，下一次 10:40
    s2 = snapshot(cfg, cal, at("2026-11-27 10:20:00"), set())
    assert coach.moved(s2) and coach.left(s2) == 50 * 60  # 按空白鍵：從現在重新計時
    assert coach.check(snapshot(cfg, cal, at("2026-11-27 10:40:00"), set())) is None
    assert coach.check(snapshot(cfg, cal, at("2026-11-27 11:10:00"), set())) is not None
    assert not coach.moved(snapshot(cfg, cal, at("2026-11-27 12:30:00"), set()))  # 午休中按空白鍵沒作用


def test_move_sleep_gap_fires_once(cfg, cal):
    coach = MoveCoach(30)
    assert coach.check(snapshot(cfg, cal, at("2026-11-27 09:10:00"), set())) is None
    # 電腦睡了 2 小時：只補一次，下一次從最近的提醒點（11:00）往後算
    assert coach.check(snapshot(cfg, cal, at("2026-11-27 11:05:00"), set())) is not None
    s = snapshot(cfg, cal, at("2026-11-27 11:05:01"), set())
    assert coach.check(s) is None and coach.left(s) == pytest.approx(25 * 60 - 1)


def test_move_dashboard_row_banner_and_ring(cfg, cal):
    coach = MoveCoach(50)
    s = snapshot(cfg, cal, at("2026-11-27 09:49:59"), set())
    d = Dashboard(s.model, move=coach)
    fx = Fx(animate=True, ms=False)
    d.update(s, fx)
    assert d.move_val.plain == "再 00:01" and not d.ring
    fx.phase = 1
    s = snapshot(cfg, cal, at("2026-11-27 09:50:00"), set())
    d.update(s, fx)
    assert d.ring and TIPS[0] in d.stream.plain and "該起來動了" in d.move_val.plain
    fx.phase = 2
    d.moved(s, fx)
    d.update(snapshot(cfg, cal, at("2026-11-27 09:50:01"), set()), fx)
    assert "很好" in d.stream.plain and d.move_val.plain.startswith("再 49:")
    lines = _lines(d.panel)
    assert all(cell_len(x) <= 64 for x in lines) and any("空白 動過" in x for x in lines)
    assert not any("久坐提醒" in x for x in _lines(dashboard(s)))  # 沒開就不顯示


def test_move_config(tmp_path):
    c = cfgmod.from_dict(dict(BASE, move={"minutes": 30, "bell": True}))
    assert (c.move_enabled, c.move_minutes, c.move_bell) == (True, 30, True)
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict(dict(BASE, move={"minutes": 5}))
    p = tmp_path / "c.toml"
    cfgmod.save_config(c, p)
    assert cfgmod.load_config(p).move_minutes == 30
