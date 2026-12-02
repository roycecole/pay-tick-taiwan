"""PayTick 指令入口。

使用 Typer 建立指令：函式的參數會自動變成命令列選項，docstring 會變成 --help 說明。
    paytick              即時儀表板（main）
    paytick breakdown    薪資明細
    paytick checkin      手動簽到
    paytick config       問答式設定
    paytick goals        存錢目標（add 新增、remove 刪除）
    paytick shift        時薪制班表（set 指定某天、off 不上班、clear 回到每週班表）
"""

from __future__ import annotations

import gc
import time as _time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.text import Text

from . import config as cfgmod
from .earnings import TZ, build_model, calendar_for, count_checkin_days, plan_day, start_day
from .goals import Goal, GoalBook
from .leave import load_leaves, save_leaves
from .marquee import STYLE_NAMES
from .move import MoveCoach
from .ui import breakdown as render_breakdown
from .treats import TreatLadder
from . import HOMEPAGE
from .ui import Dashboard, Fx, dashboard, money
from .workcal import HOLIDAY_RULES, WorkCalendar



def _utf8_output() -> None:
    """輸出被導向檔案或管線時，確保用 UTF-8。

    Windows 在終端機裡會用 Unicode 輸出，但導向檔案（paytick --once > out.txt）或管線時，
    Python 會改用舊的地區編碼（例如 cp950、cp1252），印到 emoji 或部分中文就會出錯。
    """
    import sys

    for stream in (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if enc != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


_utf8_output()
app = typer.Typer(help="PayTick 薪秒跳：上班薪資秒跳計算器", epilog=f"網站與下載：{HOMEPAGE}", add_completion=False)
console = Console()

# 多個指令共用的選項，先定義一次再重複使用
ConfigOpt = typer.Option(None, "--config", "-c", help="設定檔路徑（預設自動尋找）")
AtOpt = typer.Option(None, "--at", help="以指定時間計算，例如 '2026-11-27 14:30:00'（測試用）")

IDLE_WAKE = 0.002  # 非上班時段：在每個整秒之後 2 毫秒醒來，確保秒數已經跳過去
DING_SECONDS = 0.8  # 「叮！」提示顯示多久


def _now(at: Optional[str]) -> datetime:
    """取得現在時間；有 --at 時改用指定時間（方便測試特定時刻）。"""
    if at:
        try:
            return datetime.fromisoformat(at).replace(tzinfo=TZ)
        except ValueError:
            raise typer.BadParameter("--at 格式須為 YYYY-MM-DD HH:MM[:SS]")
    return datetime.now(TZ)


def _load(path_opt: Optional[Path], allow_setup: bool = True) -> cfgmod.Config:
    """讀取設定檔；找不到時（允許的話）進入問答式設定。"""
    path = cfgmod.resolve_config_path(path_opt)
    try:
        return cfgmod.load_config(path)
    except FileNotFoundError:
        if not allow_setup:
            console.print(f"[red]找不到設定檔：{path}[/]，請先執行 [bold]paytick config[/]")
            raise typer.Exit(1)
        console.print(f"[yellow]尚未建立設定檔（{path}），開始問答式設定。[/]")
        return _interactive(path, None)
    except cfgmod.ConfigError as e:
        console.print(f"[red]設定檔有誤（{path}）：{e}[/]")
        raise typer.Exit(1)


def _calendar(cfg: cfgmod.Config) -> WorkCalendar:
    # 時薪制換成「看班表」的行事曆：請假畫面、放假倒數、週檢視都會跟著用班表判斷上班日
    return calendar_for(cfg, WorkCalendar(cfg.extra_holidays, cfg.extra_workdays, cfg.data_dir))


def _peak_memory_mb() -> float | None:
    """本程式最高使用過的實體記憶體（MB）。Windows 沒有 resource 模組，回傳 None。"""
    try:
        import resource
        import sys
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS 回傳 bytes，Linux 回傳 KB
    return peak / 1048576 if sys.platform == "darwin" else peak / 1024


def _last_month(cfg, cal, model, leaves):
    """上個月的 PayModel（儀表板的「上月實領」用）。上個月還沒到職就回傳 None。"""
    y, m = (model.year, model.month - 1) if model.month > 1 else (model.year - 1, 12)
    if cfg.start_date and (cfg.start_date.year, cfg.start_date.month) > (y, m):
        return None
    try:
        return build_model(cfg, cal, y, m, leaves)
    except (RuntimeError, ValueError):  # 上個月的資料檔有問題：不顯示這一行就好，不影響儀表板
        return None


def _goal_book(cfg, cal, leaves, force: bool = False) -> GoalBook | None:
    """建立存錢目標簿。設定關閉或沒有目標時回傳 None（force=True：目標檢視一律要有）。"""
    if not cfg.goals or not (cfg.goals_enabled or force):
        return None
    return GoalBook(cfg.goals, lambda y, m: build_model(cfg, cal, y, m, leaves))


def _remember(cfg, key: str, value) -> None:
    """把畫面上的切換寫回設定檔 [display]。寫入失敗（例如唯讀）不影響畫面，略過即可。"""
    if cfg.path is None:
        return
    try:
        cfgmod.set_display(cfg.path, key, value)
    except OSError:
        pass


# invoke_without_command=True：直接輸入 `paytick`（沒有子指令）時也會執行這個函式
@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    config: Optional[Path] = ConfigOpt,
    at: Optional[str] = AtOpt,
    once: bool = typer.Option(False, "--once", help="只輸出一次畫面後結束"),
    fps: int = typer.Option(30, "--fps", min=1, max=60, help="上班中每秒更新次數（預設 30，約每 33 毫秒）"),
    no_anim: bool = typer.Option(False, "--no-anim", help="關閉動態效果"),
    stats: bool = typer.Option(False, "--stats", help="離開時顯示重畫次數與記憶體用量"),
    mini: Optional[bool] = typer.Option(None, "--mini/--full", help="迷你模式／完整儀表板（預設依設定檔）"),
    marquee: Optional[str] = typer.Option(None, "--marquee", help="跑馬燈樣式：coin fish spiral rainbow wave ecg stars text"),
):
    """啟動即時儀表板（l 請假、w 週、y 年、g 存錢目標、m 迷你模式、s 換跑馬燈，q 或 Ctrl+C 離開）。"""
    if ctx.invoked_subcommand is not None:
        return  # 使用者執行的是子指令（例如 breakdown），這裡不處理
    cfg = _load(config)
    cal = _calendar(cfg)
    now = _now(at)
    # --at 模式：記住「指定時間 − 真實時間」的差，之後每幀都加上這個差，時間就會從指定時刻往前走
    offset = now - datetime.now(TZ) if at else None

    def clock() -> datetime:
        return datetime.now(TZ) + offset if offset is not None else datetime.now(TZ)

    leaves = load_leaves(cfg.path)  # {日期: Leave}，請假畫面會直接修改這個 dict

    def new_day(day, model=None):
        """跨日或請假變動時呼叫：自動簽到、重新計算當天的 DayPlan。"""
        full_leave = day in leaves and leaves[day].is_full  # 請整天假就不自動簽到
        if (cfg.auto_checkin and cal.is_workday(day) and not at and not full_leave
                and not (cfg.start_date and day < cfg.start_date)):
            cfgmod.add_checkin(cfg.path, day)
        count = count_checkin_days(cfg, cal, cfgmod.load_checkins(cfg.path), day, leaves)
        return plan_day(cfg, cal, day, set(), model, checkin_count=count, leaves=leaves)

    # 戰利品階梯：設定關閉或清單為空時為 None，儀表板就不顯示那兩行
    ladder = TreatLadder(cfg.treats) if cfg.treats_enabled and cfg.treats else None

    # 顯示設定：命令列參數優先，其次是設定檔 [display]
    if marquee is not None and marquee not in STYLE_NAMES:
        console.print(f"[red]--marquee 須為 {', '.join(STYLE_NAMES)} 其中之一[/]")
        raise typer.Exit(2)
    view = {
        "mini": cfg.mini if mini is None else mini,
        "marquee": marquee or cfg.marquee,
        "marquee_text": cfg.marquee_text,
        "eggs": cfg.easter_eggs,
    }

    # 久坐提醒只建立一次：換月、請假變動重建儀表板時沿用，「已坐多久」才不會被清掉
    coach = MoveCoach(cfg.move_minutes) if cfg.move_enabled else None

    plan = new_day(start_day(cfg, cal, now, leaves))  # 夜班凌晨打開：接續昨天那一班
    if once:
        console.print(dashboard(plan.at(now), Fx(animate=False, ms=True), ladder,
                                goals=_goal_book(cfg, cal, leaves), move=coach,
                                last=_last_month(cfg, cal, plan.model, leaves), **view))
        return

    # 只有即時模式才需要 Live、鍵盤與請假畫面，延後匯入可讓其他指令啟動快一點
    from rich.live import Live

    from .editor import CHANGED, CLOSE, LeaveEditor
    from .views import CLOSE as VIEW_CLOSE
    from .views import PeriodView
    from .eggs import KONAMI
    from .keys import KeyReader

    def month_summary(y, m):
        """請假畫面用：某月的（扣薪, 預期實領, 請假天數）。"""
        mdl = build_model(cfg, cal, y, m, leaves)
        return mdl.leave_deduction, mdl.expected, mdl.leave_days

    def make_dash(model):
        """建立儀表板。換月或請假變動要重建時，沿用目前的迷你模式與跑馬燈樣式。

        存錢目標簿也一起重建：它快取了各月的 PayModel，請假變了快取就不能再用。
        """
        return Dashboard(model, ladder, goals=_goal_book(cfg, cal, leaves), move=coach,
                         last=_last_month(cfg, cal, model, leaves), **view)

    dash = make_dash(plan.model)
    editor: LeaveEditor | None = None  # None 代表目前沒開請假畫面
    period: PeriodView | None = None  # 週／年檢視；None 代表沒開
    period_panel = None  # 週／年檢視目前的畫面（每秒重畫一次）
    period_sec = -1  # 上次重畫週／年檢視是在第幾秒
    move_sec = -1  # 開著其他畫面時，上次在背後更新儀表板是第幾秒
    recent: list[str] = []  # 最近按的 10 個鍵，用來偵測秘技
    fx = Fx(animate=not no_anim)
    t0 = _time.monotonic()  # monotonic：不受系統校時影響的計時器，適合算經過時間
    frame = 1 / fps
    last_yuan = int(plan.at(now).today_earned)
    ding_until = 0.0
    ticks = renders = key_renders = 0  # 檢查幀數、計時重畫次數、按鍵觸發的重畫次數

    def screen():
        """Live 要顯示的內容。

        開著請假畫面時只顯示月曆：儀表板加月曆超過 30 行，小終端機放不下會被截掉。
        """
        if editor:
            return editor.panel
        return period_panel if period else dash.panel

    # 啟動階段建立的物件（設定、行事曆、費率表、Rich 樣式快取……）之後都不會被釋放。
    # gc.freeze() 把它們移出垃圾回收的檢查範圍，之後每次 GC 只需要掃描新物件。
    # （PyPy 沒有這個函式，所以先檢查。）
    gc.collect()
    if hasattr(gc, "freeze"):
        gc.freeze()

    dash.update(plan.at(clock()), fx)  # 先填好第一幀，避免一開始閃過空白面板

    try:
        # auto_refresh=False：不讓 Live 自己開執行緒定時重畫，改由我們決定何時重畫
        # KeyReader：把終端機切到「逐鍵讀取」模式，離開 with 區塊時自動還原
        with KeyReader() as keys, Live(screen(), console=console, auto_refresh=False) as live:
            while True:
                now = clock()
                ticks += 1
                force = False  # 這一幀是否一定要重畫（例如剛按了鍵）

                # ---- 跨日：重建 DayPlan；換月時連同版面一起重建 ----
                # 夜班跨過午夜時，plan.covers(now) 還是 True，等下班後才換到新的一天
                if now.date() != plan.day and not plan.covers(now):
                    plan = new_day(now.date(), plan.model)
                    if plan.model is not dash.model:
                        dash = make_dash(plan.model)
                        live.update(screen())
                    last_yuan = 0

                snap = plan.at(now)  # 每幀只做這一步計算
                working = snap.working
                fx.ms = working  # 上班中才顯示毫秒；其他時段顯示到秒即可

                # ---- 「叮！」：今日累積的整數元數變大時觸發 ----
                mono = _time.monotonic()
                yuan = int(snap.today_earned)
                if yuan > last_yuan:
                    fx.ding = (fx.ding if mono < ding_until else 0) + yuan - last_yuan
                    ding_until = mono + DING_SECONDS
                    last_yuan = yuan
                elif fx.ding and mono >= ding_until:
                    fx.ding = 0
                fx.phase = mono - t0

                # ---- 只有畫面真的改變才輸出到終端機（編輯請假時儀表板不在畫面上，略過）----
                if period is not None:
                    # 週／年檢視只有「今天」的金額會變，每秒重畫一次就夠了
                    if now.second != period_sec:
                        period_sec = now.second
                        period_panel = period.render(snap)
                        live.update(period_panel, refresh=True)
                        renders += 1
                elif editor is None and dash.update(snap, fx):
                    live.refresh()
                    renders += 1
                if (period is not None or editor is not None) and dash.move and now.second != move_sec:
                    # 開著其他畫面時，儀表板在背後每秒更新一次，久坐提醒才不會停
                    move_sec = now.second
                    dash.update(snap, fx)
                if dash.ring:  # 久坐提醒剛跳出來（開著其他畫面時也照樣提醒）
                    dash.ring = False
                    if cfg.move_bell:
                        console.bell()

                # ---- 等待：下一幀的時間到，或使用者按鍵，哪個先發生就先醒來 ----
                if working:
                    # 對齊固定的影格節拍（每 1/fps 秒），避免誤差累積造成忽快忽慢
                    timeout = frame - (_time.monotonic() - t0) % frame
                else:
                    # 非上班時段畫面每秒才變一次：直接睡到下一個整秒，CPU 幾乎不用工作
                    timeout = 1 - now.microsecond / 1e6 + IDLE_WAKE
                key = keys.wait(timeout)
                if key is None:
                    continue

                # ---- 處理按鍵 ----
                if period is not None:
                    result = period.handle(key)
                    if result == VIEW_CLOSE:
                        period = None
                    elif result is not None:
                        period_panel = period.render(plan.at(clock()))
                    force = result is not None
                elif editor is None:
                    recent = (recent + [key])[-len(KONAMI):]  # 只留最後 10 個
                    if cfg.easter_eggs and tuple(recent) == KONAMI:
                        dash.secret(fx)
                        recent = []
                        force = True
                    elif key == "q":
                        break
                    elif key == "space":  # 我動過了：久坐提醒重新計時
                        dash.moved(snap, fx)
                        force = True
                    elif key == "l":
                        editor = LeaveEditor(cal, leaves, plan.day, cfg.start_date, month_summary)
                        force = True
                    elif key in ("w", "y", "g"):  # 週檢視／年檢視／存錢目標
                        period = PeriodView({"w": "week", "y": "year", "g": "goals"}[key], plan.day, cal,
                                            leaves, cfg.start_date, lambda y, m: build_model(cfg, cal, y, m, leaves),
                                            dash.goals or _goal_book(cfg, cal, leaves, force=True))
                        period_panel = period.render(snap)
                        force = True
                    elif key == "m":  # 切換迷你／完整，並寫回設定檔，下次啟動沿用
                        dash.toggle_mini()
                        view["mini"] = dash.mini
                        _remember(cfg, "mini", dash.mini)
                        force = True
                    elif key == "s":  # 換下一個跑馬燈樣式
                        view["marquee"] = dash.cycle_marquee(fx)
                        _remember(cfg, "marquee", view["marquee"])
                        force = True
                else:
                    result = editor.handle(key)
                    if result == CLOSE:
                        editor = None
                    elif result == CHANGED:
                        # 請假變了：存檔，整個月重新計算，版面也換成新的月份模型
                        save_leaves(cfg.path, leaves)
                        plan = new_day(plan.day)
                        dash = make_dash(plan.model)
                        dash.update(plan.at(clock()), fx)
                        last_yuan = int(plan.at(clock()).today_earned)  # 避免誤觸發「叮！」
                    force = result is not None
                if force:
                    if editor is None and period is None:
                        dash.update(plan.at(clock()), fx)  # 回到儀表板前先更新成最新數字
                    live.update(screen(), refresh=True)
                    key_renders += 1
        console.print("[dim]下班愉快！[/]")
    except KeyboardInterrupt:
        console.print("[dim]下班愉快！[/]")
    finally:
        if stats and ticks:
            mem = _peak_memory_mb()
            mem_s = f"，記憶體峰值 {mem:.1f} MB" if mem is not None else ""
            console.print(f"[dim]檢查 {ticks} 幀，計時重畫 {renders} 次（略過 {100 * (1 - renders / ticks):.0f}%）"
                          f"，按鍵重畫 {key_renders} 次{mem_s}[/]")


