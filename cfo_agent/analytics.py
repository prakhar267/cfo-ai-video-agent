"""KPI & variance engine - deterministic, auditable maths.

Every number that reaches a video or a chat answer is computed here, never by
the LLM. The LLM only chooses which of these functions to call and how to word
the result.

Capabilities
    kpis          P&L KPIs for a period (revenue, cost of sales, GP, opex, EBITDA, NP, margins)
    compare       current vs comparison period (prior period or same period last year)
    drivers       decomposes a movement by account group / account / company / customer
                  with share-of-change and margin impact (pp)
    history_rank  where this period sits across ~8 years of history
    trend         time series for charts
    typical_change seasonal baseline ("what usually happens Q4 -> Q1")
    anomalies     movements that are statistically unusual vs history -> "for management review"
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

from cfo_agent.periods import Period, all_complete, compare_name, latest_complete, parse_period
from cfo_agent.warehouse import Warehouse, get_warehouse

METRICS = {
    "revenue": "Revenue",
    "cost_of_sales": "Cost of Sales",
    "gross_profit": "Gross Profit",
    "gross_margin": "Gross Margin",
    "operating_expenses": "Operating Expenses",
    "ebitda": "EBITDA (illustrative)",
    "net_profit": "Net Profit",
    "net_margin": "Net Margin",
}
MARGINS = {"gross_margin", "net_margin"}
COST_METRICS = {"cost_of_sales", "operating_expenses"}
CATEGORY_FOR = {"revenue": "income", "cost_of_sales": "cost_of_sales", "operating_expenses": "operating_expenses"}

METRIC_ALIASES = {
    "sales": "revenue", "income": "revenue", "turnover": "revenue", "top line": "revenue",
    "cos": "cost_of_sales", "cogs": "cost_of_sales", "cost of sales": "cost_of_sales", "direct costs": "cost_of_sales",
    "opex": "operating_expenses", "overheads": "operating_expenses", "overhead": "operating_expenses",
    "operating expenses": "operating_expenses", "expenses": "operating_expenses",
    "gp": "gross_profit", "gross profit": "gross_profit", "gm": "gross_margin", "gross margin": "gross_margin",
    "np": "net_profit", "net profit": "net_profit", "profit": "net_profit", "net margin": "net_margin",
}


def norm_metric(m: str) -> str:
    k = m.strip().lower().replace("-", " ")
    if k.replace(" ", "_") in METRICS:
        return k.replace(" ", "_")
    if k in METRIC_ALIASES:
        return METRIC_ALIASES[k]
    raise ValueError(f"Unknown metric '{m}'. Use one of: {', '.join(METRICS)}")


@dataclass
class Engine:
    wh: Warehouse

    # ------------------------------------------------------------------ helpers
    def period(self, label: str | None, grain: str = "quarter") -> Period:
        if not label or label.lower() in ("latest", "current"):
            return latest_complete(grain, self.wh.last_month)
        low = label.lower().strip()
        if low in ("last month", "latest month"):
            return latest_complete("month", self.wh.last_month)
        if low in ("last quarter", "latest quarter"):
            return latest_complete("quarter", self.wh.last_month)
        if low in ("ytd", "this fy", "fytd"):
            return latest_complete("ytd", self.wh.last_month)
        if low in ("last fy", "last year", "latest fy"):
            return latest_complete("fy", self.wh.last_month)
        return parse_period(label, self.wh.last_month)

    def _check(self, p: Period, company: str | None) -> None:
        if p.start < self.wh.first_month or p.end > self.wh.last_month:
            raise ValueError(f"No data for {p.display}. Data covers "
                             f"{Period('month', self.wh.first_month, self.wh.first_month).display} to "
                             f"{Period('month', self.wh.last_month, self.wh.last_month).display}.")
        if company and company not in self.wh.companies:
            raise ValueError(f"Unknown company '{company}'. Options: {', '.join(self.wh.companies)}")

    def _cat_sum(self, totals: dict[str, float], category: str) -> float:
        return sum(v for a, v in totals.items() if self.wh.accounts[a]["category"] == category)

    # ------------------------------------------------------------------ KPIs
    def kpis(self, p: Period, company: str | None = None) -> dict[str, float]:
        self._check(p, company)
        t = self.wh.account_totals(p.start, p.end, company)
        return self._kpis_from(t)

    def _kpis_from(self, t: dict[str, float]) -> dict[str, float]:
        rev = self._cat_sum(t, "income")
        cos = self._cat_sum(t, "cost_of_sales")
        opex = self._cat_sum(t, "operating_expenses")
        dep = self._cat_sum(t, "depreciation")
        intr = self._cat_sum(t, "interest")
        tax = self._cat_sum(t, "income_tax")
        gp = rev - cos
        ebitda = gp - opex
        np_ = ebitda - dep - intr - tax
        return {
            "revenue": rev, "cost_of_sales": cos, "gross_profit": gp,
            "gross_margin": 100 * gp / rev if rev else 0.0,
            "operating_expenses": opex, "ebitda": ebitda,
            "depreciation": dep, "interest": intr, "income_tax": tax,
            "net_profit": np_, "net_margin": 100 * np_ / rev if rev else 0.0,
        }

    def compare(self, p: Period, basis: str = "prior", company: str | None = None) -> dict:
        q = p.compare(basis)
        cur, prev = self.kpis(p, company), self.kpis(q, company)
        rows = {}
        for k in list(METRICS) + ["depreciation", "interest", "income_tax"]:
            d = cur[k] - prev[k]
            rows[k] = {
                "current": cur[k], "previous": prev[k], "delta": d,
                "pct": None if k in MARGINS or not prev[k] else 100 * d / abs(prev[k]),
                "unit": "pp" if k in MARGINS else "AUD",
            }
        return {"period": p.label, "period_display": p.display, "compare_period": q.label,
                "compare_display": q.display, "compare_name": compare_name(p, basis), "basis": basis,
                "company": company, "company_name": self.wh.companies.get(company, "All companies") if company else "All companies",
                "metrics": rows}

    # ------------------------------------------------------------------ drivers
    def drivers(self, metric: str, p: Period, basis: str = "prior", by: str = "group",
                company: str | None = None, group: str | None = None, top: int = 8) -> dict:
        """Break a movement down into its contributors.

        metric: revenue | cost_of_sales | operating_expenses
        by:     group (driver buckets) | account | company | customer (revenue only)
        group:  optional filter, e.g. 'Employee Costs' to drill into its accounts
        """
        metric = norm_metric(metric)
        if metric not in CATEGORY_FOR:
            if metric in ("gross_profit", "gross_margin"):
                return self._margin_drivers(p, basis, company, "gross")
            if metric in ("net_profit", "net_margin", "ebitda"):
                return self._margin_drivers(p, basis, company, "net")
            raise ValueError("drivers supports revenue, cost_of_sales, operating_expenses, gross_profit, net_profit")
        q = p.compare(basis)
        self._check(p, company)
        self._check(q, company)
        cat = CATEGORY_FOR[metric]
        accounts = [a for a, m in self.wh.accounts.items() if m["category"] == cat and (not group or m["group"].lower() == group.lower())]
        if not accounts:
            raise ValueError(f"No accounts found for group '{group}' in {metric}")
        rev_cur = self.kpis(p, company)["revenue"]
        rev_prev = self.kpis(q, company)["revenue"]

        if by in ("group", "account"):
            tc = self.wh.account_totals(p.start, p.end, company)
            tp = self.wh.account_totals(q.start, q.end, company)
            cur: dict[str, float] = {}
            prev: dict[str, float] = {}
            for a in accounts:
                key = self.wh.accounts[a]["group"] if by == "group" else a
                cur[key] = cur.get(key, 0) + tc.get(a, 0)
                prev[key] = prev.get(key, 0) + tp.get(a, 0)
        elif by == "company":
            if company:
                raise ValueError("by='company' cannot be combined with a single company filter")
            cur = {self.wh.companies[k]: v for k, v in self.wh.by_company(p.start, p.end, accounts).items()}
            prev = {self.wh.companies[k]: v for k, v in self.wh.by_company(q.start, q.end, accounts).items()}
        elif by == "customer":
            if metric != "revenue":
                raise ValueError("Customer drill-down is only available for revenue")
            cur = self.wh.by_customer(p.start, p.end, accounts, company)
            prev = self.wh.by_customer(q.start, q.end, accounts, company)
        else:
            raise ValueError("by must be one of: group, account, company, customer")

        total_cur, total_prev = sum(cur.values()), sum(prev.values())
        total_delta = total_cur - total_prev
        items = []
        for k in set(cur) | set(prev):
            c, pv = cur.get(k, 0.0), prev.get(k, 0.0)
            d = c - pv
            item = {"name": k, "current": c, "previous": pv, "delta": d,
                    "pct": 100 * d / pv if pv else None,
                    "share_of_change": 100 * d / total_delta if abs(total_delta) > 1e-6 else None}
            if metric in COST_METRICS and rev_cur and rev_prev:
                # +ve = margin improved, -ve = this line ate margin
                item["margin_impact_pp"] = -100 * (c / rev_cur - pv / rev_prev)
            if by == "customer":
                item["status"] = "new" if pv == 0 else ("lost" if c == 0 else "existing")
            items.append(item)
        items.sort(key=lambda x: -abs(x["delta"]))
        out = {"metric": metric, "metric_name": METRICS[metric], "by": by, "group_filter": group,
               "period": p.label, "period_display": p.display, "compare_period": q.label,
               "compare_display": q.display, "compare_name": compare_name(p, basis), "company": company,
               "total_current": total_cur, "total_previous": total_prev, "total_delta": total_delta,
               "total_pct": 100 * total_delta / total_prev if total_prev else None,
               "items": items[:top], "items_omitted": max(0, len(items) - top)}
        if by == "customer":
            out["new_customer_revenue"] = sum(i["current"] for i in items if i["status"] == "new")
            out["lost_customer_revenue"] = sum(i["previous"] for i in items if i["status"] == "lost")
        return out

    def _margin_drivers(self, p: Period, basis: str, company: str | None, level: str) -> dict:
        """Bridge (waterfall) from previous to current gross or net profit."""
        q = p.compare(basis)
        c, v = self.kpis(p, company), self.kpis(q, company)
        steps = [("Revenue", c["revenue"] - v["revenue"]), ("Cost of Sales", -(c["cost_of_sales"] - v["cost_of_sales"]))]
        if level == "net":
            steps += [("Operating Expenses", -(c["operating_expenses"] - v["operating_expenses"])),
                      ("Depreciation", -(c["depreciation"] - v["depreciation"])),
                      ("Interest", -(c["interest"] - v["interest"])),
                      ("Income Tax", -(c["income_tax"] - v["income_tax"]))]
        key = "gross_profit" if level == "gross" else "net_profit"
        return {"metric": key, "metric_name": METRICS[key], "by": "bridge", "period": p.label,
                "period_display": p.display, "compare_display": q.display, "compare_name": compare_name(p, basis),
                "start": v[key], "end": c[key],
                "steps": [{"name": n, "impact": d} for n, d in steps],
                "margin_previous": v["gross_margin" if level == "gross" else "net_margin"],
                "margin_current": c["gross_margin" if level == "gross" else "net_margin"]}

    # ------------------------------------------------------------------ history
    def _history(self, grain: str, company: str | None) -> list[tuple[Period, dict]]:
        key = ("hist", grain, company)
        if key in self.wh._cache:
            return self.wh._cache[key]
        monthly = self.wh.monthly_totals(company)
        first = self.wh.first_month
        if company:
            y, m = map(int, self.wh.company_first[company].split("-"))
            first = y * 12 + m - 1
        out = []
        for per in all_complete(grain, first, self.wh.last_month):
            agg: dict[str, float] = {}
            for t in range(per.start, per.end + 1):
                for a, v in monthly.get(t, {}).items():
                    agg[a] = agg.get(a, 0) + v
            out.append((per, self._kpis_from(agg)))
        self.wh._cache[key] = out
        return out

    def history_rank(self, metric: str, p: Period, company: str | None = None) -> dict:
        metric = norm_metric(metric)
        grain = "quarter" if p.grain == "quarter" else ("fy" if p.grain == "fy" else "month")
        if p.grain == "ytd":
            raise ValueError("Ranking is available for months, quarters and full years")
        hist = self._history(grain, company)
        vals = [(per, k[metric]) for per, k in hist if per.end <= p.end]
        cur = next((v for per, v in vals if per == p), None)
        if cur is None:
            raise ValueError(f"{p.display} is not a complete {grain}")
        ordered = sorted(vals, key=lambda x: -x[1])
        rank = 1 + sum(1 for _, v in vals if v > cur)
        return {"metric": metric, "metric_name": METRICS[metric], "period": p.label, "period_display": p.display,
                "value": cur, "rank": rank, "of": len(vals), "is_record_high": rank == 1,
                "is_record_low": rank == len(vals), "grain": grain,
                "highest": {"period": ordered[0][0].display, "value": ordered[0][1]},
                "lowest": {"period": ordered[-1][0].display, "value": ordered[-1][1]}}

    def trend(self, metric: str, grain: str = "quarter", n: int = 12, end: Period | None = None,
              company: str | None = None) -> dict:
        metric = norm_metric(metric)
        hist = self._history(grain, company)
        if end is not None:
            hist = [h for h in hist if h[0].end <= end.end]
        hist = hist[-n:] if n else hist
        return {"metric": metric, "metric_name": METRICS[metric], "grain": grain, "company": company,
                "points": [{"period": per.label, "label": per.short, "value": k[metric]} for per, k in hist]}

    def typical_change(self, metric: str, p: Period, basis: str = "prior", company: str | None = None) -> dict | None:
        """Average historical % change for the same seasonal transition (excludes the current one)."""
        metric = norm_metric(metric)
        if p.grain not in ("month", "quarter"):
            return None
        hist = self._history(p.grain, company)
        lookup = {per: k[metric] for per, k in hist}
        step = 12 if basis == "yoy" else p.months
        changes = []
        for per, k in hist:
            if per.end >= p.end or (per.start - p.start) % 12:
                continue
            prev = lookup.get(per.shift(-step))
            if prev:
                changes.append(100 * (k[metric] - prev) / abs(prev))
        if not changes:
            return None
        return {"metric": metric, "transition": f"{p.shift(-step).short} -> {p.short} (same transition in prior years)",
                "average_pct": statistics.mean(changes), "samples": len(changes)}

    # ------------------------------------------------------------------ anomalies
    def anomalies(self, p: Period, basis: str = "prior", company: str | None = None,
                  z_threshold: float = 2.0, materiality_pct_of_revenue: float = 0.4) -> dict:
        """Flag account-group movements that are unusual vs the same seasonal transition in history.

        These are the "we can see WHAT moved, management must confirm WHY" items.
        """
        if p.grain not in ("month", "quarter"):
            raise ValueError("Anomaly detection works on months and quarters")
        q = p.compare(basis)
        step = p.start - q.start
        rev = self.kpis(p, company)["revenue"]
        monthly = self.wh.monthly_totals(company)

        memo: dict[Period, dict] = {}

        def group_totals(per: Period) -> dict:
            if per in memo:
                return memo[per]
            agg: dict = {}
            memo[per] = agg
            for t in range(per.start, per.end + 1):
                for a, v in monthly.get(t, {}).items():
                    m = self.wh.accounts[a]
                    if m["category"] in ("income", "cost_of_sales", "operating_expenses"):
                        agg[(m["category"], m["group"])] = agg.get((m["category"], m["group"]), 0) + v
            return agg

        cur, prev = group_totals(p), group_totals(q)
        flags = []
        for key in cur:
            cat, grp = key
            c, v = cur[key], prev.get(key, 0)
            if not v:
                continue
            chg = 100 * (c - v) / v
            hist = []
            k = 1
            while True:  # same seasonal transition in prior years
                hp = p.shift(-12 * k)
                if hp.shift(-step).start < self.wh.first_month:
                    break
                hc, hv = group_totals(hp).get(key, 0), group_totals(hp.shift(-step)).get(key, 0)
                if hv:
                    hist.append(100 * (hc - hv) / hv)
                k += 1
            if len(hist) < 3:
                continue
            mu, sd = statistics.mean(hist), max(statistics.pstdev(hist), 2.0)
            z = (chg - mu) / sd
            material = abs(c - v) >= rev * materiality_pct_of_revenue / 100
            if abs(z) >= z_threshold and material:
                adverse = (chg > mu) if cat != "income" else (chg < mu)
                flags.append({"category": cat, "group": grp, "current": c, "previous": v, "delta": c - v,
                              "pct": chg, "typical_pct": mu, "z_score": z, "adverse": adverse,
                              "history_samples": len(hist)})
        flags.sort(key=lambda f: -abs(f["z_score"]))
        return {"period": p.label, "period_display": p.display, "compare_display": q.display,
                "compare_name": compare_name(p, basis), "company": company, "flags": flags,
                "method": f"z-score of % change vs the same seasonal transition in prior years; |z|>={z_threshold} "
                          f"and movement >= {materiality_pct_of_revenue}% of revenue"}

    def company_breakdown(self, p: Period, basis: str = "prior") -> list[dict]:
        out = []
        for cid, name in self.wh.companies.items():
            try:
                c = self.compare(p, basis, cid)["metrics"]
            except ValueError:
                continue
            if c["revenue"]["previous"] == 0:
                continue
            out.append({"company": cid, "name": name, **{k: c[k] for k in ("revenue", "net_profit", "net_margin", "gross_margin")}})
        out.sort(key=lambda r: -r["revenue"]["current"])
        return out

    # -- receivables and customers (page 4 "Company detail") --
    def receivables(self, p: Period, basis: str = "prior", company: str | None = None) -> dict:
        """Aged receivables at the end of the period, with days sales outstanding (DSO) vs the comparison."""
        self._check(p, company)

        def one(end: int) -> dict:
            ar = self.wh.aged_receivables(end, company)
            rev3 = self.kpis(Period("month", end - 2, end), company)["revenue"]
            ar["dso"] = ar["total"] / rev3 * 91 if rev3 else None
            return ar
        cur = one(p.end)
        q = p.compare(basis)
        prev = one(q.end) if q.end >= self.wh.first_month + 3 else None
        cur["as_of_display"] = Period("month", p.end, p.end).display
        cur["previous"] = ({"total": prev["total"], "overdue": prev["overdue"], "dso": prev["dso"],
                            "as_of_display": Period("month", q.end, q.end).display} if prev else None)
        return cur

    def top_customers(self, p: Period, basis: str = "prior", company: str | None = None, n: int = 5) -> dict:
        """Largest customers by revenue in the period, share of revenue, change and open balance."""
        self._check(p, company)
        q = p.compare(basis)
        income = [a for a, m in self.wh.accounts.items() if m["category"] == "income"]
        cur = self.wh.by_customer(p.start, p.end, income, company)
        prev = self.wh.by_customer(q.start, q.end, income, company)
        total = sum(cur.values())
        bal = {c["customer"]: c["balance"] for c in self.wh.aged_receivables(p.end, company)["customers"]}
        items = [{"name": k, "revenue": v, "previous": prev.get(k, 0.0), "delta": v - prev.get(k, 0.0),
                  "share": 100 * v / total if total else 0.0, "open_balance": bal.get(k, 0.0)}
                 for k, v in sorted(cur.items(), key=lambda kv: -kv[1])[:n]]
        return {"total_revenue": total, "customers": len(cur), "items": items,
                "top_share": sum(i["share"] for i in items)}


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = Engine(get_warehouse())
    return _engine
