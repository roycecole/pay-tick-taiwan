"""網站檔案：service worker 要預先快取的檔案都存在、頁面引用的檔案都存在、網頁版的選單項目有對應頁面。"""

import re
from pathlib import Path

SITE = Path(__file__).parent.parent / "site"


def test_service_worker_core_files_exist():
    core = re.search(r"const CORE = \[(.*?)\];", (SITE / "sw.js").read_text(encoding="utf-8"), re.S).group(1)
    names = re.findall(r'"([^"]+)"', core)
    missing = [n for n in names if n != "./" and not (SITE / n).is_file()]
    assert not missing, missing
    assert {"app.html", "webapp.js", "webapp.css"} <= set(names)  # 網頁版離線也要打得開


def test_pages_reference_existing_local_files():
    for page in ("index.html", "config.html", "app.html"):
        html = (SITE / page).read_text(encoding="utf-8")
        for ref in re.findall(r'(?:src|href)="([^"#?:]+\.(?:js|css|html|svg|png|webmanifest))"', html):
            assert (SITE / ref).is_file(), f"{page} 引用了不存在的 {ref}"


def test_app_page_wiring():
    app = (SITE / "app.html").read_text(encoding="utf-8")
    js = (SITE / "webapp.js").read_text(encoding="utf-8")
    # webapp.js 用 data-* 找元素：每一個都要在 app.html 裡有
    for attr in set(re.findall(r'\[(data-[\w-]+)', js)):
        assert attr in app, f"app.html 缺少 {attr}"
    assert "app.html" in (SITE / "sitemap.xml").read_text(encoding="utf-8")
