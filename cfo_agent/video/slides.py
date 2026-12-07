"""Draw the story slides with matplotlib, in the light style of the CFO dashboard (page 4).

Every slide is drawn as a function of ``t`` (0 to 1). ``render.py`` saves a short run of frames for the
intro animation, then holds the last frame (t = 1) while the narration plays.

Two families of slides:
- content slides (kpis, pnl, lines, receivables, customers, focus, watch): open with a chapter title card
  ("CHAPTER 3 · Where the money went · So what did you spend it on?"), then the page-4 view builds up:
  bars grow, numbers count up, rows slide in.
- story cards (kind "card": hook, twist, recap, cta, message, custom_hook): big kinetic text, words appearing
  one by one with one highlighted figure.
Captions are burnt in later, in the white band at the bottom (below ``CAPTION_TOP``).

The canvas is one axes in pixel units: x 0..W left to right, y 0..H top to bottom.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle, Wedge  # noqa: E402

from cfo_agent import fmt  # noqa: E402

W, H = 1280, 720
CAPTION_TOP = 618            # px from the top where the caption band starts
FPS = 25
ANIM_FRAMES = 30             # 1.2 s intro animation for a slide without a title card
CHAPTER_FRAMES = 70          # 2.8 s: title card (about 1.1 s) then the content builds
CARD_FRAMES = 45             # 1.8 s of kinetic text on a story card
SPLIT = 0.4                  # share of a chapter's intro spent on its title card

# Same light palette as the web app (web/index.html :root): neutral off-white, white cards, one blue accent.
BG, CARD, LINE = "#f6f7f9", "#ffffff", "#e7e8ec"
TINT, INK, MUTED, FAINT = "#eef1ff", "#16181d", "#6b7180", "#f0f1f4"
BLUE, BLUE_L, TEAL, GREEN, RED, ORANGE = "#4361ee", "#c9d2fd", "#8b7cf6", "#0e9f6e", "#e5484d", "#f28a5b"
GREY, DIM = "#b4bac6", "#9aa0ad"
AR_COLORS = ["#4361ee", "#8ea2ff", "#fbbf77", "#f28a5b", "#e5484d"]
TONE = {"blue": BLUE, "orange": ORANGE, "green": GREEN, "teal": TEAL, "red": RED}
COST = {"cost_of_sales", "operating_expenses"}

plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": INK})


# ---------------------------------------------------------------- easing helpers
def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def k(t: float, delay: float = 0.0, dur: float = 0.55) -> float:
    """Local progress of one element that starts at ``delay`` and lasts ``dur`` (in units of t)."""
    dur = max(0.05, min(dur, 1.0 - delay))  # every element finishes by t = 1, so the held frame is complete
    return ease((t - delay) / dur)


def frames_for(slide: dict) -> int:
    if slide.get("kind") == "card":
        return CARD_FRAMES
    return CHAPTER_FRAMES if slide.get("chapter") else ANIM_FRAMES


# ---------------------------------------------------------------- drawing primitives
_WIDTH_CACHE: dict[tuple, float] = {}


class Canvas:
    def __init__(self):
        self.fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(H, 0)
        self.ax.axis("off")
        self.fig.patch.set_facecolor(BG)
        self._r = None

    def rect(self, x, y, w, h, color, r=0, alpha=1.0, edge=None, z=1):
        if w <= 0 or h <= 0 or alpha <= 0:
            return
        if r:
            r = min(r, w / 2, h / 2)
            p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", facecolor=color,
                               edgecolor=edge or "none", lw=1 if edge else 0, alpha=alpha, zorder=z, mutation_aspect=1)
        else:
            p = Rectangle((x, y), w, h, facecolor=color, edgecolor=edge or "none", lw=1 if edge else 0, alpha=alpha, zorder=z)
        self.ax.add_patch(p)

    def text(self, x, y, s, size=13, color=INK, weight="normal", ha="left", va="baseline", alpha=1.0, z=5, style="normal"):
        if alpha <= 0.01:
            return
        self.ax.text(x, y, s, fontsize=size, color=color, weight=weight, ha=ha, va=va, alpha=min(1.0, alpha), zorder=z,
                     fontstyle=style)

    def width(self, s: str, size: float, weight: str = "normal") -> float:
        key = (s, size, weight)
        if key not in _WIDTH_CACHE:
            if self._r is None:
                self._r = self.fig.canvas.get_renderer()
            t = self.ax.text(0, 0, s, fontsize=size, weight=weight)
            _WIDTH_CACHE[key] = t.get_window_extent(self._r).width
            t.remove()
        return _WIDTH_CACHE[key]

    def words(self, cx, y, parts: list[tuple[str, str]], size: float, t: float, delay=0.0, per=0.08,
              weight="bold", z=6):
        """Kinetic line: words rise and fade in one by one. parts = [(text, colour), ...]; centred on cx."""
        tokens = [(w, col) for txt, col in parts for w in txt.split()]
        sp = self.width("a a", size, weight) - 2 * self.width("a", size, weight)
        widths = [self.width(w, size, weight) for w, _ in tokens]
        x = cx - (sum(widths) + sp * (len(tokens) - 1)) / 2
        for i, ((w, col), wd) in enumerate(zip(tokens, widths)):
            e = k(t, delay + per * i, 0.3)
            self.text(x, y + (1 - e) * 18, w, size=size, color=col, weight=weight, alpha=e, z=z)
            x += wd + sp

    def card(self, x, y, w, h, alpha=1.0):
        self.rect(x, y, w, h, CARD, r=12, alpha=alpha, edge=LINE)

    def save(self, path: Path):
        self.fig.savefig(path, dpi=100, facecolor=BG)
        plt.close(self.fig)


def _cust(name: str) -> str:
    """'Brightwater Holdings (C)' -> 'Brightwater Holdings · Company C' for group views."""
    if name.endswith(")") and " (" in name:
        base, co = name.rsplit(" (", 1)
        return f"{base} · Company {co[:-1]}"
    return name


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def _nice(v: float) -> float:
    """Round an axis maximum up to a 1-2-2.5-5 step so tick labels are clean."""
    if v <= 0:
        return 1.0
    mag = 10 ** len(str(int(v))) / 10
    for step in (1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10):  # each splits cleanly into 4 ticks
        if v <= step * mag:
            return step * mag
    return 10 * mag


def _short(v: float) -> str:
    return "$0" if v == 0 else f"${v / 1e6:.1f}M" if abs(v) >= 1e6 else f"${v / 1e3:.0f}K" if abs(v) >= 1e3 else f"${v:.0f}"


def _arrow(delta: float, cost: bool = False) -> tuple[str, str]:
    """Arrow and colour: up/down, green when the change is good for the business."""
    if abs(delta) < 1e-9:
        return "■", MUTED
    good = delta < 0 if cost else delta > 0
    return ("▲" if delta > 0 else "▼"), (GREEN if good else RED)


def _change(m: dict) -> str:
    if m.get("unit") == "pp":
        return f"{abs(m['delta']):.1f} pts"
    return f"{abs(m['pct']):.1f}%" if m.get("pct") is not None else fmt.money(abs(m["delta"]))


def _vs(report: dict) -> str:
    return "last year" if report["basis"] == "yoy" else "previous"


def _progress(c: Canvas, idx: int, total: int, y: float, light: bool = True, z: int = 7):
    seg = (W - 72) / max(1, total)
    for i in range(total):
        col = BLUE if i < idx else "#dfe2ea"
        c.rect(36 + i * seg, y, seg - 4, 4, col, r=2, z=z)


def _band(c: Canvas):
    c.rect(0, CAPTION_TOP, W, H - CAPTION_TOP, CARD, z=30)
    c.rect(0, CAPTION_TOP, W, 1.5, LINE, z=30)


def _chrome(c: Canvas, report: dict, title: str, idx: int, total: int):
    c.rect(0, 0, W, 64, CARD, z=0)
    c.rect(0, 64, W, 1.5, LINE, z=0)
    c.rect(36, 22, 6, 24, BLUE, r=3, z=1)
    c.text(52, 41, _clip(title, 60), size=21, color=INK, weight="bold")
    c.text(W - 36, 30, report["entity"], size=11.5, color=INK, ha="right", weight="bold")
    c.text(W - 36, 48, f"{report['period_display']} vs {report['compare_display']}", size=10.5, color=MUTED, ha="right")
    _progress(c, idx, total, 74)
    _band(c)


def _title_card(c: Canvas, report: dict, slide: dict, idx: int, total: int, t: float, alpha: float = 1.0):
    """Chapter opener: navy card with kicker, big title and the chapter's question."""
    ch = slide["chapter"]
    c.rect(0, 0, W, CAPTION_TOP, TINT, alpha=alpha, z=20)
    kick = f"POINT {ch['n']} OF {ch['of']}" if ch.get("point") else f"CHAPTER {ch['n']}"
    e1, e2 = k(t, 0.0, 0.35), k(t, 0.12, 0.4)
    c.text(W / 2, 230 + (1 - e1) * 14, kick, size=15, color=BLUE, weight="bold", ha="center", alpha=e1 * alpha, z=21)
    lines = textwrap.wrap(ch["title"], 30)[:2]
    for j, ln in enumerate(lines):
        c.text(W / 2, 300 + j * 62 + (1 - e2) * 22, ln, size=44, color=INK, weight="bold", ha="center",
               alpha=e2 * alpha, z=21)
    q = "" if ch.get("point") else ch.get("q", "")
    if q:
        e3 = k(t, 0.35, 0.4)
        c.text(W / 2, 300 + len(lines) * 62 + 24, q, size=21, color=MUTED, ha="center", alpha=e3 * alpha, z=21,
               style="italic")
    if alpha > 0.5:
        c.text(36, 40, report["entity"], size=11.5, color=MUTED, weight="bold", z=21)
        _progress(c, idx, total, 74, z=21)


