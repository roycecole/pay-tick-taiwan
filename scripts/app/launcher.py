"""雙擊版的進入點（PyInstaller 打包用）。

行為跟 `paytick` 指令完全一樣，只多幾件「雙擊」才需要的事：
  - 沒給參數（雙擊）時，把視窗放大到放得下整個儀表板；
  - 出錯時先停住等使用者按 Enter，否則視窗會一閃而過看不到錯誤訊息。
從終端機加參數執行（例如 PayTick.exe verify 28887）時，這些都不會發生。
"""

from __future__ import annotations

import os
import sys
import traceback

COLS, LINES = 80, 40  # 完整儀表板需要的視窗大小


def _utf8() -> None:
    """舊版 Windows 主控台預設不是 UTF-8，中文與框線會變亂碼。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _resize() -> None:
    if not (sys.stdout.isatty() and sys.stdin.isatty()):
        return
    if sys.platform == "win32":
        os.system(f"mode con: cols={COLS} lines={LINES}")
        os.system("title PayTick 薪秒跳")
    else:
        sys.stdout.write(f"\x1b[8;{LINES};{COLS}t\x1b]0;PayTick 薪秒跳\x07")  # xterm 視窗大小與標題
        sys.stdout.flush()


def _pause(message: str) -> None:
    if sys.stdin.isatty():
        try:
            input(f"\n{message}，按 Enter 關閉視窗…")
        except (EOFError, KeyboardInterrupt):
            pass


def main() -> int:
    double_clicked = len(sys.argv) == 1
    _utf8()
    if double_clicked:
        _resize()
    from paytick.cli import app

    try:
        app()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except KeyboardInterrupt:
        code = 0
    except Exception:  # 不預期的錯誤：把訊息留在畫面上
        traceback.print_exc()
        code = 1
    else:
        code = 0
    if code != 0 and double_clicked:
        _pause("發生錯誤")
    return code


if __name__ == "__main__":
    sys.exit(main())
