"""CFO chat agent.

LLM mode   : Claude decides which analytics tools to call (tool use loop) and writes the answer.
             All figures come from tool results (the deterministic KPI engine), never from the model.
Offline mode: a keyword router calls the same tools and formats a templated answer, so the POC
             works end-to-end without any API key.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Callable

from cfo_agent import fmt, i18n, llm
from cfo_agent.analytics import METRICS, get_engine, norm_metric
from cfo_agent.periods import FULL_MONTHS, Period, latest_complete

# Hook the API layer sets so the agent can kick off a video build.
VIDEO_HOOK: Callable[[str | None, str, str | None, str], dict] | None = None

NULLABLE_STR = {"type": ["string", "null"]}
TOOLS = [
    {"name": "list_dimensions",
     "description": "List companies, metrics, account groups (drivers), data coverage and the latest complete periods. "
                    "Call this first if unsure what periods or names exist.",
     "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}},
    {"name": "get_kpis",
     "description": "P&L KPIs (revenue, cost of sales, gross profit/margin, operating expenses, EBITDA, net profit/margin) "
                    "for a period versus a comparison period, with $ and % change (pp for margins).",
     "input_schema": {"type": "object", "properties": {
         "period": {"type": "string", "description": "2026-11 | FY2027-Q1 | FY2026 | FY2027-YTD | 'last month' | 'last quarter'"},
         "basis": {"type": "string", "enum": ["prior", "yoy"], "description": "prior = previous month/quarter/year; yoy = same period last year"},
         "company": {**NULLABLE_STR, "description": "Company id A-E, or null for the whole group"}},
         "required": ["period", "basis", "company"], "additionalProperties": False}},
    {"name": "get_drivers",
     "description": "Explain WHAT drove a movement: decompose the change in revenue, cost_of_sales, operating_expenses "
                    "(by group, account, company or customer) or a gross/net profit bridge. Returns share of change and "
                    "margin impact in pp. Drill down by passing group (e.g. 'Employee Costs') with by='account'.",
     "input_schema": {"type": "object", "properties": {
         "metric": {"type": "string", "enum": ["revenue", "cost_of_sales", "operating_expenses", "gross_profit", "net_profit"]},
         "period": {"type": "string"}, "basis": {"type": "string", "enum": ["prior", "yoy"]},
         "by": {"type": "string", "enum": ["group", "account", "company", "customer"]},
         "company": NULLABLE_STR, "group": {**NULLABLE_STR, "description": "Optional account-group filter for drill-down"}},
         "required": ["metric", "period", "basis", "by", "company", "group"], "additionalProperties": False}},
    {"name": "get_trend",
     "description": "Time series of a metric (monthly, quarterly or fiscal-year) for trend questions.",
     "input_schema": {"type": "object", "properties": {
         "metric": {"type": "string", "enum": list(METRICS)},
         "grain": {"type": "string", "enum": ["month", "quarter", "fy"]},
         "n": {"type": "integer", "description": "Number of most recent periods (0 = all history)"},
         "company": NULLABLE_STR}, "required": ["metric", "grain", "n", "company"], "additionalProperties": False}},
    {"name": "get_history_rank",
     "description": "Rank a period's metric against all ~8 years of history (record highs / lows).",
     "input_schema": {"type": "object", "properties": {
         "metric": {"type": "string", "enum": list(METRICS)}, "period": {"type": "string"}, "company": NULLABLE_STR},
         "required": ["metric", "period", "company"], "additionalProperties": False}},
    {"name": "find_anomalies",
     "description": "Movements that are statistically unusual versus the same seasonal transition in prior years. "
                    "These are the items management should explain (the data shows what, not why).",
     "input_schema": {"type": "object", "properties": {
         "period": {"type": "string"}, "basis": {"type": "string", "enum": ["prior", "yoy"]}, "company": NULLABLE_STR},
         "required": ["period", "basis", "company"], "additionalProperties": False}},
    {"name": "get_management_commentary",
     "description": "Business explanations recorded by management for a period (the 'why' that the ledger does not hold).",
     "input_schema": {"type": "object", "properties": {"period": NULLABLE_STR}, "required": ["period"], "additionalProperties": False}},
    {"name": "generate_video_report",
     "description": "Start building a narrated video briefing (takes about a minute). Only call when the user asks for a video "
                    "or presentation. If the user gives a brief or talking points, pass them: the video then tells that story, "
                    "one chapter per point in the user's order, using the real figures. Keep the user's wording for each point.",
     "input_schema": {"type": "object", "properties": {
         "period": {"type": "string"}, "basis": {"type": "string", "enum": ["prior", "yoy"]}, "company": NULLABLE_STR,
         "prompt": {"type": ["string", "null"], "description": "The brief or audience, e.g. 'Board update on Q1'"},
         "points": {"type": ["array", "null"], "items": {"type": "string"}, "description": "Talking points, in order"}},
         "required": ["period", "basis", "company", "prompt", "points"], "additionalProperties": False}},
]
for _t in TOOLS:
    _t["strict"] = True


def _round(o):
    if isinstance(o, float):
        return round(o, 1) if abs(o) >= 100 else round(o, 2)
    if isinstance(o, dict):
        return {k: _round(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_round(v) for v in o]
    return o


def run_tool(name: str, args: dict) -> dict:
    e = get_engine()
    company = args.get("company") or None
    if company:
        company = company.strip().upper().replace("COMPANY ", "")[:1]
    if name == "list_dimensions":
        groups: dict[str, list[str]] = {}
        for a, m in e.wh.accounts.items():
            groups.setdefault(m["category"], [])
            if m["group"] not in groups[m["category"]]:
                groups[m["category"]].append(m["group"])
        lm = e.wh.last_month
        return {"companies": e.wh.companies, "metrics": METRICS, "account_groups": groups,
                "data_from": Period("month", e.wh.first_month, e.wh.first_month).display,
                "data_to": Period("month", lm, lm).display,
                "latest": {g: latest_complete(g, lm).label for g in ("month", "quarter", "fy", "ytd")},
                "fiscal_year": "July to June (FY2027 = Jul 2026 - Jun 2027)", "currency": "AUD", "basis": "accrual"}
    if name == "get_kpis":
        return e.compare(e.period(args["period"]), args.get("basis", "prior"), company)
    if name == "get_drivers":
        return e.drivers(args["metric"], e.period(args["period"]), args.get("basis", "prior"), args.get("by", "group"),
                         company, args.get("group") or None)
    if name == "get_trend":
        return e.trend(args["metric"], args.get("grain", "quarter"), int(args.get("n", 12)), None, company)
    if name == "get_history_rank":
        return e.history_rank(args["metric"], e.period(args["period"]), company)
    if name == "find_anomalies":
        return e.anomalies(e.period(args["period"]), args.get("basis", "prior"), company)
    if name == "get_management_commentary":
        per = args.get("period")
        return {"commentary": e.wh.commentary(e.period(per).label if per else None)}
    if name == "generate_video_report":
        if VIDEO_HOOK is None:
            return {"error": "Video generation is available from the web app (python -m cfo_agent serve) or CLI."}
        return VIDEO_HOOK(args["period"], args.get("basis", "prior"), company, "chat",
                          prompt=args.get("prompt"), points=[p for p in (args.get("points") or []) if p.strip()] or None)
    raise ValueError(f"Unknown tool {name}")


def _system() -> str:
    e = get_engine()
    lm = e.wh.last_month
    return f"""You are the AI finance analyst for Clear Tax Group, answering Finance leadership (CFO, controllers).

