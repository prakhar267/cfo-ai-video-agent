"""Turns engine output into a story-style video script, chapter by chapter.

Standard story: the period told as a story about dashboard page 4 ("Company detail"):
  hook (a surprising contrast) -> the scorecard (KPI cards) -> month by month (P&L chart view) ->
  where the money went (operating expenses by account) -> the cost of delivering (cost of sales) ->
  money owed to you (aged receivables) -> who pays the bills (top customers) -> the twist ->
  three things to remember -> your next step.

Custom story (``points`` given, e.g. from a chat prompt): hook from the prompt, one chapter per point in
the user's order (each mapped to real numbers, or a plain message card), then recap and next step.

Style: conversational, second person, short sentences, a question then the answer, everyday analogies.
Every figure comes from the engine. Step 2 (optional) lets Claude polish the wording; llm.polish_narration
rejects any rewrite that introduces a number not present in this template text.

Each slide: key (unique), kind (how it is drawn), title, narration (one caption per sentence), data,
and optionally chapter (the title card shown before the content builds).
"""
from __future__ import annotations

import re

from cfo_agent import fmt
from cfo_agent.analytics import Engine
from cfo_agent.periods import FULL_MONTHS, Period

ORG = "Clear Tax Group"

# Ledger account -> the line names used on dashboard page 4
PAGE4_LINES = {
    "Wages and salaries": "Wages and super", "Superannuation": "Wages and super", "Workcover": "Wages and super",
    "Marketing and advertising": "Marketing", "Travel and entertainment": "Travel", "Other operating expenses": "Other",
    "Direct purchases": "Purchases",
}


def spoken_period(p: Period) -> str:
    """How the period is said out loud: 'Q1 FY2027', 'November 2026', 'FY2027 to date'."""
    if p.grain == "ytd":
        return p.label.replace("-YTD", "") + " to date"
    return p.display


def _up(x: float, up: str, down: str, flat: str = "was flat") -> str:
    return fmt.direction(x, up, down, flat)


def _pc(v: float | None) -> str:
    return "n/a" if v is None else f"{abs(v):.1f}%"


def _signed(v: float | None) -> str:
    return "n/a" if v is None else f"{'+' if v >= 0 else '-'}{abs(v):.1f}%"


def _co(name: str) -> str:
    return name.replace(" Pty Ltd", "")


def _short_name(name: str, company: str | None) -> str:
    """'Jacaranda Family Trust (A)' -> 'Jacaranda Family Trust' when the video is about one company."""
    return name.rsplit(" (", 1)[0] if company else name


def _spoken_customer(name: str) -> str:
    """'Brightwater Holdings (C)' -> 'Brightwater Holdings, at Company C'."""
    if name.endswith(")") and " (" in name:
        base, co = name.rsplit(" (", 1)
        return f"{base}, at Company {co[:-1]},"
    return name


def _months(engine: Engine, p: Period, company: str | None) -> list[dict]:
    """Months for the P&L chart view: the months of the period (the last six months for a single month)."""
    start = p.start if p.end > p.start else p.end - 5
    out = []
    for t in range(max(start, engine.wh.first_month), p.end + 1):
        k = engine.kpis(Period("month", t, t), company)
        y, m = divmod(t, 12)
        out.append({"ym": t, "label": FULL_MONTHS[m][:3], "name": FULL_MONTHS[m], "year": y, "in_period": t >= p.start,
                    "revenue": k["revenue"], "operating_expenses": k["operating_expenses"],
                    "net_profit": k["net_profit"], "net_margin": k["net_margin"]})
    return out


def _lines(engine: Engine, metric: str, p: Period, basis: str, company: str | None, revenue: float) -> list[dict]:
    """Account-level lines as page 4 shows them, with % of revenue, largest first."""
    items = engine.drivers(metric, p, basis, "account", company, top=200)["items"]
    out: dict[str, dict] = {}
    for i in items:
        name = PAGE4_LINES.get(i["name"], i["name"])
        o = out.setdefault(name, {"name": name, "current": 0.0, "previous": 0.0, "accounts": []})
        o["current"] += i["current"]
        o["previous"] += i["previous"]
        o["accounts"].append(i["name"])
    for o in out.values():
        o["delta"] = o["current"] - o["previous"]
        o["pct"] = 100 * o["delta"] / o["previous"] if o["previous"] else None
        o["share_of_revenue"] = 100 * o["current"] / revenue if revenue else 0.0
    return sorted(out.values(), key=lambda o: -o["current"])


def _why(engine: Engine, metric: str, p: Period, basis: str, company: str | None, group: str) -> dict:
    acct = engine.drivers(metric, p, basis, "account", company, group=group, top=1)["items"]
    why = {"account": acct[0] if acct else None, "company": None}
    if not company:
        co = engine.drivers(metric, p, basis, "company", group=group, top=1)["items"]
        why["company"] = co[0] if co else None
    return why


def _why_words(why: dict, group: str) -> str:
    """' wages and salaries at Company A' (leading space), or '' when there is nothing to add."""
    bits = []
    if why.get("account") and why["account"]["name"].lower() != group.lower():
        bits.append(why["account"]["name"].lower())
    if why.get("company"):
        bits.append(f"at {_co(why['company']['name'])}")
    return (" " + " ".join(bits)) if bits else ""