def _parse_amount(text: str) -> Decimal:
    """薪資單金額：可以帶千分位逗號、NT$ 或「元」。"""
    t = text.upper().replace("NT$", "").replace("$", "").replace(",", "").replace("元", "").strip()
    try:
        v = Decimal(t)
    except InvalidOperation:
        raise typer.BadParameter(f"看不懂這個金額：{text}") from None
    if v < 0:
        raise typer.BadParameter("金額不能是負的")
    return v


@app.command()
def verify(
    amount: str = typer.Argument(..., help="薪資單上的實領金額，例如 28887 或 28,887"),
    month: Optional[str] = typer.Option(None, "--month", "-m", help="哪個月的薪資單 YYYY-MM（預設：上個月）"),
    config: Optional[Path] = ConfigOpt,
    at: Optional[str] = AtOpt,
):
    """薪資單對帳：跟工具算的實領比對，對不上就列出可能的原因。"""
    from .verify import diagnose

    actual = _parse_amount(amount)
    cfg = _load(config, allow_setup=False)
    now = _now(at)
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            date(y, m, 1)
        except ValueError:
            raise typer.BadParameter("月份格式須為 YYYY-MM，例如 2026-11") from None
    else:
        y, m = (now.year, now.month - 1) if now.month > 1 else (now.year - 1, 12)
    v = diagnose(cfg, _calendar(cfg), load_leaves(cfg.path), y, m, actual)
    if not v.model.workday_count:
        console.print(f"[yellow]{y} 年 {m} 月在設定的到職日之前（或沒有排班），工具沒有這個月的資料可以比。[/]")
        raise typer.Exit(1)
    console.print(f"[bold]{y} 年 {m} 月[/]  薪資單 NT$ {money(actual, 0)}  ·  工具算出 NT$ {money(v.expected, 0)}")
    if v.matches:
        console.print("[green]✓ 相符[/]（差 1 元以內是四捨五入）")
        return
    sign = "多" if v.diff > 0 else "少"
    console.print(f"[yellow]✗ 薪資單比工具{sign} NT$ {money(abs(v.diff), 0)}[/]")
    if v.findings:
        console.print("可能的原因（每個都是單獨一個假設，換了之後剛好對上）：")
        for f in v.findings:
            console.print(f"  • {f.label} → 工具會算出 NT$ {money(f.amount, 0)}")
        console.print("[dim]確認原因後，到設定檔改成公司實際的級距或人數，之後的畫面就會跟薪資單一致。[/]")
    else:
        console.print("找不到單一原因。薪資單比較多，常見是獎金、津貼、加班費；比較少，常見是福利金、所得稅扣繳、"
                      "遲到曠職。這些工具沒有計算。" if v.diff > 0 else
                      "找不到單一原因。薪資單比較少，常見是福利金、所得稅扣繳、遲到曠職、借支；"
                      "也可能是勞保、健保級距不同，用 [bold]paytick breakdown[/] 對照薪資單上的各項扣款。")
    for w in v.model.warnings:
        console.print(f"[yellow]⚠ {w}[/]")


