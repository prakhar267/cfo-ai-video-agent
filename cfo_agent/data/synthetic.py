"""Generate ~8.5 years of synthetic, QuickBooks-shaped general-ledger data.

This stands in for the GCP-hosted database that the existing QuickBooks extraction
already populates. The schema intentionally mirrors what the QuickBooks
ProfitAndLoss / CustomerSales reports give you: one row per
(month, company, account, customer) with an amount.

The data is deterministic (fixed seed) and contains realistic patterns plus a
handful of injected "business events" so the variance engine has real stories
to find (new hires, a marketing campaign, a lost client, a one-off project,
software renewals, COVID dip, rent increases, the legislated superannuation
guarantee rising every year).

Run:  python -m cfo_agent.data.synthetic  [--db data/warehouse.db]
"""
from __future__ import annotations

import argparse
import random
import sqlite3
from pathlib import Path

from cfo_agent.periods import fiscal_year, ym, ym_parts, ym_str

SEED = 20260706
FIRST_MONTH = ym(2018, 7)   # FY2019 start
LAST_MONTH = ym(2026, 11)   # latest closed month (today is Dec 2026)

COMPANIES = [
    # id, name, FY2019 annual revenue target (AUD), annual organic growth, first month, customers
    ("A", "Company A Pty Ltd", 2_400_000, 0.085, FIRST_MONTH, 70),
    ("B", "Company B Pty Ltd", 1_700_000, 0.065, FIRST_MONTH, 55),
    ("C", "Company C Pty Ltd", 1_200_000, 0.090, FIRST_MONTH, 45),
    ("D", "Company D Pty Ltd", 800_000, 0.040, FIRST_MONTH, 35),
    ("E", "Company E Pty Ltd", 300_000, 0.160, ym(2020, 7), 22),  # acquired Jul 2020
]

# account, category, group (driver bucket used in narratives), sort order
ACCOUNTS = [
    ("Accounting fees", "income", "Accounting & Compliance", 10),
    ("Tax returns", "income", "Tax Returns", 11),
    ("SMSF services", "income", "SMSF Services", 12),
    ("Advisory & consulting", "income", "Advisory & Consulting", 13),
    ("Bookkeeping & payroll", "income", "Bookkeeping & Payroll", 14),
    ("Trust services", "income", "Trust Services", 15),
    ("Subcontractors", "cost_of_sales", "Contractor Costs", 20),
    ("Software licences resold", "cost_of_sales", "Direct Technology Costs", 21),
    ("Direct purchases", "cost_of_sales", "Materials & Delivery", 22),
    ("Wages and salaries", "operating_expenses", "Employee Costs", 30),
    ("Superannuation", "operating_expenses", "Employee Costs", 31),
    ("Workcover", "operating_expenses", "Employee Costs", 32),
    ("Rent and occupancy", "operating_expenses", "Occupancy", 33),
    ("Software and subscriptions", "operating_expenses", "Technology & Software", 34),
    ("Marketing and advertising", "operating_expenses", "Marketing", 35),
    ("Professional fees", "operating_expenses", "Professional Fees", 36),
    ("Travel and entertainment", "operating_expenses", "Travel", 37),
    ("Other operating expenses", "operating_expenses", "Other Overheads", 38),
    ("Depreciation", "depreciation", "Depreciation", 40),
    ("Interest expense", "interest", "Interest", 41),
    ("Income tax expense", "income_tax", "Income Tax", 42),
]

INCOME_LINES = [a[0] for a in ACCOUNTS if a[1] == "income"]

# Seasonality by calendar month (Jan..Dec) per service line - accounting firm patterns.
SEASON = {
    "Accounting fees":        [0.75, 0.90, 1.00, 0.95, 1.00, 1.05, 1.05, 1.15, 1.15, 1.10, 1.00, 0.90],
    "Tax returns":            [0.40, 0.60, 0.80, 0.70, 0.80, 0.80, 1.60, 1.70, 1.50, 1.60, 0.90, 0.60],
    "SMSF services":          [0.70, 1.20, 1.30, 1.30, 1.40, 0.90, 0.80, 0.90, 0.90, 0.90, 0.90, 0.70],
    "Advisory & consulting":  [0.70, 0.90, 1.00, 0.95, 1.20, 1.50, 1.00, 0.95, 0.95, 1.00, 1.00, 0.85],
    "Bookkeeping & payroll":  [0.95, 1.00, 1.00, 1.00, 1.00, 1.05, 1.05, 1.00, 1.00, 1.00, 1.00, 0.95],
    "Trust services":         [0.70, 0.80, 0.90, 0.90, 1.00, 1.40, 1.40, 1.20, 1.00, 0.95, 0.90, 0.85],
}
for k, v in SEASON.items():  # normalise to mean 1
    mean = sum(v) / 12
    SEASON[k] = [x / mean for x in v]

# Legislated superannuation guarantee rate by fiscal year (real Australian schedule)
SUPER_RATE = {2019: 0.095, 2020: 0.095, 2021: 0.095, 2022: 0.10, 2023: 0.105,
              2024: 0.11, 2025: 0.115, 2026: 0.12, 2027: 0.12}