def _flags(engine: Engine, period: Period, basis: str, company: str | None, explained: set[str]) -> list[dict]:
    if period.grain not in ("month", "quarter"):
        return []
    return [f for f in engine.anomalies(period, basis, company)["flags"] if f["group"].lower() not in explained]


class _Facts:
    """Everything the chapters need, computed once."""

    def __init__(self, engine: Engine, period: Period, basis: str, company: str | None, org: str):
        self.e, self.p, self.basis, self.company = engine, period, basis, company
        self.cmp = engine.compare(period, basis, company)
        self.m = self.cmp["metrics"]
        self.entity = engine.wh.companies[company] if company else org
        self.cname = self.cmp["compare_name"]
        self.said = spoken_period(period)
        rev = self.m["revenue"]["current"]
        self.opex_lines = _lines(engine, "operating_expenses", period, basis, company, rev)
        self.cos_lines = _lines(engine, "cost_of_sales", period, basis, company, rev)
        self.drv_opex = engine.drivers("operating_expenses", period, basis, "group", company)
        self.drv_cos = engine.drivers("cost_of_sales", period, basis, "group", company)
        self.drv_rev = engine.drivers("revenue", period, basis, "group", company)
        self.ar = engine.receivables(period, basis, company)
        self.top = engine.top_customers(period, basis, company)
        self.cust = engine.drivers("revenue", period, basis, "customer", company, top=1)
        self.commentary = [c for c in engine.wh.commentary(period.label) if not company or c["company"] in (None, company)]
        explained = {(c.get("account_group") or "").lower() for c in self.commentary}
        self.flags = _flags(engine, period, basis, company, explained)
        self.lead_opex = self.drv_opex["items"][0] if self.drv_opex["items"] else None
        self.months = _months(engine, period, company)

    def share(self, v: float) -> float:
        rev = self.m["revenue"]["current"]
        return 100 * v / rev if rev else 0.0


# ---------------------------------------------------------------- chapters (shared by both stories)
def _ch(key, kind, title, narration, data, chapter=None) -> dict:
    s = {"key": key, "kind": kind, "title": title, "narration": [x for x in narration if x], "data": data}
    if chapter:
        s["chapter"] = chapter
    return s


def _kpis(f: _Facts, key="kpis", chapter=None, opener=None) -> dict:
    m, ar = f.m, f.ar
    rev, gp, opex, np_, gm, nm = (m[k] for k in ("revenue", "gross_profit", "operating_expenses", "net_profit",
                                                 "gross_margin", "net_margin"))
    keep = max(0.0, nm["current"])
    clue = opener is None and (rev["pct"] or 0) > 0 and (opex["pct"] or 0) > (rev["pct"] or 0)  # pays off in "The answer"
    s = [opener or f"First, the scorecard for {_co(f.entity)}.",
         f"Revenue came in at {fmt.money(rev['current'])}, {_up(rev['delta'], 'up', 'down')} {_pc(rev['pct'])}.",
         f"After the cost of delivering the work, {fmt.money(gp['current'])} was left: a {gm['current']:.1f}% gross margin.",
         f"Then operating expenses took {fmt.money(opex['current'])}, {_up(opex['delta'], 'up', 'down')} {_pc(opex['pct'])}.",
         "Notice that: costs grew faster than revenue. Hold that thought." if clue else None,
         f"What's left is net profit: {fmt.money(np_['current'])}, a {nm['current']:.1f}% margin, "
         f"{_up(nm['delta'], 'up', 'down', 'unchanged')} {abs(nm['delta']):.1f} points.",
         f"Put simply: out of every $100 a client paid, you kept ${keep:.0f}."]
    s = [x for x in s if x]
    other = rev["current"] - m["cost_of_sales"]["current"] - opex["current"] - np_["current"]
    split = [{"name": "Cost of sales", "value": m["cost_of_sales"]["current"]},
             {"name": "Operating expenses", "value": opex["current"]},
             {"name": "Tax, interest and depreciation", "value": other}, {"name": "Net profit", "value": np_["current"]}]
    return _ch(key, "kpis", "The scorecard", s,
               {"metrics": m, "receivables": {k: ar[k] for k in ("total", "overdue", "dso")}, "split": split},
               chapter or {"n": 1, "title": "The scorecard", "q": f"{f.said} vs {f.cname}"})