# ---------------------------------------------------------------- content slides (page 4)
def _kpis(c: Canvas, report: dict, d: dict, t: float):
    m, ar = d["metrics"], d["receivables"]
    cards = [("Revenue", "revenue", None, None),
             ("Gross profit", "gross_profit", f"{m['gross_margin']['current']:.1f}% margin", m["gross_margin"]),
             ("Operating expenses", "operating_expenses", None, None),
             ("Net profit", "net_profit", f"{m['net_margin']['current']:.1f}% margin", m["net_margin"]),
             ("Total receivables", None, None, None)]
    cw, gap, y0 = 228, 15, 100
    for i, (label, key, sub, margin) in enumerate(cards):
        e = k(t, 0.08 * i)
        x, y = 36 + i * (cw + gap), y0 + (1 - e) * 24
        c.card(x, y, cw, 168, alpha=e)
        c.text(x + 18, y + 32, label, size=11.5, color=MUTED, alpha=e)
        if key:
            mm = m[key]
            c.text(x + 18, y + 78, fmt.money(mm["current"] * k(t, 0.08 * i, 0.8)), size=25, weight="bold", alpha=e)
            arrow, col = _arrow(mm["delta"], key in COST)
            c.text(x + 18, y + 108, f"{arrow} {_change(mm)} vs {_vs(report)}", size=11.5, color=col, weight="bold", alpha=e)
            if sub:
                a2, c2 = _arrow(margin["delta"])
                c.text(x + 18, y + 134, f"{sub} · {a2} {abs(margin['delta']):.1f} pts", size=11, color=c2, alpha=e)
        else:
            c.text(x + 18, y + 78, fmt.money(ar["total"] * k(t, 0.08 * i, 0.8)), size=25, weight="bold", alpha=e)
            c.text(x + 18, y + 108, f"{fmt.money(ar['overdue'])} overdue", size=11.5, color=RED, weight="bold", alpha=e)
            if ar.get("dso"):
                c.text(x + 18, y + 134, f"DSO {ar['dso']:.0f} days", size=11, color=MUTED, alpha=e)

    e = k(t, 0.3, 0.7)
    c.card(36, 292, W - 72, 304, alpha=min(1, e * 1.5))
    c.text(60, 332, "Out of every $100 a client paid", size=15, weight="bold")
    rev = m["revenue"]["current"] or 1
    colors = [TEAL, GREY, "#cbd5e1", GREEN]
    x, bw = 60, W - 120
    for i, part in enumerate(d["split"]):
        w = max(0.0, part["value"]) / rev * bw * e
        c.rect(x, 356, w, 64, colors[i], r=6 if i in (0, 3) else 0)
        x += w
    for i, part in enumerate(d["split"]):
        lx = 60 + i * 290
        c.rect(lx, 456, 14, 14, colors[i], r=3)
        share = 100 * part["value"] / rev
        c.text(lx + 24, 468, part["name"], size=12, color=MUTED)
        c.text(lx + 24, 510, f"${share * e:.0f}", size=26, weight="bold", color=GREEN if i == 3 else INK)
        c.text(lx + 24, 540, fmt.money(part["value"]), size=11.5, color=MUTED)