SURNAMES = ["Bansal", "Nguyen", "Patel", "Smith", "Chen", "Williams", "Singh", "Brown", "Kaur", "Wilson",
            "Taylor", "Martin", "Anderson", "Thomas", "Walker", "Harris", "Lee", "Ryan", "Kelly", "Murphy",
            "Gupta", "Sharma", "O'Brien", "Clarke", "Wright", "Mitchell", "Rossi", "Kowalski", "Tran", "Ali",
            "Morris", "Cooper", "Hughes", "Russo", "Papadopoulos", "Jones", "Evans", "Reid", "Campbell", "Shaw"]
BUSINESS = ["Arrow Heights", "Kangaroo Logistics", "Harbourview", "Blue Gum", "Southern Cross", "Redback",
            "Coastal", "Banksia", "Wattle Creek", "Outback", "Ironbark", "Silver Gull", "Opal", "Riverina",
            "Summit", "Brightwater", "Eastside", "Granite", "Pinnacle", "Lighthouse", "Sandstone", "Jacaranda",
            "Waratah", "Eucalypt", "Saltbush", "Cobalt", "Mulga", "Bondi", "Yarra", "Magpie"]
ENTITY = ["Pty Ltd", "Holdings", "Family Trust", "Super Fund", "Unit Trust", "Partners", "Group"]


def _season(line: str, idx: int) -> float:
    return SEASON[line][ym_parts(idx)[1] - 1]


def _covid(idx: int) -> float:
    """Revenue shock Apr-Sep 2020 with recovery."""
    return {ym(2020, 4): 0.86, ym(2020, 5): 0.84, ym(2020, 6): 0.88,
            ym(2020, 7): 0.92, ym(2020, 8): 0.95, ym(2020, 9): 0.98}.get(idx, 1.0)