def _pnl(f: _Facts, key="pnl", chapter=None, opener="Was it steady, or one lucky month?") -> dict:
    months, m = f.months, f.m
    inside = [x for x in months if x["in_period"]]
    s = [opener]
    if len(months) >= 2:
        pool = inside if len(inside) >= 2 else months
        best = max(pool, key=lambda x: x["revenue"])
        s.append(f"{best['name']} was the best month, with income of {fmt.money(best['revenue'])}.")
        a, b = pool[0], pool[-1]
        ch = 100 * (b["revenue"] - a["revenue"]) / a["revenue"] if a["revenue"] else 0
        if abs(ch) < 3:
            s.append(f"Income held steady, from {fmt.money(a['revenue'])} in {a['name']} to {fmt.money(b['revenue'])} in {b['name']}.")
        else:
            s.append(f"Income {'climbed' if ch > 0 else 'slipped'} from {fmt.money(a['revenue'])} in {a['name']} "
                     f"to {fmt.money(b['revenue'])} in {b['name']}.")
        if abs(b["net_margin"] - a["net_margin"]) >= 0.5:
            better = b["net_margin"] > a["net_margin"]
            s.append(f"But look at net margin: it {'improved' if better else 'slipped'} from "
                     f"{a['net_margin']:.1f}% to {b['net_margin']:.1f}%.")
            s.append("So things got better as the period went on." if better else
                     "So the squeeze built up over time. It wasn't just one bad month.")
        else:
            s.append(f"Net margin stayed close to {b['net_margin']:.1f}%, so it was steady, not one lucky month.")
    else:
        s.append(f"Net profit for {f.said} is {fmt.money(m['net_profit']['current'])}.")
    totals = {k: m[k]["current"] for k in ("revenue", "operating_expenses", "net_profit")}
    return _ch(key, "pnl", "Month by month", s,
               {"months": months, "totals": totals, "period_label": f.p.short, "period_display": f.p.display},
               chapter or {"n": 2, "title": "Month by month", "q": opener})


def _mystery(f: _Facts) -> bool:
    """True when revenue grew but profit lagged: the story is then 'where did the money go?'."""
    r, n = f.m["revenue"]["pct"] or 0, f.m["net_profit"]["pct"] or 0
    return r > 0 and n < r


def _opex(f: _Facts, key="opex", chapter=None, opener=None) -> dict:
    opex = f.m["operating_expenses"]
    lines, lead = f.opex_lines, f.lead_opex
    share = f.share(opex["current"])
    standard = opener is None
    if standard:
        opener = "So, where did the money go?" if _mystery(f) else "So what did you spend it on?"
    s = [opener] + (["Let's follow the costs."] if standard and _mystery(f) else [])
    if lines:
        top = lines[0]
        s.append(f"Operating expenses took ${share:.0f} of every $100 of revenue, and ${top['share_of_revenue']:.0f} "
                 f"of that was {top['name'].lower()}.")
    why = {}
    if lead and abs(lead["delta"]) > 0:
        why = _why(f.e, "operating_expenses", f.p, f.basis, f.company, lead["name"])
        ww = _why_words(why, lead["name"])
        s.append(f"The biggest change? {lead['name']}, {_up(lead['delta'], 'up', 'down')} {fmt.money(abs(lead['delta']))}, "
                 f"or {_pc(lead['pct'])}" + (f", mostly{ww}." if ww else "."))
        second = f.drv_opex["items"][1] if len(f.drv_opex["items"]) > 1 else None
        if second and abs(second["delta"]) > 0.1 * abs(opex["delta"]):
            s.append(f"{second['name']} came next, {_up(second['delta'], 'up', 'down')} {fmt.money(abs(second['delta']))}.")
        cname, _, clead = _cost_driver(f)
        if standard and _mystery(f) and cname == "operating expenses" and clead and clead["name"] == lead["name"] and lead["delta"] > 0:
            s.append(f"Keep {lead['name']} in mind. It comes back at the end.")
    return _ch(key, "lines", "Where the money went", s,
               {"heading": "Operating expenses", "metric": opex, "lines": lines[:7], "share_of_revenue": share,
                "lead": lead, "why": why, "color": "blue"},
               chapter or {"n": 3, "title": "Where the money went", "q": "Where did the money go?" if _mystery(f) else opener})


def _cos(f: _Facts, key="cos", chapter=None, opener="What did it cost to deliver the work?") -> dict:
    cos = f.m["cost_of_sales"]
    lines = f.cos_lines
    share = f.share(cos["current"])
    s = [opener,
         f"Cost of sales was {fmt.money(cos['current'])}, {share:.0f}% of revenue, {_up(cos['delta'], 'up', 'down')} {_pc(cos['pct'])}."]
    lead = max(lines, key=lambda o: abs(o["delta"])) if lines else None
    if lines:
        if lead is lines[0] and abs(lead["delta"]) > 0:
            s.append(f"{lines[0]['name']} is the biggest piece, {fmt.money(lines[0]['current'])}, and moved the most, "
                     f"{_up(lead['delta'], 'up', 'down')} {fmt.money(abs(lead['delta']))}.")
        else:
            s.append(f"{lines[0]['name']} is the biggest piece, at {fmt.money(lines[0]['current'])}.")
            if lead and abs(lead["delta"]) > 0:
                s.append(f"{lead['name']} moved the most, {_up(lead['delta'], 'up', 'down')} {fmt.money(abs(lead['delta']))}.")
    r, c = f.m["revenue"]["pct"], cos["pct"]
    if r is not None and c is not None and r > 0:
        if cos["delta"] < 0:
            s.append("So delivering the work actually got cheaper.")
        elif c < r:
            s.append("That grew more slowly than revenue, so delivery costs aren't the problem.")
        elif c > r:
            s.append("That grew faster than revenue, so delivery is squeezing margins too.")
    return _ch(key, "lines", "The cost of delivering", s,
               {"heading": "Cost of sales", "metric": cos, "lines": lines[:7], "share_of_revenue": share,
                "lead": lead, "why": {}, "color": "teal"},
               chapter or {"n": 4, "title": "The cost of delivering", "q": opener})


