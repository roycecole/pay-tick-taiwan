"""級距對應與勞保、就保、健保、勞退自提的個人自付額計算。

【什麼是級距】
勞保、健保、勞退都不是直接用你的月薪計算，而是先把月薪對應到「投保薪資分級表」
的某一級（例如月薪 40,000 → 40,100），再用這個級距金額乘上費率。

【個人負擔比例】
    勞保普通事故：級距 × 費率 × 20%
    就業保險：    級距 × 1%  × 20%
    健保：        級距 × 5.17% × 30% × (1 + 眷屬數，最多 3)
    勞退自提：    級距 × 自提率（0–6%，全額由個人負擔）
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import datafiles


def round_yuan(x: Decimal) -> Decimal:
    """四捨五入到元。

    Python 內建的 round() 採「銀行家捨入」（2.5 → 2），跟一般四捨五入不同，
    所以這裡明確指定 ROUND_HALF_UP（2.5 → 3）。
    """
    return x.quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def lookup_grade(grades: list[int], salary: Decimal | int) -> int:
    """取大於或等於月薪的最低級距；超過上限取最高級、低於下限取最低級。

    bisect_left 用二分搜尋在「已排序」的清單中找插入位置，
    比從頭逐一比較快（58 級最多只要比 6 次）。
    例：grades=[38200, 40100, 42000]，salary=40000 → 位置 1 → 40100
    """
    i = bisect.bisect_left(grades, Decimal(salary))
    return grades[min(i, len(grades) - 1)]  # 超過最後一級就取最後一級（上限）


# frozen=True 讓費率表建立後不能被意外修改
@dataclass(frozen=True, slots=True)
class RateTable:
    """某一年度的費率與分級表。"""

    year: int
    labor_rate: Decimal
    ei_rate: Decimal
    labor_share: Decimal
    labor_grades: list[int]
    nhi_rate: Decimal
    nhi_share: Decimal
    nhi_max_dependents: int
    nhi_grades: list[int]
    pension_grades: list[int]
    pension_max_rate: Decimal
    estimate_parts: tuple[str, ...]  # 尚屬預估的項目，例如 ("健保",)
    note: str
    # 勞保「部分工時」才能用的較低級距（低於最低工資）；健保沒有部分工時級距
    labor_part_grades: tuple[int, ...] = ()

    @classmethod
    def from_dict(cls, d: dict) -> "RateTable":
        """從 JSON 資料建立。費率在 JSON 裡存成字串（"0.115"），避免 float 誤差。"""
        est = []
        for key, label in (("labor", "勞保"), ("nhi", "健保"), ("pension", "勞退")):
            if d[key].get("status") != "official":
                est.append(label)
        return cls(
            year=d["year"],
            labor_rate=Decimal(d["labor"]["rate"]),
            ei_rate=Decimal(d["labor"]["ei_rate"]),
            labor_share=Decimal(d["labor"]["employee_share"]),
            labor_grades=sorted(d["labor"]["grades"]),  # 二分搜尋需要排序好的清單
            nhi_rate=Decimal(d["nhi"]["rate"]),
            nhi_share=Decimal(d["nhi"]["employee_share"]),
            nhi_max_dependents=int(d["nhi"]["max_dependents"]),
            nhi_grades=sorted(d["nhi"]["grades"]),
            pension_grades=sorted(d["pension"]["grades"]),
            pension_max_rate=Decimal(d["pension"]["max_voluntary_rate"]),
            estimate_parts=tuple(est),
            note=d.get("note", ""),
            labor_part_grades=tuple(sorted(d["labor"].get("part_time_grades", []))),
        )


def load_rates(year: int, user_dir: Path | None = None) -> tuple[RateTable, list[str]]:
    """載入指定年度費率；缺少時改用最接近的較早年度，並回傳明確警告（不默默沿用）。"""
    warnings: list[str] = []
    data = datafiles.load("rates", year, user_dir)
    if data is None:
        years = datafiles.available_years("rates", user_dir)
        if not years:
            raise RuntimeError("找不到任何費率資料檔 rates_<年>.json")
        earlier = [y for y in years if y < year]
        fallback = earlier[-1] if earlier else years[0]
        data = datafiles.load("rates", fallback, user_dir)
        warnings.append(f"缺少 {year} 年費率資料，暫用 {fallback} 年，金額可能不正確")
    table = RateTable.from_dict(data)
    if table.estimate_parts:
        warnings.append(f"{table.year} 年{'、'.join(table.estimate_parts)}級距尚未公告，金額為預估")
    return table, warnings


@dataclass(frozen=True, slots=True)
class Deductions:
    """一個月的扣除明細。"""

    salary: Decimal  # 當月應領月薪（到職當月為折算後金額）
    labor_grade: int
    nhi_grade: int
    pension_grade: int
    labor: Decimal  # 勞保普通事故自付
    ei: Decimal  # 就業保險自付
    nhi: Decimal  # 健保自付（含眷屬）
    pension: Decimal  # 勞退自願提繳
    dependents_billed: int
    prorate_days: int | None = None  # 到職當月的在職天數（以 30 天計），None 為全月

    # @property：像屬性一樣讀取（d.total），但每次讀取時才計算，不必另外存一份
    @property
    def total(self) -> Decimal:
        return self.labor + self.ei + self.nhi + self.pension

    @property
    def net(self) -> Decimal:
        """實質月薪 = 月薪 − 所有自付額。"""
        return self.salary - self.total


def compute_deductions(
    table: RateTable,
    salary: Decimal,
    pension_rate: Decimal,
    dependents: int = 0,
    labor_grade: int | None = None,
    nhi_grade: int | None = None,
    pension_grade: int | None = None,
    prorate_days: int | None = None,
    prorate_salary: bool = True,
    part_time: bool = False,
) -> Deductions:
    """計算自付額。

    labor_grade / nhi_grade / pension_grade：公司實際申報的級距；None 代表依月薪自動對應。
    prorate_days：到職當月的在職日曆天數（上限 30）。月薪、勞保、就保、勞退按「天數 ÷ 30」
    折算；健保只要月底在保即收全月，不折算。None 代表全月在職。
    prorate_salary=False：salary 已經是當月實際工資（時薪制按排班加總），不再折算，只折算保費。
    級距填 -1：不在這份工作投保（例如健保依附家人、勞保在職業工會），那一項自付額為 0。
    part_time=True：部分工時，勞保可以用低於最低工資的級距（11,100、12,540……）。
        健保沒有部分工時級距，最低一級就是最低工資；勞退本來就有低級距，所有人都適用。
    """
    if pension_rate < 0 or pension_rate > table.pension_max_rate:
        raise ValueError(f"勞退自提率須在 0–{table.pension_max_rate * 100}% 之間")
    # `a or b`：a 是 None（或 0）時改用 b
    labor_grades = sorted([*table.labor_part_grades, *table.labor_grades]) if part_time else table.labor_grades
    lg = labor_grade or lookup_grade(labor_grades, salary)
    ng = nhi_grade or lookup_grade(table.nhi_grades, salary)
    pg = pension_grade or lookup_grade(table.pension_grades, salary)

    f = Decimal(1) if prorate_days is None else Decimal(min(prorate_days, 30)) / 30  # 折算比例
    pay = Decimal(salary) if prorate_days is None or not prorate_salary else round_yuan(Decimal(salary) * f)
    # 勞保與就保分開四捨五入，再相加（與勞保局算法一致）
    labor = round_yuan(lg * table.labor_rate * table.labor_share * f) if lg > 0 else Decimal(0)
    ei = round_yuan(lg * table.ei_rate * table.labor_share * f) if lg > 0 else Decimal(0)
    billed = min(max(dependents, 0), table.nhi_max_dependents)  # 眷屬最多計 3 人
    # 健保先算本人一份並四捨五入，再乘上人數
    nhi = round_yuan(ng * table.nhi_rate * table.nhi_share) * (1 + billed) if f > 0 and ng > 0 else Decimal(0)
    pension = round_yuan(pg * pension_rate * f) if pg > 0 else Decimal(0)
    return Deductions(pay, lg, ng, pg, labor, ei, nhi, pension, billed, prorate_days)
