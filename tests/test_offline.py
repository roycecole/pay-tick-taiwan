"""離線使用：封掉網路後所有指令照樣能用。"""

from paytick import config as cfgmod

from helpers import BASE


def test_runs_without_network(tmp_path, monkeypatch):
    """把網路整個封掉，所有指令照樣能用：費率、行事曆、時區資料都內建在套件裡。"""
    import socket

    from typer.testing import CliRunner

    from paytick.cli import app

    def no_network(*a, **k):
        raise OSError("離線測試：不允許連網")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    p = tmp_path / "config.toml"
    c = cfgmod.from_dict(dict(BASE, goals={"items": [{"name": "旅行", "amount": 50000, "since": "2026-11-02"}]}))
    cfgmod.save_config(c, p)
    when = ["--at", "2026-11-27 14:30:00"]
    for args in (["--once", *when], ["breakdown", *when], ["week", *when], ["year", *when], ["goals", *when]):
        r = CliRunner().invoke(app, [*args, "-c", str(p)])
        assert r.exit_code == 0, (args, r.output)
    # 內建資料以外的年份（例如 2031）也不會去網路抓，只會顯示預估警告
    r = CliRunner().invoke(app, ["breakdown", "--at", "2031-03-02 10:00:00", "-c", str(p)])
    assert r.exit_code == 0 and "2031" in r.output


def test_site_screenshot_cjk_width():
    """網站截圖：中文字的 textLength 要用格數（2 格）計算，才不會疊在一起。"""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "screenshots", Path(__file__).resolve().parents[1] / "scripts" / "site" / "screenshots.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    svg = '<text x="24.4" textLength="85.4" y="1">每秒賺&#160;&#160;&#160;&#160;</text><text textLength="24.4" x="0">ab</text>'
    out = mod.fix_cjk_width(svg)
    assert 'textLength="122"' in out and 'textLength="24.4"' in out
