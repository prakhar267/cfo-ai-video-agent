"""Explainer-style motion-graphics video from a report (the story built by ``narrative.build_report``).

Style: a storytelling YouTube explainer. Chapter stingers that slam in, a whip transition between scenes,
a slow camera drift with punch-in zooms on the key number, kinetic word-by-word captions, highlighter marks,
count-up figures, charts that draw themselves (bars grow, gridlines sweep in, sparklines trace), a slowly
moving background (drifting light, rotating rings, floating motes, a passing trend line), and a soft music
bed that ducks under the voice. No sound effects on the cuts.

Pipeline (all deterministic, no network):
  1. narration: with Kokoro, one pass per slide (natural flow) with each sentence's start and end from the
     voice model's word timings; otherwise one TTS clip per sentence, measured and placed on a timeline
  2. audio: voice + synthesised music bed mixed into one WAV (numpy)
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
import os
import re
import shutil
import subprocess
import wave
import zlib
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
NARRATOR_EXT = (".png", ".jpg", ".jpeg", ".webp")


def narrator_image() -> Path | None:
    """The presenter's photo for the round badge at the bottom left: CFO_NARRATOR_IMAGE, else motion_assets/narrator.<ext>."""
    env = os.environ.get("CFO_NARRATOR_IMAGE")
    if env:
        p = Path(env).expanduser()
        return p if p.is_file() else None
    return next((p for ext in NARRATOR_EXT if (p := ASSETS / f"narrator{ext}").is_file()), None)


