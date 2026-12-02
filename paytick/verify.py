"""薪資單對帳：把薪資單上的實領金額跟工具算的比，對不上時列出可能的原因。

做法：把設定「換一個假設」重算一次（少扣某一項、換相鄰級距、請假天數不同……），
重算結果跟薪資單差不到 1 元的，就是可能的原因。每次只換一個假設，所以結果是線索，不是定論。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from .earnings import PayModel, build_model
from .insurance import load_rates
from .leave import Leave

TOLERANCE = Decimal(1)  # 薪資單都是整數元，差 1 元以內視為相符
NEIGHBORS = 3  # 級距往上、往下各試幾級


@dataclass(frozen=True)
class Finding:
    """一個可能的原因，以及假設它成立時工具會算出的金額。"""

    label: str
    amount: Decimal


@dataclass(frozen=True)
class Verdict:
    model: PayModel
    actual: Decimal
    expected: Decimal  # 工具算的本月實領（整數元，跟薪資單同樣四捨五入）
    findings: tuple[Finding, ...]

    @property
    def diff(self) -> Decimal:
        """薪資單 − 工具；正數代表薪資單比較多。"""
        return self.actual - self.expected

    @property
    def matches(self) -> bool:
        return abs(self.diff) <= TOLERANCE


def _yuan(x: Decimal) -> Decimal:
    return x.quantize(Decimal(1))


def _near(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= TOLERANCE


def _neighbors(grades, current: int) -> list[int]:
    """表裡跟目前級距相鄰的幾級（不含目前這一級）。"""
    grades = sorted(set(grades))
    if current not in grades:
        return []
    i = grades.index(current)
    return [g for g in grades[max(0, i - NEIGHBORS): i + NEIGHBORS + 1] if g != current]


def diagnose(cfg, cal, leaves: dict[date, Leave], year: int, month: int, actual: Decimal) -> Verdict:
    """對帳：actual 是薪資單上的實領金額。"""
    model = build_model(cfg, cal, year, month, leaves)
    expected = _yuan(model.expected)
    verdict = Verdict(model, actual, expected, ())
    if verdict.matches:
        return verdict

    d = model.deductions
    found: list[Finding] = []

    def try_it(label: str, c=cfg, lv=leaves) -> None:
        alt = _yuan(build_model(c, cal, year, month, lv).expected)
        if alt != expected and _near(alt, actual):
            found.append(Finding(label, alt))

    # 1. 公司沒扣某一項（或不在這份工作投保）
    for name, amount, key in (("勞保", d.labor, "labor_grade"), ("健保", d.nhi, "nhi_grade"),
                             ("勞退自提", d.pension, "pension_grade")):
        if amount > 0:
            try_it(f"{name}沒有扣（不在這份工作投保，級距填 -1）", replace(cfg, **{key: -1}))
    if d.labor > 0 and d.ei > 0:
        # 勞保跟就保共用投保薪資級距：只有就保沒扣的情形很少，直接用金額比
        if _near(_yuan(model.expected + d.ei), actual):
            found.append(Finding("就保沒有扣", _yuan(model.expected + d.ei)))

    # 2. 公司申報的級距跟設定不同
    table, _ = load_rates(year, cfg.data_dir)
    labor_grades = [*table.labor_part_grades, *table.labor_grades] if cfg.hourly else table.labor_grades
    for name, key, grades, cur in (("勞保投保薪資", "labor_grade", labor_grades, d.labor_grade),
                                   ("健保投保金額", "nhi_grade", table.nhi_grades, d.nhi_grade),
                                   ("勞退月提繳工資", "pension_grade", table.pension_grades, d.pension_grade)):
        for g in _neighbors(grades, cur):
            try_it(f"{name}申報 {g:,}（設定目前是 {cur:,}）", replace(cfg, **{key: g}))

    # 3. 健保眷屬人數、勞退自提率
    for n in range(table.nhi_max_dependents + 1):
        if n != d.dependents_billed:
            try_it(f"健保眷屬 {n} 人（設定目前是 {d.dependents_billed} 人）", replace(cfg, nhi_dependents=n))
    for pct in (Decimal(0), Decimal(6)):
        if pct != cfg.pension_rate_percent:
            try_it(f"勞退自提 {pct:g}%（設定目前是 {cfg.pension_rate_percent:g}%）",
                   replace(cfg, pension_rate_percent=pct))

    # 4. 請假：完全不算、或少算一天
    if model.leaves:
        try_it("請假沒有扣薪（薪資單沒有扣到這個月的請假）", lv={})
        for day in sorted(model.leaves):
            rest = {k: v for k, v in leaves.items() if k != day}
            try_it(f"{day:%m/%d} 的{model.leaves[day].label}沒有扣薪", lv=rest)

    # 5. 差額剛好是整天（半天）的日薪，或整點（半小時）的時薪
    diff = actual - expected
    if not found and diff != 0:
        found.extend(_by_unit(model, diff, actual))

    return Verdict(model, actual, expected, tuple(found))


def _by_unit(model: PayModel, diff: Decimal, actual: Decimal) -> list[Finding]:
    """差額是不是剛好整數天的日薪（月薪制）或整數小時的時薪（時薪制）。"""
    out: list[Finding] = []
    if model.hourly_mode:
        unit, name = model.rate * model.factor / 2, "小時"  # 半小時為單位
        per = Decimal(2)
    else:
        unit, name = model.salary_day / 2, "天日薪"  # 半天為單位
        per = Decimal(2)
    if unit <= 0:
        return out
    n = (abs(diff) / unit).quantize(Decimal(1))
    if 0 < n <= 31 * per and abs(abs(diff) - n * unit) <= TOLERANCE:
        count = f"{(n / per).normalize():f}"
        direction = "多" if diff > 0 else "少"
        what = ("工時算多了" if diff > 0 else "工時少算了") if model.hourly_mode else (
            "請假少扣了或到職日算得不同" if diff > 0 else "多扣了請假，或到職日算得不同")
        out.append(Finding(f"薪資單比工具{direction}約 {count} {name}：可能是{what}", actual))
    return out
