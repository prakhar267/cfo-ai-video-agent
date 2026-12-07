"""Explainer-style motion-graphics video from a report (the story built by ``narrative.build_report``).

Style: a storytelling YouTube explainer. Chapter stingers that slam in, a whip transition between scenes,
a slow camera drift with punch-in zooms on the key number, kinetic word-by-word captions, highlighter marks,
count-up figures, bars that grow, a soft music bed that ducks under the voice, and whooshes on every cut.

Pipeline (all deterministic, no network):
  1. narration: one TTS clip per sentence (``tts.synth``), measured, placed on a timeline
  2. audio: voice + synthesised music bed + whooshes mixed into one WAV (numpy)
  3. composition: an HTML page in the HyperFrames format (scenes as timed clips, one paused GSAP timeline
     built by ``motion_assets/scenes.js`` from a JSON plan)
  4. render: ``npx hyperframes render`` (headless Chrome) to MP4

The scene layouts mirror dashboard page 4 (KPI cards, P&L chart view, overheads by account, cost of sales,
aged receivables, top customers) in the same light palette as the web app.
"""
from __future__ import annotations

import html
import json
import math
import re
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from cfo_agent import fmt
from cfo_agent.video import tts

ASSETS = Path(__file__).resolve().parent / "motion_assets"
HF = ["npx", "-y", "hyperframes@0.10.20"]
SR = 44100
W, H, FPS = 1920, 1080, 30
GAP, LEAD, TAIL, OVERLAP = 0.22, 0.45, 0.55, 0.5
NUM = re.compile(r"[\d$%]")

e = html.escape


def available() -> bool:
    return bool(shutil.which("npx") and shutil.which("ffmpeg"))


# ---------------------------------------------------------------- small helpers
def _m(v: float) -> str:
    return fmt.money(v)


def _pc(v: float | None, signed: bool = True) -> str:
    return "" if v is None else (f"{v:+.1f}%" if signed else f"{v:.1f}%")


def _up(good: bool) -> str:
    return "up" if good else "down"


def _arrow(v: float) -> str:
    return "▲" if v >= 0 else "▼"


def _count(v: float, kind: str = "money", final: str | None = None) -> str:
    """Attributes for a count-up number (scenes.js)."""
    fin = final if final is not None else (_m(v) if kind == "money" else "")
    return f'data-to="{v:.4f}" data-fmt="{kind}" data-final="{e(fin)}"'


def _words(text: str, tone: str | None = None) -> str:
    """Words as spans (for slam-in); figures get the tone colour and a highlighter."""
    out = []
    for w in text.split():
        if NUM.search(w) and tone:
            cls = {"blue": "b", "orange": "r", "red": "r", "green": "g"}.get(tone, "b")
            col = {"blue": "var(--blue)", "orange": "var(--bad)", "red": "var(--bad)", "green": "var(--good)"}.get(tone, "var(--blue)")
            out.append(f'<span class="hl {cls}" style="color:{col}">{e(w)}<i data-beat="{{b}}" data-fx="hl" data-delay="0.35"></i></span>')
        else:
            out.append(f"<span>{e(w)}</span>")
    return " ".join(out)


# ---------------------------------------------------------------- scenes (each returns html, beat count, punch)
def _chip(slide: dict, n: int | None) -> str:
    lab = f"<em>{n:02d}</em> {e(slide['title'])}" if n else e(slide["title"])
    return f'<div class="chip">{lab}</div>'


def _sting(slide: dict) -> str:
    ch = slide["chapter"]
    num = f"POINT {ch['n']} OF {ch['of']}" if ch.get("point") else f"CHAPTER {ch['n']}"
    title = " ".join(f"<span>{e(w)}</span>" for w in ch["title"].split())
    q = "" if ch.get("point") else ch.get("q", "")
    return (f'<div class="sting"><div class="num">{num}</div><div class="tt">{title}</div>'
            + (f'<div class="q">{e(q)}</div>' if q else "") + "</div>")