def _pnl(c: Canvas, report: dict, d: dict, t: float):
    """P&L summary in chart view: grouped monthly bars (income, operating expenses, net profit)."""
    months = d["months"]
    c.card(36, 92, W - 72, 516)
    c.text(60, 130, "Profit and loss summary", size=16, weight="bold")
    c.text(60, 152, "Accrual basis · AUD · monthly", size=11, color=MUTED)
    lx = W - 60
    for lab, col in reversed((("Income", BLUE), ("Operating expenses", GREY), ("Net profit", GREEN))):
        lx -= c.width(lab, 11.5) + 18
        c.rect(lx, 122, 12, 12, col, r=2)
        c.text(lx + 18, 133, lab, size=11.5, color=MUTED)
        lx -= 22
    top = _nice(max(max(x["revenue"] for x in months), 1) * 1.08)
    low = min(0.0, min(x["net_profit"] for x in months))
    x0, y_base, ch = 110, 512, 310
    scale = ch / (top - low)
    zero = y_base - (0 - low) * scale
    for g in range(5):
        v = low + (top - low) * g / 4
        gy = y_base - (v - low) * scale
        c.rect(x0, gy, W - 60 - x0, 1, FAINT, z=0)
        c.text(x0 - 10, gy + 4, _short(v), size=10, color=MUTED, ha="right")
    n = len(months)
    cw = (W - 72 - x0) / max(1, n)
    bw = min(46, cw * 0.24)
    for i, mo in enumerate(months):
        e = k(t, 0.04 * i, 0.6)
        cx = x0 + cw * i + cw / 2
        for j, (key, col, light) in enumerate((("revenue", BLUE, BLUE_L), ("operating_expenses", GREY, "#e2e5eb"),
                                               ("net_profit", GREEN, "#bfe8d8"))):
            v = mo[key] * scale * e
            bx = cx + (j - 1) * (bw + 5) - bw / 2
            c.rect(bx, zero - max(v, 0), bw, abs(v), col if mo["in_period"] else light, r=4)
            if key == "net_profit" and mo["in_period"] and e > 0.9:
                c.text(bx + bw / 2, zero - max(v, 0) - 8, f"{mo['net_margin']:.0f}%", size=9.5, color=GREEN, ha="center",
                       weight="bold")
        c.text(cx, y_base + 22, mo["label"], size=11, color=INK if mo["in_period"] else MUTED, ha="center")
    years = sorted({m["year"] for m in months})
    c.text(x0 + (W - 72 - x0) / 2, y_base + 44, " / ".join(str(y) for y in years), size=10, color=MUTED, ha="center",
           weight="bold")
    tot = d["totals"]
    e = k(t, 0.5, 0.5)
    c.text(60, 592, f"{d['period_display']} total: income {fmt.money(tot['revenue'])} · operating expenses "
                    f"{fmt.money(tot['operating_expenses'])} · net profit {fmt.money(tot['net_profit'])}  "
                    f"(green labels = net margin)", size=11.5, color=MUTED, alpha=e)


