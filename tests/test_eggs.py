"""隨機彩蛋與秘技。"""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from rich.cells import cell_len

from paytick import eggs, marquee as mq
from paytick.earnings import TZ, snapshot
from paytick.ui import Dashboard, Fx

from helpers import at


def _eggs_between(cfg, cal, t0, t1, step=1.0):
    """從 t0 跑到 t1（每 step 秒一幀），收集所有彩蛋文字。"""
    from datetime import timedelta as _td
    box, out = eggs.EggBox(), []
    t, end = at(t0), at(t1)
    while t <= end:
        e = box.check(snapshot(cfg, cal, t, set()))
        if e:
            out.append((t.strftime("%H:%M:%S"), e.text))
        t += _td(seconds=step)
    return out


def test_egg_special_moments(cfg, cal):
    got = _eggs_between(cfg, cal, "2026-11-27 13:13:58", "2026-11-27 13:14:02")
    assert ("13:14:00", eggs.MOMENTS[2][4]) in got
    # 週五 15:00 是 TGIF，不是下午茶
    got = _eggs_between(cfg, cal, "2026-11-27 14:59:59", "2026-11-27 15:00:01")
    assert [t for _, t in got] == [eggs.MOMENTS[3][4]]
    got = _eggs_between(cfg, cal, "2026-11-26 14:59:59", "2026-11-26 15:00:01")
    assert [t for _, t in got] == [eggs.MOMENTS[4][4]]


def test_egg_lucky_amount_and_month(cfg, cal):
    # 秒薪約 0.0606：今日累積在 09:00 + 520/0.0606 秒左右跨過 520
    s = snapshot(cfg, cal, at("2026-11-27 09:00:00"), set())
    sec = int(520 / s.per_second)
    t = at("2026-11-27 09:00:00") + timedelta(seconds=sec - 1)
    box = eggs.EggBox()
    box.check(snapshot(cfg, cal, t, set()))
    e = box.check(snapshot(cfg, cal, t + timedelta(seconds=2), set()))
    assert e and "520" in e.text
    # 本月跨過一個萬
    box = eggs.EggBox()
    base = snapshot(cfg, cal, at("2026-11-27 10:00:00"), set())
    from dataclasses import replace
    box.check(replace(base, month_earned=Decimal("29999.9")))
    e = box.check(replace(base, now=base.now + timedelta(seconds=1), month_earned=Decimal("30000.1")))
    assert e and "30,000" in e.text


def test_egg_random_is_reproducible_and_skips_gaps(cfg, cal):
    day = date(2026, 11, 27)
    picks = [eggs.slot_egg(day, n) for n in range(54, 108)]  # 09:00–18:00
    assert picks == [eggs.slot_egg(day, n) for n in range(54, 108)]  # 同樣的種子 → 同樣結果
    hits = [p for p in picks if p]
    assert 5 <= len(hits) <= 30  # 約 3 成
    at_sec, _ = hits[0]
    t = datetime.combine(day, time(0), TZ) + timedelta(seconds=at_sec)
    box = eggs.EggBox()
    box.check(snapshot(cfg, cal, t - timedelta(seconds=1), set()))
    assert box.check(snapshot(cfg, cal, t, set())) is not None
    # 跳過太多時間（例如剛睡醒）不觸發
    box = eggs.EggBox()
    box.check(snapshot(cfg, cal, t - timedelta(seconds=30), set()))
    assert box.check(snapshot(cfg, cal, t, set())) is None


def test_egg_no_quotes_outside_work(cfg, cal):
    got = _eggs_between(cfg, cal, "2026-11-27 19:00:00", "2026-11-27 21:00:00", step=1.0)
    assert got == []  # 下班後沒有隨機小語（也沒有特別時刻）


def test_egg_texts_fit_banner(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 10:00:00"), set())
    ps = s.per_second
    vals = dict(blink="0.0182", sec10="0.61", min1="3.64", min3="10.91", min4="14.55", min5="18.18",
                today="12,345.67")
    texts = [q.format(**vals) for q in eggs.QUOTES] + list(eggs.LUCKY.values())
    texts += [m[4] for m in eggs.MOMENTS] + [eggs.GOLD, eggs.SECRET_TEXT, "🎊 本月累積突破 NT$ 100,000！"]
    for text in texts:
        assert cell_len(f" {text} ") <= 60, text
    assert ps > 0


def test_secret_marquee_and_dashboard_egg(cfg, cal):
    parts = mq.render("unicorn", 3, 60, True)
    assert cell_len("".join(p for p, _ in parts)) == 60 and len(parts) > 3
    assert mq.next_style("unicorn") == "coin"
    s = snapshot(cfg, cal, at("2026-11-27 13:13:59"), set())
    d = Dashboard(s.model)
    fx = Fx(animate=True, ms=False)
    d.update(s, fx)
    fx.phase = 1
    d.update(snapshot(cfg, cal, at("2026-11-27 13:14:00"), set()), fx)
    assert "13:14" in d.stream.plain
    d.secret(fx)
    assert d.marquee == "unicorn"
    off = Dashboard(s.model, eggs=False)
    off.update(s, fx)
    fx.phase = 2
    off.update(snapshot(cfg, cal, at("2026-11-27 13:14:00"), set()), fx)
    assert "13:14" not in off.stream.plain