@app.command()
def breakdown(config: Optional[Path] = ConfigOpt, at: Optional[str] = AtOpt):
    """顯示扣除明細與日薪、時薪、秒薪。"""
    cfg = _load(config, allow_setup=False)
    now = _now(at)
    model = build_model(cfg, _calendar(cfg), now.year, now.month, load_leaves(cfg.path))
    console.print(render_breakdown(model))
    for w in model.warnings:
        console.print(f"[yellow]⚠ {w}[/]")
    console.print("[dim]秒薪為顯示用換算值，不可作為加班費或勞動權益的計算依據。[/]")


def _period_once(kind: str, config: Optional[Path], at: Optional[str]) -> None:
    """paytick week／paytick year：印出一次週或年檢視。"""
    from .views import PeriodView

    cfg = _load(config, allow_setup=False)
    cal = _calendar(cfg)
    now = _now(at)
    leaves = load_leaves(cfg.path)
    day = start_day(cfg, cal, now, leaves)
    count = count_checkin_days(cfg, cal, cfgmod.load_checkins(cfg.path), day, leaves)
    snap = plan_day(cfg, cal, day, set(), checkin_count=count, leaves=leaves).at(now)
    v = PeriodView(kind, day, cal, leaves, cfg.start_date, lambda y, m: build_model(cfg, cal, y, m, leaves),
                   _goal_book(cfg, cal, leaves, force=True))
    console.print(v.render(snap))