def _card(slide: dict, report: dict):
    d = slide.get("data", {})
    st = d.get("style")
    kick = f'<div class="kick" data-beat="0" data-fx="up">{e(d.get("kicker", ""))}</div>'
    if st == "hook":
        lines = d.get("lines", [])
        body = "".join(f'<div class="big" data-beat="{i}" data-fx="slam">{_words(t, tone).replace("{b}", str(i))}</div>'
                       for i, (t, tone) in enumerate(lines))
        q = f'<div class="q" data-beat="{len(lines)}" data-fx="pop">{e(d.get("q", ""))}</div>' if d.get("q") else ""
        return f'<div class="story">{kick}{body}{q}</div>', len(lines) + 1, [{"beat": len(lines), "sel": ".q", "z": 1.12}]
    if st == "twist":
        lines = d.get("lines", [])
        vals = []
        for t, _ in lines:
            m = re.search(r"([+\-]?\d+(?:\.\d+)?)%", t)
            vals.append(float(m.group(1)) if m else 0.0)
        mx = max([abs(v) for v in vals] + [1])
        rows = []
        for i, ((t, tone), v) in enumerate(zip(lines, vals)):
            label = re.sub(r"\s*[+\-]?\d+(?:\.\d+)?%", "", t)
            col = "var(--bad)" if tone in ("orange", "red") else "var(--blue)"
            rows.append(f'<div class="row" data-beat="{i + 1}" data-fx="left"><div>{e(label)}</div>'
                        f'<div class="bar"><i data-beat="{i + 1}" data-fx="grow" data-delay="0.15" style="background:{col};width:{abs(v) / mx * 100:.1f}%"></i></div>'
                        f'<div class="pc" style="color:{col}" {_count(v, "spct", _pc(v))} data-beat="{i + 1}" data-fx="fade" data-delay="0.15">{e(_pc(v))}</div></div>')
        sub = f'<div class="sub" data-beat="{len(lines) + 1}" data-fx="slam">{e(d.get("sub", ""))}</div>' if d.get("sub") else ""
        return (f'<div class="story">{kick.replace("data-fx=\"up\"", "data-fx=\"slam\"")}<div class="vs">{"".join(rows)}</div>{sub}</div>',
                len(lines) + 2, [{"beat": len(lines) + 1, "sel": ".sub", "z": 1.12}])
    if st == "recap":
        items = d.get("items", [])
        li = "".join(f'<div class="card li" data-beat="{i + 1}" data-fx="left"><div class="n">{i + 1}</div><div>{e(x)}</div></div>'
                     for i, x in enumerate(items))
        return f'<div class="story">{kick}<div class="big" style="font-size:96px" data-beat="0" data-fx="slam">{e(d.get("headline", "Three things to remember"))}</div><div class="list">{li}</div></div>', len(items) + 1, []
    if st == "cta":
        chips = "".join(f'<span data-beat="1" data-fx="pop" data-delay="{i * 0.12:.2f}">{e(x)}</span>' for i, x in enumerate(d.get("followups", [])[:4]))
        return (f'<div class="story">{kick}<div class="big" style="font-size:104px" data-beat="0" data-fx="slam">{e(d.get("headline", "Now it's your turn"))}</div>'
                f'<div class="chips">{chips}</div><div class="ask" data-beat="2" data-fx="pop"><div class="orb"></div>{e(d.get("ask", "Ask the AI assistant"))}</div>'
                f'<div style="display:none"></div></div>'), 3, [{"beat": 2, "sel": ".ask", "z": 1.1}]
    if st == "message":
        quote = " ".join(f'<span data-beat="1" data-fx="up" data-delay="{i * 0.06:.2f}">{e(w)}</span>' for i, w in enumerate(d.get("text", "").split()))
        chk = ""
        if d.get("check"):
            ok = d.get("check_ok")
            chk = (f'<div class="check" data-beat="2" data-fx="pop" style="background:{"var(--goodbg)" if ok else "var(--amberbg)"};'
                   f'color:{"var(--good)" if ok else "var(--amber)"}">{"✓" if ok else "!"} {e(d["check"])}</div>')
        return f'<div class="story">{kick}<div class="quote">“{quote}”</div>{chk}</div>', 3, [{"beat": 2, "sel": ".check", "z": 1.1}] if chk else []
    if st == "custom_hook":
        pts = "".join(f'<div class="card li" data-beat="2" data-fx="left" data-delay="{i * 0.18:.2f}" style="font-size:38px;padding:20px 30px"><div class="n">{i + 1}</div><div>{e(p)}</div></div>'
                      for i, p in enumerate(d.get("points", [])[:6]))
        return (f'<div class="story">{kick}<div class="big" style="font-size:112px" data-beat="1" data-fx="slam">{e(d.get("title", ""))}</div>'
                f'<div class="list" style="gap:18px;margin-top:34px">{pts}</div></div>'), 3, []
    # unknown card: title + first sentence
    return f'<div class="story">{kick}<div class="big" style="font-size:96px" data-beat="1" data-fx="slam">{e(slide["title"])}</div></div>', 2, []


