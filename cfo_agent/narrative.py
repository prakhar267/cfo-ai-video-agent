"""Turns engine output into a slide-by-slide report script.

Step 1 (always): deterministic template narration built only from engine facts.
Step 2 (optional): Claude rewrites the narration for flow and emphasis. Every
number in the rewrite is checked against the facts; a slide whose rewrite
introduces a number that is not in the facts falls back to the template text.
"""
from __future__ import annotations

from cfo_agent import fmt
from cfo_agent.analytics import METRICS, Engine
from cfo_agent.periods import Period

ORG = "Clear Tax Group"


def _lead(items: list[dict]) -> dict | None:
    return items[0] if items else None


def build_report(engine: Engine, period: Period, basis: str = "prior", company: str | None = None,
                 org: str = ORG) -> dict:
    cmp = engine.compare(period, basis, company)
    m = cmp["metrics"]
    entity = engine.wh.companies[company] if company else org
    cname = cmp["compare_name"]
    rev, cos, gp, opex = m["revenue"], m["cost_of_sales"], m["gross_profit"], m["operating_expenses"]
    ebitda, np_, nm, gm = m["ebitda"], m["net_profit"], m["net_margin"], m["gross_margin"]

    drv_rev = engine.drivers("revenue", period, basis, "group", company)
    drv_cos = engine.drivers("cost_of_sales", period, basis, "group", company)
    drv_opex = engine.drivers("operating_expenses", period, basis, "group", company)
    bridge = engine.drivers("net_profit", period, basis, company=company)
    anomalies = engine.anomalies(period, basis, company) if period.grain in ("month", "quarter") else {"flags": []}
    typical = engine.typical_change("revenue", period, basis, company)
    hist_grain = "quarter" if period.grain == "quarter" else ("fy" if period.grain == "fy" else "month")
    ranks = {}
    if period.grain != "ytd":
        for k in ("revenue", "gross_profit", "operating_expenses", "net_profit"):
            ranks[k] = engine.history_rank(k, period, company)
    commentary = engine.wh.commentary(period.label)

    def mv(name: str, x: dict, verb_up: str = "increased", verb_down: str = "decreased") -> str:
        return f"{fmt.direction(x['delta'], verb_up, verb_down)} by {fmt.delta_phrase(x['delta'], x['pct'])}"

    slides: list[dict] = []

    # 1 - Executive overview ---------------------------------------------------
    s1 = [f"This is the {'monthly' if period.grain == 'month' else 'quarterly' if period.grain == 'quarter' else 'annual'} "
          f"executive report for {entity}, covering {period.display} compared with {cmp['compare_display']}, on the accrual basis.",
          f"{entity} recorded Revenue of {fmt.money(rev['current'])} this period, "
          f"{'an increase' if rev['delta'] >= 0 else 'a decrease'} of {fmt.delta_phrase(rev['delta'], rev['pct'])} compared to {cname}."]
    lead_word = "Consequently" if (rev["delta"] >= 0) != (np_["delta"] >= 0) else "Meanwhile"
    s1.append(f"{lead_word}, illustrative EBITDA {fmt.direction(ebitda['delta'], 'rose', 'fell')} "
              f"{fmt.delta_phrase(ebitda['delta'], ebitda['pct'])} to {fmt.money(ebitda['current'])}, and Net Profit "
              f"{fmt.direction(np_['delta'])} by {fmt.delta_phrase(np_['delta'], np_['pct'])} to {fmt.money(np_['current'])}, "
              f"moving Net Margin {'up' if nm['delta'] >= 0 else 'down'} by {fmt.pp(nm['delta'])} to {fmt.pct(nm['current'], False)}.")
    slides.append({"key": "overview", "title": "Executive Overview", "narration": s1,
                   "data": {"metrics": m, "cards": ["revenue", "gross_profit", "gross_margin", "net_profit"]}})

    # 2 - Revenue --------------------------------------------------------------
    s2 = [f"Total Revenue {'reached' if rev['delta'] >= 0 else 'fell to'} {fmt.money(rev['current'])}, "
          f"{'up' if rev['delta'] >= 0 else 'down'} {fmt.delta_phrase(rev['delta'], rev['pct'])} from {fmt.money(rev['previous'])} {cname}."]
    lead = _lead(drv_rev["items"])
    if lead and lead["share_of_change"] is not None:
        s2.append(f"{lead['name']} {fmt.direction(lead['delta'], 'grew', 'declined')} {fmt.delta_phrase(lead['delta'], lead['pct'])} "
                  f"to {fmt.money(lead['current'])}, the largest single movement, equal to {abs(lead['share_of_change']):.1f}% "
                  f"of the net revenue change.")
        offset = next((i for i in drv_rev["items"][1:] if (i["delta"] >= 0) != (lead["delta"] >= 0)), None)
        if offset and abs(offset["delta"]) > 0.15 * abs(lead["delta"]):
            s2.append(f"This was partly offset by {offset['name']}, which {fmt.direction(offset['delta'], 'rose', 'fell')} "
                      f"{fmt.delta_phrase(offset['delta'], offset['pct'])}.")
    if typical:
        gap = (rev["pct"] or 0) - typical["average_pct"]
        base_txt = ("year-on-year growth for this period has averaged" if basis == "yoy" else "this seasonal transition has averaged")
        s2.append(f"Over prior years, {base_txt} {fmt.pct(typical['average_pct'])}, so this period was "
                  f"{'ahead of' if gap > 1 else 'behind' if gap < -1 else 'in line with'} the usual pattern.")
    slides.append({"key": "revenue", "title": "Revenue Performance", "narration": s2,
                   "data": {"metric": rev, "drivers": drv_rev}})

    # 3 - Cost of sales ----------------------------------------------------------
    s3 = [f"Cost of Sales {mv('Cost of Sales', cos)} to {fmt.money(cos['current'])} from {fmt.money(cos['previous'])}."]
    lead = _lead(drv_cos["items"])
    if lead and lead["share_of_change"] is not None:
        s3.append(f"{lead['name']} accounted for {abs(lead['share_of_change']):.1f}% of this movement, "
                  f"{fmt.direction(lead['delta'], 'rising', 'falling')} {fmt.delta_phrase(lead['delta'], lead['pct'])} "
                  f"to {fmt.money(lead['current'])}, a {fmt.pp(lead['margin_impact_pp'])} impact on Gross Margin.")
    slides.append({"key": "cost_of_sales", "title": "Cost of Sales", "narration": s3,
                   "data": {"metric": cos, "drivers": drv_cos}})

    # 4 - Gross profit & margin --------------------------------------------------
    s4 = [f"Gross Profit {mv('Gross Profit', gp)} to {fmt.money(gp['current'])}, with Gross Margin "
          f"{'improving to' if gm['delta'] > 0.05 else 'slipping to' if gm['delta'] < -0.05 else 'steady at'} {fmt.pct(gm['current'], False)} "
          f"({fmt.pp(gm['delta'])})."]
    worst = min(drv_cos["items"], key=lambda i: i.get("margin_impact_pp", 0), default=None)
    if worst and worst.get("margin_impact_pp", 0) < -0.05:
        s4.append(f"The largest drag on margin was {worst['name']}, which reduced Gross Margin by {fmt.pp(worst['margin_impact_pp'])}.")
    gp_trend = engine.trend("gross_profit", hist_grain, 12, period, company)
    gm_trend = engine.trend("gross_margin", hist_grain, 12, period, company)
    slides.append({"key": "gross_profit", "title": "Gross Profit and Margin", "narration": s4,
                   "data": {"gp": gp, "gm": gm, "gp_trend": gp_trend, "gm_trend": gm_trend}})

    # 5 - Operating expenses ----------------------------------------------------
    s5 = [f"Operating Expenses {mv('Operating Expenses', opex, 'rose', 'fell')} to {fmt.money(opex['current'])}."]
    lead = _lead(drv_opex["items"])
    if lead and lead["share_of_change"] is not None:
        s5.append(f"{lead['name']} contributed {abs(lead['share_of_change']):.1f}% of this movement, "
                  f"{fmt.direction(lead['delta'], 'expanding', 'reducing')} by {fmt.delta_phrase(lead['delta'], lead['pct'])} "
                  f"to {fmt.money(lead['current'])} and impacting Net Margin by {fmt.pp(lead['margin_impact_pp'])}.")
        second = drv_opex["items"][1] if len(drv_opex["items"]) > 1 else None
        if second and abs(second["delta"]) > 0.1 * abs(opex["delta"]):
            s5.append(f"{second['name']} was next, {fmt.direction(second['delta'], 'up', 'down')} {fmt.delta_phrase(second['delta'], second['pct'])}.")
    slides.append({"key": "opex", "title": "Operating Expenses", "narration": s5,
                   "data": {"metric": opex, "drivers": drv_opex}})

    # 6 - Profitability bridge --------------------------------------------------
    s6 = [f"Illustrative EBITDA {mv('EBITDA', ebitda)} to {fmt.money(ebitda['current'])}.",
          f"Net Profit {fmt.direction(np_['delta'], 'grew', 'declined')} by {fmt.delta_phrase(np_['delta'], np_['pct'])} to "
          f"{fmt.money(np_['current'])}, {'lifting' if nm['delta'] >= 0 else 'reducing'} Net Margin by {fmt.pp(nm['delta'])} "
          f"to {fmt.pct(nm['current'], False)}."]
    slides.append({"key": "profitability", "title": "Profitability", "narration": s6,
                   "data": {"bridge": bridge, "ebitda": ebitda, "np": np_, "nm": nm}})

    # 7 - Companies (group view only) -------------------------------------------
    if not company:
        comp = engine.company_breakdown(period, basis)
        drv_co = engine.drivers("revenue", period, basis, "company")
        best = max(comp, key=lambda r: r["revenue"]["delta"])
        worst_c = min(comp, key=lambda r: r["net_margin"]["current"])
        s7 = [f"By company, {best['name']} delivered the largest revenue movement, "
              f"{fmt.delta_phrase(best['revenue']['delta'], best['revenue']['pct'])}."]
        s7.append(f"{worst_c['name']} has the lowest Net Margin at {fmt.pct(worst_c['net_margin']['current'], False)}, "
                  f"{fmt.pp(worst_c['net_margin']['delta'])} versus {cname}.")
        decliners = [r for r in comp if r["revenue"]["delta"] < 0]
        if decliners:
            names = ", ".join(r["name"] for r in decliners)
            s7.append(f"Revenue declined at {names}.")
        slides.append({"key": "companies", "title": "Company Performance", "narration": s7,
                       "data": {"companies": comp, "drivers": drv_co}})

    # 8 - Historical context ------------------------------------------------------
    s8 = []
    if ranks:
        r = ranks["revenue"]
        unit = {"quarter": "quarters", "month": "months", "fy": "years"}[r["grain"]]
        if r["is_record_high"]:
            s8.append(f"Revenue of {fmt.money(r['value'])} is the highest on record, ranking 1 of {r['of']} {unit} analysed.")
        else:
            s8.append(f"Revenue ranked {r['rank']} of {r['of']} {unit} analysed; the peak was {fmt.money(r['highest']['value'])} "
                      f"in {r['highest']['period']}.")
        o = ranks["operating_expenses"]
        if o["rank"] <= 3:
            also = " also" if r["is_record_high"] else ""
            s8.append(f"Operating Expenses{also} {'reached a historical high' if o['is_record_high'] else 'ranked ' + str(o['rank']) + ' of ' + str(o['of'])} "
                      f"at {fmt.money(o['value'])}.")
        n = ranks["net_profit"]
        s8.append(f"Net Profit ranked {n['rank']} of {n['of']} {unit}.")
    rev_tr = engine.trend("revenue", hist_grain, 0 if hist_grain != "month" else 36, period, company)
    np_tr = engine.trend("net_profit", hist_grain, 0 if hist_grain != "month" else 36, period, company)
    gp_tr = engine.trend("gross_profit", hist_grain, 0 if hist_grain != "month" else 36, period, company)
    if s8:
        slides.append({"key": "history", "title": "Historical Context", "narration": s8,
                       "data": {"revenue": rev_tr, "gross_profit": gp_tr, "net_profit": np_tr, "ranks": ranks}})

    # 9 - Highlights & management review -------------------------------------------
    favourable, adverse = [], []
    for k in ("revenue", "gross_profit", "net_profit", "net_margin", "gross_margin", "operating_expenses", "cost_of_sales"):
        x = m[k]
        good = x["delta"] > 0 if k not in ("operating_expenses", "cost_of_sales") else x["delta"] < 0
        size = abs(x["delta"]) if k not in ("net_margin", "gross_margin") else abs(x["delta"]) * rev["current"] / 100
        if size < 0.01 * rev["current"]:
            continue
        label = METRICS[k]
        val = fmt.pp(x["delta"]) if k in ("net_margin", "gross_margin") else fmt.delta_phrase(x["delta"], x["pct"])
        (favourable if good else adverse).append({"name": label, "value": val})
    review = []
    explained = {(c.get("account_group") or "").lower() for c in commentary}
    for f in [f for f in anomalies["flags"] if f["group"].lower() not in explained][:3]:
        review.append(f"Management to confirm the driver behind {f['group']} moving {fmt.pct(f['pct'])} ({fmt.money(f['delta'], True)}), "
                      f"against a usual {fmt.pct(f['typical_pct'])} for this period.")
    s9 = ["Key highlights."]
    if ranks and ranks["revenue"]["is_record_high"]:
        s9.append(f"Revenue reached a historical peak of {fmt.money(rev['current'])} ({fmt.pct(rev['pct'])}, {fmt.money(rev['delta'], True)}).")
    elif favourable:
        s9.append(f"Favourable: {favourable[0]['name']} {favourable[0]['value']}.")
    if adverse:
        s9.append("Adverse: " + "; ".join(f"{a['name']} {a['value']}" for a in adverse[:2]) + ".")
    for c in commentary[:2]:
        s9.append(f"Management commentary: {c['note']}")
    if review:
        s9.append("For management review.")
        s9.extend(review[:2])
    s9.append("This concludes the executive report.")
    slides.append({"key": "highlights", "title": "Management Highlights", "narration": s9,
                   "data": {"favourable": favourable, "adverse": adverse, "review": review, "commentary": commentary}})

    return {
        "org": org, "entity": entity, "company": company, "period": period.label, "period_display": period.display,
        "compare_period": cmp["compare_period"], "compare_display": cmp["compare_display"], "basis": basis,
        "compare_name": cname, "slides": slides, "anomalies": anomalies["flags"], "source": engine.wh.source,
    }