def _badge(src: Path, dest: Path, size: int = 480) -> None:
    """Square crop (leaning to the top, where faces are) scaled to size x size."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    s = int(min(im.size) * 0.85)  # a little tighter than the full width, so the face fills the circle
    left = (im.width - s) // 2
    top = int((im.height - s) * 0.1)
    im.crop((left, top, left + s, top + s)).resize((size, size), Image.LANCZOS).save(dest, quality=92)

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


def _amount(v: float, beat: int, delay: float, text: str | None = None) -> str:
    """Attributes for a figure that counts up when its row arrives."""
    return f'{_count(v, "money", text if text is not None else _m(v))} data-beat="{beat}" data-fx="count" data-delay="{delay:.2f}"'


def _spark(values: list[float], color: str, beat: int, delay: float) -> str:
    """A sparkline that traces itself from left to right, with a soft area fill fading in under it."""
    if len(values) < 2:
        return ""
    w, h, pad = 240.0, 56.0, 5.0
    lo, hi = min(values), max(values)
    span = (hi - lo) or abs(hi) or 1.0
    pts = [(pad + k * (w - 2 * pad) / (len(values) - 1), h - pad - (v - lo) / span * (h - 2 * pad)) for k, v in enumerate(values)]
    line = " ".join(f"{'M' if k == 0 else 'L'}{x:.1f},{y:.1f}" for k, (x, y) in enumerate(pts))
    length = sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
    area = line + f" L{pts[-1][0]:.1f},{h:.1f} L{pts[0][0]:.1f},{h:.1f} Z"
    gid = f"g{zlib.crc32(repr((values, color, beat, delay)).encode()):08x}"
    x, y = pts[-1]
    return (f'<svg class="spark" viewBox="0 0 {w:.0f} {h:.0f}" preserveAspectRatio="none">'
            f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{color}" stop-opacity=".22"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>'
            f'<path d="{area}" fill="url(#{gid})" data-beat="{beat}" data-fx="fade" data-delay="{delay + 0.6:.2f}"/>'
            f'<path d="{line}" fill="none" stroke="{color}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" '
            f'stroke-dasharray="{length:.1f}" stroke-dashoffset="{length:.1f}" data-beat="{beat}" data-fx="draw" data-len="{length:.1f}" data-off="0" data-delay="{delay:.2f}"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{color}" data-beat="{beat}" data-fx="pop" data-delay="{delay + 1.0:.2f}"/></svg>')


def _background(total: float) -> str:
    """Slow, looping ambient layers behind every scene: wandering colour fields, a drifting dot grid,
    two turning halo rings, a faint trend line gliding past and floating motes. Positions are fixed
    (no randomness) so every render of the same report looks the same."""
    motes = []
    for k in range(22):
        x = (k * 397 + 120) % W
        y = (k * 263 + 80) % H
        size = 6 + (k * 7) % 12
        motes.append(f'<i class="mote" id="mt{k}" style="left:{x}px;top:{y}px;width:{size}px;height:{size}px;'
                     f'opacity:{0.18 + (k % 5) * 0.06:.2f}"></i>')
    # a gentle "chart" wave whose shape repeats every `period` px, so sliding it by one period loops seamlessly
    period, amp = 640, 70
    pts = []
    for n in range(0, W + 2 * period + 1, 20):
        ph = 2 * math.pi * n / period
        pts.append(f"{n},{amp * math.sin(ph) + amp * 0.45 * math.sin(2 * ph + 1.1):.1f}")
    wave = (f'<svg class="trend" id="trend" width="{W + 2 * period}" height="300" viewBox="0 -150 {W + 2 * period} 300">'
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="#4361ee" stroke-width="3" stroke-linecap="round"/></svg>')
    return ('<div class="paper" id="paper"></div>'
            + "".join(f'<div class="blob b{k}" id="b{k}"></div>' for k in range(1, 5))
            + '<div class="halo h1" id="h1"></div><div class="halo h2" id="h2"></div>'
            + wave + "".join(motes))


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


ROW_STEP = 0.38  # seconds between table rows arriving, one by one


def _cue(*phrases, opt: bool = False) -> dict:
    """A beat that fires when the narration first says one of ``phrases`` (case-insensitive).
    ``opt``: if nothing matches, a reveal is hidden and a highlight is skipped (instead of being timed evenly)."""
    return {"cue": [p for p in phrases if p], "opt": opt}


def _fig(text: str) -> str | None:
    """'Profit -4.4%' -> '4.4%' (how the narration says it)."""
    m = re.search(r"[+\-]?(\d+(?:\.\d+)?)%", text)
    return f"{m.group(1)}%" if m else None


def _short(name: str) -> str:
    """'Jacaranda Family Trust (A)' -> 'Jacaranda Family Trust'."""
    return re.sub(r"\s*\([A-E]\)$", "", name)


_GENERIC = {"other", "others", "current"}


def _card(slide: dict, report: dict):
    d = slide.get("data", {})
    st = d.get("style")
    hi = report.get("lang") == "hi"
    kick = f'<div class="kick" data-beat="0" data-fx="up">{e(d.get("kicker", ""))}</div>'
    if st == "hook":
        lines = d.get("lines", [])
        specs = [None if i == 0 else _cue(_fig(t) or re.sub(r"\s*[+\-]?\d.*$", "", t)) for i, (t, _) in enumerate(lines)]
        body = "".join(f'<div class="big" data-beat="{i}" data-fx="slam">{_words(t, tone).replace("{b}", str(i))}</div>'
                       for i, (t, tone) in enumerate(lines))
        q = f'<div class="q" data-beat="{len(lines)}" data-fx="pop">{e(d.get("q", ""))}</div>' if d.get("q") else ""
        return f'<div class="story">{kick}{body}{q}</div>', specs + [None], [{"beat": len(lines), "sel": ".q", "z": 1.12}]
    if st == "twist":
        lines = d.get("lines", [])
        vals = []
        for t, _ in lines:
            m = re.search(r"([+\-]?\d+(?:\.\d+)?)%", t)
            vals.append(float(m.group(1)) if m else 0.0)
        mx = max([abs(v) for v in vals] + [1])
        specs, rows = [None], []
        for i, ((t, tone), v) in enumerate(zip(lines, vals)):
            label = re.sub(r"\s*[+\-]?\d+(?:\.\d+)?%", "", t)
            col = "var(--bad)" if tone in ("orange", "red") else "var(--blue)"
            k = len(specs)
            specs.append(_cue(label, _fig(t)))
            rows.append(f'<div class="row" data-beat="{k}" data-fx="left"><div>{e(label)}</div>'
                        f'<div class="bar"><i data-beat="{k}" data-fx="grow" data-delay="0.15" style="background:{col};width:{abs(v) / mx * 100:.1f}%"></i></div>'
                        f'<div class="pc" style="color:{col}" {_count(v, "spct", _pc(v))} data-beat="{k}" data-fx="fade" data-delay="0.15">{e(_pc(v))}</div></div>')
        extra = ""
        lead = d.get("lead") or {}
        if lead.get("name"):
            k = len(specs)
            specs.append(_cue(lead["name"], opt=True))
            bad = lead.get("delta", 0) > 0
            extra += (f'<div class="callout" data-beat="{k}" data-fx="pop"><span>{"सबसे बड़ा कारण" if hi else "Biggest part"}</span>'
                      f'<b>{e(lead["name"])}</b><em class="{"down" if bad else "up"} tab" {_count(lead.get("delta", 0), "smoney", fmt.money(lead.get("delta", 0), True))} '
                      f'data-beat="{k}" data-fx="fade" data-delay="0.2">{e(fmt.money(lead.get("delta", 0), True))}</em></div>')
        k_sub = len(specs)
        specs.append(_cue("that's why", "that's where", "so more of every", "so net profit", "यानी") if d.get("sub") else None)
        sub = f'<div class="sub" data-beat="{k_sub}" data-fx="slam">{e(d.get("sub", ""))}</div>' if d.get("sub") else ""
        flag = ""
        if d.get("flags"):
            a = d["flags"][0]
            k = len(specs)
            specs.append(_cue("one more thing", a["group"], opt=True))
            flag = (f'<div class="flag" data-beat="{k}" data-fx="up"><span>{"एक और बात" if hi else "One more thing"}</span>'
                    f'<b>{e(a["group"])} {e(_pc(a["pct"]))}</b><em>{"आम तौर पर" if hi else "usually"} {e(_pc(a["typical_pct"]))}</em></div>')
        return (f'<div class="story twist">{kick.replace("data-fx=\"up\"", "data-fx=\"slam\"")}<div class="vs">{"".join(rows)}</div>{extra}{sub}{flag}</div>',
                specs, [{"beat": k_sub, "sel": ".sub", "z": 1.12}] if sub else [])
    if st == "recap":
        items = d.get("items", [])
        li = "".join(f'<div class="card li" data-beat="{i + 1}" data-fx="left"><div class="n">{i + 1}</div><div>{e(x)}</div></div>'
                     for i, x in enumerate(items))
        return (f'<div class="story">{kick}<div class="big" style="font-size:96px" data-beat="0" data-fx="slam">{e(d.get("headline", "Three things to remember"))}</div><div class="list">{li}</div></div>',
                [None] * (len(items) + 1), [])
    if st == "cta":
        chips = "".join(f'<span data-beat="1" data-fx="pop" data-delay="{i * 0.12:.2f}">{e(x)}</span>' for i, x in enumerate(d.get("followups", [])[:4]))
        return (f'<div class="story">{kick}<div class="big" style="font-size:104px" data-beat="0" data-fx="slam">{e(d.get("headline", "Now it's your turn"))}</div>'
                f'<div class="chips">{chips}</div><div class="ask" data-beat="2" data-fx="pop"><div class="orb"></div>{e(d.get("ask", "Ask the AI assistant"))}</div>'
                f'<div style="display:none"></div></div>'), [None, _cue("assistant", "AI"), None], [{"beat": 2, "sel": ".ask", "z": 1.1}]
    if st == "message":
        quote = " ".join(f'<span data-beat="1" data-fx="up" data-delay="{i * 0.06:.2f}">{e(w)}</span>' for i, w in enumerate(d.get("text", "").split()))
        chk = ""
        if d.get("check"):
            ok = d.get("check_ok")
            chk = (f'<div class="check" data-beat="2" data-fx="pop" style="background:{"var(--goodbg)" if ok else "var(--amberbg)"};'
                   f'color:{"var(--good)" if ok else "var(--amber)"}">{"✓" if ok else "!"} {e(d["check"])}</div>')
        return f'<div class="story">{kick}<div class="quote">“{quote}”</div>{chk}</div>', [None] * 3, [{"beat": 2, "sel": ".check", "z": 1.1}] if chk else []
    if st == "custom_hook":
        pts = "".join(f'<div class="card li" data-beat="2" data-fx="left" data-delay="{i * 0.18:.2f}" style="font-size:38px;padding:20px 30px"><div class="n">{i + 1}</div><div>{e(p)}</div></div>'
                      for i, p in enumerate(d.get("points", [])[:6]))
        return (f'<div class="story">{kick}<div class="big" style="font-size:112px" data-beat="1" data-fx="slam">{e(d.get("title", ""))}</div>'
                f'<div class="list" style="gap:18px;margin-top:34px">{pts}</div></div>'), [None] * 3, []
    # unknown card: title + first sentence
    return f'<div class="story">{kick}<div class="big" style="font-size:96px" data-beat="1" data-fx="slam">{e(slide["title"])}</div></div>', [None] * 2, []


def _kpis(slide: dict, report: dict):
    d, m = slide["data"], slide["data"]["metrics"]
    ar = d.get("receivables") or {}
    cost = {"operating_expenses", "cost_of_sales"}
    cards = []
    # 0: the cards arrive · 1: "out of every $100" · 2: "you kept $17" · then a highlight on each card as it is read out
    specs = [None, _cue("out of every", "every $100"), _cue("you kept", "kept")]

    months = next((x["data"].get("months") for x in report.get("slides", []) if x.get("kind") == "pnl"), None) or []
    series = {k: [mo[k] for mo in months if k in mo] for k in ("revenue", "operating_expenses", "net_profit")}
    spark_col = {"revenue": "#4361ee", "operating_expenses": "#8b7cf6", "net_profit": "#0e9f6e"}
    spot_of = {}

    def card(i, label, key, sub="", cue=()):
        x = m[key]
        k = spot_of[key] = len(specs)
        specs.append(_cue(*cue, _m(x["current"]), opt=True))
        good = (x["delta"] < 0) if key in cost else (x["delta"] >= 0)
        badge = f'<span class="badge {_up(good)}">{_arrow(x["delta"])} {_pc(abs(x["pct"]) if x["pct"] is not None else None, False)}</span>'
        cards.append(f'<div class="card kpi" id="k-{key}" data-beat="0" data-fx="up" data-delay="{i * 0.12:.2f}" data-spot="{k}"><div class="l">{label}</div>'
                     f'<div class="v tab" {_count(x["current"])} data-beat="0" data-fx="fade" data-delay="{i * 0.12:.2f}">{e(_m(x["current"]))}</div>{badge}'
                     f'<div class="s">{sub}</div>'
                     + (_spark(series[key], spark_col[key], 0, 0.5 + i * 0.12) if key in series else "") + '</div>')
    card(0, "Revenue", "revenue", "vs " + e(report["compare_display"].split(" (")[0]), ("revenue",))
    gm, nm = m["gross_margin"], m["net_margin"]
    card(1, "Gross profit", "gross_profit", f"{gm['current']:.1f}% margin", ("gross",))
    card(2, "Operating expenses", "operating_expenses", f"{m['operating_expenses']['current'] / max(m['revenue']['current'], 1) * 100:.1f}% of revenue", ("operating expenses",))
    card(3, "Net profit", "net_profit", f"{nm['current']:.1f}% margin · {nm['delta']:+.1f} pts", ("net profit",))
    if ar:
        k = len(specs)
        specs.append(_cue("owe you", "owed to you", _m(ar["total"]), opt=True))
        cards.append(f'<div class="card kpi" id="k-ar" data-beat="0" data-fx="up" data-delay="0.48" data-spot="{k}"><div class="l">Owed to you</div>'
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
    return body, specs, [{"beat": spot_of["net_profit"], "sel": "#k-net_profit", "z": 1.07, "dt": 0.4}, {"beat": 2, "sel": "#np100", "z": 1.1}]


def _mc(v: float) -> str:
    """Compact money for tight chart labels: $447K, $1.32M, -$5K."""
    a, s = abs(v), "-" if v < 0 else ""
    if a >= 1e6:
        return f"{s}${a / 1e6:.2f}M"
    if a >= 1e3:
        return f"{s}${a / 1e3:.0f}K"
    return f"{s}${a:.0f}"


def _ticks(vmax: float, n: int = 4) -> tuple[float, float]:
    """A round step and top for an axis covering 0..vmax with about ``n`` gridlines."""
    raw = max(vmax, 1) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = next(f * mag for f in (1, 2, 2.5, 5, 10) if f * mag >= raw)
    return step, step * math.ceil(max(vmax, 1) / step)


def _pnl(slide: dict, report: dict):
    d = slide["data"]
    inside = [x for x in d["months"] if x.get("in_period", True)]
    # the months the narration talks about: the period itself, or the run-up to a single month
    months = (inside if len(inside) >= 2 else d["months"])[-12:]
    n = len(months)
    step, top = _ticks(max([x["revenue"] for x in months] + [1]))
    best = max(range(n), key=lambda i: months[i]["revenue"]) if months else 0  # the month the narration calls best
    # 0: the chart builds · 1: margins, when net margin is mentioned · 2: the best month · 3: the totals line
    specs = [None, _cue("net margin", "margin"), _cue(months[best].get("name"), _m(months[best]["revenue"])) if months else None, None]
    size = 22 if n <= 3 else 17 if n <= 6 else 15
    step_t = min(0.3, 7.0 / max(1, 3 * n))  # bars grow one after another, the whole chart in at most ~7 s
    series = (("revenue", "var(--blue)", "var(--blue)"), ("operating_expenses", "var(--grey)", "#6b7180"),
              ("net_profit", "var(--good)", "var(--good)"))
    grps, labs = [], []
    for i, x in enumerate(months):
        bars = []
        for j, (k, fill, ink) in enumerate(series):
            v = x[k]
            delay = 0.3 + (i * 3 + j) * step_t
            label = ""
            if n <= 6 or k == "revenue":  # every bar is labelled; long runs label income only, the axis does the rest
                col = "var(--bad)" if v < 0 else ink
                if n <= 3:
                    label = f'<b class="bv tab" style="color:{col};font-size:{size}px" {_amount(v, 0, delay + 0.25)}>{e(_m(v))}</b>'
                else:
                    label = (f'<b class="bv tab" style="color:{col};font-size:{size}px" data-beat="0" data-fx="fade" '
                             f'data-delay="{delay + 0.45:.2f}">{e(_mc(v))}</b>')
            bars.append(f'<div class="bc" style="height:{max(0, v) / top * 100:.2f}%">{label}'
                        f'<i data-beat="0" data-fx="growy" data-delay="{delay:.2f}" style="background:{fill}"></i></div>')
        spot = ""
        if i != best and x.get("name"):  # light up a month while it is being talked about
            spot = f' data-spot="{len(specs)}"'
            specs.append(_cue(x["name"], opt=True))
        grps.append(f'<div class="grp" {"id=\"best\"" if i == best else ""}{spot}><div class="bars3">{"".join(bars)}</div></div>')
        mg = f'{x["net_margin"]:.1f}%' if n <= 6 else f'{x["net_margin"]:.0f}%'
        labs.append(f'<div class="{"cur" if x.get("in_period", True) and len(inside) < 2 else ""}">{e(x["label"])}'
                    f'<span class="mg" data-beat="1" data-fx="pop" data-delay="{i * 0.06:.2f}">{mg}</span></div>')
    ticks = []
    for k in range(int(round(top / step)) + 1):
        pos = k * step / top * 100
        line = "" if k == 0 else f'<i class="gl" style="bottom:{pos:.2f}%" data-beat="0" data-fx="grow" data-delay="{k * 0.07:.2f}"></i>'
        ticks.append(f'{line}<span class="yl tab" style="bottom:{pos:.2f}%" data-beat="0" data-fx="fade" data-delay="{k * 0.07:.2f}">{e(_mc(k * step))}</span>')
    t = d.get("totals", {})
    tot = (f'{e(d.get("period_label", ""))} total: income {_m(t.get("revenue", 0))} · operating expenses '
           f'{_m(t.get("operating_expenses", 0))} · net profit {_m(t.get("net_profit", 0))}')
    body = (f'<div class="card chart" data-beat="0" data-fx="up"><div style="display:flex;justify-content:space-between;align-items:center">'
            f'<div style="font-size:34px;font-weight:800">Profit and loss, month by month</div><div class="legend">'
            f'<span><i style="background:var(--blue)"></i>Income</span><span><i style="background:var(--grey)"></i>Operating expenses</span>'
            f'<span><i style="background:var(--good)"></i>Net profit</span><span><em class="mg">%</em>Net margin</span></div></div>'
            f'<div class="plot"><div class="yaxis">{"".join(ticks)}</div>{"".join(grps)}</div><div class="mlab">{"".join(labs)}</div>'
            f'<div class="tot" data-beat="3" data-fx="up">{tot}</div></div>')
    return body, specs, [{"beat": 2, "sel": "#best", "z": 1.07}]


def _lines(slide: dict, report: dict):
    d = slide["data"]
    lines = d.get("lines", [])[:6]
    cost = slide["key"] in ("opex", "cos") or d.get("color") != "green"
    mx = max([x["current"] for x in lines] + [1])
    col = "var(--blue)" if slide["key"] == "opex" else "var(--violet)"
    lead, why = d.get("lead") or {}, (d.get("why") or {}).get("account") or {}
    # 0: the rows · 1: the biggest change · 2: what drove it · then each row lights up when it is named
    specs = [None, _cue("biggest change", lead.get("name")) if lead else None, _cue(why.get("name"), "mostly") if why else None]
    rows = []
    for i, x in enumerate(lines):
        bad = x["delta"] > 0 if cost else x["delta"] < 0
        spot = ""
        if x["name"].lower() not in _GENERIC:
            spot = f' data-spot="{len(specs)}"'
            specs.append(_cue(x["name"], opt=True))
        d0 = 0.3 + i * ROW_STEP
        rows.append(f'<div class="rw" data-beat="0" data-fx="left" data-delay="{d0:.2f}"{" id=\"toprow\"" if i == 0 else ""}{spot}><div class="nm">{e(x["name"])}</div>'
                    f'<div class="am tab" {_amount(x["current"], 0, d0 + 0.1)}>{e(_m(x["current"]))}</div><div class="sh">{x.get("share_of_revenue", 0):.1f}%</div>'
                    f'<div class="dl {"down" if bad else "up"}">{_arrow(x["delta"])} {e(_m(abs(x["delta"])))}</div>'
                    f'<div class="tr"><i data-beat="0" data-fx="grow" data-delay="{d0 + 0.15:.2f}" style="width:{x["current"] / mx * 100:.1f}%;background:{col}"></i></div></div>')
    met = d.get("metric", {})
    head = (f'<div style="display:flex;justify-content:space-between;align-items:baseline"><div style="font-size:36px;font-weight:800">{e(d.get("heading", slide["title"]))}</div>'
            f'<div style="font-size:24px;color:var(--muted);font-weight:600">{e(_m(met.get("current", 0)))} · {d.get("share_of_revenue", 0):.1f}% of revenue</div></div>')
    side = ""
    if lead:
        bad = lead["delta"] > 0 if cost else lead["delta"] < 0
        side = (f'<div class="card lead" data-beat="1" data-fx="right" id="leadcard"><div class="l">Biggest change</div><div class="nm">{e(lead["name"])}</div>'
                f'<div class="v {"down" if bad else "up"} tab" {_count(lead["delta"], "smoney", fmt.money(lead["delta"], True))} data-beat="1" data-fx="fade" data-delay="0.2">{e(fmt.money(lead["delta"], True))}</div>'
                f'<div class="s {"down" if bad else "up"}">{_pc(lead.get("pct"))} vs {e(report["compare_display"].split(" (")[0])}</div>'
                + (f'<div class="why" data-beat="2" data-fx="up">Mostly from<b>{e(why["name"])} {e(fmt.money(why["delta"], True))}</b></div>' if why else "")
                + "</div>")
    body = (f'<div class="two"><div class="card rows" data-beat="0" data-fx="up">{head}<div style="margin-top:14px">{"".join(rows)}</div></div>{side}</div>')
    return body, specs, ([{"beat": 1, "sel": "#leadcard", "z": 1.05}] if lead else [])


def _receivables(slide: dict, report: dict):
    ar = slide["data"]["receivables"]
    cols = ["var(--blue)", "#8ea2ff", "#fbbf77", "#f28a5b", "var(--bad)"]
    prev = ar.get("previous") or {}
    slower = prev and ar.get("dso", 0) > prev.get("dso", 0)
    debtors = ar.get("customers", [])[:2]
    late = sum(b["amount"] for b in ar["buckets"][3:])
    # 0: the total and its split · 1: what is overdue · 2: days to get paid · 3: who owes the most · 4: the 60+ day buckets
    specs = [None, _cue(_m(ar["overdue"]), "overdue"), _cue("to pay", "days to", f'{round(ar.get("dso", 0))} days'),
             _cue("owes the most", _short(debtors[0]["customer"])) if debtors else None,
             _cue("60 days", _m(late), opt=True)]
    segs = "".join(f'<i data-beat="0" data-fx="grow" data-delay="{i * 0.22:.2f}" style="width:{b["pct"]:.2f}%;background:{cols[i]}"></i>'
                   for i, b in enumerate(ar["buckets"]))
    rows = "".join(f'<div class="bk" data-beat="1" data-fx="left" data-delay="{0.3 + i * ROW_STEP:.2f}"{" data-spot=\"4\"" if i >= 3 else ""}><i style="background:{cols[i]}"></i><span>{e(b["name"])}</span>'
                   f'<b class="tab" {_amount(b["amount"], 1, 0.4 + i * ROW_STEP)}>{e(_m(b["amount"]))}</b><em>{b["pct"]:.1f}%</em></div>' for i, b in enumerate(ar["buckets"]))
    owes = "".join(f'<div style="display:flex;justify-content:space-between;font-size:26px;font-weight:600;padding:8px 0;color:var(--ink2)">'
                   f'<span>{e(_short(c["customer"]))}</span><b style="color:var(--ink)">{e(_m(c["balance"]))}</b></div>'
                   for c in debtors)
    owes = (f'<div data-beat="3" data-fx="up" id="owes"><div style="margin-top:18px;font-size:22px;color:var(--muted);font-weight:700">OWES THE MOST</div>{owes}</div>'
            if debtors else "")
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
            + f'</div>{owes}</div></div>')
    return body, specs, [{"beat": 1, "sel": "#overdue", "z": 1.08}, {"beat": 2, "sel": "#dso", "z": 1.06, "dt": 0.6}]


def _customers(slide: dict, report: dict):
    top = slide["data"]["top"]
    items = top["items"][:5]
    mx = max([x["revenue"] for x in items] + [1])
    share = sum(x["share"] for x in items)
    # 0: the ranking · 1: the share donut · 2: customer count · then each customer lights up when named
    specs = [None, _cue("top five", "top 5", f"{share:.0f}%"), None]
    rows = []
    for i, x in enumerate(items):
        k = len(specs)
        specs.append(_cue(_short(x["name"]), opt=True))
        d0 = 0.3 + i * ROW_STEP
        rows.append(f'<div class="cust" data-beat="0" data-fx="left" data-delay="{d0:.2f}" data-spot="{k}"><div class="k">{i + 1}</div>'
                    f'<div style="min-width:0"><div class="nm">{e(x["name"])}</div><div class="sb">{x["share"]:.1f}% of revenue · {e(_m(x.get("open_balance", 0)))} open</div></div>'
                    f'<div class="rv tab" {_amount(x["revenue"], 0, d0 + 0.1)}>{e(_m(x["revenue"]))}</div><div class="tr"><i data-beat="0" data-fx="grow" data-delay="{d0 + 0.2:.2f}" style="width:{x["revenue"] / mx * 100:.1f}%"></i></div></div>')
    circ = 2 * math.pi * 150
    donut = (f'<div class="donut" id="donut"><svg viewBox="0 0 360 360"><circle cx="180" cy="180" r="150" fill="none" stroke="#eceef3" stroke-width="44"/>'
             f'<circle cx="180" cy="180" r="150" fill="none" stroke="#4361ee" stroke-width="44" stroke-linecap="round" stroke-dasharray="{circ:.1f}" '
             f'stroke-dashoffset="{circ * (1 - share / 100):.1f}" data-beat="1" data-fx="draw" data-len="{circ:.1f}" data-off="{circ * (1 - share / 100):.1f}"/></svg>'
             f'<div class="c"><b class="tab" {_count(share, "int", f"{share:.0f}%")} data-suf="%" data-beat="1" data-fx="fade">{share:.0f}%</b></div></div>')
    body = (f'<div class="two" style="grid-template-columns:1.5fr 1fr"><div class="card" style="padding:30px 44px" data-beat="0" data-fx="up">'
            f'<div style="font-size:36px;font-weight:800">Top customers by revenue</div><div style="margin-top:10px">{"".join(rows)}</div></div>'
            f'<div class="card" style="padding:34px 40px;text-align:center" data-beat="1" data-fx="right"><div style="font-size:34px;font-weight:800">Share of revenue</div>{donut}'
            f'<div style="font-size:26px;color:var(--muted);font-weight:600;margin-top:18px" data-beat="2" data-fx="up">{top.get("customers", 0)} customers in total</div></div></div>')
    return body, specs, [{"beat": 1, "sel": "#donut", "z": 1.06}]


def _focus(slide: dict, report: dict):
    d = slide["data"]
    items = d.get("items", [])[:7]
    mx = max([abs(x.get("delta", 0)) for x in items] + [1])
    cost = d.get("cost")
    big = d.get("big") or {}
    specs = [None, _cue(fmt.money(big["value"], True), fmt.money(abs(big["value"]))) if big else None, None]
    rows = []
    for i, x in enumerate(items):
        bad = (x["delta"] > 0) if cost else (x["delta"] < 0)
        tag = x.get("tag")
        tg = f'<span class="tag" style="background:{"var(--goodbg)" if tag == "new" else "var(--badbg)"};color:{"var(--good)" if tag == "new" else "var(--bad)"}">{tag}</span>' if tag else ""
        spot = ""
        if x["name"].lower() not in _GENERIC:
            spot = f' data-spot="{len(specs)}"'
            specs.append(_cue(_short(x["name"]), opt=True))
        d0 = 0.3 + i * ROW_STEP
        rows.append(f'<div class="rw" style="grid-template-columns:1fr 180px 170px" data-beat="0" data-fx="left" data-delay="{d0:.2f}"{spot}><div class="nm">{e(x["name"])}{tg}</div>'
                    f'<div class="am tab" {_amount(x.get("current", 0), 0, d0 + 0.1)}>{e(_m(x.get("current", 0)))}</div><div class="dl {"down" if bad else "up"}">{e(fmt.money(x["delta"], True))}</div>'
                    f'<div class="tr"><i data-beat="0" data-fx="grow" data-delay="{d0 + 0.15:.2f}" style="width:{abs(x["delta"]) / mx * 100:.1f}%;background:{"var(--bad)" if bad else "var(--good)"}"></i></div></div>')
    side = ""
    if big:
        bad = (big["value"] > 0) if big.get("cost") else (big["value"] < 0)
        facts = "".join(f'<div><span>{e(a)}</span><b>{e(b)}</b></div>' for a, b in d.get("facts", [])[:3])
        side = (f'<div class="card lead" id="bigc" data-beat="1" data-fx="right"><div class="l">{e(big.get("label", ""))}</div>'
                f'<div class="v {"down" if bad else "up"} tab" {_count(big["value"], "smoney", fmt.money(big["value"], True))} data-beat="1" data-fx="fade" data-delay="0.2">{e(fmt.money(big["value"], True))}</div>'
                f'<div class="s {"down" if bad else "up"}">{_pc(big.get("pct"))}</div><div class="facts" data-beat="2" data-fx="up">{facts}</div></div>')
    body = (f'<div class="two"><div class="card rows" data-beat="0" data-fx="up"><div style="font-size:34px;font-weight:800">{e(d.get("heading", ""))}</div>'
            f'<div style="margin-top:14px">{"".join(rows)}</div></div>{side}</div>')
    return body, specs, ([{"beat": 1, "sel": "#bigc", "z": 1.05}] if big else [])


def _watch(slide: dict, report: dict):
    items = slide["data"].get("watch", [])[:3]
    if not items:
        items = [{"title": "Nothing unusual", "text": "Every line moved within its usual range.", "bad": False}]
    rows = "".join(f'<div class="card wi" data-beat="{i}" data-fx="left"><div class="ic" style="background:{"var(--badbg)" if x.get("bad") else "var(--goodbg)"};'
                   f'color:{"var(--bad)" if x.get("bad") else "var(--good)"}">{"!" if x.get("bad") else "✓"}</div><div><b>{e(x["title"])}</b><span>{e(x.get("text", ""))}</span></div></div>'
                   for i, x in enumerate(items))
    return f'<div class="watch">{rows}</div>', [None if i == 0 else _cue(x["title"]) for i, x in enumerate(items)], []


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


def _mix(voice: list[tuple[float, np.ndarray]], total: float) -> np.ndarray:
    n = int(SR * total) + SR
    v = np.zeros(n, dtype=np.float32)
    for t0, a in voice:
        i = int(t0 * SR)
        v[i:i + len(a)] += a[: max(0, n - i)]
    # duck the bed under the voice (smoothed envelope)
    env = np.convolve((np.abs(v) > 0.01).astype(np.float32), np.ones(int(0.25 * SR)) / int(0.25 * SR), mode="same")
    bed = _bed(n / SR)[:n] * (0.55 - 0.32 * np.clip(env * 3, 0, 1))
    out = v * 1.0 + bed
    fade = int(1.5 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out / max(1.0, float(np.max(np.abs(out))) / 0.95)


def _slide_voice(sentences: list[str], work: Path, name: str, voice: str | None):
    """Kokoro reads the whole slide at once: (audio at SR, [(start, end)] per sentence) or None."""
    got = tts.synth_slide(sentences, voice)
    if not got:
        return None
    audio, spans = got
    raw = tts._write_pcm(audio, work / f"{name}.wav")
    out = work / f"{name}_44k.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(out)], check=True)
    return _read_wav(out), spans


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


def _caption_chunks(sent: str, tt: float, d: float, caps: list[dict]) -> list[float]:
    """Split a sentence into caption chunks over [tt, tt + d], word times by length. Returns every word's start."""
    starts: list[float] = []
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
        starts += wt
        ct += cd
    return starts