def _kpis(slide: dict, report: dict):
    d, m = slide["data"], slide["data"]["metrics"]
    ar = d.get("receivables") or {}
    cost = {"operating_expenses", "cost_of_sales"}
    cards = []

    def card(i, label, key, sub=""):
        x = m[key]
        good = (x["delta"] < 0) if key in cost else (x["delta"] >= 0)
        badge = f'<span class="badge {_up(good)}">{_arrow(x["delta"])} {_pc(abs(x["pct"]) if x["pct"] is not None else None, False)}</span>'
        cards.append(f'<div class="card kpi" id="k-{key}" data-beat="0" data-fx="up" data-delay="{i * 0.12:.2f}"><div class="l">{label}</div>'
                     f'<div class="v tab" {_count(x["current"])} data-beat="0" data-fx="fade" data-delay="{i * 0.12:.2f}">{e(_m(x["current"]))}</div>{badge}'
                     f'<div class="s">{sub}</div></div>')
    card(0, "Revenue", "revenue", "vs " + e(report["compare_display"].split(" (")[0]))
    gm, nm = m["gross_margin"], m["net_margin"]
    card(1, "Gross profit", "gross_profit", f"{gm['current']:.1f}% margin")
    card(2, "Operating expenses", "operating_expenses", f"{m['operating_expenses']['current'] / max(m['revenue']['current'], 1) * 100:.1f}% of revenue")
    card(3, "Net profit", "net_profit", f"{nm['current']:.1f}% margin · {nm['delta']:+.1f} pts")
    if ar:
        cards.append(f'<div class="card kpi" id="k-ar" data-beat="0" data-fx="up" data-delay="0.48"><div class="l">Owed to you</div>'
                     f'<div class="v tab" {_count(ar["total"])} data-beat="0" data-fx="fade" data-delay="0.48">{e(_m(ar["total"]))}</div>'
                     f'<span class="badge down">{e(_m(ar["overdue"]))} overdue</span><div class="s">{ar.get("dso", 0):.0f} days to get paid</div></div>')
    split = d.get("split") or []
    rev = max(m["revenue"]["current"], 1)
    cols = ["var(--violet)", "var(--grey)", "#d6dae2", "var(--good)"]
    segs = "".join(f'<i data-beat="1" data-fx="grow" data-delay="{i * 0.35:.2f}" style="width:{max(0, s["value"]) / rev * 100:.2f}%;background:{cols[i % 4]}"></i>'
                   for i, s in enumerate(split))
    leg = "".join(f'<div data-beat="1" data-fx="up" data-delay="{i * 0.35 + 0.2:.2f}" {"id=\"np100\"" if i == len(split) - 1 else ""}>{e(s["name"])}'
                  f'<b class="tab" {_count(s["value"] / rev * 100, "cents", "$" + str(round(s["value"] / rev * 100)))} style="{"color:var(--good)" if i == len(split) - 1 else ""}">${round(s["value"] / rev * 100)}</b></div>'
                  for i, s in enumerate(split))
    body = (f'<div class="kpis">{"".join(cards)}</div>'
            f'<div class="card split" data-beat="1" data-fx="up"><div class="t">Out of every $100 a client paid</div>'
            f'<div class="sbar">{segs}</div><div class="sleg">{leg}</div></div>')
    return body, 3, [{"beat": 1, "sel": "#k-net_profit", "z": 1.07, "dt": 0.4}, {"beat": 2, "sel": "#np100", "z": 1.1}]


def _pnl(slide: dict, report: dict):
    d = slide["data"]
    months = [x for x in d["months"] if x.get("in_period", True)][-12:]
    mx = max([x["revenue"] for x in months] + [1]) * 1.08
    best = max(range(len(months)), key=lambda i: months[i]["net_profit"]) if months else 0
    grps, labs = [], []
    for i, x in enumerate(months):
        bars = "".join(f'<i data-beat="0" data-fx="growy" data-delay="{i * 0.08 + j * 0.05:.2f}" style="height:{max(0, x[k]) / mx * 100:.1f}%;background:{c}"></i>'
                       for j, (k, c) in enumerate((("revenue", "var(--blue)"), ("operating_expenses", "var(--grey)"), ("net_profit", "var(--good)"))))
        top = (1 - max(0, x["net_profit"]) / mx) * 100
        mg = f'<div class="m" data-beat="1" data-fx="pop" data-delay="{i * 0.06:.2f}" style="top:calc({top:.1f}% - 48px);left:calc(50% + 20px)">{x["net_margin"]:.0f}%</div>'
        grps.append(f'<div class="grp" {"id=\"best\"" if i == best else ""}><div class="bars3">{bars}</div>{mg}</div>')
        labs.append(f'<div>{e(x["label"])}</div>')
    t = d.get("totals", {})
    tot = (f'{e(d.get("period_label", ""))} total: income {_m(t.get("revenue", 0))} · operating expenses '
           f'{_m(t.get("operating_expenses", 0))} · net profit {_m(t.get("net_profit", 0))}')
    ring = f'<div class="ring" id="ring" data-beat="2" data-fx="ring" style="display:none"></div>'
    body = (f'<div class="card chart" data-beat="0" data-fx="up"><div style="display:flex;justify-content:space-between;align-items:center">'
            f'<div style="font-size:34px;font-weight:800">Profit and loss, month by month</div><div class="legend">'
            f'<span><i style="background:var(--blue)"></i>Income</span><span><i style="background:var(--grey)"></i>Operating expenses</span>'
            f'<span><i style="background:var(--good)"></i>Net profit</span></div></div>'
            f'<div class="plot">{"".join(grps)}{ring}</div><div class="mlab">{"".join(labs)}</div>'
            f'<div class="tot" data-beat="3" data-fx="up">{tot}</div></div>')
    return body, 4, [{"beat": 2, "sel": "#best", "z": 1.07}]


