"""Turns engine output into a short, slide-by-slide video script.

The briefing mirrors page 4 of the CFO dashboard ("Company detail"): KPIs, profit and loss,
operating expenses, cost of sales, money owed by customers, top customers, and what to watch.
It is meant to take under two minutes, in plain English for Finance leadership.

Step 1 (always): deterministic template narration built only from engine facts.
Step 2 (optional): Claude rewrites the narration for flow and emphasis. Every number in the
rewrite is checked against the facts; a slide whose rewrite introduces a number that is not in
the facts falls back to the template text.
"""
from __future__ import annotations

from cfo_agent import fmt
from cfo_agent.analytics import Engine
from cfo_agent.periods import FULL_MONTHS, Period

ORG = "Clear Tax Group"


def spoken_period(p: Period) -> str:
    """How the period is said out loud: 'Q1 FY2027', 'November 2026', 'FY2027 to date'."""
    if p.grain == "ytd":
        return p.label.replace("-YTD", "") + " to date"
    return p.display


def _up(x: float, up: str, down: str, flat: str = "was flat") -> str:
    return fmt.direction(x, up, down, flat)


def _pct_abs(v: float | None) -> str:
    return "n/a" if v is None else f"{abs(v):.1f}%"


def _months(engine: Engine, p: Period, company: str | None) -> list[dict]:
    """Months to chart: the months of the period, or the six months to its end for short periods."""
    start = p.start if p.end - p.start >= 2 else p.end - 5
    out = []
    for t in range(max(start, engine.wh.first_month), p.end + 1):
        k = engine.kpis(Period("month", t, t), company)
        y, m = divmod(t, 12)
        out.append({"ym": t, "label": f"{FULL_MONTHS[m][:3]} {str(y)[2:]}", "in_period": t >= p.start,
                    "revenue": k["revenue"], "net_profit": k["net_profit"]})
    return out


def _short_name(name: str, company: str | None) -> str:
    """'Jacaranda Family Trust (A)' -> 'Jacaranda Family Trust' when the video is about one company."""
    return name.rsplit(" (", 1)[0] if company else name