def _find(phrases: list[str], sents: list[str], lo: int) -> tuple[int, int] | None:
    """(sentence, word) where the narration first says any of ``phrases``, from sentence ``lo`` on."""
    for si in range(lo, len(sents)):
        low, best = sents[si].lower(), None
        for ph in phrases:
            pat = r"(?<!\w)" + re.escape(ph.lower().strip()) + (r"(?!\w)" if ph.strip()[-1:].isalnum() else "")
            m = re.search(pat, low)
            if m and (best is None or m.start() < best):
                best = m.start()
        if best is not None:
            pre = sents[si][:best]
            return si, max(0, len(pre.split()) - (1 if pre and not pre[-1].isspace() else 0))
    return None


def _resolve_beats(specs: list, sents: list[str], times: list, words: list[list[float]], b0: float, lo: int):
    """Time every beat of a scene. Beat 0 is when the scene's content appears. A beat with a cue fires on the
    word that names it, so a figure or a row shows up (or lights up) exactly as the narrator says it. A reveal
    with no match comes in with the next sentence; an optional beat with no match is None (hidden or skipped)."""
    n = len(specs)
    at: list[float | None] = [None] * n
    sent_of: dict[int, int] = {}
    at[0] = b0
    for k in range(1, n):
        sp = specs[k]
        hit = _find(sp["cue"], sents, lo) if sp and sp["cue"] else None
        if hit:
            si, wi = hit
            ws = words[si] if si < len(words) else []
            at[k] = max(b0 + 0.05, ws[min(wi, len(ws) - 1)] if ws else times[si][0])
            sent_of[k] = si
    # a reveal nobody names comes in with the sentence after the previous beat's sentence
    last = lo
    for k in range(1, n):
        if k in sent_of:
            last = sent_of[k]
        elif not (specs[k] and specs[k]["opt"]):
            last = min(last + 1, len(times) - 1) if times else last
            at[k] = max(b0 + 0.05, times[last][0] if times else b0)
    holds = [0.0] * n
    spots = sorted((at[k], k) for k in range(n) if specs[k] and specs[k]["opt"] and at[k] is not None)
    for idx, (t, k) in enumerate(spots):
        end = times[sent_of[k]][1] if k in sent_of else t + 2
        h = min(3.6, max(1.2, end - t + 0.35))
        nxt = [t2 for t2, _ in spots[idx + 1:] if t2 > t + 0.05]
        if nxt:
            h = min(h, max(0.7, nxt[0] - t + 0.05))
        holds[k] = round(h, 3)
    return [None if x is None else round(x, 3) for x in at], holds