@app.command()
def week(config: Optional[Path] = ConfigOpt, at: Optional[str] = AtOpt):
    """週檢視：本週每天賺了多少、本週已賺與預期。"""
    _period_once("week", config, at)


@app.command()
def year(config: Optional[Path] = ConfigOpt, at: Optional[str] = AtOpt):
    """年檢視：今年每月實領、上班日、請假，今年已賺與預期。"""
    _period_once("year", config, at)


# 子指令群組：paytick goals、paytick goals add、paytick goals remove
goals_app = typer.Typer(help="存錢目標：每天實領的一部分存進目標，看還要多久才達成。")
app.add_typer(goals_app, name="goals")


@goals_app.callback(invoke_without_command=True)
def goals_show(ctx: typer.Context, config: Optional[Path] = ConfigOpt, at: Optional[str] = AtOpt):
    """顯示所有存錢目標的進度與預計達成日。"""
    if ctx.invoked_subcommand is None:
        _period_once("goals", config, at)


def _save_goals(cfg: cfgmod.Config, goals: tuple[Goal, ...]) -> None:
    """改寫設定檔的 [goals] 區塊（其他區塊與註解不動）。先驗證，不合法就不寫入。"""
    cfg.goals = goals
    try:
        cfg.validate()
    except cfgmod.ConfigError as e:
        console.print(f"[red]{e}[/]")
        raise typer.Exit(1)
    cfgmod.replace_section(cfg.path, "goals", cfgmod.render_goals(cfg))