def _receivables(f: _Facts, key="receivables", chapter=None, opener=None) -> dict:
    ar = f.ar
    total = ar["total"] or 1
    b = ar["buckets"]
    over60, over90 = sum(x["amount"] for x in b[3:]), b[4]["amount"]
    standard = opener is None
    s = (["Profit is one thing. Cash in the bank is another.", "Have you actually been paid?"] if standard else [opener])
    s.append(f"Not all of it. Customers owe you {fmt.money(ar['total'])}, and {fmt.money(ar['overdue'])} of it, "
             f"{100 * ar['overdue'] / total:.0f}%, is overdue.")
    if standard and ar["overdue"] >= 0.25 * total:
        s.append("That's money you've earned but can't spend yet.")
    if over60 > 0.02 * total:
        s.append(f"{fmt.money(over60)} is more than 60 days late.")
    if ar["dso"] is not None:
        line = f"Customers take {ar['dso']:.0f} days to pay, on average"
        prev = ar.get("previous")
        if prev and prev["dso"] is not None and round(prev["dso"]) != round(ar["dso"]):
            line += f", {'slower' if ar['dso'] > prev['dso'] else 'faster'} than {prev['dso']:.0f} days before"
        s.append(line + ".")
    if ar["customers"]:
        c0 = ar["customers"][0]
        who = _short_name(c0["customer"], f.company) if f.company else _spoken_customer(c0["customer"])
        s.append(f"{who} owes the most, {fmt.money(c0['balance'])}.")
    return _ch(key, "receivables", "Money owed to you", s, {"receivables": ar},
               chapter or {"n": 5, "title": "Money owed to you", "q": "Have you actually been paid?"})


def _customers(f: _Facts, key="customers", chapter=None, opener="So who pays the bills?") -> dict:
    top = f.top
    items = top["items"]
    s = [opener, f"Your top five customers brought in {top['top_share']:.0f}% of all revenue."]
    if items:
        t1 = items[0]
        s.append(f"{_short_name(t1['name'], True)} leads with {fmt.money(t1['revenue'])}, {t1['share']:.1f}% of revenue"
                 + (f", and still owes you {fmt.money(t1['open_balance'])}." if t1["open_balance"] >= 1000 else "."))
    if top["top_share"] >= 40:
        s.append("That's a lot riding on five names, so keep them close.")
    elif top["top_share"] <= 25:
        s.append("Revenue is well spread, so no single customer can make or break the year.")
    else:
        s.append("A healthy spread, but worth watching.")
    lost = f.cust.get("lost_customer_revenue", 0.0)
    if lost > 0.02 * f.m["revenue"]["current"]:
        s.append(f"One warning: customers who stopped buying took {fmt.money(lost)} of revenue with them.")
    return _ch(key, "customers", "Who pays the bills", s,
               {"top": {**top, "items": [{**i, "name": _short_name(i["name"], f.company)} for i in items]},
                "lost_customer_revenue": lost},
               chapter or {"n": 6, "title": "Who pays the bills", "q": opener})


def _cost_driver(f: _Facts) -> tuple[str, dict, dict | None]:
    """The cost line that grew fastest ('operating expenses' or 'cost of sales') and its biggest group."""
    m = f.m
    name, mm = max([("operating expenses", m["operating_expenses"]), ("cost of sales", m["cost_of_sales"])],
                   key=lambda kv: (kv[1]["pct"] or 0))
    drv = f.drv_opex if name == "operating expenses" else f.drv_cos
    return name, mm, (drv["items"][0] if drv["items"] else None)


def _twist(f: _Facts) -> dict:
    m = f.m
    r, n = m["revenue"]["pct"] or 0, m["net_profit"]["pct"] or 0
    cname, cm, lead = _cost_driver(f)
    c = cm["pct"] or 0
    title, kicker = "The twist", "THE TWIST"
    named = None  # the cost line the narration names, shown as a callout on screen
    if r > 0 and n < r:
        title, kicker = "The answer", "THE ANSWER"
        s = ["So, back to our question: where did the money go?", f"Revenue grew {_pc(r)}, but {cname} grew {_pc(c)}."]
        if lead and lead["delta"] > 0:
            s.append(f"The biggest part was {lead['name']}, up {fmt.money(lead['delta'])}.")
            named = {"name": lead["name"], "delta": lead["delta"]}
        s.append("That's where the extra money went." if n >= 0 else "That's why profit went backwards.")
        lines = [(f"Revenue {_signed(r)}", "blue"), (f"{cname.capitalize()} {_signed(c)}", "orange")]
        sub = "Costs grew faster than sales"
    elif r > 0:
        s = ["Here's the good news.", f"Revenue grew {_pc(r)}, and net profit grew even faster, {_pc(n)}.",
             "Costs grew more slowly than sales, so more of every extra dollar stayed with you."]
        lines = [(f"Revenue {_signed(r)}", "blue"), (f"Net profit {_signed(n)}", "green")]
        sub = "Profit grew faster than sales"
    else:
        s = ["Here's the hard part.", f"Revenue fell {_pc(r)}, while {cname} moved {_signed(c)}.",
             f"So net profit {_up(m['net_profit']['delta'], 'still grew', 'fell')} {_pc(n)}."]
        lines = [(f"Revenue {_signed(r)}", "orange"), (f"Net profit {_signed(n)}", "orange" if n < 0 else "green")]
        sub = "Sales went backwards"
    if f.flags:
        a = f.flags[0]
        s.append(f"One more thing: {a['group']} is {_up(a['delta'], 'up', 'down')} {_pc(a['pct'])}, against a usual "
                 f"{_pc(a['typical_pct'])}. Someone should explain why.")
    return _ch("twist", "card", title, s,
               {"style": "twist", "kicker": kicker, "lines": lines, "sub": sub,
                "lead": named,
                "flags": [{"group": x["group"], "pct": x["pct"], "typical_pct": x["typical_pct"]} for x in f.flags[:2]]})