# ---------------------------------------------------------------- build
def _voice_track(voice: list, total: float) -> np.ndarray:
    """The narration alone (no music), on the video's own timeline."""
    n = int(SR * total) + SR
    v = np.zeros(n, dtype=np.float32)
    for t0, a in voice:
        i = int(t0 * SR)
        v[i:i + len(a)] += a[: max(0, n - i)]
    return v


BADGE = 236  # px on the 1920x1080 frame
BADGE_AT = (40, H - 24 - BADGE)


def _talking_clip(photo: Path, voice: list, total: float, caps: list, out: Path, progress=None) -> bool:
    """Animate the presenter's photo to the narration (MuseTalk lip-sync, blinks, brows). False if that isn't possible here:
    no model weights yet (python -m cfo_agent avatar-setup) or CFO_PRESENTER=still."""
    from cfo_agent.video import talkinghead
    if os.environ.get("CFO_PRESENTER", "talking") == "still" or not talkinghead.available():
        return False
    try:
        v = _voice_track(voice, total)
        emph = [c["w"][i] for c in caps for i, w in enumerate(c["text"].split()) if NUM.search(w) or w.strip(".,").lower() in ("but", "not", "twist", "however")]
        step = (lambda f: progress(0.52 + 0.08 * f, f"Animating the presenter {int(f * 100)}%")) if progress else None
        talkinghead.render_clip(photo, v, SR, total, out / "narrator_talk.mp4", emphasis=emph, size=2 * BADGE, progress=step)
        _badge_art(out)
        return True
    except Exception as ex:  # keep the video; fall back to the still badge
        print(f"presenter animation skipped: {ex}")
        return False