def _lines(c: Canvas, report: dict, d: dict, t: float):
    """Operating expenses or cost of sales by account, as page 4 lists them, plus the biggest change."""
    color = TONE.get(d.get("color"), BLUE)
    items = d["lines"]
    mm = d["metric"]
    c.card(36, 92, 760, 516)
    c.text(60, 130, d["heading"], size=16, weight="bold")
    c.text(60, 152, f"{fmt.money(mm['current'])} · {d['share_of_revenue']:.1f}% of revenue", size=11.5, color=MUTED)
    c.text(650, 152, "% of revenue", size=9.5, color=MUTED, ha="right")
    mx = max((i["current"] for i in items), default=1) or 1
    rows = items[:7]
    for j, it in enumerate(rows):
        e = k(t, 0.05 * j, 0.6)
        y = 196 + j * 56
        c.text(60, y, _clip(it["name"], 30), size=12.5)
        c.text(560, y, fmt.money(it["current"] * e), size=12.5, weight="bold", ha="right")
        c.text(650, y, f"{it['share_of_revenue']:.1f}%", size=10.5, color=MUTED, ha="right")
        arrow, col = _arrow(it["delta"], True)
        c.text(772, y, f"{arrow} {_short(abs(it['delta']))}", size=10.5, color=col, ha="right", weight="bold")
        c.rect(60, y + 10, 712, 9, FAINT, r=4.5)
        c.rect(60, y + 10, 712 * it["current"] / mx * e, 9, color, r=4.5)
    if len(rows) <= 4:  # room for the analogy
        e = k(t, 0.35, 0.5)
        y = 196 + len(rows) * 56 + 30
        c.rect(60, y, 712, 120, TINT, r=10, alpha=e)
        c.text(84, y + 44, "Out of every $100 of revenue", size=12.5, color=MUTED, alpha=e)
        c.text(84, y + 96, f"${d['share_of_revenue'] * e:.0f}", size=40, weight="bold", color=color, alpha=e)
        c.text(84 + c.width(f"${d['share_of_revenue']:.0f}", 40, "bold") + 16, y + 90, "goes on " + d["heading"].lower(),
               size=15, color=INK, alpha=e)

    lead = d.get("lead")
    e = k(t, 0.35, 0.6)
    y = 92 + (1 - e) * 20
    c.card(816, y, 428, 516, alpha=e)
    if lead:
        arrow, col = _arrow(lead["delta"], True)
        c.text(840, y + 40, "Biggest change", size=12, color=MUTED, alpha=e)
        c.text(840, y + 78, _clip(lead["name"], 26), size=19, weight="bold", alpha=e)
        c.text(840, y + 140, f"{arrow} {fmt.money(abs(lead['delta']) * e)}", size=32, color=col, weight="bold", alpha=e)
        if lead.get("pct") is not None:
            c.text(840, y + 172, f"{abs(lead['pct']):.1f}% vs {_vs(report)}", size=12, color=col, alpha=e)
        why = d.get("why") or {}
        yy = y + 232
        if why.get("account") or why.get("company"):
            c.text(840, yy, "Mostly from", size=12, color=MUTED, alpha=e)
            yy += 34
        for key in ("account", "company"):
            it = why.get(key)
            if it:
                c.rect(840, yy - 22, 380, 46, FAINT, r=8, alpha=e)
                c.text(856, yy + 6, _clip(it["name"].replace(" Pty Ltd", ""), 28), size=12.5, alpha=e)
                c.text(1206, yy + 6, fmt.money(it["delta"], True), size=12.5, weight="bold", color=col, ha="right", alpha=e)
                yy += 60
        c.text(840, 586, "Ask the AI assistant why →", size=12, color=BLUE, alpha=e, weight="bold")