@goals_app.command("add")
def goals_add(
    name: str = typer.Argument(..., help="目標名稱，例如 日本旅行"),
    amount: str = typer.Argument(..., help="目標金額（元）"),
    percent: str = typer.Option("10", "--percent", "-p", help="每天實領的幾 % 存進這個目標（1–100）"),
    saved: str = typer.Option("0", "--saved", help="已經存了多少（元）"),
    icon: str = typer.Option("", "--icon", help="圖示 emoji，例如 ✈️"),
    since: Optional[str] = typer.Option(None, "--since", help="從哪天開始存 YYYY-MM-DD（預設今天）"),
    config: Optional[Path] = ConfigOpt,
):
    """新增一個存錢目標。"""
    cfg = _load(config, allow_setup=False)
    if any(g.name == name for g in cfg.goals):
        console.print(f"[red]已經有叫「{name}」的目標了[/]")
        raise typer.Exit(1)
    try:
        start = datetime.fromisoformat(since).date() if since else datetime.now(TZ).date()
        goal = Goal(name, Decimal(amount), start, Decimal(percent), Decimal(saved), icon)
    except (ValueError, InvalidOperation):
        console.print("[red]金額、比例須為數字，--since 須為 YYYY-MM-DD[/]")
        raise typer.Exit(1)
    _save_goals(cfg, cfg.goals + (goal,))
    console.print(f"[green]✔ 已新增目標 {goal.label}[/]：NT$ {goal.amount:,}，每天存 {goal.percent.normalize():f}%，"
                  f"{goal.since} 起")
    _period_once("goals", config, None)


