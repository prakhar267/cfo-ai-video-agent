"""Fiscal period logic (Australian financial year: 1 July - 30 June).

Months are represented internally as an integer index ``ym = year * 12 + (month - 1)``
so period arithmetic is simple integer maths.

Supported period labels:
    "2026-11"        a calendar month
    "FY2027-Q1"      a fiscal quarter (Q1 = Jul-Sep, Q2 = Oct-Dec, Q3 = Jan-Mar, Q4 = Apr-Jun)
    "FY2026"         a full fiscal year
    "FY2027-YTD"     fiscal year to date (up to the latest month with data)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
FULL_MONTHS = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


def ym(year: int, month: int) -> int:
    return year * 12 + (month - 1)


def ym_parts(idx: int) -> tuple[int, int]:
    return idx // 12, idx % 12 + 1


def ym_str(idx: int) -> str:
    y, m = ym_parts(idx)
    return f"{y:04d}-{m:02d}"


def fiscal_year(idx: int) -> int:
    y, m = ym_parts(idx)
    return y + 1 if m >= 7 else y


def fiscal_quarter(idx: int) -> int:
    _, m = ym_parts(idx)
    return ((m - 7) % 12) // 3 + 1


def fy_start(fy: int) -> int:
    return ym(fy - 1, 7)


@dataclass(frozen=True)
class Period:
    grain: str  # month | quarter | fy | ytd
    start: int  # inclusive ym index
    end: int    # inclusive ym index

    @property
    def months(self) -> int:
        return self.end - self.start + 1

    @property
    def label(self) -> str:
        if self.grain == "month":
            return ym_str(self.start)
        fy = fiscal_year(self.start)
        if self.grain == "quarter":
            return f"FY{fy}-Q{fiscal_quarter(self.start)}"
        if self.grain == "fy":
            return f"FY{fy}"
        return f"FY{fy}-YTD"

    @property
    def display(self) -> str:
        """Human friendly label, e.g. 'Q1 FY2027' or 'November 2026'."""
        if self.grain == "month":
            y, m = ym_parts(self.start)
            return f"{FULL_MONTHS[m - 1]} {y}"
        fy = fiscal_year(self.start)
        if self.grain == "quarter":
            return f"Q{fiscal_quarter(self.start)} FY{fy}"
        if self.grain == "fy":
            return f"FY{fy}"
        y, m = ym_parts(self.end)
        return f"FY{fy} YTD (to {MONTH_NAMES[m - 1]} {y})"

    @property
    def short(self) -> str:
        if self.grain == "month":
            y, m = ym_parts(self.start)
            return f"{MONTH_NAMES[m - 1]} {str(y)[2:]}"
        fy = fiscal_year(self.start)
        if self.grain == "quarter":
            return f"Q{fiscal_quarter(self.start)} FY{str(fy)[2:]}"
        return f"FY{str(fy)[2:]}" + (" YTD" if self.grain == "ytd" else "")

    def shift(self, months: int) -> "Period":
        return Period(self.grain, self.start + months, self.end + months)

    def prior(self) -> "Period":
        """The immediately preceding period of the same length (MoM / QoQ / prior FY)."""
        if self.grain == "ytd":
            return self.shift(-12)
        return self.shift(-self.months)

    def same_last_year(self) -> "Period":
        return self.shift(-12)

    def compare(self, basis: str) -> "Period":
        basis = (basis or "prior").lower()
        if basis in ("yoy", "last_year", "same_period_last_year"):
            return self.same_last_year()
        return self.prior()


def compare_name(period: Period, basis: str) -> str:
    basis = (basis or "prior").lower()
    if basis in ("yoy", "last_year", "same_period_last_year"):
        return "the same period last year"
    return {"month": "last month", "quarter": "last quarter", "fy": "last year", "ytd": "the same period last year"}[period.grain]


def parse_period(label: str, latest_month: int) -> Period:
    """Parse a period label. ``latest_month`` is the last month with data (used for YTD)."""
    s = label.strip().upper().replace(" ", "")
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", s)
    if m:
        idx = ym(int(m.group(1)), int(m.group(2)))
        return Period("month", idx, idx)
    m = re.fullmatch(r"FY(\d{4})-?Q([1-4])", s) or re.fullmatch(r"Q([1-4])-?FY(\d{4})", s)
    if m:
        if s.startswith("Q"):
            q, fy = int(m.group(1)), int(m.group(2))
        else:
            fy, q = int(m.group(1)), int(m.group(2))
        start = fy_start(fy) + (q - 1) * 3
        return Period("quarter", start, start + 2)
    m = re.fullmatch(r"FY(\d{4})-?YTD", s)
    if m:
        fy = int(m.group(1))
        return Period("ytd", fy_start(fy), min(latest_month, fy_start(fy) + 11))
    m = re.fullmatch(r"FY(\d{4})", s)
    if m:
        fy = int(m.group(1))
        return Period("fy", fy_start(fy), fy_start(fy) + 11)
    raise ValueError(f"Unrecognised period '{label}'. Use e.g. 2026-11, FY2027-Q1, FY2026 or FY2027-YTD.")


def latest_complete(grain: str, latest_month: int) -> Period:
    if grain == "month":
        return Period("month", latest_month, latest_month)
    if grain == "quarter":
        # last quarter whose final month <= latest_month
        q_end = latest_month
        while fiscal_quarter(q_end) == fiscal_quarter(q_end + 1):
            q_end -= 1
        return Period("quarter", q_end - 2, q_end)
    if grain == "fy":
        fy = fiscal_year(latest_month)
        if ym_parts(latest_month)[1] != 6:
            fy -= 1
        return Period("fy", fy_start(fy), fy_start(fy) + 11)
    fy = fiscal_year(latest_month)
    return Period("ytd", fy_start(fy), latest_month)


def all_complete(grain: str, first_month: int, latest_month: int) -> list[Period]:
    """Every complete period of a grain fully inside [first_month, latest_month]."""
    out: list[Period] = []
    if grain == "month":
        return [Period("month", i, i) for i in range(first_month, latest_month + 1)]
    step = 3 if grain == "quarter" else 12
    i = first_month
    # align to fiscal boundary
    while (grain == "quarter" and (ym_parts(i)[1] - 7) % 3 != 0) or (grain == "fy" and ym_parts(i)[1] != 7):
        i += 1
    while i + step - 1 <= latest_month:
        out.append(Period(grain, i, i + step - 1))
        i += step
    return out