def _lines(slide: dict, report: dict):
    d = slide["data"]
    lines = d.get("lines", [])[:6]
    cost = slide["key"] in ("opex", "cos") or d.get("color") != "green"
    mx = max([x["current"] for x in lines] + [1])
    col = "var(--blue)" if slide["key"] == "opex" else "var(--violet)"
    rows = []
    for i, x in enumerate(lines):
        bad = x["delta"] > 0 if cost else x["delta"] < 0
        rows.append(f'<div class="rw" data-beat="0" data-fx="left" data-delay="{i * 0.1:.2f}"{" id=\"toprow\"" if i == 0 else ""}><div class="nm">{e(x["name"])}</div>'
                    f'<div class="am tab">{e(_m(x["current"]))}</div><div class="sh">{x.get("share_of_revenue", 0):.1f}%</div>'
                    f'<div class="dl {"down" if bad else "up"}">{_arrow(x["delta"])} {e(_m(abs(x["delta"])))}</div>'
                    f'<div class="tr"><i data-beat="0" data-fx="grow" data-delay="{i * 0.1 + 0.15:.2f}" style="width:{x["current"] / mx * 100:.1f}%;background:{col}"></i></div></div>')
    met = d.get("metric", {})
    head = (f'<div style="display:flex;justify-content:space-between;align-items:baseline"><div style="font-size:36px;font-weight:800">{e(d.get("heading", slide["title"]))}</div>'
            f'<div style="font-size:24px;color:var(--muted);font-weight:600">{e(_m(met.get("current", 0)))} · {d.get("share_of_revenue", 0):.1f}% of revenue</div></div>')
    lead, why = d.get("lead") or {}, (d.get("why") or {}).get("account") or {}
    side = ""
    if lead:
        bad = lead["delta"] > 0 if cost else lead["delta"] < 0
        side = (f'<div class="card lead" data-beat="1" data-fx="right" id="leadcard"><div class="l">Biggest change</div><div class="nm">{e(lead["name"])}</div>'
                f'<div class="v {"down" if bad else "up"} tab" {_count(lead["delta"], "smoney", fmt.money(lead["delta"], True))} data-beat="1" data-fx="fade" data-delay="0.2">{e(fmt.money(lead["delta"], True))}</div>'
                f'<div class="s {"down" if bad else "up"}">{_pc(lead.get("pct"))} vs {e(report["compare_display"].split(" (")[0])}</div>'
                + (f'<div class="why" data-beat="2" data-fx="up">Mostly from<b>{e(why["name"])} {e(fmt.money(why["delta"], True))}</b></div>' if why else "")
                + "</div>")
    body = (f'<div class="two"><div class="card rows" data-beat="0" data-fx="up">{head}<div style="margin-top:14px">{"".join(rows)}</div></div>{side}</div>')
    return body, 3, ([{"beat": 1, "sel": "#leadcard", "z": 1.05}] if lead else [])


def _receivables(slide: dict, report: dict):
    ar = slide["data"]["receivables"]
    cols = ["var(--blue)", "#8ea2ff", "#fbbf77", "#f28a5b", "var(--bad)"]
    segs = "".join(f'<i data-beat="0" data-fx="grow" data-delay="{i * 0.22:.2f}" style="width:{b["pct"]:.2f}%;background:{cols[i]}"></i>'
                   for i, b in enumerate(ar["buckets"]))
    rows = "".join(f'<div class="bk" data-beat="1" data-fx="left" data-delay="{i * 0.1:.2f}"><i style="background:{cols[i]}"></i><span>{e(b["name"])}</span>'
                   f'<b class="tab">{e(_m(b["amount"]))}</b><em>{b["pct"]:.1f}%</em></div>' for i, b in enumerate(ar["buckets"]))
    prev = ar.get("previous") or {}
    slower = prev and ar.get("dso", 0) > prev.get("dso", 0)
    owes = "".join(f'<div style="display:flex;justify-content:space-between;font-size:26px;font-weight:600;padding:8px 0;color:var(--ink2)">'
                   f'<span>{e(re.sub(r" [(][A-E][)]$", "", c["customer"]))}</span><b style="color:var(--ink)">{e(_m(c["balance"]))}</b></div>'
                   for c in ar.get("customers", [])[:2])
    body = (f'<div class="card" style="padding:34px 44px;margin-top:30px" data-beat="0" data-fx="up">'
            f'<div style="display:flex;justify-content:space-between;align-items:baseline"><div style="font-size:52px;font-weight:800;letter-spacing:-.02em">'
            f'<span class="tab" {_count(ar["total"])} data-beat="0" data-fx="fade">{e(_m(ar["total"]))}</span> owed to you</div>'
            f'<div style="font-size:24px;color:var(--muted);font-weight:600">at the end of {e(ar.get("as_of_display", ""))}</div></div>'
            f'<div class="stack">{segs}</div>'
            f'<div style="margin-top:18px;font-size:32px;font-weight:800;color:var(--bad)" id="overdue" data-beat="1" data-fx="pop">'
            f'<span class="hl r">{e(_m(ar["overdue"]))} overdue ({ar["overdue"] / max(ar["total"], 1) * 100:.0f}%)<i data-beat="1" data-fx="hl" data-delay="0.3"></i></span></div></div>'
            f'<div class="two" style="grid-template-columns:1.2fr 1fr;margin-top:24px"><div class="card" style="padding:24px 40px">{rows}</div>'
            f'<div class="card" style="padding:30px 40px" data-beat="2" data-fx="right" id="dso"><div style="font-size:26px;color:var(--muted);font-weight:600">Average days to get paid</div>'
            f'<div class="days tab" {_count(ar.get("dso", 0), "int", str(round(ar.get("dso", 0))))} data-suf="" data-beat="2" data-fx="fade">{round(ar.get("dso", 0))}</div>'
            f'<div style="font-size:28px;font-weight:700;color:{"var(--bad)" if slower else "var(--good)"};margin-top:8px">'
            + (f'{round(prev.get("dso", 0))} days a year ago · {"slower" if slower else "faster"}' if prev else "days")
            + f'</div><div style="margin-top:18px;font-size:22px;color:var(--muted);font-weight:700">OWES THE MOST</div>{owes}</div></div>')
    return body, 3, [{"beat": 1, "sel": "#overdue", "z": 1.08}, {"beat": 2, "sel": "#dso", "z": 1.06, "dt": 0.6}]