@goals_app.command("remove")
def goals_remove(name: str = typer.Argument(..., help="要刪除的目標名稱"), config: Optional[Path] = ConfigOpt):
    """刪除一個存錢目標。"""
    cfg = _load(config, allow_setup=False)
    left = tuple(g for g in cfg.goals if g.name != name)
    if len(left) == len(cfg.goals):
        names = "、".join(g.name for g in cfg.goals) or "（沒有目標）"
        console.print(f"[red]找不到「{name}」[/]，目前的目標：{names}")
        raise typer.Exit(1)
    _save_goals(cfg, left)
    console.print(f"[green]✔ 已刪除目標「{name}」[/]")


# 子指令群組：paytick shift、paytick shift set/off/clear（時薪制的指定日期班表）
shift_app = typer.Typer(help="時薪制班表：看接下來的班、指定某天的班、某天不上班。")
app.add_typer(shift_app, name="shift")


def _hourly_cfg(config: Optional[Path]) -> cfgmod.Config:
    cfg = _load(config, allow_setup=False)
    if not cfg.hourly:
        console.print("[yellow]班表只用在時薪制。[/]請在設定檔 [salary] 設定 type = \"hourly\"，或執行 paytick config。")
        raise typer.Exit(1)
    return cfg


def _shift_label(sc) -> str:
    if sc.break_start:  # 兩段：09:00-12:00 13:00-18:00
        out = f"{sc.start:%H:%M}-{sc.break_start:%H:%M} {sc.break_end:%H:%M}-{sc.end:%H:%M}"
    else:
        out = f"{sc.start:%H:%M}-{sc.end:%H:%M}"
    if sc.overnight:
        out += " 🌙"
    return out


@shift_app.callback(invoke_without_command=True)
def shift_show(
    ctx: typer.Context,
    days: int = typer.Option(14, "--days", "-n", min=1, max=62, help="顯示幾天"),
    config: Optional[Path] = ConfigOpt,
    at: Optional[str] = AtOpt,
):
    """列出接下來幾天的班表：時間、時數、國定假日、休息日、加班、請假。"""
    if ctx.invoked_subcommand is not None:
        return
    from datetime import timedelta

    from rich.table import Table

    from .ui import WEEKDAYS, money

    cfg = _hourly_cfg(config)
    cal = _calendar(cfg)
    leaves = load_leaves(cfg.path)
    start = _now(at).date()
    models: dict = {}
    t = Table(title=f"班表 {start:%m/%d} 起 {days} 天", show_lines=False)
    for col, just in (("日期", "left"), ("", "left"), ("班", "left"), ("時數", "right"), ("稅前", "right"), ("說明", "left")):
        t.add_column(col, justify=just, style="dim" if col == "說明" else "")
    total_h = total = Decimal(0)
    for i in range(days):
        d = start + timedelta(days=i)
        k = (d.year, d.month)
        if k not in models:
            models[k] = build_model(cfg, cal, *k, leaves)
        m = models[k]
        wd = WEEKDAYS[d.weekday()]
        notes = []
        if d in cfg.shift_dates:
            notes.append("指定")
        if d in m.holiday_pay:
            t.add_row(f"{d:%m/%d}", wd, "放假", "", money(m.holiday_pay[d] / m.factor, 0),
                      f"{cal.holiday_name(d)}，工資照給")
            total += m.holiday_pay[d] / m.factor
            continue
        if not cal.is_workday(d) or (cfg.start_date and d < cfg.start_date):
            t.add_row(f"{d:%m/%d}", wd, Text("—", style="grey42"), "", "",
                      cal.holiday_name(d) or ("不上班" if d in cfg.shift_dates else ""))
            continue
        sc = m.schedule_on(d)
        hours = Decimal(sc.work_seconds) / 3600
        gross = m.gross_on(d)
        tiers = m.tiers_on(d)
        if tiers[0][3]:
            notes.append(tiers[0][3])  # 國定假日 ×2、休息日 ×1.34
        if sc.work_seconds > 8 * 3600 and tiers[0][3] == "":
            notes.append(f"加班 {hours - 8:g} 小時")
        if d in m.leaves:
            notes.append(f"請假：{m.leaves[d].label}")
        total_h += hours
        total += gross
        t.add_row(f"{d:%m/%d}", wd, _shift_label(sc), f"{hours:g}", money(gross, 0), "、".join(notes))
    t.add_section()
    t.add_row("合計", "", "", f"{total_h:g}", money(total, 0), "稅前，含國定假日照給")
    console.print(t)
    console.print("[dim]shift set 日期 10:00-15:00：指定某天的班 · shift off 日期：不上班 · shift clear 日期：回到每週班表[/]")


def _save_shift_dates(cfg: cfgmod.Config) -> None:
    cfg.validate()
    cfgmod.replace_section(cfg.path, "shift_dates", cfgmod.render_shift_dates(cfg))