def _recap(takeaways: list[str]) -> dict:
    words = ["One", "Two", "Three"]
    s = ["Three things to remember."] + [f"{words[i]}: {t}" for i, t in enumerate(takeaways[:3])]
    return _ch("recap", "card", "Three things to remember", s,
               {"style": "recap", "kicker": "RECAP", "items": [t[0].upper() + t[1:] for t in takeaways[:3]]})


def _standard_takeaways(f: _Facts) -> list[str]:
    m = f.m
    cname, cm, lead = _cost_driver(f)
    t = [f"revenue {_up(m['revenue']['delta'], 'up', 'down')} {_pc(m['revenue']['pct'])} to {fmt.money(m['revenue']['current'])}.",
         f"{cname} {_up(cm['delta'], 'up', 'down')} {_pc(cm['pct'])}" + (f", led by {lead['name']}." if lead else ".")]
    ar = f.ar
    t.append(f"{fmt.money(ar['overdue'])} overdue, and {ar['dso']:.0f} days to get paid."
             if ar.get("dso") else f"{fmt.money(ar['overdue'])} is overdue.")
    return t


def _hook(f: _Facts) -> dict:
    m = f.m
    r, n = m["revenue"]["pct"] or 0, m["net_profit"]["pct"] or 0
    if r > 0 and n < r:
        s = [f"Revenue grew {_pc(r)}.", f"So profit grew {_pc(r)} too, right?",
             f"Not quite. Net profit {_up(m['net_profit']['delta'], 'grew', 'fell')} {_pc(n)}.",
             "Where did the money go? Let's find out."]
        lines = [(f"Revenue {_signed(r)}", "blue"), (f"Profit {_signed(n)}", "orange")]
        q = "So where did the extra money go?"
    elif r > 0:
        s = [f"Revenue grew {_pc(r)}.", f"And profit? It grew even faster: {_pc(n)}.", "How did that happen? Let's find out."]
        lines = [(f"Revenue {_signed(r)}", "blue"), (f"Profit {_signed(n)}", "green")]
        q = "How did that happen?"
    else:
        s = [f"Revenue fell {_pc(r)}.",
             f"And profit? {'It fell' if n < 0 else 'It actually grew'} {_pc(n)}.", "So what really happened? Let's find out."]
        lines = [(f"Revenue {_signed(r)}", "orange"), (f"Profit {_signed(n)}", "orange" if n < 0 else "green")]
        q = "So what really happened?"
    return _ch("hook", "card", "The big question", s,
               {"style": "hook", "kicker": f"{_co(f.entity).upper()} · {f.said.upper()}", "lines": lines, "q": q})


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


# ---------------------------------------------------------------- custom story (prompt + points)
_SYNONYMS = [  # checked in order; the first hit wins
    (r"wage|salar|hiring|\bhire|headcount|staff|payroll cost|superannuation|people cost|employee", ("group", "Employee Costs")),
    (r"\brent\b|occupancy|office", ("group", "Occupancy")),
    (r"subcontract|contractor", ("group", "Contractor Costs")),
    (r"marketing|campaign|advertis", ("group", "Marketing")),
    (r"software|technology|subscription|licen", ("group", "Technology & Software")),
    (r"travel", ("group", "Travel")),
]
_TOPICS = [
    (r"overdue|invoice|receivable|collect|debtor|chase|\bdso\b|owed|\bowe|cash|payment|paid|\bpay\b", "receivables"),
    (r"unusual|risk|anomal|\bodd\b|red flag|concern|worry|watch", "anomalies"),
    (r"cost of sales|direct cost|cogs|purchases|cost to deliver", "cos"),
    (r"overhead|opex|operating expense|expense|spend|\bcosts?\b", "opex"),
    (r"profit|margin|bottom line|earning", "profit"),
    (r"customer|client", "customers"),
    (r"revenue|sales|income|growth|grew|turnover|top line", "revenue"),
]
_GENERIC = {"costs", "services", "other", "direct", "returns", "expenses", "delivery", "materials", "fees", "overheads"}
_NUM = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s?(?:%|[kKmM]\b)?")