def _customers(slide: dict, report: dict):
    top = slide["data"]["top"]
    items = top["items"][:5]
    mx = max([x["revenue"] for x in items] + [1])
    rows = "".join(f'<div class="cust" data-beat="0" data-fx="left" data-delay="{i * 0.12:.2f}"><div class="k">{i + 1}</div>'
                   f'<div style="min-width:0"><div class="nm">{e(x["name"])}</div><div class="sb">{x["share"]:.1f}% of revenue · {e(_m(x.get("open_balance", 0)))} open</div></div>'
                   f'<div class="rv tab">{e(_m(x["revenue"]))}</div><div class="tr"><i data-beat="0" data-fx="grow" data-delay="{i * 0.12 + 0.2:.2f}" style="width:{x["revenue"] / mx * 100:.1f}%"></i></div></div>'
                   for i, x in enumerate(items))
    share = sum(x["share"] for x in items)
    circ = 2 * math.pi * 150
    donut = (f'<div class="donut" id="donut"><svg viewBox="0 0 360 360"><circle cx="180" cy="180" r="150" fill="none" stroke="#eceef3" stroke-width="44"/>'
             f'<circle cx="180" cy="180" r="150" fill="none" stroke="#4361ee" stroke-width="44" stroke-linecap="round" stroke-dasharray="{circ:.1f}" '
             f'stroke-dashoffset="{circ * (1 - share / 100):.1f}" data-beat="1" data-fx="draw" data-len="{circ:.1f}" data-off="{circ * (1 - share / 100):.1f}"/></svg>'
             f'<div class="c"><b class="tab" {_count(share, "int", f"{share:.0f}")} data-beat="1" data-fx="fade">{share:.0f}</b><span>% from the top five</span></div></div>')
    body = (f'<div class="two" style="grid-template-columns:1.5fr 1fr"><div class="card" style="padding:30px 44px" data-beat="0" data-fx="up">'
            f'<div style="font-size:36px;font-weight:800">Top customers by revenue</div><div style="margin-top:10px">{rows}</div></div>'
            f'<div class="card" style="padding:34px 40px;text-align:center" data-beat="1" data-fx="right"><div style="font-size:34px;font-weight:800">Share of revenue</div>{donut}'
            f'<div style="font-size:26px;color:var(--muted);font-weight:600;margin-top:18px" data-beat="2" data-fx="up">{top.get("customers", 0)} customers in total</div></div></div>')
    return body, 3, [{"beat": 1, "sel": "#donut", "z": 1.06}]