def _receivables(c: Canvas, report: dict, d: dict, t: float):
    ar = d["receivables"]
    total = ar["total"] or 1
    c.card(36, 92, W - 72, 200)
    c.text(60, 132, "Aged receivables", size=16, weight="bold")
    c.text(60, 156, f"{fmt.money(ar['total'])} outstanding at the end of {ar['as_of_display']}"
                    + (f" · DSO {ar['dso']:.0f} days" if ar.get("dso") else ""), size=11.5, color=MUTED)
    x, bw, e = 60, W - 120 - 8, k(t, 0.0, 0.8)
    for i, b in enumerate(ar["buckets"]):
        w = b["amount"] / total * bw * e
        c.rect(x, 180, w, 40, AR_COLORS[i], r=6 if i in (0, 4) else 0)
        x += w + 2
    c.text(60, 262, f"{fmt.money(ar['overdue'])} overdue ({100 * ar['overdue'] / total:.0f}%)", size=13, color=RED,
           weight="bold")

    c.card(36, 312, 760, 296)
    for i, b in enumerate(ar["buckets"]):
        e = k(t, 0.15 + 0.07 * i, 0.45)
        y = 358 + i * 52
        c.rect(60, y - 13, 14, 14, AR_COLORS[i], r=3, alpha=e)
        c.text(86, y, b["name"], size=13, alpha=e)
        c.text(640, y, fmt.money(b["amount"]), size=13, weight="bold", ha="right", alpha=e)
        c.text(772, y, f"{b['pct']:.1f}%", size=12, color=MUTED, ha="right", alpha=e)
        if i < 4:
            c.rect(60, y + 18, 712, 1, FAINT, alpha=e)

    e = k(t, 0.3, 0.6)
    c.card(816, 312, 428, 296, alpha=e)
    c.text(840, 350, "Average days to get paid", size=12, color=MUTED, alpha=e)
    if ar.get("dso"):
        c.text(840, 416, f"{ar['dso'] * e:.0f} days", size=40, weight="bold", alpha=e)
        prev = ar.get("previous")
        if prev and prev.get("dso"):
            diff = ar["dso"] - prev["dso"]
            col = RED if diff > 0.5 else GREEN if diff < -0.5 else MUTED
            word = "slower" if diff > 0.5 else "faster" if diff < -0.5 else "about the same"
            c.text(840, 452, f"{prev['dso']:.0f} days in {prev['as_of_display']} · {word}", size=12, color=col, alpha=e)
    top = ar["customers"][:3]
    if top:
        c.text(840, 500, "Owes the most", size=11, color=MUTED, alpha=e)
        for i, cu in enumerate(top):
            name = cu["customer"].rsplit(" (", 1)[0] if report.get("company") else _cust(cu["customer"])
            c.text(840, 528 + i * 24, _clip(name, 34), size=11.5, alpha=e)
            c.text(1220, 528 + i * 24, fmt.money(cu["balance"]), size=11.5, weight="bold", ha="right", alpha=e)