def match_point(engine: Engine, point: str) -> tuple[str, str | None]:
    """Map a user's point to (topic, detail): ('group', 'Employee Costs'), ('company', 'B'), ('receivables', None) ...
    or ('message', None) when nothing in the data matches."""
    s = point.lower()
    co = re.search(r"\bcompany\s+([a-e])\b", s)
    if co:  # "Marketing campaign for Company B" is about Marketing (at Company B), not the whole company
        rest = s.replace(co.group(0), " ")
        hit = match_point(engine, rest)
        return hit if hit[0] == "group" else ("company", co.group(1).upper())
    for pat, hit in _SYNONYMS:
        if re.search(pat, s):
            return hit
    groups = sorted({m["group"] for m in engine.wh.accounts.values()
                     if m["category"] in ("income", "cost_of_sales", "operating_expenses")}, key=len, reverse=True)
    for g in groups:  # a named group, e.g. "advisory" -> Advisory & Consulting
        words = [w for w in re.findall(r"[a-z]{5,}", g.lower()) if w not in _GENERIC]
        if g.lower() in s or any(re.search(rf"\b{w}", s) for w in words):
            return "group", g
    for pat, topic in _TOPICS:
        if re.search(pat, s):
            return topic, None
    return "message", None


def _numbers(point: str) -> list[tuple[float, str]]:
    """Numbers a user wrote in a point: (value, kind) with kind '%' or '$'."""
    out = []
    for raw in _NUM.findall(point):
        t = raw.replace(",", "").replace("$", "").strip()
        kind = "%" if t.endswith("%") else "$" if raw.startswith("$") or t[-1:].lower() in ("k", "m") else None
        if not kind:
            continue
        mult = 1e3 if t[-1:].lower() == "k" else 1e6 if t[-1:].lower() == "m" else 1
        try:
            out.append((float(t.rstrip("%kKmM").strip()) * mult, kind))
        except ValueError:
            continue
    return out


def _check_claim(point: str, pct: float | None, amount: float | None, said_pct: str, said_amount: str) -> tuple[str, str | None]:
    """(how to quote the point, correction sentence or None). A user's number that disagrees with the
    accounts is never repeated as fact: the point is quoted without it and the accounts' figure is given."""
    nums = _numbers(point)
    bad = any((kind == "%" and pct is not None and abs(abs(pct) - v) > 0.5) or
              (kind == "$" and amount is not None and abs(abs(amount) - v) > 0.05 * max(abs(amount), 1))
              for v, kind in nums)
    if not bad:
        return point.rstrip("."), None
    quoted = re.sub(r"\s+", " ", _NUM.sub("", point))
    quoted = re.sub(r"\b(by|of|to)\s*([.,]|$)", r"\2", quoted).strip(" .,")
    fig = said_pct if any(k == "%" for _, k in nums) and said_pct else said_amount
    return quoted, f"The accounts show {fig}."


def _with_fix(slide: dict, fix: str | None, title: str) -> dict:
    if fix:
        slide["narration"].insert(1, fix)
    slide["title"] = title
    return slide