def _parse_day(s: str):
    try:
        return datetime.fromisoformat(s).date()
    except ValueError:
        raise typer.BadParameter("日期格式須為 YYYY-MM-DD")


@shift_app.command("set")
def shift_set(
    day: str = typer.Argument(..., help="日期 YYYY-MM-DD"),
    spans: list[str] = typer.Argument(..., help="時段，例如 10:00-15:00；有休息就寫兩段：09:00-12:00 13:00-18:00"),
    config: Optional[Path] = ConfigOpt,
):
    """指定某天的班（加班、換班、代班），蓋過每週班表。"""
    cfg = _hourly_cfg(config)
    d = _parse_day(day)
    try:
        cfg.shift_dates[d] = cfgmod._parse_shift(spans, day)
    except cfgmod.ConfigError as e:
        console.print(f"[red]{e}[/]")
        raise typer.Exit(1)
    _save_shift_dates(cfg)
    console.print(f"[green]✔ {d} 排班 {' '.join(spans)}[/]")


@shift_app.command("off")
def shift_off(day: str = typer.Argument(..., help="日期 YYYY-MM-DD"), config: Optional[Path] = ConfigOpt):
    """某天不上班（即使每週班表有排）。"""
    cfg = _hourly_cfg(config)
    d = _parse_day(day)
    cfg.shift_dates[d] = None
    _save_shift_dates(cfg)
    console.print(f"[green]✔ {d} 不上班[/]")


@shift_app.command("clear")
def shift_clear(day: str = typer.Argument(..., help="日期 YYYY-MM-DD"), config: Optional[Path] = ConfigOpt):
    """取消某天的指定，回到每週班表。"""
    cfg = _hourly_cfg(config)
    d = _parse_day(day)
    if cfg.shift_dates.pop(d, "missing") == "missing":
        console.print(f"[yellow]{d} 沒有指定的班表[/]")
        raise typer.Exit(1)
    _save_shift_dates(cfg)
    console.print(f"[green]✔ {d} 回到每週班表[/]")


@app.command()
def checkin(config: Optional[Path] = ConfigOpt):
    """手動簽到（每日只計一次）。"""
    cfg = _load(config, allow_setup=False)
    today = datetime.now(TZ).date()
    added = cfgmod.add_checkin(cfg.path, today)
    total = count_checkin_days(cfg, _calendar(cfg), cfgmod.load_checkins(cfg.path), today, load_leaves(cfg.path))
    if added:
        console.print(f"[green]✔ {today} 簽到成功[/]，累計 {total} 天")
    else:
        console.print(f"[yellow]{today} 已簽到過[/]，累計 {total} 天")


@app.command("config")
def config_cmd(
    config: Optional[Path] = ConfigOpt,
    show: bool = typer.Option(False, "--show", help="只顯示目前設定檔內容"),
    path_only: bool = typer.Option(False, "--path", help="只顯示設定檔路徑"),
):
    """建立或修改設定（問答式）。也可直接編輯設定檔。"""
    path = cfgmod.resolve_config_path(config)
    if path_only:
        console.print(str(path))
        return
    existing = None
    if path.is_file():
        try:
            existing = cfgmod.load_config(path)
        except cfgmod.ConfigError as e:
            console.print(f"[yellow]現有設定有誤：{e}，將重新設定[/]")
    if show:
        if not path.is_file():
            console.print(f"[red]找不到設定檔：{path}[/]")
            raise typer.Exit(1)
        console.print(f"[dim]{path}[/]")
        console.print(path.read_text(encoding="utf-8"), markup=False, highlight=False)
        return
    _interactive(path, existing)


def _ask(label: str, default, parse, check=None):
    while True:
        raw = typer.prompt(label, default=default)
        try:
            val = parse(str(raw).strip())
            if check and (msg := check(val)):
                raise ValueError(msg)
            return val
        except (ValueError, InvalidOperation) as e:
            console.print(f"[red]輸入有誤：{e}[/]")