def _customers(c: Canvas, report: dict, d: dict, t: float):
    top = d["top"]
    items = top["items"]
    c.card(36, 92, 800, 516)
    c.text(60, 130, "Top customers by revenue", size=16, weight="bold")
    c.text(60, 152, f"top 5 = {top['top_share']:.1f}% of revenue", size=11.5, color=MUTED)
    mx = max((i["revenue"] for i in items), default=1) or 1
    for j, it in enumerate(items):
        e = k(t, 0.07 * j, 0.55)
        y = 204 + j * 80
        c.rect(60, y - 22, 34, 34, FAINT, r=17)
        c.text(77, y + 1, str(j + 1), size=13, weight="bold", ha="center", color=BLUE)
        c.text(110, y - 4, _clip(_cust(it["name"]), 46), size=13, weight="bold")
        c.text(110, y + 16, f"{it['share']:.1f}% of revenue · {fmt.money(it['open_balance'])} open", size=10.5, color=MUTED)
        c.text(812, y + 1, fmt.money(it["revenue"] * e), size=14, weight="bold", ha="right")
        c.rect(110, y + 26, 702, 6, FAINT, r=3)
        c.rect(110, y + 26, 702 * it["revenue"] / mx * e, 6, BLUE, r=3)

    e = k(t, 0.25, 0.75)
    c.card(856, 92, 388, 516)
    c.text(880, 130, "Share of revenue", size=16, weight="bold")
    cx, cy, r = 1050, 330, 120
    c.ax.add_patch(Wedge((cx, cy), r, 0, 360, width=34, facecolor=FAINT, zorder=2))
    share = top["top_share"]
    if share * e > 0.2:  # y runs downwards here, so angles increase clockwise from 270 (= 12 o'clock)
        c.ax.add_patch(Wedge((cx, cy), r, 270, 270 + 3.6 * share * e, width=34, facecolor=BLUE, zorder=3))
    c.text(cx, cy + 4, f"{share * e:.0f}%", size=30, weight="bold", ha="center", va="center")
    c.text(cx, cy + 40, "top five", size=11, color=MUTED, ha="center")
    c.text(880, 520, f"{top['customers']} customers in total", size=12, color=MUTED)
    lost = d.get("lost_customer_revenue", 0)
    if lost:
        c.text(880, 548, f"{fmt.money(lost)} lost from customers who left", size=11.5, color=RED)


def _focus(c: Canvas, report: dict, d: dict, t: float):
    """One topic from a user's point: the lines behind it on the left, the change and key facts on the right."""
    items = d["items"]
    c.card(36, 92, 760, 516)
    c.text(60, 130, _clip(d["heading"], 52), size=16, weight="bold")
    c.text(640, 158, "this period", size=9.5, color=MUTED, ha="right")
    c.text(772, 158, "change", size=9.5, color=MUTED, ha="right")
    mx = max((abs(i["delta"]) for i in items), default=1) or 1
    for j, it in enumerate(items[:6]):
        e = k(t, 0.06 * j, 0.55)
        y = 196 + j * 66
        arrow, col = _arrow(it["delta"], d.get("cost", False))
        name = _clip(_cust(it["name"]), 38)
        c.text(60, y, name, size=12.5)
        if it.get("tag"):
            nx = 60 + c.width(name, 12.5) + 10
            tw = c.width(it["tag"], 9.5, "bold") + 14
            c.rect(nx, y - 15, tw, 19, "#e3f6ee" if it["tag"] == "new" else "#fdeaea", r=9)
            c.text(nx + 7, y - 1, it["tag"], size=9.5, weight="bold", color=GREEN if it["tag"] == "new" else RED)
        c.text(640, y, fmt.money(it["current"]), size=12, color=MUTED, ha="right")
        c.text(772, y, f"{arrow} {fmt.money(abs(it['delta']) * e)}", size=12.5, weight="bold", color=col, ha="right")
        c.rect(60, y + 12, 712, 9, FAINT, r=4.5)
        c.rect(60, y + 12, 712 * abs(it["delta"]) / mx * e, 9, col, r=4.5, alpha=0.85)
    big = d["big"]
    e = k(t, 0.3, 0.6)
    y = 92 + (1 - e) * 20
    c.card(816, y, 428, 516, alpha=e)
    arrow, col = _arrow(big["value"], big.get("cost", False))
    c.text(840, y + 44, _clip(big["label"], 34), size=13, color=MUTED, alpha=e)
    c.text(840, y + 116, f"{arrow} {fmt.money(abs(big['value']) * e)}", size=36, color=col, weight="bold", alpha=e)
    if big.get("pct") is not None:
        c.text(840, y + 150, f"{abs(big['pct']):.1f}% vs {_vs(report)}", size=13, color=col, alpha=e)
    for j, (lab, val) in enumerate(d.get("facts", [])[:3]):
        yy = y + 216 + j * 70
        c.rect(840, yy - 26, 380, 56, FAINT, r=8, alpha=e)
        c.text(856, yy + 6, lab, size=12, color=MUTED, alpha=e)
        c.text(1206, yy + 6, _clip(str(val), 22), size=13.5, weight="bold", ha="right", alpha=e)
    c.text(840, 586, "Checked against the accounts", size=11.5, color=BLUE, alpha=e, weight="bold")


def _watch(c: Canvas, report: dict, d: dict, t: float):
    items = d["watch"] or [{"title": "Nothing unusual", "text": "Movements are in line with previous years.", "bad": False}]
    c.text(36, 126, "What needs attention", size=16, weight="bold")
    for i, w in enumerate(items[:3]):
        e = k(t, 0.1 * i, 0.5)
        y = 146 + i * 146 + (1 - e) * 18
        c.card(36, y, W - 72, 128, alpha=e)
        col = RED if w.get("bad") else GREEN if w.get("bad") is False else BLUE
        c.rect(36, y + 14, 5, 100, col, r=2, alpha=e)
        c.text(62, y + 50, _clip(w["title"], 60), size=17, weight="bold", alpha=e)
        c.text(62, y + 86, _clip(w["text"], 110), size=12.5, color=MUTED, alpha=e)