def build_report(engine: Engine, period: Period, basis: str = "prior", company: str | None = None,
                 org: str = ORG) -> dict:
    cmp = engine.compare(period, basis, company)
    m = cmp["metrics"]
    entity = engine.wh.companies[company] if company else org
    cname = cmp["compare_name"]
    rev, cos, gp, opex = m["revenue"], m["cost_of_sales"], m["gross_profit"], m["operating_expenses"]
    np_, nm, gm = m["net_profit"], m["net_margin"], m["gross_margin"]
    said = spoken_period(period)

    drv_cos = engine.drivers("cost_of_sales", period, basis, "group", company)
    drv_opex = engine.drivers("operating_expenses", period, basis, "group", company)
    ar = engine.receivables(period, basis, company)
    top = engine.top_customers(period, basis, company)
    cust = engine.drivers("revenue", period, basis, "customer", company, top=1)
    anomalies = engine.anomalies(period, basis, company) if period.grain in ("month", "quarter") else {"flags": []}
    commentary = [c for c in engine.wh.commentary(period.label) if not company or c["company"] in (None, company)]
    opex_share = 100 * opex["current"] / rev["current"] if rev["current"] else 0.0
    cos_share = 100 * cos["current"] / rev["current"] if rev["current"] else 0.0
    slides: list[dict] = []

    # 1 - At a glance --------------------------------------------------------------
    s = [f"Here is your {said} summary for {entity}, compared with {cname}.",
         f"Revenue {_up(rev['delta'], 'grew', 'fell')} {_pct_abs(rev['pct'])} to {fmt.money(rev['current'])}, "
         f"and net profit {_up(np_['delta'], 'rose', 'fell')} {_pct_abs(np_['pct'])} to {fmt.money(np_['current'])}, "
         f"a net margin of {nm['current']:.1f}%."]
    other = rev["current"] - cos["current"] - opex["current"] - np_["current"]
    split = [{"name": "Cost of sales", "value": cos["current"]}, {"name": "Operating expenses", "value": opex["current"]},
             {"name": "Tax, interest and depreciation", "value": other}, {"name": "Net profit", "value": np_["current"]}]
    slides.append({"key": "kpis", "title": "At a glance", "narration": s,
                   "data": {"metrics": m, "receivables": {k: ar[k] for k in ("total", "overdue", "dso")}, "split": split}})

    # 2 - Profit and loss -------------------------------------------------------------
    months = _months(engine, period, company)
    s = [f"Gross profit {_up(gp['delta'], 'rose', 'fell')} to {fmt.money(gp['current'])}, a gross margin of "
         f"{gm['current']:.1f}%, {'up' if gm['delta'] >= 0 else 'down'} {abs(gm['delta']):.1f} points.",
         f"Operating expenses {_up(opex['delta'], 'rose', 'fell')} {_pct_abs(opex['pct'])} on {cname}, "
         f"and now take {opex_share:.1f}% of revenue."]
    inside = [x for x in months if x["in_period"]]
    if len(inside) >= 3:
        best = max(inside, key=lambda x: x["revenue"])
        y, mo = divmod(best["ym"], 12)
        s.append(f"{FULL_MONTHS[mo]} was the strongest month, with revenue of {fmt.money(best['revenue'])}.")
    rows = [(k, m[k]) for k in ("revenue", "cost_of_sales", "gross_profit", "operating_expenses", "net_profit",
                                "gross_margin", "net_margin")]
    slides.append({"key": "pnl", "title": "Profit and loss", "narration": s,
                   "data": {"months": months, "rows": rows, "current_label": period.short,
                            "compare_label": period.compare(basis).short}})

    # 3 - Operating expenses ------------------------------------------------------------
    s = [f"Operating expenses {_up(opex['delta'], 'rose', 'fell')} {fmt.money(abs(opex['delta']))} to {fmt.money(opex['current'])}."]
    lead = drv_opex["items"][0] if drv_opex["items"] else None
    why = {}
    if lead and abs(lead["delta"]) > 0:
        acct = engine.drivers("operating_expenses", period, basis, "account", company, group=lead["name"], top=1)["items"]
        why["account"] = acct[0] if acct else None
        if not company:
            co = engine.drivers("operating_expenses", period, basis, "company", group=lead["name"], top=1)["items"]
            why["company"] = co[0] if co else None
        bits = []
        if why.get("account") and why["account"]["name"].lower() != lead["name"].lower():
            bits.append(why["account"]["name"].lower())
        if why.get("company"):
            bits.append(f"at {why['company']['name'].replace(' Pty Ltd', '')}")
        s.append(f"The biggest change was {lead['name']}, {_up(lead['delta'], 'up', 'down')} "
                 f"{fmt.money(abs(lead['delta']))} or {_pct_abs(lead['pct'])}" + (f", mostly {' '.join(bits)}." if bits else "."))
        second = drv_opex["items"][1] if len(drv_opex["items"]) > 1 else None
        if second and abs(second["delta"]) > 0.1 * abs(opex["delta"]):
            s.append(f"{second['name']} was next, {_up(second['delta'], 'up', 'down')} {fmt.money(abs(second['delta']))}.")
    slides.append({"key": "opex", "title": "Operating expenses", "narration": s,
                   "data": {"metric": opex, "drivers": drv_opex, "why": why, "share_of_revenue": opex_share}})

    # 4 - Cost of sales -----------------------------------------------------------------
    s = [f"Cost of sales {_up(cos['delta'], 'rose', 'fell')} {_pct_abs(cos['pct'])} to {fmt.money(cos['current'])}, "
         f"or {cos_share:.1f}% of revenue."]
    lead_c = drv_cos["items"][0] if drv_cos["items"] else None
    if lead_c and abs(lead_c["delta"]) > 0:
        s.append(f"{lead_c['name']} moved the most, {_up(lead_c['delta'], 'up', 'down')} {fmt.money(abs(lead_c['delta']))}.")
    slides.append({"key": "cos", "title": "Cost of sales", "narration": s,
                   "data": {"metric": cos, "drivers": drv_cos, "share_of_revenue": cos_share}})

    # 5 - Money owed by customers -----------------------------------------------------------
    over60 = sum(b["amount"] for b in ar["buckets"][3:])
    s = [f"Customers owe {fmt.money(ar['total'])} at the end of {ar['as_of_display']}, and "
         f"{fmt.money(ar['overdue'])}, or {100 * ar['overdue'] / ar['total']:.0f}%, is overdue."]
    if over60 > 0.02 * ar["total"]:
        s.append(f"{fmt.money(over60)} has been waiting for more than 60 days.")
    if ar["dso"] is not None:
        line = f"On average customers take {ar['dso']:.0f} days to pay"
        prev = ar.get("previous")
        if prev and prev["dso"] is not None and round(prev["dso"]) != round(ar["dso"]):
            line += f", {'slower' if ar['dso'] > prev['dso'] else 'faster'} than {prev['dso']:.0f} days in {prev['as_of_display']}"
        s.append(line + ".")
    slides.append({"key": "receivables", "title": "Money owed to us", "narration": s, "data": {"receivables": ar}})

    # 6 - Top customers -------------------------------------------------------------------------
    items = top["items"]
    s = [f"Your top five customers brought in {top['top_share']:.0f}% of revenue."]
    if items:
        t1 = items[0]
        s.append(f"{_short_name(t1['name'], True)} is the largest at {fmt.money(t1['revenue'])}"
                 + (f", and still owes {fmt.money(t1['open_balance'])}." if t1["open_balance"] >= 1000 else "."))
    lost = cust.get("lost_customer_revenue", 0.0)
    if lost > 0.02 * rev["current"]:
        s.append(f"Customers who stopped buying took {fmt.money(lost)} of revenue away compared with {cname}.")
    slides.append({"key": "customers", "title": "Top customers", "narration": s,
                   "data": {"top": {**top, "items": [{**i, "name": _short_name(i["name"], company)} for i in items]},
                            "lost_customer_revenue": lost}})

    # 7 - What to watch ---------------------------------------------------------------------------
    explained = {(c.get("account_group") or "").lower() for c in commentary}
    watch: list[dict] = []
    for f in [f for f in anomalies["flags"] if f["group"].lower() not in explained][:2]:
        watch.append({"title": f"{f['group']} {_up(f['delta'], 'up', 'down')} {_pct_abs(f['pct'])}",
                      "text": f"Usually {fmt.pct(f['typical_pct'])} at this time of year. Management to confirm why.",
                      "bad": f["adverse"], "flag": f,
                      "say": f"{f['group']} is {_up(f['delta'], 'up', 'down')} {_pct_abs(f['pct'])}, when it usually "
                             f"{'rises' if f['typical_pct'] >= 0 else 'falls'} about {_pct_abs(f['typical_pct'])} at this "
                             f"time of year, so management should confirm why."})
    if len(watch) < 2 and (opex["pct"] or 0) > (rev["pct"] or 0) + 1:
        watch.append({"title": "Costs growing faster than sales",
                      "text": f"Operating expenses {fmt.pct(opex['pct'])} vs revenue {fmt.pct(rev['pct'])}.", "bad": True,
                      "say": f"Operating expenses grew {_pct_abs(opex['pct'])} while revenue grew {_pct_abs(rev['pct'])}, "
                             f"so costs are rising faster than sales."})
    prev_ar = ar.get("previous")
    if len(watch) < 3 and prev_ar and prev_ar["dso"] and ar["dso"] and ar["dso"] - prev_ar["dso"] >= 2:
        watch.append({"title": "Customers paying more slowly",
                      "text": f"{ar['dso']:.0f} days to pay, was {prev_ar['dso']:.0f}.", "bad": True, "say": None})
    for c in commentary[:1]:
        watch.append({"title": "Management note", "text": c["note"], "bad": None, "say": f"Management note: {c['note']}"})
    flagged = [w for w in watch if w.get("flag")]
    if len(flagged) >= 2:  # one sentence for two unusual movements keeps the video short
        a1, a2 = flagged[0]["flag"], flagged[1]["flag"]
        s = [f"{a1['group']} is {_up(a1['delta'], 'up', 'down')} {_pct_abs(a1['pct'])} and {a2['group']} is "
             f"{_up(a2['delta'], 'up', 'down')} {_pct_abs(a2['pct'])}, well outside the usual pattern for this time of year, "
             f"so management should confirm why."]
    else:
        s = [w["say"] for w in watch if w["say"]][:2]
    s = s or ["Nothing looks unusual compared with previous years."]
    s.append("Ask the AI analyst below this video if you want to go deeper.")
    followups = _followups(lead, company, period)
    slides.append({"key": "watch", "title": "What to watch", "narration": s,
                   "data": {"watch": watch[:3], "followups": followups}})

    return {
        "org": org, "entity": entity, "company": company, "period": period.label, "period_display": period.display,
        "compare_period": cmp["compare_period"], "compare_display": cmp["compare_display"], "basis": basis,
        "compare_name": cname, "slides": slides, "anomalies": anomalies["flags"], "source": engine.wh.source,
        "followups": followups,
    }


def _followups(lead_opex: dict | None, company: str | None, period: Period) -> list[str]:
    """Questions a leader might ask after watching. The UI appends the period and company, and the
    offline chat router can answer each of them (receivables questions are left out until chat covers them)."""
    q = []
    if lead_opex:
        q.append(f"Why did {lead_opex['name']} {'go up' if lead_opex['delta'] >= 0 else 'go down'}?")
    q += ["What drove net profit?", "Which customers drove revenue?", "What drove cost of sales?"]
    if not company:
        q.append("Which companies drove revenue?")
    if period.grain in ("month", "quarter"):
        q.append("Anything unusual?")
    return q[:6]