def _badge_art(out: Path) -> None:
    """Round mask for the clip, and the ring (white rim, blue line, soft shadow) laid over its edge."""
    from PIL import Image, ImageDraw, ImageFilter
    k, S = 4, BADGE
    mask = Image.new("L", (S * k, S * k), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, S * k - 1, S * k - 1), fill=255)
    mask.resize((S, S), Image.LANCZOS).save(out / "badge_mask.png")
    pad = 26
    ring = Image.new("RGBA", ((S + 2 * pad) * k, (S + 2 * pad) * k), (0, 0, 0, 0))
    sh = Image.new("RGBA", ring.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((pad * k, (pad + 8) * k, (pad + S) * k, (pad + 8 + S) * k), fill=(67, 97, 238, 70))
    ring.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9 * k)))
    d = ImageDraw.Draw(ring)
    box = (pad * k, pad * k, (pad + S) * k - 1, (pad + S) * k - 1)
    d.ellipse(box, outline=(255, 255, 255, 255), width=8 * k)            # white rim
    d.ellipse(tuple(x + (-3 * k if i < 2 else 3 * k) for i, x in enumerate(box)), outline=(67, 97, 238, 255), width=3 * k)  # blue line outside it
    # cut the centre so the clip shows through; keep the shadow only outside the badge
    hole = Image.new("L", ring.size, 255)
    ImageDraw.Draw(hole).ellipse((pad * k + 8 * k, pad * k + 8 * k, (pad + S) * k - 8 * k, (pad + S) * k - 8 * k), fill=0)
    ring.putalpha(Image.composite(ring.getchannel("A"), Image.new("L", ring.size, 0), hole))
    ring.resize((S + 2 * pad, S + 2 * pad), Image.LANCZOS).save(out / "badge_ring.png")