def _interactive(path: Path, cur: Optional[cfgmod.Config]) -> cfgmod.Config:
    c = cur or cfgmod.Config(monthly_salary=Decimal(0))
    ptime = lambda s: cfgmod._parse_time(s, "時間")  # noqa: E731
    fmt = lambda t: t.strftime("%H:%M") if t else ""  # noqa: E731

    def pstart(v):
        return cfgmod._parse_start(v)

    start_date = _ask("到職日 YYYY-MM-DD（全月在職可留空）",
                      c.start_date.isoformat() if c.start_date else "", pstart)
    pay_type = _ask("計薪方式：monthly 月薪 / hourly 時薪", c.pay_type, str,
                    lambda v: "請輸入 monthly 或 hourly" if v not in cfgmod.PAY_TYPES else None)
    salary, rate, shifts, holiday_work = c.monthly_salary, c.hourly_rate, c.shifts, c.holiday_work
    start, end, bs, be = c.work_start, c.work_end, c.break_start, c.break_end
    if pay_type == "hourly":
        rate = _ask("時薪（稅前，元）", str(c.hourly_rate) if c.hourly_rate else None, Decimal,
                    lambda v: "須大於 0" if v <= 0 else None)
        console.print("[dim]每週班表：例如 10:00-15:00；中間有休息寫兩段 09:00-12:00,13:00-18:00；不上班直接按 Enter。[/]")
        names = "一二三四五六日"

        def pshift(key):
            return lambda v: cfgmod._parse_shift(v.split(",") if v else "", key)

        while True:
            shifts = {}
            for i, key in enumerate(cfgmod.WEEKDAY_KEYS):
                cur_sh = cfgmod._shift_text(c.shifts[i]).strip('[]"').replace('", "', ",") if i in c.shifts else ""
                sh = _ask(f"週{names[i]}班表", cur_sh, pshift(key))
                if sh:
                    shifts[i] = sh
            if shifts:
                break
            console.print("[red]時薪制至少要有一天排班[/]")
        holiday_work = typer.confirm("國定假日照班表上班嗎？（是：工資加倍；否：放假、工資照給）", default=c.holiday_work)
    else:
        salary = _ask("月薪（稅前經常性薪資，元）", str(c.monthly_salary) if cur else None, Decimal,
                      lambda v: "須大於 0" if v <= 0 else None)
        start = _ask("上班時間 HH:MM", fmt(c.work_start), ptime)
        end = _ask("下班時間 HH:MM", fmt(c.work_end), ptime, lambda v: "須晚於上班時間" if v <= start else None)
        has_break = typer.confirm("有休息時間（不計薪）嗎？", default=c.break_start is not None)
        bs = be = None
        if has_break:
            bs = _ask("休息開始 HH:MM", fmt(c.break_start) or "12:00", ptime,
                      lambda v: "須在上下班時間內" if not (start <= v < end) else None)
            be = _ask("休息結束 HH:MM", fmt(c.break_end) or "13:00", ptime,
                      lambda v: "須晚於休息開始且不晚於下班" if not (bs < v <= end) else None)
    pension = _ask("勞退自願提繳率 %（0–6）", str(c.pension_rate_percent), Decimal,
                   lambda v: "須在 0–6 之間" if not 0 <= v <= 6 else None)
    deps = _ask("健保眷屬人數", str(c.nhi_dependents), int, lambda v: "不可為負數" if v < 0 else None)

    grade = lambda s: int(s) if s else 0  # noqa: E731
    console.print("[dim]以下級距輸入 0 代表依薪資自動對應、-1 代表不在這份工作投保；公司申報值不同時請填實際值。[/]")
    lg = _ask("勞保投保薪資", str(c.labor_grade or 0), grade)
    ng = _ask("健保投保金額", str(c.nhi_grade or 0), grade)
    pg = _ask("勞退月提繳工資", str(c.pension_grade or 0), grade)

    payday = _ask("每月發薪日（1–31）", str(c.payday), int, lambda v: "須在 1–31" if not 1 <= v <= 31 else None)
    rule = _ask("發薪日遇假日：before 提前 / after 順延 / none 不調整", c.payday_holiday_rule, str,
                lambda v: "請輸入 before、after 或 none" if v not in HOLIDAY_RULES else None)
    auto = typer.confirm("上班日開啟儀表板時自動簽到？", default=c.auto_checkin)
    init_days = _ask("另外加計的簽到天數（到職日起的上班日會自動計入）", str(c.initial_checkin_days), int,
                     lambda v: "不可為負數" if v < 0 else None)

    new = cfgmod.Config(
        monthly_salary=salary, work_start=start, work_end=end, break_start=bs, break_end=be,
        pension_rate_percent=pension, nhi_dependents=deps,
        labor_grade=lg or None, nhi_grade=ng or None, pension_grade=pg or None,
        payday=payday, payday_holiday_rule=rule,
        extra_holidays=c.extra_holidays, extra_workdays=c.extra_workdays,
        auto_checkin=auto, initial_checkin_days=init_days, start_date=start_date,
        treats_enabled=c.treats_enabled, treats=c.treats,  # 問答沒問戰利品，沿用原本設定
        block_minutes=c.block_minutes,  # 工作區塊長度、顯示設定也沿用
        mini=c.mini, marquee=c.marquee, marquee_text=c.marquee_text, easter_eggs=c.easter_eggs,
        goals_enabled=c.goals_enabled, goals=c.goals,  # 存錢目標用 paytick goals 管理，這裡沿用
        move_enabled=c.move_enabled, move_minutes=c.move_minutes, move_bell=c.move_bell,
        pay_type=pay_type, hourly_rate=rate, shifts=shifts, holiday_work=holiday_work,
    )
    new.validate()
    cfgmod.save_config(new, path)
    console.print(f"[green]✔ 設定已儲存：{path}[/]")
    return new


if __name__ == "__main__":
    app()