Data: monthly accrual P&L from QuickBooks for {len(e.wh.companies)} companies ({', '.join(f'{k} = {v}' for k, v in e.wh.companies.items())}), \
{Period('month', e.wh.first_month, e.wh.first_month).display} to {Period('month', lm, lm).display}, AUD. Fiscal year runs July-June. \
Latest complete month {latest_complete('month', lm).label}, quarter {latest_complete('quarter', lm).label}, year {latest_complete('fy', lm).label}. \
Today is {dt.date.today().isoformat()}.

Rules:
- Every figure must come from a tool result. Never estimate, extrapolate or do arithmetic the tools did not return; call another tool instead.
- Focus on what leadership cares about: revenue, cost of sales and overheads (operating expenses), and their drivers. \
Drill down (group -> account -> company -> customer) until the main contributor is clear.
- Separate WHAT from WHY. The ledger shows which accounts, companies and customers moved; it does not record business reasons. \
Only state a reason if it appears in management commentary. Otherwise say the driver needs management confirmation.
- Do not forecast. If asked for predictions, say this POC reports actuals and offer historical context instead.
- Answer in short markdown: a one-line headline, then 2-5 bullets with figures (format money like $1.29M or +$200.5K, \
percentages to 1 dp, margins in pp). Use a small table only when comparing 3+ items."""


def _llm_answer(messages: list[dict], lang: str = "en") -> dict:
    convo = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant")]
    calls, video = [], None
    for _ in range(10):
        resp = llm.create_message(max_tokens=16000, system=_system() + i18n.system_note(lang), tools=TOOLS, messages=convo,
                                  output_config={"effort": "medium"}, cache_control={"type": "ephemeral"})
        if resp.stop_reason == "refusal":
            return {"reply": "I can't help with that request.", "tool_calls": calls, "mode": "llm"}
        if resp.stop_reason == "pause_turn":
            convo.append({"role": "assistant", "content": resp.content})
            continue
        uses = [b for b in resp.content if b.type == "tool_use"]
        if not uses:
            text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
            return {"reply": text or "(no answer)", "tool_calls": calls, "mode": f"llm:{llm.MODEL}", "video": video}
        convo.append({"role": "assistant", "content": resp.content})
        results = []
        for u in uses:
            try:
                out = _round(run_tool(u.name, dict(u.input)))
                if u.name == "generate_video_report":
                    video = out
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": json.dumps(out, default=str)})
                calls.append({"name": u.name, "input": dict(u.input)})
            except Exception as ex:  # surface errors to the model so it can correct itself
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": f"Error: {ex}", "is_error": True})
                calls.append({"name": u.name, "input": dict(u.input), "error": str(ex)})
        convo.append({"role": "user", "content": results})
    return {"reply": "I needed too many steps to answer that; please narrow the question.", "tool_calls": calls, "mode": "llm"}


# ------------------------------------------------------------------ video brief parsing
_BULLET = re.compile(r"^\s*(?:[-*•–·]|\d{1,2}[.)])\s+(.+)$")


def extract_points(q: str) -> tuple[str | None, list[str] | None]:
    """Split a 'make a video' request into its brief and talking points.

    Points are bullet or numbered lines, inline "1. … 2. …", or a list after a colon separated by ';' (or by commas
    when each part is a phrase). Returns (prompt, points); points is None for a plain "make a video" request.
    """
    lines = [ln for ln in q.splitlines() if ln.strip()]
    bullets = [m.group(1).strip() for ln in lines if (m := _BULLET.match(ln))]
    head = " ".join(ln.strip() for ln in lines if not _BULLET.match(ln)).strip()
    if not bullets:
        inline = re.split(r"(?:^|\s)\d{1,2}[.)]\s+", q)
        if len(inline) >= 3:
            head, bullets = inline[0].strip(), [x.strip(" ;,.") for x in inline[1:]]
        elif ":" in q:
            head, tail = q.split(":", 1)
            parts = [x.strip(" .") for x in re.split(r";|\n", tail)]
            if len([x for x in parts if x]) < 2:
                parts = [x.strip(" .") for x in re.split(r",\s*(?:and\s+)?|\s+and\s+(?=[A-Z])", tail)]
                if not all(len(x.split()) >= 3 for x in parts if x):
                    parts = []
            bullets = [x for x in parts if x]
    bullets = [b.rstrip(" ;,") for b in bullets if len(b.split()) >= 2][:8]
    if len(bullets) < 1:
        return None, None
    prompt = re.sub(r"(?i)\b(please\s+)?(make|create|build|generate|prepare)\s+(me\s+)?(a\s+)?(short\s+)?(video|presentation)\b", "", head)
    prompt = re.sub(r"(?i)\b(with|using|covering|on)\s+(these|the following|this)?\s*(points|topics)\b", "", prompt).strip(" :,-.")
    prompt = re.sub(r"(?i)^(for|to)\s+(the\s+|our\s+)?", "", prompt).strip()
    prompt = prompt[:1].upper() + prompt[1:] if prompt else prompt
    return (prompt or None), bullets


# ------------------------------------------------------------------ offline router
MONTHS = {m.lower(): i + 1 for i, m in enumerate(FULL_MONTHS)} | {m[:3].lower(): i + 1 for i, m in enumerate(FULL_MONTHS)}


def _parse_question(q: str) -> dict:
    e = get_engine()
    s = q.lower()
    metric = None
    for alias in sorted(list(METRICS) + list(__import__("cfo_agent.analytics", fromlist=["x"]).METRIC_ALIASES), key=len, reverse=True):
        if alias.replace("_", " ") in s:
            metric = norm_metric(alias.replace("_", " "))
            break
    period = None
    m = re.search(r"fy\s?(\d{4})\s*[- ]?\s*q([1-4])|q([1-4])\s*(?:of\s*)?fy\s?(\d{4})", s)
    if m:
        fy, qn = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        period = f"FY{fy}-Q{qn}"
    elif re.search(r"fy\s?(\d{4})\s*ytd|ytd|year to date", s):
        mm = re.search(r"fy\s?(\d{4})", s)
        period = f"FY{mm.group(1)}-YTD" if mm else "ytd"
    elif re.search(r"\bfy\s?(\d{4})\b", s):
        period = "FY" + re.search(r"\bfy\s?(\d{4})\b", s).group(1)
    elif re.search(r"\b(\d{4})-(\d{1,2})\b", s):
        mm = re.search(r"\b(\d{4})-(\d{1,2})\b", s)
        period = f"{mm.group(1)}-{int(mm.group(2)):02d}"
    else:
        mm = re.search(r"\b(" + "|".join(MONTHS) + r")[a-z]*\s+(\d{4})\b", s)
        if mm:
            period = f"{mm.group(2)}-{MONTHS[mm.group(1)]:02d}"
        elif "month" in s:
            period = "last month"
        elif "year" in s and "last year" not in s:
            period = "last fy"
    basis = "yoy" if re.search(r"last year|yoy|year on year|year-over-year|same period", s) else "prior"
    company = None
    mm = re.search(r"company\s+([a-e])\b", s)
    if mm:
        company = mm.group(1).upper()
    by = "group"
    if "customer" in s or "client" in s:
        by = "customer"
    elif "by company" in s or "which compan" in s or "entity" in s:
        by = "company"
    elif "account" in s:
        by = "account"
    intent = "kpis"
    if "video" in s or "presentation" in s:
        intent = "video"
    elif re.search(r"unusual|anomal|odd|strange|review|red flag|concern", s):
        intent = "anomalies"
    elif re.search(r"trend|history|over time|last \d+ (quarters|months|years)", s):
        intent = "trend"
    elif re.search(r"why|driver|drove|driving|caused|because|contribut|break ?down|explain|behind", s):
        intent = "drivers"
    elif re.search(r"record|highest|lowest|rank|best|worst", s):
        intent = "rank"
    # a named driver group ("Marketing", "Employee Costs", "Tax Returns"...) means: drill into that group's accounts
    group = None
    cat_metric = {"income": "revenue", "cost_of_sales": "cost_of_sales", "operating_expenses": "operating_expenses"}
    for acct, info in sorted(e.wh.accounts.items(), key=lambda kv: -len(kv[1]["group"])):
        if info["category"] in cat_metric and info["group"].lower() in s:
            group, metric = info["group"], cat_metric[info["category"]]
            if by == "group":
                by = "account"
            if intent == "kpis":
                intent = "drivers"
            break
    return {"metric": metric, "period": period or "last quarter", "basis": basis, "company": company, "by": by, "intent": intent, "group": group,
            "period_obj": e.period(period or "last quarter")}


def _offline_answer(messages: list[dict], lang: str = "en") -> dict:
    q = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    p = _parse_question(i18n.to_english(q, lang))
    L = lambda key, **kw: i18n.T(lang, key, **kw)  # noqa: E731
    N = lambda english: i18n.name(lang, english)  # noqa: E731
    per = p["period_obj"].label
    calls = []

    def call(name, **kw):
        calls.append({"name": name, "input": kw})
        return run_tool(name, kw)

    lines: list[str] = []
    video = None
    if p["intent"] == "video":
        prompt, points = extract_points(q)
        if points:  # take the period/company from the brief only: words inside the points ("this year") are content
            p = _parse_question(i18n.to_english(prompt or "", lang))
            per = p["period_obj"].label
        r = call("generate_video_report", period=per, basis=p["basis"], company=p["company"], prompt=prompt, points=points)
        video = r
        if "error" in r:
            lines.append(r["error"])
        elif points:
            lines.append(L("video_custom", p=p["period_obj"].display, n=len(points)))
            lines += [f"{i}. {pt}" for i, pt in enumerate(points, 1)]
            lines.append("\n" + L("video_custom_how"))
        else:
            lines.append(L("video_ready") if r.get("ready_made") else L("video", p=p["period_obj"].display))
    elif p["intent"] == "anomalies":
        a = call("find_anomalies", period=per, basis=p["basis"], company=p["company"])
        lines.append(L("anom_title", p=a["period_display"], c=a["compare_display"]))
        for f in a["flags"] or []:
            lines.append(L("anom_line", g=f["group"], pct=fmt.pct(f["pct"]), delta=fmt.money(f["delta"], True),
                           typ=fmt.pct(f["typical_pct"]), adv=L("adverse" if f["adverse"] else "favourable")))
        if not a["flags"]:
            lines.append(L("anom_none"))
    elif p["intent"] == "trend":
        metric = p["metric"] or "revenue"
        t = call("get_trend", metric=metric, grain="quarter" if p["period_obj"].grain != "month" else "month", n=8, company=p["company"])
        who = get_engine().wh.companies.get(p["company"], "Clear Tax Group") if p["company"] else "Clear Tax Group"
        lines.append(L("trend_title", who=who, metric=N(t["metric_name"]), n=len(t["points"]), grain=L("grain_" + t["grain"])) + "\n")
        lines.append(L("trend_head") + "\n|---|---|")
        for pt in t["points"]:
            v = fmt.pct(pt["value"], False) if metric in ("gross_margin", "net_margin") else fmt.money(pt["value"])
            lines.append(f"| {pt['label']} | {v} |")
    elif p["intent"] == "rank":
        metric = p["metric"] or "revenue"
        r = call("get_history_rank", metric=metric, period=per, company=p["company"])
        lines.append(L("rank", metric=N(r["metric_name"]), p=r["period_display"], rank=r["rank"], of=r["of"], grain=L("grain_" + r["grain"])))
        lines.append(L("rank_hl", h=r["highest"]["period"], l=r["lowest"]["period"]))
    elif p["intent"] == "drivers" or p["metric"] in ("cost_of_sales", "operating_expenses"):
        metric = p["metric"] or "revenue"
        if metric in ("gross_margin", "net_margin", "ebitda"):
            metric = "net_profit" if metric != "gross_margin" else "gross_profit"
        d = call("get_drivers", metric=metric, period=per, basis=p["basis"], by=p["by"], company=p["company"], group=p["group"])
        if d.get("by") == "bridge":
            lines.append(L("bridge", metric=N(d["metric_name"]), a=fmt.money(d["start"]), b=fmt.money(d["end"]),
                           p=d["period_display"], c=d["compare_display"]))
            for s in sorted(d["steps"], key=lambda x: -abs(x["impact"])):
                lines.append(f"- {N(s['name'])}: {fmt.money(s['impact'], True)}")
        else:
            title = N(f"{d['group_filter']} ({d['metric_name']})" if d.get("group_filter") else d["metric_name"])
            lines.append(L("drivers_title", title=title, verb=fmt.direction(d["total_delta"], L("rose"), L("fell")),
                           delta=fmt.delta_phrase(d["total_delta"], d["total_pct"]), cur=fmt.money(d["total_current"]),
                           p=d["period_display"], c=d["compare_display"]) + "\n")
            lines.append(L("drivers_head") + (L("margin_head") if metric != "revenue" else " |"))
            lines.append("|---|---|---|---" + ("|---|" if metric != "revenue" else "|"))
            for i in d["items"][:6]:
                row = f"| {i['name']} | {fmt.money(i['delta'], True)} | {fmt.pct(i['pct'])} | {fmt.pct(i['share_of_change'], False) if i['share_of_change'] is not None else 'n/a'}"
                row += f" | {fmt.pp(i['margin_impact_pp'])} |" if "margin_impact_pp" in i else " |"
                lines.append(row)
            top = d["items"][0] if d["items"] else None
            if top and p["by"] == "group" and metric != "revenue":
                sub = call("get_drivers", metric=metric, period=per, basis=p["basis"], by="account", company=p["company"], group=top["name"])
                lines.append("\n" + L("drill", name=top["name"]) + "; ".join(
                    f"{i['name']} {fmt.money(i['delta'], True)}" for i in sub["items"][:3]) + ".")
            if p["group"] and p["company"] is None:
                co = call("get_drivers", metric=metric, period=per, basis=p["basis"], by="company", company=None, group=p["group"])
                lines.append("\n" + L("which_company") + "; ".join(f"{i['name'].replace(' Pty Ltd', '')} {fmt.money(i['delta'], True)}" for i in co["items"][:5]) + ".")
            if p["company"] is None and metric == "revenue" and p["by"] == "group":
                co = call("get_drivers", metric=metric, period=per, basis=p["basis"], by="company", company=None, group=None)
                lines.append("\n" + L("by_company") + "; ".join(f"{i['name'].replace(' Pty Ltd', '')} {fmt.money(i['delta'], True)}" for i in co["items"][:5]) + ".")
        com = call("get_management_commentary", period=per)["commentary"]
        if com:
            lines.append("\n" + L("commentary") + " ".join(c["note"] for c in com[:3]))
        else:
            lines.append("\n" + L("no_commentary"))
    else:
        k = call("get_kpis", period=per, basis=p["basis"], company=p["company"])
        mt = k["metrics"]
        focus = p["metric"]
        lines.append(L("kpi_title", co=N(k["company_name"]), p=k["period_display"], c=k["compare_display"]) + "\n")
        lines.append(L("kpi_head") + "\n|---|---|---|---|")
        for key in ([focus] if focus else []) + [x for x in ("revenue", "cost_of_sales", "gross_profit", "gross_margin", "operating_expenses", "ebitda", "net_profit", "net_margin") if x != focus]:
            r = mt[key]
            if r["unit"] == "pp":
                lines.append(f"| {N(METRICS[key])} | {fmt.pct(r['current'], False)} | {fmt.pct(r['previous'], False)} | {fmt.pp(r['delta'])} |")
            else:
                lines.append(f"| {N(METRICS[key])} | {fmt.money(r['current'])} | {fmt.money(r['previous'])} | {fmt.delta_phrase(r['delta'], r['pct'])} |")
        lines.append("\n" + L("ask_why"))
    return {"reply": "\n".join(lines), "tool_calls": calls, "mode": "offline", "lang": lang, "video": video}


def answer(messages: list[dict], lang: str | None = None) -> dict:
    """messages: [{'role': 'user'|'assistant', 'content': str}, ...]; lang: en / hi / pa / bn (None = detect)."""
    q = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    lang = i18n.norm_lang(lang, q)
    if llm.llm_enabled():
        try:
            return {**_llm_answer(messages, lang), "lang": lang}
        except Exception as ex:  # auth / network problems -> degrade gracefully
            res = _offline_answer(messages, lang)
            res["reply"] += f"\n\n_(Claude unavailable: {type(ex).__name__}; answered by the built-in analyst.)_"
            return res
    try:
        return _offline_answer(messages, lang)
    except ValueError as ex:
        return {"reply": i18n.T(lang, "error", ex=ex), "tool_calls": [], "mode": "offline", "lang": lang}