def build_project(report: dict, out: Path, provider: str | None = None, progress=None) -> dict:
    """Write the HyperFrames project (index.html, assets, mix.wav). Returns the timing plan."""
    out.mkdir(parents=True, exist_ok=True)
    work = out / "_tts"
    work.mkdir(exist_ok=True)
    provider = provider or tts.pick_provider()
    slides = report["slides"]
    total_s = sum(len(s["narration"]) for s in slides)
    t, done = LEAD, 0
    scenes, caps, voice, cues = [], [], [], []
    trs = ["whip", "zoom", "whip", "up"]
    chapter_no = 0
    for i, s in enumerate(slides):
        start = t if i == 0 else t - OVERLAP
        sting = bool(s.get("chapter"))
        kind = s.get("kind")
        first = start + (0.65 if sting else 0.35)
        times, tt = [], first
        got = _slide_voice(s["narration"], work, f"s{i:02d}", report.get("voice")) if provider == "kokoro" else None
        if got:  # one natural read of the whole slide; each sentence placed by the model's own timings
            a, spans = got
            off = first - spans[0][0]
            if off < 0:
                a, off = a[int(-off * SR):], 0.0
            voice.append((off, a))
            times = [(off + a0, off + b0) for a0, b0 in spans]
            done += len(spans)
            if progress:
                progress(0.05 + 0.4 * done / max(1, total_s), f"Recording the voice: chapter {i + 1} of {len(slides)}")
        else:
            for j, sent in enumerate(s["narration"]):
                done += 1
                if progress:
                    progress(0.05 + 0.4 * done / max(1, total_s), f"Recording the voice: chapter {i + 1} of {len(slides)}")
                a = _voice(sent, work, f"s{i:02d}_{j:02d}", provider, report.get("voice"))
                d = max(0.6, len(a) / SR)
                voice.append((tt, a))
                times.append((tt, tt + d))
                tt += d + (GAP + 0.14 if sent.rstrip().endswith("?") else GAP)  # a beat longer after a question
        words = []
        for (t0, t1), sent in zip(times, s["narration"]):
            cues.append((t0, t1, sent))
            words.append(_caption_chunks(sent, t0, max(0.6, t1 - t0), caps))
        tt = (times[-1][1] if times else first) + GAP
        intro = (times[0][1] + 0.35) if sting and times else start + 0.3
        end = tt - GAP + TAIL
        if kind == "card" or kind not in BUILDERS:
            body, specs, punch = _card(s, report)
        else:
            chapter_no += 1
            body, specs, punch = BUILDERS[kind](s, report)
        # beats: the content appears after the chapter card (or with the first sentence); every other beat is
        # cued to the word in the narration that names it
        b0 = intro + 0.1 if sting else (times[0][0] if times else intro)
        beats, holds = _resolve_beats(specs, s["narration"], times, words, b0, 1 if sting else 0)
        pl = [{"sel": p["sel"], "z": p.get("z", 1.15), "t": round(beats[p["beat"]] + p.get("dt", 0.7), 3)}
              for p in punch if p["beat"] < len(beats) and beats[p["beat"]] is not None]
        body = fmt.trim0(body)
        chip = _chip(s, chapter_no if sting else None)
        scenes.append({"id": f"sc{i}", "start": round(start, 3), "end": round(end, 3), "intro": round(intro, 3), "kind": kind,
                       "tr": trs[i % len(trs)] if i else "zoom", "beats": beats, "holds": holds, "punch": pl,
                       "html": (f'<div class="inner"><div class="streak"></div><div class="drift" style="position:absolute;inset:0">'
                                f'{chip}<div class="cam">{body}</div></div>' + (_sting(s) if sting else "") + "</div>")})
        t = end
    total = round(t + 0.6, 3)
    scenes[-1]["end"] = total  # hold the last scene to the final frame
    for k, sc in enumerate(scenes):
        sc["exit"] = scenes[k + 1]["start"] if k + 1 < len(scenes) else None
    if progress:
        progress(0.5, "Mixing voice and music")
    _write_wav(_mix(voice, total), out / "mix.wav")
    for f in ASSETS.iterdir():
        if not f.name.startswith("narrator"):  # the presenter photo is processed below, not copied raw
            shutil.copy(f, out / f.name)
    photo = narrator_image()
    talk = False
    for stale in ("narrator.jpg", "narrator_talk.mp4", "badge_mask.png", "badge_ring.png"):
        (out / stale).unlink(missing_ok=True)
    if photo:
        _badge(photo, out / "narrator.jpg")  # the still badge, used when the animated one can't be made
        if progress:
            progress(0.52, "Animating the presenter")
        talk = _talking_clip(photo, voice, total, caps, out, progress)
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
<div id="root" class="{'hi' if report.get('lang') == 'hi' else ''}{' has-av' if photo else ''}" data-composition-id="cfo" data-start="0" data-width="{W}" data-height="{H}" data-duration="{total}" data-fps="{FPS}">
<section id="bg" class="clip" data-start="0" data-duration="{total}" data-track-index="0">{_background(total)}</section>
{scene_html}
<section id="hud" class="clip" data-start="0" data-duration="{total}" data-track-index="5"><div class="prog"><i id="prog-i"></i></div>
<div class="brand"><b>CT</b><div>{e(report['entity'].replace(' Pty Ltd', ''))}<small>{e(report['period_display'].split(' (')[0])} vs {e(report['compare_display'].split(' (')[0])}</small></div></div></section>
<section id="caps" class="clip" data-start="0" data-duration="{total}" data-track-index="6">{cap_html}</section>
{'<section id="avatar" class="clip" data-start="0" data-duration="' + str(total) + '" data-track-index="8"><div class="av"><i class="ring"></i><img src="narrator.jpg" alt=""></div></section>' if photo and not talk else ''}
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
    talk = project / "narrator_talk.mp4"
    if talk.exists() and (project / "badge_mask.png").exists():
        x, y = BADGE_AT
        pad = 26
        fc = (f"[2:v]scale={BADGE}:{BADGE},format=rgba[t];[3:v]format=gray[m];[t][m]alphamerge[a];"
              f"[0:v][a]overlay={x}:{y}:shortest=1[v1];[v1][4:v]overlay={x - pad}:{y - pad}:shortest=1[v]")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(project / "mix.wav"),
                        "-i", str(talk), "-loop", "1", "-i", str(project / "badge_mask.png"), "-loop", "1", "-i", str(project / "badge_ring.png"),
                        "-filter_complex", fc, "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "17", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", str(mp4)], check=True)
    else:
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
