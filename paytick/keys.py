"""跨平台的「不阻塞」鍵盤讀取。

【為什麼需要這個模組】
input() 會停住整個程式，直到使用者按 Enter。但儀表板要一邊每 33 毫秒更新畫面、
一邊接收按鍵，所以需要「最多等 N 秒，有按鍵就立刻回傳，沒有就回傳 None」。

【終端機的兩種模式】
- 一般模式（canonical）：終端機先把你打的字存起來，按 Enter 才交給程式，還會回顯字元。
- cbreak 模式：每按一個鍵就立刻交給程式、不回顯。Ctrl+C 仍然有效。
  macOS / Linux 用 termios + tty 切換；離開時「一定」要切回來，否則終端機會怪怪的，
  所以寫成 context manager（with 區塊），不論正常結束或發生例外都會還原。

【等待按鍵 = 取代 sleep】
select.select() 可以「等到檔案有資料或逾時」。把它當成 sleep 使用：
沒按鍵時效果跟 sleep 一樣，有按鍵時立刻醒來，反應不會延遲。

【方向鍵】
方向鍵不是一個字元，而是一串「跳脫序列」，例如 ↑ = ESC [ A。
Windows 則是 '\\xe0' 或 '\\x00' 再接一個代碼。這裡統一轉成 "up"、"left" 這類名稱。
"""

from __future__ import annotations

import os
import sys
import time

# POSIX（macOS/Linux）跳脫序列 → 按鍵名稱
_ESC_SEQ = {
    "[A": "up", "[B": "down", "[C": "right", "[D": "left",
    "OA": "up", "OB": "down", "OC": "right", "OD": "left",
    "[5~": "pgup", "[6~": "pgdn", "[3~": "delete", "[H": "home", "[F": "end",
}
# Windows 方向鍵第二碼 → 按鍵名稱
_WIN_SEQ = {"H": "up", "P": "down", "K": "left", "M": "right", "I": "pgup", "Q": "pgdn",
            "S": "delete", "G": "home", "O": "end"}
_SINGLE = {"\r": "enter", "\n": "enter", " ": "space", "\x7f": "backspace", "\x08": "backspace",
           "\t": "tab"}


def parse(buf: str) -> tuple[str | None, str]:
    """從緩衝區開頭解析出一個按鍵，回傳（按鍵名稱, 剩下的緩衝區）。

    獨立成純函式，不碰終端機，方便寫單元測試。
    """
    if not buf:
        return None, ""
    if buf[0] == "\x1b":
        rest = buf[1:]
        for seq, name in _ESC_SEQ.items():
            if rest.startswith(seq):
                return name, rest[len(seq):]
        return "esc", rest  # 單獨的 ESC 鍵
    ch = buf[0]
    return _SINGLE.get(ch, ch), buf[1:]


class KeyReader:
    """用法：
        with KeyReader() as keys:
            key = keys.wait(0.033)   # 最多等 33 毫秒
    """

    def __init__(self) -> None:
        self.enabled = False
        self._buf = ""  # 一次讀進多個按鍵時，暫存還沒處理的部分
        self._fd: int | None = None
        self._old = None

    def __enter__(self) -> "KeyReader":
        if not sys.stdin.isatty():
            return self  # 輸入被導向檔案或管線時，不讀鍵盤，只當 sleep 用
        if os.name == "nt":
            self.enabled = True
            return self
        import termios
        import tty

        self._fd = sys.stdin.fileno()
        self._old = termios.tcgetattr(self._fd)  # 先記下原本設定，離開時還原
        tty.setcbreak(self._fd)
        self.enabled = True
        return self

    def __exit__(self, *exc) -> None:
        if self._old is not None:
            import termios

            # TCSADRAIN：等輸出都送完才切換，避免畫面殘缺
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old)
            self._old = None

    def wait(self, timeout: float) -> str | None:
        """最多等 timeout 秒；有按鍵回傳名稱，逾時回傳 None。"""
        if self._buf:  # 上次多讀到的按鍵先處理
            key, self._buf = parse(self._buf)
            return key
        timeout = max(timeout, 0.0)
        if not self.enabled:
            time.sleep(timeout)
            return None
        if os.name == "nt":
            return self._wait_windows(timeout)
        return self._wait_posix(timeout)

    def _wait_posix(self, timeout: float) -> str | None:
        import select

        ready, _, _ = select.select([self._fd], [], [], timeout)
        if not ready:
            return None
        data = os.read(self._fd, 64).decode("utf-8", errors="ignore")
        # 只讀到 ESC：可能是單獨按 ESC，也可能序列還沒到齊，再多等 20 毫秒看看
        if data == "\x1b":
            more, _, _ = select.select([self._fd], [], [], 0.02)
            if more:
                data += os.read(self._fd, 64).decode("utf-8", errors="ignore")
        key, self._buf = parse(data)
        return key

    def _wait_windows(self, timeout: float) -> str | None:
        import msvcrt  # 只有 Windows 有這個模組

        end = time.monotonic() + timeout
        while True:
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):  # 特殊鍵：還有第二個字元
                    return _WIN_SEQ.get(msvcrt.getwch())
                return "esc" if ch == "\x1b" else _SINGLE.get(ch, ch)
            left = end - time.monotonic()
            if left <= 0:
                return None
            time.sleep(min(0.01, left))  # Windows 沒有可用於 console 的 select，只能短間隔輪詢