# ---------------------------------------------------------------- story cards
def _card_bg(c: Canvas, report: dict, idx: int, total: int, kicker: str, t: float, color=BLUE):
    c.rect(0, 0, W, 6, color, z=1)
    e = k(t, 0, 0.3)
    c.text(W / 2, 120, kicker, size=14, color=color, weight="bold", ha="center", alpha=e)
    c.text(36, 44, report["entity"], size=11, color=MUTED, weight="bold")
    _progress(c, idx, total, 594)


def _parts(text: str, tone: str) -> list[tuple[str, str]]:
    """'Revenue +14.7%' -> the label in ink, the figure (last word) in the tone colour."""
    *head, last = text.split()
    return ([(" ".join(head), INK)] if head else []) + [(last, TONE.get(tone, BLUE))]


def _figure(text: str) -> float:
    try:
        return abs(float(text.split()[-1].strip("+-%")))
    except ValueError:
        return 0.0


def _card(c: Canvas, report: dict, slide: dict, idx: int, total: int, t: float):
    d = slide["data"]
    st = d["style"]
    if st == "hook":
        _card_bg(c, report, idx, total, d["kicker"], t)
        for j, (txt, tone) in enumerate(d["lines"]):
            c.words(W / 2, 250 + j * 96, _parts(txt, tone), 62, t, delay=0.05 + 0.25 * j, per=0.07)
        e = k(t, 0.62, 0.35)
        c.text(W / 2, 480 + (1 - e) * 12, d["q"], size=30, color=BLUE, ha="center", alpha=e, style="italic", weight="bold")
    elif st == "twist":
        _card_bg(c, report, idx, total, d["kicker"], t, ORANGE)
        mx = max(_figure(x) for x, _ in d["lines"]) or 1
        for j, (txt, tone) in enumerate(d["lines"]):
            e = k(t, 0.08 + 0.2 * j, 0.45)
            x = 140 + j * 560
            *label, fig = txt.split()
            c.text(x, 210, " ".join(label), size=22, color=MUTED, alpha=e)
            c.text(x, 300 + (1 - e) * 16, fig, size=72, color=TONE.get(tone, BLUE), weight="bold", alpha=e)
            c.rect(x, 336, 440, 16, FAINT, r=8)
            c.rect(x, 336, 440 * _figure(txt) / mx * k(t, 0.25 + 0.2 * j, 0.5), 16, TONE.get(tone, BLUE), r=8)
        if len(d["lines"]) == 2:
            c.text(W / 2 - 6, 290, "vs", size=26, color=MUTED, ha="center", alpha=k(t, 0.3, 0.3))
        e = k(t, 0.6, 0.35)
        c.text(W / 2, 430 + (1 - e) * 10, d["sub"], size=30, weight="bold", ha="center", alpha=e)
        for j, f in enumerate(d.get("flags", [])[:2]):
            ee = k(t, 0.7 + 0.1 * j, 0.25)
            txt = f"{f['group']} {f['pct']:+.1f}% · usually {f['typical_pct']:+.1f}%"
            wd = c.width(txt, 13, "bold") + 36
            c.rect(W / 2 - wd / 2, 470 + j * 46, wd, 36, "#fff5e8", r=18, alpha=ee, edge="#fbd9a8")
            c.text(W / 2, 494 + j * 46, txt, size=13, weight="bold", color=ORANGE, ha="center", alpha=ee)
    elif st == "recap":
        _card_bg(c, report, idx, total, d["kicker"], t, GREEN)
        c.words(W / 2, 190, [("Three things to", INK), ("remember", BLUE)], 40, t, per=0.05)
        for j, item in enumerate(d["items"]):
            e = k(t, 0.25 + 0.18 * j, 0.35)
            y = 236 + j * 110 + (1 - e) * 14
            c.rect(90, y, W - 180, 88, CARD, r=14, alpha=e, edge=LINE)
            c.ax.add_patch(Circle((140, y + 44), 24, facecolor=BLUE, alpha=e, zorder=6))
            c.text(140, y + 52, str(j + 1), size=20, weight="bold", color="white", ha="center", alpha=e, z=7)
            c.text(184, y + 54, _clip(item, 76), size=19, weight="bold", alpha=e)
    elif st == "cta":
        _card_bg(c, report, idx, total, d["kicker"], t)
        c.words(W / 2, 190, [("Ask why.", INK), ("Add the reason.", BLUE)], 44, t, per=0.06)
        e = k(t, 0.3, 0.4)
        c.rect(120, 236, 620, 330, TINT, r=16, alpha=e, edge=BLUE_L)
        c.text(150, 280, "Ask the AI assistant, below this video", size=16, weight="bold", color=BLUE, alpha=e)
        for j, q in enumerate(d.get("followups", [])[:4]):
            ee = k(t, 0.4 + 0.08 * j, 0.3)
            y = 302 + j * 62
            c.rect(150, y, 560, 48, CARD, r=24, alpha=ee, edge=BLUE_L)
            c.text(174, y + 31, _clip(q, 46), size=13.5, alpha=ee)
            c.text(690, y + 31, "→", size=15, color=BLUE, ha="right", alpha=ee)
        e2 = k(t, 0.5, 0.4)
        c.rect(770, 236, 390, 330, CARD, r=16, alpha=e2, edge=LINE)
        c.text(800, 280, "Know the business reason?", size=16, weight="bold", alpha=e2)
        for j, ln in enumerate(textwrap.wrap("Add it in one click. Next month's video will explain the why, "
                                             "not just the what.", 34)):
            c.text(800, 320 + j * 26, ln, size=13, color=MUTED, alpha=e2)
        c.rect(800, 470, 220, 50, BLUE, r=25, alpha=e2)
        c.text(910, 502, "+ Add reason", size=15, weight="bold", color="white", ha="center", alpha=e2)
    elif st == "message":
        _card_bg(c, report, idx, total, d["kicker"] + " · A MESSAGE FROM YOU", t)
        c.text(W / 2, 250, "“", size=110, color=BLUE_L, ha="center", weight="bold", alpha=k(t, 0, 0.3))
        lines = textwrap.wrap(d["text"], 30)[:3]
        for j, ln in enumerate(lines):
            c.words(W / 2, 320 + j * 76, [(ln, INK)], 46, t, delay=0.1 + 0.15 * j, per=0.05)
        if d.get("check"):
            e = k(t, 0.65, 0.3)
            ok = d.get("check_ok", True)
            wd = c.width(d["check"], 15, "bold") + 48
            y = 320 + len(lines) * 76
            c.rect(W / 2 - wd / 2, y, wd, 44, "#e3f6ee" if ok else "#fff5e8", r=22, alpha=e)
            c.text(W / 2, y + 29, ("✓ " if ok else "! ") + d["check"], size=15, weight="bold",
                   color=GREEN if ok else ORANGE, ha="center", alpha=e)
    elif st == "custom_hook":
        _card_bg(c, report, idx, total, d["kicker"], t)
        lines = textwrap.wrap(d["title"], 28)[:2]
        for j, ln in enumerate(lines):
            c.words(W / 2, 200 + j * 64, [(ln, INK)], 50, t, per=0.06, delay=0.03)
        y0 = 200 + len(lines) * 64 + 20
        for j, pt in enumerate(d["points"][:5]):
            e = k(t, 0.35 + 0.1 * j, 0.3)
            y = y0 + j * 54
            c.ax.add_patch(Circle((300, y - 6), 17, facecolor=BLUE, alpha=e, zorder=6))
            c.text(300, y, str(j + 1), size=14, weight="bold", color="white", ha="center", alpha=e, z=7)
            c.text(332, y + 1, _clip(pt, 62), size=18, alpha=e)
    _band(c)