def build(db_path: Path) -> dict:
    rnd = random.Random(SEED)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO dim_account VALUES (?,?,?,?)", ACCOUNTS)

    used_names: set[str] = set()

    def customer_name() -> str:
        while True:
            if rnd.random() < 0.5:
                n = f"{rnd.choice(SURNAMES)} {rnd.choice(['Family Trust', 'Super Fund', 'Holdings', 'Investments'])}"
            else:
                n = f"{rnd.choice(BUSINESS)} {rnd.choice(ENTITY)}"
            if n not in used_names:
                used_names.add(n)
                return n

    rows: list[tuple] = []
    cust_id = 0
    for cid, cname, target, growth, first, n_cust in COMPANIES:
        con.execute("INSERT INTO dim_company VALUES (?,?,?)", (cid, cname, ym_str(first)))
        # ---- customers (bottom-up revenue) ----
        customers = []
        for i in range(n_cust):
            cust_id += 1
            # ~70% present from the start, the rest join over time; ~15% churn
            start = first if i < int(n_cust * 0.7) else rnd.randint(first + 6, LAST_MONTH - 3)
            end = rnd.randint(start + 18, LAST_MONTH + 40) if rnd.random() < 0.15 else LAST_MONTH + 99
            weight = rnd.paretovariate(1.6)
            lines = rnd.sample(INCOME_LINES, k=rnd.choice([1, 1, 2, 2, 3]))
            mix = {ln: rnd.uniform(0.5, 1.5) for ln in lines}
            if "Accounting fees" not in mix and rnd.random() < 0.6:
                mix["Accounting fees"] = rnd.uniform(0.8, 1.6)
            tot = sum(mix.values())
            mix = {k: v / tot for k, v in mix.items()}
            g = growth + rnd.gauss(0, 0.03)
            customers.append(dict(id=cust_id, name=customer_name(), start=start, end=end, w=weight, mix=mix, g=g))
            con.execute("INSERT INTO dim_customer VALUES (?,?,?)", (cust_id, cid, customers[-1]["name"]))

        # The biggest founding customer of Company D is lost in July 2026 (story for FY27)
        if cid == "D":
            big = max((c for c in customers if c["start"] == first), key=lambda c: c["w"])
            big["end"] = ym(2026, 6)
            big["w"] *= 1.6
        # Company B loses a client in Jan 2024
        if cid == "B":
            big = sorted((c for c in customers if c["start"] == first), key=lambda c: -c["w"])[1]
            big["end"] = ym(2023, 12)

        base_w = sum(c["w"] for c in customers if c["start"] == first)
        monthly_unit = target / 12 / base_w
        rev_by_month: dict[int, float] = {}
        for t in range(first, LAST_MONTH + 1):
            total = 0.0
            for c in customers:
                if not (c["start"] <= t <= c["end"]):
                    continue
                years = (t - first) / 12
                for line, share in c["mix"].items():
                    amt = monthly_unit * c["w"] * share * (1 + c["g"]) ** years
                    amt *= _season(line, t) * _covid(t) * rnd.lognormvariate(0, 0.07)
                    # One-off advisory project for Company C in Oct 2026
                    if cid == "C" and line == "Advisory & consulting" and t == ym(2026, 10) and c["w"] > 1.5:
                        amt += 45_000
                    amt = round(amt, 2)
                    if amt > 0:
                        rows.append((ym_str(t), t, cid, line, c["id"], amt))
                        total += amt
            rev_by_month[t] = total

        # ---- costs (driven by revenue, with step changes) ----
        fy_avg: dict[int, float] = {}
        for t, v in rev_by_month.items():
            fy_avg.setdefault(fiscal_year(t), []).append(v)  # type: ignore[arg-type]
        fy_avg = {k: sum(v) / len(v) for k, v in fy_avg.items()}  # type: ignore[assignment]

        wage_ratio = {"A": 0.205, "B": 0.215, "C": 0.20, "D": 0.225, "E": 0.19}[cid]
        for t in range(first, LAST_MONTH + 1):
            rev = rev_by_month[t]
            fy = fiscal_year(t)
            base = fy_avg.get(fy - 1, fy_avg[fy])  # last year's run-rate sets this year's budget
            months_in = (ym_parts(t)[1] - 7) % 12
            n = lambda s: rnd.lognormvariate(0, s)  # noqa: E731

            sub = 0.30 * rev * n(0.05)
            if cid == "D" and t >= ym(2026, 7):
                sub *= 1.22  # contractor overrun on a fixed-fee job
            lic = 0.075 * rev * n(0.08)
            pur = 0.04 * rev * n(0.12)

            wages = wage_ratio * base * 1.05 * (1 + 0.004 * months_in) * n(0.012)
            if cid == "A" and t >= ym(2026, 7):
                wages *= 1.16  # five new hires in July 2026
            if cid == "B" and t >= ym(2026, 7):
                wages *= 1.06
            sup = wages * SUPER_RATE[fy] * n(0.01)
            work = wages * 0.012 * n(0.03)

            rent = 0.045 * fy_avg[min(fy_avg)] * (1.03 ** (fy - fiscal_year(first))) * n(0.005)
            if fy >= 2023:
                rent *= 1.08  # CPI-linked rent review
            soft = 0.022 * base * n(0.05)
            if ym_parts(t)[1] == 11:
                soft *= 2.3  # annual licence renewals land in November
            mkt = 0.016 * base * n(0.18)
            if cid == "B" and t in (ym(2026, 8), ym(2026, 9)):
                mkt *= 3.4  # brand campaign
            prof = 0.011 * base * n(0.25) * (1.6 if ym_parts(t)[1] in (9, 10) else 1.0)  # audit season
            trav = 0.008 * base * n(0.30) * (0.2 if ym(2020, 4) <= t <= ym(2021, 6) else 1.0)
            oth = 0.020 * base * n(0.10)
            dep = 0.014 * base * n(0.02)
            intr = 0.004 * base * n(0.03)

            costs = dict(zip(
                ["Subcontractors", "Software licences resold", "Direct purchases", "Wages and salaries",
                 "Superannuation", "Workcover", "Rent and occupancy", "Software and subscriptions",
                 "Marketing and advertising", "Professional fees", "Travel and entertainment",
                 "Other operating expenses", "Depreciation", "Interest expense"],
                [sub, lic, pur, wages, sup, work, rent, soft, mkt, prof, trav, oth, dep, intr]))
            pbt = rev - sum(costs.values())
            costs["Income tax expense"] = max(0.0, 0.30 * pbt)
            for acct, amt in costs.items():
                rows.append((ym_str(t), t, cid, acct, None, round(amt, 2)))

    con.executemany("INSERT INTO fact_gl VALUES (?,?,?,?,?,?)", rows)
    con.execute("INSERT INTO meta VALUES ('first_month', ?), ('last_month', ?), ('source', ?)",
                (ym_str(FIRST_MONTH), ym_str(LAST_MONTH), "synthetic QuickBooks-shaped data (seed %d)" % SEED))
    con.commit()
    con.close()
    return {"rows": len(rows), "db": str(db_path)}


SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE dim_company (company_id TEXT PRIMARY KEY, name TEXT, first_month TEXT);
CREATE TABLE dim_account (account TEXT PRIMARY KEY, category TEXT, account_group TEXT, sort INTEGER);
CREATE TABLE dim_customer (customer_id INTEGER PRIMARY KEY, company_id TEXT, name TEXT);
CREATE TABLE fact_gl (
    month TEXT, ym INTEGER, company_id TEXT, account TEXT, customer_id INTEGER, amount REAL
);
CREATE INDEX ix_gl_ym ON fact_gl (ym);
CREATE INDEX ix_gl_acct ON fact_gl (account, ym);
-- Management commentary closes the "we know WHAT changed but not WHY" gap over time.
CREATE TABLE management_commentary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    period TEXT, company_id TEXT, account_group TEXT, note TEXT, author TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default="data/warehouse.db")
    args = ap.parse_args()
    print(build(Path(args.db)))


if __name__ == "__main__":
    main()
