"""請假日：假別、全天或半天、扣薪比例與 leaves.json 讀寫。

【扣薪怎麼算】
依勞基法慣例，請假扣薪以「月薪 ÷ 30」當作一日工資，半天就是一半：
    特休、公假：薪資照給，不扣
    病假：      給半薪，扣（一日工資 × 天數）的 50%
    事假：      不給薪，扣（一日工資 × 天數）的 100%
實際規則以公司工作規則為準。

【上午、下午怎麼切】
有設定休息時間時：上午 = 上班到休息開始，下午 = 休息結束到下班。
沒有休息時間時：以上下班的正中間切開。
上午與下午的時數可能不同（例如 08:30–12:00 與 13:00–17:30），但扣薪一律算半天。

【請假日怎麼累積】
請假的那段時間不會逐秒跳，而是一開始就把「請假那半天可拿的錢」直接計入；
沒請假的那半天照常逐秒累積。整天加起來剛好是「日薪 − 當日扣薪」，
所以月底的「目前累積」會等於「本月預期實領」。

leaves.json 放在設定檔同一資料夾，由儀表板的請假畫面寫入，也可以手動編輯：
    {
      "2026-12-03": "事假",                              ← 全天（舊格式也相容）
      "2026-12-10": {"type": "病假", "half": "上午"}      ← 半天
    }
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

# 假別 → 薪資照給的比例。dict 會保留插入順序，按 t 切換時就依這個順序。
LEAVE_TYPES: dict[str, Decimal] = {
    "特休": Decimal(1),
    "事假": Decimal(0),
    "病假": Decimal("0.5"),
    "公假": Decimal(1),
}
LEAVE_STYLE = {"特休": "green", "事假": "red", "病假": "yellow", "公假": "cyan"}
PARTS = ("全天", "上午", "下午")  # 按 h 切換時依這個順序
HALF = Decimal("0.5")


@dataclass(frozen=True, slots=True)
class Leave:
    """一筆請假。frozen 讓它可以直接用 == 比較，也能放進 set 或當 dict 的鍵。"""

    kind: str  # 假別：特休、事假、病假、公假
    part: str = "全天"  # 全天、上午、下午

    @property
    def days(self) -> Decimal:
        """請假天數：全天 1、半天 0.5。"""
        return Decimal(1) if self.part == "全天" else HALF

    @property
    def is_full(self) -> bool:
        return self.part == "全天"

    @property
    def label(self) -> str:
        """顯示用文字，例如「事假」或「病假（上午）」。"""
        return self.kind if self.is_full else f"{self.kind}（{self.part}）"


def leaves_path(config_path: Path) -> Path:
    return config_path.parent / "leaves.json"


def _parse_item(v) -> Leave | None:
    """把 JSON 的一筆值轉成 Leave；格式不對回傳 None（略過該筆）。"""
    if isinstance(v, str):  # 舊格式："事假" 代表全天
        return Leave(v) if v in LEAVE_TYPES else None
    if isinstance(v, dict):
        kind, part = v.get("type"), v.get("half", "全天")
        if kind in LEAVE_TYPES and part in PARTS:
            return Leave(kind, part)
    return None


def load_leaves(config_path: Path | None) -> dict[date, Leave]:
    """讀取請假日。檔案不存在或格式錯誤時回傳空字典，不讓整個程式中斷。"""
    if config_path is None:
        return {}
    p = leaves_path(config_path)
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        out = {}
        for k, v in raw.items():
            lv = _parse_item(v)
            if lv:
                out[date.fromisoformat(k)] = lv
        return out
    except (ValueError, AttributeError):
        return {}


def save_leaves(config_path: Path, leaves: dict[date, Leave]) -> None:
    """寫入請假日（依日期排序，方便人工閱讀），權限限本人讀寫。"""
    p = leaves_path(config_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {
        d.isoformat(): lv.kind if lv.is_full else {"type": lv.kind, "half": lv.part}
        for d, lv in sorted(leaves.items())
    }
    # 先寫到暫存檔再改名：寫到一半當機也不會留下壞掉的 leaves.json
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
