"""儀表板：渲染優化、戰利品、放假倒數、工作區塊與午休、跑馬燈與迷你模式。"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from rich.cells import cell_len
from rich.console import Console

from paytick import config as cfgmod, marquee as mq
from paytick.breaks import find_breaks
from paytick.earnings import snapshot, split_blocks
from paytick.leave import Leave
from paytick.treats import DEFAULT_TREATS, Treat, TreatLadder, fmt_duration
from paytick.ui import Dashboard, Fx, _block_texts, _lunch_texts, dashboard

from helpers import BASE, HALF_AM, _lines, at


LADDER = TreatLadder((Treat("便當", Decimal(100)), Treat("珍奶", Decimal(50)), Treat("火鍋", Decimal(500))))


def test_dayplan_matches_snapshot(cfg, cal):
    from paytick.earnings import plan_day
    plan = plan_day(cfg, cal, date(2026, 11, 27), set())
    for ts in ("2026-11-27 08:00:00", "2026-11-27 14:30:00.250", "2026-11-27 20:00:00"):
        assert plan.at(at(ts)) == snapshot(cfg, cal, at(ts), set())


def test_dashboard_skips_unchanged_frames(cfg, cal):
    from paytick.earnings import plan_day
    from paytick.ui import Dashboard, Fx
    plan = plan_day(cfg, cal, date(2026, 11, 27), set())
    dash = Dashboard(plan.model)
    fx = Fx(animate=True, ms=False)
    # 下班後只顯示到秒：同一秒內的第二幀不需重畫，跨秒才重畫
    assert dash.update(plan.at(at("2026-11-27 19:00:00.100")), fx)
    assert not dash.update(plan.at(at("2026-11-27 19:00:00.900")), fx)
    assert dash.update(plan.at(at("2026-11-27 19:00:01.000")), fx)
    # 上班中顯示毫秒：每幀都不同
    fx.ms = True
    assert dash.update(plan.at(at("2026-11-27 14:30:00.000")), fx)
    assert dash.update(plan.at(at("2026-11-27 14:30:00.033")), fx)


def test_ladder_sorted_and_levels():
    assert [t.name for t in LADDER.treats] == ["珍奶", "便當", "火鍋"]
    s = LADDER.status(Decimal(0))
    assert s.got is None and s.next.name == "珍奶" and s.remaining == 50 and s.tier == 0
    s = LADDER.status(Decimal(50))  # 剛好等於價格就算解鎖
    assert s.got.name == "珍奶" and s.got_count == 1 and s.next.name == "便當" and s.tier == 1
    s = LADDER.status(Decimal(250))
    assert s.got.name == "便當" and s.got_count == 2 and s.next.name == "火鍋"
    assert s.remaining == 250 and s.progress == pytest.approx(150 / 400)


def test_ladder_beyond_top_keeps_going():
    s = LADDER.status(Decimal(1200))
    assert s.got.name == "火鍋" and s.got_count == 2
    assert s.next.name == "火鍋" and s.next_count == 3 and s.remaining == 300
    assert s.tier == 4  # 3 個等級 + 第 2 個火鍋
    assert LADDER.status(Decimal(1500)).tier == 5


def test_fmt_duration():
    assert fmt_duration(0.2) == "1秒"
    assert fmt_duration(45) == "45秒"
    assert fmt_duration(192) == "3分12秒"
    assert fmt_duration(3720) == "1時02分"


def test_treats_config(tmp_path):
    d = dict(BASE, treats={"enabled": True, "items": [{"name": "咖啡", "price": 80, "icon": "☕"}]})
    c = cfgmod.from_dict(d, tmp_path / "c.toml")
    assert c.treats == (Treat("咖啡", Decimal(80), "☕"),)
    assert cfgmod.from_dict(BASE).treats == DEFAULT_TREATS  # 沒寫就用預設
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict(dict(BASE, treats={"items": [{"name": "壞掉"}]}))
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict(dict(BASE, treats={"items": [{"name": "免費", "price": 0}]}))
    p = tmp_path / "round.toml"
    cfgmod.save_config(c, p)
    assert cfgmod.load_config(p).treats == c.treats


def test_dashboard_treat_rows_and_unlock_banner(cfg, cal):
    from rich.console import Console
    from paytick.earnings import plan_day
    from paytick.ui import Dashboard, Fx
    plan = plan_day(cfg, cal, date(2026, 11, 27), set())
    dash = Dashboard(plan.model, TreatLadder(DEFAULT_TREATS))
    fx = Fx(phase=0.0, ms=False)
    # 秒薪 ≈ 0.059474：09:18:12 約 64.95 元（還沒到珍奶 65），09:18:13 約 65.01 元
    dash.update(plan.at(at("2026-11-27 09:18:12")), fx)
    con = Console(width=80, record=True)
    con.print(dash.panel)
    out = con.export_text()
    assert "還沒解鎖" in out and "珍奶" in out and "再 1秒" in out
    fx.phase = 1.0
    dash.update(plan.at(at("2026-11-27 09:18:13")), fx)
    con.print(dash.panel)
    assert "解鎖 🧋 珍奶" in con.export_text()
    fx.phase = 5.0  # 3 秒後橫幅消失
    dash.update(plan.at(at("2026-11-27 09:18:18")), fx)
    con.print(dash.panel)
    assert "解鎖" not in con.export_text().split("已解鎖")[0]


def test_dashboard_without_treats(cfg, cal):
    from rich.console import Console
    from paytick.ui import dashboard
    con = Console(width=80, record=True)
    con.print(dashboard(snapshot(cfg, cal, at("2026-11-27 14:30:00"), set())))
    assert "戰利品" not in con.export_text()


def test_treat_out_of_reach_today(cfg, cal):
    from rich.console import Console
    from paytick.ui import dashboard
    con = Console(width=80, record=True)
    # 17:00 已賺約 1,498，最多到日薪 1,712.86，下一個 1,800 今天到不了
    con.print(dashboard(snapshot(cfg, cal, at("2026-11-27 17:00:00"), set()), ladder=TreatLadder(DEFAULT_TREATS)))
    assert "今天到不了" in con.export_text()


def test_next_weekend_countdown(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 14:30:00"), set())  # 週五
    assert s.breaks.current is None
    assert (s.breaks.next.start, s.breaks.next.days, s.breaks.next.name) == (date(2026, 11, 28), 2, "週末")
    assert s.off_countdown == timedelta(hours=3, minutes=30)  # 到 18:00 下班
    assert snapshot(cfg, cal, at("2026-11-27 19:00:00"), set()).off_countdown == timedelta(0)


def test_in_weekend(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-29 10:00:00"), set())  # 週日
    assert s.breaks.current.start == date(2026, 11, 28) and s.breaks.current.end == date(2026, 11, 29)
    assert s.off_countdown is None and s.breaks.next.start == date(2026, 12, 5)


def test_next_long_weekend_named(cal):
    b = find_breaks(cal, date(2026, 11, 27))
    assert b.next_long.name == "行憲紀念日連假" and b.next_long.start == date(2026, 12, 25) and b.next_long.days == 3
    b = find_breaks(cal, date(2027, 1, 20))
    assert b.next_long.name == "春節連假" and b.next_long.days == 7
    b = find_breaks(cal, date(2026, 12, 28))
    assert b.next_long.name == "元旦連假" and b.next_long.start == date(2027, 1, 1)
    b = find_breaks(cal, date(2026, 10, 1))
    assert b.next_long.name == "國慶連假"


def test_in_long_break(cal):
    b = find_breaks(cal, date(2027, 2, 6))
    assert b.current.name == "春節連假" and b.current.is_long
    assert b.next_long.name == "228連假"


def test_leave_makes_long_weekend(cal):
    b = find_breaks(cal, date(2026, 12, 1), {date(2026, 12, 4): Leave("特休")})
    assert b.next.start == date(2026, 12, 4) and b.next.days == 3 and b.next.name == "請假連休"
    assert b.next_long == b.next
    # 半天假不算放假
    b = find_breaks(cal, date(2026, 12, 1), {date(2026, 12, 4): Leave("特休", "下午")})
    assert b.next.start == date(2026, 12, 5)


def test_half_day_pm_leave_moves_off_time(cfg, cal):
    s = snapshot(cfg, cal, at("2026-12-04 10:00:00"), set(), leaves={date(2026, 12, 4): Leave("特休", "下午")})
    assert s.off_countdown == timedelta(hours=2)  # 12:00 就開始放


def test_break_rows_render(cfg, cal):
    from rich.console import Console
    from paytick.ui import dashboard
    con = Console(width=80, record=True)
    for ts in ("2026-11-27 14:30:00", "2026-11-28 10:00:00", "2027-02-06 10:00:00", "2026-11-27 19:00:00"):
        con.print(dashboard(snapshot(cfg, cal, at(ts), set())))
    out = con.export_text()
    assert "0 天 03:30:00" in out and "11/28（六）起放 2 天" in out
    assert "行憲紀念日連假 12/25 起 3 天" in out
    assert "放假中" in out and "還剩 2 天，11/30 上班" in out
    assert "連假中" in out and "春節連假 到 2/10，共 7 天" in out
    assert "開始放假" in out


def test_split_blocks_merges_short_tail():
    h = 3600
    # 08:30–12:00 切 60 分：最後 30 分鐘（剛好半段）自成一段
    assert len(split_blocks(((int(8.5 * h), 12 * h),), h)) == 4
    # 08:30–11:50：最後 20 分鐘不到半段，併進前一段
    assert split_blocks(((int(8.5 * h), 11 * h + 3000),), h)[-1] == (int(10.5 * h), 11 * h + 3000, 0)
    # 剛好整除、兩個時段
    b = split_blocks(((9 * h, 12 * h), (13 * h, 18 * h)), h)
    assert len(b) == 8 and b[3] == (13 * h, 14 * h, 1)
    assert split_blocks(((9 * h, 12 * h),), 0) == ()


@pytest.mark.parametrize(
    "ts,status,no,done,left",
    [
        ("08:00:00", "上班前", 0, 0, None),
        ("09:00:00", "上班中・上午", 1, 0, 3600),
        ("10:15:00", "上班中・上午", 2, 1, 2700),
        ("12:00:00", "休息時間", 0, 3, None),
        ("13:30:00", "上班中・下午", 4, 3, 1800),
        ("18:00:00", "已下班", 0, 8, None),
    ],
)
def test_blocks_and_period_status(cfg, cal, ts, status, no, done, left):
    s = snapshot(cfg, cal, at(f"2026-11-27 {ts}"), set())
    assert s.status == status and s.block_no == no and s.blocks_done == done
    assert s.working == status.startswith("上班中")
    if left is not None:
        assert s.block_left == pytest.approx(left)


def test_lunch_countdown(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 11:00:00"), set())
    assert s.lunch_left == pytest.approx(3600)
    assert _lunch_texts(s) == ("1:00:00 後", "yellow", "12:00–13:00 休 60 分鐘")
    s = snapshot(cfg, cal, at("2026-11-27 12:45:00"), set())
    assert s.lunch_left == pytest.approx(900) and s.per_second_now == 0
    assert _lunch_texts(s)[0] == "剩 15:00"
    s = snapshot(cfg, cal, at("2026-11-27 14:00:00"), set())
    assert s.lunch_left is None and _lunch_texts(s)[0] == "✓ 已休息"


def test_blocks_follow_half_day_leave(cfg, cal):
    am = snapshot(cfg, cal, at("2026-12-03 10:00:00"), set(), leaves=HALF_AM)
    assert len(am.blocks) == 5 and am.block_no == 0  # 上午請假：只有下午 5 段
    pm = snapshot(cfg, cal, at("2026-12-03 10:00:00"), set(),
                  leaves={date(2026, 12, 3): Leave("事假", "下午")})
    assert len(pm.blocks) == 3 and pm.lunch is None  # 下午請假：中午直接走，沒有午休
    full = snapshot(cfg, cal, at("2026-12-03 10:00:00"), set(),
                    leaves={date(2026, 12, 3): Leave("特休")})
    assert full.blocks == () and _block_texts(full)[0] == (("—", "dim"),)


def test_block_bar_text(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 13:30:00"), set())
    parts, note = _block_texts(s)
    assert "".join(p for p, _ in parts) == "███┊▅░░░░"  # 上午 3 段完成、下午第 1 段過半
    assert note == "第 4/8 段  剩 30:00"
    s = snapshot(cfg, cal, at("2026-11-27 19:00:00"), set())
    assert _block_texts(s)[1] == "8 段全部完成 ✓"


def test_block_and_lunch_banners(cfg, cal):
    d = Dashboard(snapshot(cfg, cal, at("2026-11-27 09:59:59"), set()).model)
    fx = Fx(animate=False, ms=False)
    d.update(snapshot(cfg, cal, at("2026-11-27 09:59:59"), set()), fx)
    assert d._banner == ""  # 第一幀只記錄
    fx.phase = 1
    d.update(snapshot(cfg, cal, at("2026-11-27 10:00:00"), set()), fx)
    assert "完成第 1/8 段" in d.stream.plain
    fx.phase = 10
    d.update(snapshot(cfg, cal, at("2026-11-27 11:59:59"), set()), fx)
    fx.phase = 11
    d.update(snapshot(cfg, cal, at("2026-11-27 12:00:00"), set()), fx)
    assert "午休時間到" in d.stream.plain  # 同時完成第 3 段，午休提示優先


def test_blocks_disabled(tmp_path, cal):
    c = cfgmod.from_dict(dict(BASE, blocks={"minutes": 0}), tmp_path / "c.toml")
    assert snapshot(c, cal, at("2026-11-27 10:00:00"), set()).blocks == ()
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict(dict(BASE, blocks={"minutes": 5}), tmp_path / "c.toml")


@pytest.mark.parametrize("style", [k for k, _ in mq.STYLES])
def test_marquee_width_is_exact(style):
    for shift in range(0, 40, 3):
        for live in (True, False):
            parts = mq.render(style, shift, 60, live, "加油 Go！")
            assert cell_len("".join(t for t, _ in parts)) == 60
    # 會動的樣式：不同時間畫面不同（星空原地閃爍也算）
    a = mq.render(style, 0, 60, True)
    b = mq.render(style, 5, 60, True)
    assert a != b


def test_marquee_static_when_not_live():
    parts = mq.render("rainbow", 7, 60, False)
    assert len(parts) == 1 and parts[0][1] == "grey35"
    assert len(mq.render("rainbow", 7, 60, True)) > 10  # 彩虹有很多色段


def test_marquee_cycle_and_unknown():
    keys = [k for k, _ in mq.STYLES]
    assert len(keys) == 8
    seen, st = [], "coin"
    for _ in range(8):
        st = mq.next_style(st)
        seen.append(st)
    assert set(seen) == set(keys) and st == "coin"
    assert mq.render("nope", 0, 10, True)[0][1] == "gold3"  # 不認得的名稱用金幣


def test_display_config_and_set_display(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('[salary]\nmonthly = 40000\n\n[display]\nmini = false   # 註解\nmarquee = "coin"\n\n[treats]\nenabled = true\n', encoding="utf-8")
    cfgmod.set_display(p, "marquee", "fish")
    cfgmod.set_display(p, "mini", True)
    text = p.read_text(encoding="utf-8")
    assert "mini = true   # 註解" in text and "[treats]\nenabled = true" in text
    c = cfgmod.load_config(p)
    assert c.mini and c.marquee == "fish"
    p.write_text("[salary]\nmonthly = 40000\n", encoding="utf-8")  # 沒有 [display]：加在最後
    cfgmod.set_display(p, "marquee", "wave")
    assert cfgmod.load_config(p).marquee == "wave"
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.from_dict(dict(BASE, display={"marquee": "unicorn"}))
    assert "marquee = \"coin\"" in cfgmod.render_toml(cfgmod.from_dict(BASE))


def test_mini_mode_panel(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 10:15:00"), set())
    d = Dashboard(s.model, mini=True)
    d.update(s, Fx(animate=False, ms=False))
    lines = _lines(d.panel)
    assert len(lines) == 6
    assert "今日 NT$" in lines[2] and "第 2/8 段" in lines[4] and "下班 7:45:00" in lines[4]
    d.toggle_mini()
    assert d.update(s, Fx(animate=False, ms=False))  # 換版面一定要重畫
    assert len(_lines(d.panel)) > 15
    lunch = snapshot(cfg, cal, at("2026-11-27 12:20:00"), set())
    d.toggle_mini()
    d.update(lunch, Fx(animate=False, ms=False))
    assert "午休剩 40:00" in _lines(d.panel)[4]


def test_cycle_marquee_shows_banner(cfg, cal):
    s = snapshot(cfg, cal, at("2026-11-27 10:15:00"), set())
    d = Dashboard(s.model)
    fx = Fx(animate=True, ms=False)
    d.update(s, fx)
    assert d.cycle_marquee(fx) == "fish"
    d.update(s, fx)
    assert "跑馬燈：🐟 魚群" in d.stream.plain
    fx.phase = 10  # 橫幅 3 秒後消失，換成魚群
    d.update(s, fx)
    assert "><>" in d.stream.plain


def test_last_month_row(cfg, cal, cfg_started):
    from paytick.cli import _last_month
    from paytick.earnings import build_model
    s = snapshot(cfg, cal, at("2026-12-01 10:00:00"), set())
    last = _last_month(cfg, cal, s.model, {})
    assert (last.year, last.month) == (2026, 11)
    text = "\n".join(_lines(dashboard(s, last=last)))
    nov = build_model(cfg, cal, 2026, 11)
    assert "上月實領" in text and f"{nov.expected:,.0f}" in text
    assert "11 月全月 · 計薪 21 天" in text
    # 沒傳上月模型（或上月還沒到職）就不顯示這一行
    assert "上月實領" not in "\n".join(_lines(dashboard(s)))
    assert _last_month(cfg_started, cal, build_model(cfg_started, cal, 2026, 11), {}) is None
    # 上月到職：說明寫「到職起」
    s2 = snapshot(cfg_started, cal, at("2026-12-01 10:00:00"), set())
    text = "\n".join(_lines(dashboard(s2, last=_last_month(cfg_started, cal, s2.model, {}))))
    assert "11 月到職起" in text
    # 一月看上個月 = 去年十二月
    jan = build_model(cfg, cal, 2027, 1)
    assert (_last_month(cfg, cal, jan, {}).year, _last_month(cfg, cal, jan, {}).month) == (2026, 12)


def test_homepage_shown_and_clickable(cfg, cal):
    from rich.console import Console
    s = snapshot(cfg, cal, at("2026-12-01 10:00:00"), set())
    assert "paytick.shyetech.com" in "\n".join(_lines(dashboard(s)))
    con = Console(width=70, force_terminal=True, color_system="standard", record=False)
    with con.capture() as cap:
        con.print(dashboard(s))
    assert "\x1b]8;" in cap.get() and "https://paytick.shyetech.com/" in cap.get()  # 終端機超連結（OSC 8）