def _focus(slide: dict, report: dict):
    d = slide["data"]
    items = d.get("items", [])[:7]
    mx = max([abs(x.get("delta", 0)) for x in items] + [1])
    cost = d.get("cost")
    rows = []
    for i, x in enumerate(items):
        bad = (x["delta"] > 0) if cost else (x["delta"] < 0)
        tag = x.get("tag")
        tg = f'<span class="tag" style="background:{"var(--goodbg)" if tag == "new" else "var(--badbg)"};color:{"var(--good)" if tag == "new" else "var(--bad)"}">{tag}</span>' if tag else ""
        rows.append(f'<div class="rw" style="grid-template-columns:1fr 180px 170px" data-beat="0" data-fx="left" data-delay="{i * 0.1:.2f}"><div class="nm">{e(x["name"])}{tg}</div>'
                    f'<div class="am tab">{e(_m(x.get("current", 0)))}</div><div class="dl {"down" if bad else "up"}">{e(fmt.money(x["delta"], True))}</div>'
                    f'<div class="tr"><i data-beat="0" data-fx="grow" data-delay="{i * 0.1 + 0.15:.2f}" style="width:{abs(x["delta"]) / mx * 100:.1f}%;background:{"var(--bad)" if bad else "var(--good)"}"></i></div></div>')
    big = d.get("big") or {}
    side = ""
    if big:
        bad = (big["value"] > 0) if big.get("cost") else (big["value"] < 0)
        facts = "".join(f'<div><span>{e(a)}</span><b>{e(b)}</b></div>' for a, b in d.get("facts", [])[:3])
        side = (f'<div class="card lead" id="bigc" data-beat="1" data-fx="right"><div class="l">{e(big.get("label", ""))}</div>'
                f'<div class="v {"down" if bad else "up"} tab" {_count(big["value"], "smoney", fmt.money(big["value"], True))} data-beat="1" data-fx="fade" data-delay="0.2">{e(fmt.money(big["value"], True))}</div>'
                f'<div class="s {"down" if bad else "up"}">{_pc(big.get("pct"))}</div><div class="facts" data-beat="2" data-fx="up">{facts}</div></div>')
    body = (f'<div class="two"><div class="card rows" data-beat="0" data-fx="up"><div style="font-size:34px;font-weight:800">{e(d.get("heading", ""))}</div>'
            f'<div style="margin-top:14px">{"".join(rows)}</div></div>{side}</div>')
    return body, 3, ([{"beat": 1, "sel": "#bigc", "z": 1.05}] if big else [])


def _watch(slide: dict, report: dict):
    items = slide["data"].get("watch", [])[:3]
    if not items:
        items = [{"title": "Nothing unusual", "text": "Every line moved within its usual range.", "bad": False}]
    rows = "".join(f'<div class="card wi" data-beat="{i}" data-fx="left"><div class="ic" style="background:{"var(--badbg)" if x.get("bad") else "var(--goodbg)"};'
                   f'color:{"var(--bad)" if x.get("bad") else "var(--good)"}">{"!" if x.get("bad") else "✓"}</div><div><b>{e(x["title"])}</b><span>{e(x.get("text", ""))}</span></div></div>'
                   for i, x in enumerate(items))
    return f'<div class="watch">{rows}</div>', len(items), []


BUILDERS = {"kpis": _kpis, "pnl": _pnl, "lines": _lines, "receivables": _receivables, "customers": _customers,
            "focus": _focus, "watch": _watch}


# ---------------------------------------------------------------- audio
def _read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        if w.getnchannels() == 2:
            a = a.reshape(-1, 2).mean(axis=1)
    return a


def _voice(sentence: str, work: Path, name: str, provider: str, voice: str | None = None) -> np.ndarray:
    raw = tts.synth(sentence, work / name, provider, voice)
    out = work / f"{name}_44k.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(out)], check=True)
    a = _read_wav(out)
    nz = np.flatnonzero(np.abs(a) > 0.004)  # trim leading/trailing silence so the pacing is tight
    return a[max(0, nz[0] - 800): nz[-1] + 1600] if len(nz) else a


def _whoosh(dur: float = 0.55) -> np.ndarray:
    n = int(SR * dur)
    t = np.linspace(0, 1, n)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n)
    out, lp = np.zeros(n), 0.0
    for i in range(n):  # sweeping one-pole low-pass: dark -> bright -> dark
        a = 0.02 + 0.5 * math.sin(math.pi * t[i]) ** 2
        lp += a * (noise[i] - lp)
        out[i] = lp
    return (out * np.sin(np.pi * t) ** 1.5 * 0.35).astype(np.float32)