def _point_chapter(f: _Facts, i: int, n: int, point: str) -> tuple[dict, str | None]:
    """One chapter for one user point; returns (slide, takeaway or None)."""
    e, p, basis, company = f.e, f.p, f.basis, f.company
    topic, detail = match_point(e, point)
    key = f"point{i}"
    title = point.rstrip(".")
    title = title if len(title) <= 46 else title[:45].rsplit(" ", 1)[0] + "…"
    chapter = {"n": i, "of": n, "title": title, "q": f"Point {i} of {n}", "point": True}
    hl = "You wanted to highlight: "

    if topic == "group":
        pc = re.search(r"\bcompany\s+([a-e])\b", point.lower())
        if pc and not company:  # a point about one company's line: use that company's numbers
            company = pc.group(1).upper()
        cat = next(m["category"] for m in e.wh.accounts.values() if m["group"] == detail)
        metric = {"income": "revenue", "cost_of_sales": "cost_of_sales", "operating_expenses": "operating_expenses"}[cat]
        g = next((x for x in e.drivers(metric, p, basis, "group", company, top=100)["items"] if x["name"] == detail), None)
        delta, pct, cur = (g["delta"], g["pct"], g["current"]) if g else (0.0, None, 0.0)
        quoted, fix = _check_claim(point, pct, delta, _pc(pct), fmt.money(abs(delta)))
        s = [f"{hl}{quoted}."] + ([fix] if fix else [])
        label = f"{detail} revenue" if metric == "revenue" else detail
        s.append(f"Here's what the accounts say: {label} {_up(delta, 'rose', 'fell')} {fmt.money(abs(delta))}"
                 + (f", or {_pc(pct)}," if pct is not None else "") + f" to {fmt.money(cur)}.")
        facts = []
        if metric == "revenue":
            cu = e.drivers("revenue", p, basis, "customer", company, group=detail, top=6)
            new = cu.get("new_customer_revenue", 0.0)
            if new > 0:
                s.append(f"New clients in {detail} brought in {fmt.money(new)}.")
            elif re.search(r"\bnew\b", point.lower()):
                s.append(f"But no new {detail} clients show up this period, so any change came from existing ones.")
            if delta <= 0 and re.search(r"grow|growth|grew|\bup\b|rise|increase", point.lower()):
                lead = f.drv_rev["items"][0] if f.drv_rev["items"] else None
                if lead and lead["name"] != detail and lead["delta"] > 0:
                    s.append(f"The growth actually came from {lead['name']}, up {fmt.money(lead['delta'])}.")
            items = [{"name": _short_name(x["name"], company), "current": x["current"], "delta": x["delta"],
                      "tag": "new" if x.get("status") == "new" else "lost" if x.get("status") == "lost" else None}
                     for x in cu["items"]]
            facts = [("New-client revenue", fmt.money(new)), ("Share of all revenue", f"{f.share(cur):.1f}%")]
            heading = f"{detail}: customers that moved most"
        else:
            why = _why(e, metric, p, basis, company, detail)
            ww = _why_words(why, detail)
            if ww:
                s.append(f"Most of it was{ww}.")
            acc = e.drivers(metric, p, basis, "account", company, group=detail, top=6)
            items = [{"name": x["name"], "current": x["current"], "delta": x["delta"]} for x in acc["items"]]
            if why.get("company"):
                facts.append(("Mostly at", _co(why["company"]["name"])))
            facts.append(("Share of revenue", f"{f.share(cur):.1f}%"))
            com = [c for c in f.commentary if (c.get("account_group") or "").lower() == detail.lower()]
            s.append(f"Management note: {com[0]['note']}" if com else
                     "The accounts show what moved. Add the business reason so the next video can explain why.")
            heading = f"{detail}{' at ' + _co(e.wh.companies[company]) if company and not f.company else ''}: by account"
        slide = _ch(key, "focus", title, s,
                    {"heading": heading, "items": items, "cost": metric != "revenue", "group": detail,
                     "big": {"label": f"{detail} change", "value": delta, "pct": pct, "cost": metric != "revenue"},
                     "facts": facts}, chapter)
        return slide, f"{detail} {_up(delta, 'up', 'down')} {fmt.money(abs(delta))}."

    if topic == "company":
        sub = _Facts(e, p, basis, detail, ORG)
        m = sub.m
        quoted, fix = _check_claim(point, m["revenue"]["pct"], m["revenue"]["delta"], _pc(m["revenue"]["pct"]),
                                   fmt.money(abs(m["revenue"]["delta"])))
        slide = _kpis(sub, key=key, chapter=chapter, opener=f"{hl}{quoted}.")
        slide["narration"] = slide["narration"][:5]
        return _with_fix(slide, fix, title), \
            f"{_co(sub.entity)} revenue {_up(m['revenue']['delta'], 'up', 'down')} {_pc(m['revenue']['pct'])}."

    if topic == "receivables":
        quoted, fix = _check_claim(point, None, f.ar["overdue"], "", fmt.money(f.ar["overdue"]))
        slide = _receivables(f, key=key, chapter=chapter, opener=f"{hl}{quoted}.")
        slide["narration"][1] = slide["narration"][1].replace("Not all of it. ", "")
        return _with_fix(slide, fix, title), f"{fmt.money(f.ar['overdue'])} is overdue and needs chasing."

    if topic in ("opex", "cos"):
        mm = f.m["operating_expenses" if topic == "opex" else "cost_of_sales"]
        quoted, fix = _check_claim(point, mm["pct"], mm["delta"], _pc(mm["pct"]), fmt.money(abs(mm["delta"])))
        slide = (_opex if topic == "opex" else _cos)(f, key=key, chapter=chapter, opener=f"{hl}{quoted}.")
        name = "operating expenses" if topic == "opex" else "cost of sales"
        return _with_fix(slide, fix, title), f"{name} {_up(mm['delta'], 'up', 'down')} {_pc(mm['pct'])}."

    if topic == "profit":
        np_ = f.m["net_profit"]
        quoted, fix = _check_claim(point, np_["pct"], np_["delta"], _pc(np_["pct"]), fmt.money(abs(np_["delta"])))
        slide = _pnl(f, key=key, chapter=chapter, opener=f"{hl}{quoted}.")
        return _with_fix(slide, fix, title), \
            f"net profit {_up(np_['delta'], 'up', 'down')} {_pc(np_['pct'])} to {fmt.money(np_['current'])}."

    if topic == "customers":
        quoted, fix = _check_claim(point, f.top["top_share"], None, f"{f.top['top_share']:.0f}%", "")
        slide = _customers(f, key=key, chapter=chapter, opener=f"{hl}{quoted}.")
        return _with_fix(slide, fix, title), f"the top five customers bring in {f.top['top_share']:.0f}% of revenue."

    if topic == "revenue":
        rev = f.m["revenue"]
        quoted, fix = _check_claim(point, rev["pct"], rev["delta"], _pc(rev["pct"]), fmt.money(abs(rev["delta"])))
        s = [f"{hl}{quoted}."] + ([fix] if fix else [])
        s.append(f"Revenue {_up(rev['delta'], 'grew', 'fell')} {_pc(rev['pct'])} to {fmt.money(rev['current'])}.")
        lead = f.drv_rev["items"][0] if f.drv_rev["items"] else None
        if lead:
            s.append(f"The biggest mover was {lead['name']}, {_up(lead['delta'], 'up', 'down')} {fmt.money(abs(lead['delta']))}.")
        items = [{"name": x["name"], "current": x["current"], "delta": x["delta"]} for x in f.drv_rev["items"][:6]]
        slide = _ch(key, "focus", title, s,
                    {"heading": "Revenue by service line", "items": items, "cost": False,
                     "big": {"label": "Revenue change", "value": rev["delta"], "pct": rev["pct"], "cost": False},
                     "facts": [("Revenue", fmt.money(rev["current"]))]}, chapter)
        return slide, f"revenue {_up(rev['delta'], 'up', 'down')} {_pc(rev['pct'])}."

    if topic == "anomalies":
        s = [f"{hl}{point.rstrip('.')}."]
        watch = [{"title": f"{a['group']} {_up(a['delta'], 'up', 'down')} {_pc(a['pct'])}",
                  "text": f"Usually {fmt.pct(a['typical_pct'])} at this time of year.", "bad": a["adverse"]} for a in f.flags[:3]]
        if f.flags:
            a = f.flags[0]
            s.append(f"{a['group']} stands out: {_up(a['delta'], 'up', 'down')} {_pc(a['pct'])}, when it usually moves "
                     f"about {_pc(a['typical_pct'])} at this time of year.")
            if len(f.flags) > 1:
                b = f.flags[1]
                s.append(f"{b['group']} is also outside its usual pattern, {_up(b['delta'], 'up', 'down')} {_pc(b['pct'])}.")
            s.append("Someone should confirm the reason for each.")
        else:
            s.append("Good news: nothing looks unusual compared with the same period in previous years.")
        slide = _ch(key, "watch", title, s, {"watch": watch, "followups": []}, chapter)
        return slide, (f"{f.flags[0]['group']} needs an explanation." if f.flags else None)

    # message card: the user's own words, no figures added (a "record" claim is checked against history)
    s = [f"And a message from you: {point.rstrip('.')}."]
    data = {"style": "message", "kicker": f"POINT {i} OF {n}", "text": point.rstrip(".")}
    if re.search(r"\brecord\b|\bbest ever\b|\bhighest\b", point.lower()) and p.grain in ("month", "quarter", "fy"):
        r = e.history_rank("revenue", p, company)
        ok = r["rank"] == 1
        s.append(f"The numbers agree: it was the highest revenue of all {r['of']} {r['grain']}s on record." if ok else
                 f"For accuracy: revenue ranked {r['rank']} of {r['of']} {r['grain']}s, so it was not a record.")
        data.update(check=(f"Highest revenue of {r['of']} {r['grain']}s" if ok else
                           f"Revenue ranked {r['rank']} of {r['of']} {r['grain']}s"), check_ok=ok)
    return _ch(key, "card", title, s, data), None