DRAW = {"kpis": _kpis, "pnl": _pnl, "lines": _lines, "receivables": _receivables, "customers": _customers,
        "focus": _focus, "watch": _watch}


def draw(report: dict, slide: dict, idx: int, total: int, t: float, out: Path) -> Path:
    c = Canvas()
    kind = slide.get("kind", slide["key"])
    if kind == "card":
        _card(c, report, slide, idx, total, t)
    elif slide.get("chapter") and t < SPLIT:
        _chrome(c, report, slide["title"], idx, total)
        _title_card(c, report, slide, idx, total, t / SPLIT)
    else:
        tt = (t - SPLIT) / (1 - SPLIT) if slide.get("chapter") else t
        _chrome(c, report, slide["title"], idx, total)
        DRAW[kind](c, report, slide["data"], tt)
        if slide.get("chapter") and tt < 0.18:  # the title card dissolves into the page
            _title_card(c, report, slide, idx, total, 1.0, alpha=1 - tt / 0.18)
    c.save(out)
    return out


def render_slide(report: dict, slide: dict, idx: int, total: int, out_dir: Path, frames: int | None = None) -> list[Path]:
    """Intro animation frames for one slide; the last frame is the finished slide (t = 1)."""
    frames = frames or frames_for(slide)
    paths = []
    for f in range(frames):
        t = f / (frames - 1)
        paths.append(draw(report, slide, idx, total, t, out_dir / f"s{idx:02d}_{f:03d}.png"))
    return paths