def _bed(total: float) -> np.ndarray:
    """A calm, hopeful pad (Cmaj7 - Am7 - Fmaj7 - G6, 4 s each) with a soft pulse. Synthesised, so no licensing."""
    n = int(SR * total)
    t = np.arange(n) / SR
    chords = [[261.63, 329.63, 392.0, 493.88], [220.0, 261.63, 329.63, 392.0], [174.61, 220.0, 261.63, 329.63], [196.0, 246.94, 293.66, 329.63]]
    out = np.zeros(n, dtype=np.float32)
    seg = 4.0
    for k in range(int(total // seg) + 1):
        a, b = int(k * seg * SR), min(n, int((k + 1) * seg * SR + SR))
        if a >= n:
            break
        tt = t[a:b] - k * seg
        env = np.minimum(1, tt / 0.8) * np.minimum(1, np.maximum(0, (seg + 1 - tt) / 1.2))
        for f in chords[k % 4]:
            out[a:b] += (0.6 * np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(2 * np.pi * f * 2 * tt + 0.3)) * env * 0.05
        bass = chords[k % 4][0] / 2
        out[a:b] += np.sin(2 * np.pi * bass * tt) * env * 0.08
    beat = 60 / 92  # soft pulse
    for k in range(int(total / beat)):
        a = int(k * beat * SR)
        m = min(n - a, int(0.18 * SR))
        if m <= 0:
            break
        tt = np.arange(m) / SR
        out[a:a + m] += np.sin(2 * np.pi * (70 - 30 * tt / 0.18) * tt) * np.exp(-tt * 28) * (0.22 if k % 2 == 0 else 0.1)
    return out


def _mix(voice: list[tuple[float, np.ndarray]], cuts: list[float], total: float) -> np.ndarray:
    n = int(SR * total) + SR
    v = np.zeros(n, dtype=np.float32)
    for t0, a in voice:
        i = int(t0 * SR)
        v[i:i + len(a)] += a[: max(0, n - i)]
    # duck the bed under the voice (smoothed envelope)
    env = np.convolve((np.abs(v) > 0.01).astype(np.float32), np.ones(int(0.25 * SR)) / int(0.25 * SR), mode="same")
    bed = _bed(n / SR)[:n] * (0.55 - 0.32 * np.clip(env * 3, 0, 1))
    fx = np.zeros(n, dtype=np.float32)
    w = _whoosh()
    for c in cuts:
        i = max(0, int((c - 0.18) * SR))
        fx[i:i + len(w)] += w[: max(0, n - i)]
    out = v * 1.0 + bed + fx
    fade = int(1.5 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out / max(1.0, float(np.max(np.abs(out))) / 0.95)


def _write_wav(a: np.ndarray, path: Path) -> None:
    with wave.open(str(path), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------- captions
def _chunks(sentence: str, n: int = 8) -> list[str]:
    words = sentence.split()
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= n or (len(cur) >= 4 and re.search(r"[,;:]$", w) and len(words) > n):
            out.append(" ".join(cur))
            cur = []
    if cur:
        if out and len(cur) <= 2:
            out[-1] += " " + " ".join(cur)
        else:
            out.append(" ".join(cur))
    return out


# ---------------------------------------------------------------- build
def build_project(report: dict, out: Path, provider: str | None = None, progress=None) -> dict:
    """Write the HyperFrames project (index.html, assets, mix.wav). Returns the timing plan."""
    out.mkdir(parents=True, exist_ok=True)
    work = out / "_tts"
    work.mkdir(exist_ok=True)
    provider = provider or tts.pick_provider()
    slides = report["slides"]
    total_s = sum(len(s["narration"]) for s in slides)
    t, done = LEAD, 0
    scenes, caps, voice, cues, cuts = [], [], [], [], []
    trs = ["whip", "zoom", "whip", "up"]
    chapter_no = 0
    for i, s in enumerate(slides):
        start = t if i == 0 else t - OVERLAP
        cuts.append(start)
        sting = bool(s.get("chapter"))
        kind = s.get("kind")
        first = start + (0.65 if sting else 0.35)
        times, tt = [], first
        for j, sent in enumerate(s["narration"]):
            done += 1
            if progress:
                progress(0.05 + 0.4 * done / max(1, total_s), f"Recording the voice: chapter {i + 1} of {len(slides)}")
            a = _voice(sent, work, f"s{i:02d}_{j:02d}", provider, report.get("voice"))
            d = max(0.6, len(a) / SR)
            voice.append((tt, a))
            times.append((tt, tt + d))
            cues.append((tt, tt + d, sent))
            parts = _chunks(sent)
            tot_chars = sum(len(p) + 1 for p in parts)
            ct = tt
            for p in parts:
                cd = d * (len(p) + 1) / tot_chars
                ws = p.split()
                wch = sum(len(w) + 1 for w in ws)
                wt, acc = [], ct
                for w in ws:
                    wt.append(round(acc, 3))
                    acc += cd * (len(w) + 1) / wch
                caps.append({"id": f"c{len(caps)}", "s": round(ct, 3), "e": round(ct + cd, 3), "w": wt, "text": p})
                ct += cd
            tt += d + GAP
        intro = (times[0][1] + 0.35) if sting and times else start + 0.3
        content = [a for a, _ in times[1:]] if sting else [a for a, _ in times]
        end = tt - GAP + TAIL
        if kind == "card" or kind not in BUILDERS:
            body, nb, punch = _card(s, report)
        else:
            chapter_no += 1
            body, nb, punch = BUILDERS[kind](s, report)
        # beats: first beat when the content appears, the rest spread over the remaining sentences
        b0 = intro + (0.1 if sting else 0)
        pool = [x for x in content if x > b0 + 0.3] or [b0]
        beats = [b0] + [pool[min(len(pool) - 1, round(k * (len(pool) - 1) / max(1, nb - 2)))] for k in range(nb - 1)] if nb > 1 else [b0]
        if not sting:
            beats = [times[min(len(times) - 1, round(k * (len(times) - 1) / max(1, nb - 1)))][0] for k in range(nb)] if times else [b0]
        pl = [{"sel": p["sel"], "z": p.get("z", 1.15), "t": round(beats[min(p["beat"], len(beats) - 1)] + p.get("dt", 0.7), 3)} for p in punch]
        chip = _chip(s, chapter_no if sting else None)
        scenes.append({"id": f"sc{i}", "start": round(start, 3), "end": round(end, 3), "intro": round(intro, 3), "kind": kind,
                       "tr": trs[i % len(trs)] if i else "zoom", "beats": [round(b, 3) for b in beats], "punch": pl,
                       "html": (f'<div class="inner"><div class="streak"></div><div class="drift" style="position:absolute;inset:0">'
                                f'{chip}<div class="cam">{body}</div></div>' + (_sting(s) if sting else "") + "</div>")})
        t = end
    total = round(t + 0.6, 3)
    scenes[-1]["end"] = total  # hold the last scene to the final frame
    for k, sc in enumerate(scenes):
        sc["exit"] = scenes[k + 1]["start"] if k + 1 < len(scenes) else None
    if progress:
        progress(0.5, "Mixing voice, music and sound effects")
    _write_wav(_mix(voice, cuts, total), out / "mix.wav")
    for f in ASSETS.iterdir():
        shutil.copy(f, out / f.name)
    plan = {"total": total, "scenes": [{k: v for k, v in sc.items() if k != "html"} for sc in scenes],
            "caps": [{k: v for k, v in c.items() if k != "text"} for c in caps]}
    cap_html = "".join(f'<div class="cap" id="{c["id"]}">' + " ".join(f'<span class="w{" n" if NUM.search(w) else ""}">{e(w)}</span>' for w in c["text"].split())
                       + "</div>" for c in caps)
    scene_html = "\n".join(f'<section class="scene clip" id="{sc["id"]}" data-start="{sc["start"]}" data-duration="{round(sc["end"] - sc["start"] + 0.05, 3)}" data-track-index="{2 + k % 2}">{sc["html"]}</section>'
                           for k, sc in enumerate(scenes))
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width={W}, height={H}">
<title>{e(report.get('title') or report['entity'])}</title>
<link rel="stylesheet" href="style.css"><script src="gsap.min.js"></script></head>
<body>
<div id="root" class="{'hi' if report.get('lang') == 'hi' else ''}" data-composition-id="cfo" data-start="0" data-width="{W}" data-height="{H}" data-duration="{total}" data-fps="{FPS}">
<section id="bg" class="clip" data-start="0" data-duration="{total}" data-track-index="0"><div class="paper"></div>
<div class="blob b1" id="b1"></div><div class="blob b2" id="b2"></div><div class="blob b3" id="b3"></div></section>
{scene_html}
<section id="hud" class="clip" data-start="0" data-duration="{total}" data-track-index="5"><div class="prog"><i id="prog-i"></i></div>
<div class="brand"><b>CT</b><div>{e(report['entity'].replace(' Pty Ltd', ''))}<small>{e(report['period_display'].split(' (')[0])} vs {e(report['compare_display'].split(' (')[0])}</small></div></div></section>
<section id="caps" class="clip" data-start="0" data-duration="{total}" data-track-index="6">{cap_html}</section>
<audio id="mix" src="mix.wav" data-start="0" data-duration="{total}" data-track-index="7" data-volume="1"></audio>
</div>
<script>window.PLAN = {json.dumps(plan)};</script>
<script src="scenes.js"></script>
</body></html>
"""
    (out / "index.html").write_text(page)
    return {"total": total, "cues": cues, "scenes": scenes}


def render(project: Path, mp4: Path, progress=None, chunk: float = 25.0) -> None:
    """Render in short chunks (each one's temporary frames are freed before the next), then join the
    pictures and lay the single mixed audio track over them. Keeps disk use small on laptops."""
    total = json.loads(re.search(r"window.PLAN = (\{.*?\});</script>", (project / "index.html").read_text()).group(1))["total"]
    parts, k, t0 = [], 0, 0.0
    while t0 < total - 0.01:
        t1 = min(total, t0 + chunk)
        if progress:
            progress(0.55 + 0.4 * t0 / total, f"Rendering the motion graphics ({int(t0 // 60)}:{int(t0 % 60):02d} of {int(total // 60)}:{int(total % 60):02d})")
        seg = project / f"part_{k:02d}.mp4"
        r = subprocess.run(HF + ["render", str(project), "-o", str(seg), "--quality", "standard", "--quiet",
                                 "--start", f"{t0:.3f}", "--end", f"{t1:.3f}", "--workers", "2"], capture_output=True, text=True)
        if r.returncode != 0 or not seg.exists():
            raise RuntimeError(f"hyperframes render failed: {(r.stderr or r.stdout)[-1500:]}")
        parts.append(seg)
        k, t0 = k + 1, t1
    lst = project / "parts.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(project / "mix.wav"),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", str(mp4)], check=True)
    for p in parts:
        p.unlink(missing_ok=True)


def thumbnails(mp4: Path, scenes: list[dict], slides_dir: Path) -> list[str]:
    """Chapter thumbnails: the finished state of each scene, just before it hands over."""
    slides_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for i, sc in enumerate(scenes, 1):
        at = max(sc["start"] + 0.5, sc["end"] - 0.9)
        p = slides_dir / f"slide_{i:02d}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=1280:-2", str(p)], check=True)
        names.append(f"slides/{p.name}")
    return names