def _title(prompt: str | None, points: list[str] | None) -> str:
    base = (prompt or (points[0] if points else "Your briefing")).strip()
    base = re.split(r"[:\n]| - ", base)[0].strip().rstrip(".")
    return base if len(base) <= 48 else base[:47].rsplit(" ", 1)[0] + "…"


def _custom_hook(f: _Facts, prompt: str | None, points: list[str]) -> dict:
    title = _title(prompt, points)
    s = [prompt.strip().rstrip(".?!") + "." if prompt else f"{title}.",
         f"You gave me {len(points)} point{'s' if len(points) != 1 else ''} for {_co(f.entity)}, "
         f"{f.said} compared with {f.cname}.",
         "Let's take them one by one, and check each against the accounts."]
    return _ch("hook", "card", title, s, {"style": "custom_hook", "kicker": f"{_co(f.entity).upper()} · {f.said.upper()}",
                                          "title": title, "points": points})


# ---------------------------------------------------------------- entry point
def build_report(engine: Engine, period: Period, basis: str = "prior", company: str | None = None,
                 org: str = ORG, *, prompt: str | None = None, points: list[str] | None = None,
                 use_llm: bool = False) -> dict:
    """Build the script. ``use_llm`` polishes the wording with Claude (numbers guardrail applies);
    report.generate() does that step itself, so the default here is off."""
    rep = _build(engine, period, basis, company, org, prompt, points)
    if use_llm:
        from cfo_agent import llm
        rep, log = llm.polish_narration(rep)
        rep["narration_log"] = log
    return rep


def _build(engine, period, basis, company, org, prompt, points) -> dict:
    f = _Facts(engine, period, basis, company, org)
    followups = _followups(f.lead_opex, company, period)
    points = [p.strip().lstrip("-•* ").strip() for p in (points or []) if p and p.strip()]

    if points:
        slides = [_custom_hook(f, prompt, points)]
        takeaways: list[str] = []
        for i, pt in enumerate(points, 1):
            slide, take = _point_chapter(f, i, len(points), pt)
            slides.append(slide)
            if take:
                takeaways.append(take)
        for t in _standard_takeaways(f):
            if len(takeaways) >= 3:
                break
            if t not in takeaways:
                takeaways.append(t)
        cost_groups = [s["data"]["group"] for s in slides if s["kind"] == "focus" and s["data"].get("cost")]
        followups = list(dict.fromkeys([f"Why did {g} go up?" for g in cost_groups[:2]] + followups))[:6]
        slides.append(_recap(takeaways))
        title = _title(prompt, points)
    else:
        slides = [_hook(f), _kpis(f), _pnl(f), _opex(f), _cos(f), _receivables(f), _customers(f), _twist(f),
                  _recap(_standard_takeaways(f))]
        title = f"{_co(f.entity)}: {period.display}"

    return {
        "org": org, "entity": f.entity, "company": company, "period": period.label, "period_display": period.display,
        "compare_period": f.cmp["compare_period"], "compare_display": f.cmp["compare_display"], "basis": basis,
        "compare_name": f.cname, "slides": slides, "anomalies": f.flags, "source": engine.wh.source,
        "followups": followups, "title": title, "prompt": prompt if points else None, "points": points or None,
        "custom": bool(points),
    }
