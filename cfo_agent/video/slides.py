"""Draw the briefing slides with matplotlib, in the light style of the CFO dashboard (page 4).

Every slide is drawn as a function of ``t`` (0 to 1): bars grow, numbers count up and cards
slide in as ``t`` goes from 0 to 1. ``render.py`` saves a short run of frames for the intro
animation, then holds the last frame (t = 1) while the narration plays. Captions are burnt in
later, in the white band at the bottom (below ``CAPTION_TOP``).

The canvas is one axes in pixel units: x 0..W left to right, y 0..H top to bottom.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle, Wedge  # noqa: E402

from cfo_agent import fmt  # noqa: E402

W, H = 1280, 720
CAPTION_TOP = 618            # px from the top where the caption band starts
FPS = 25
ANIM_FRAMES = 30             # 1.2 s intro animation per slide

BG, CARD, LINE = "#f4f6fa", "#ffffff", "#e3e8f0"
NAVY, INK, MUTED, FAINT = "#0f1a33", "#0f172a", "#64748b", "#eef2f7"
BLUE, BLUE_L, TEAL, GREEN, RED = "#1d4ed8", "#bfd0f7", "#0f766e", "#15803d", "#b91c1c"
AR_COLORS = ["#1d4ed8", "#60a5fa", "#fdba74", "#ea580c", "#9a3412"]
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


# ---------------------------------------------------------------- drawing primitives
class Canvas:
    def __init__(self):
        self.fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, W)
        self.ax.set_ylim(H, 0)
        self.ax.axis("off")
        self.fig.patch.set_facecolor(BG)

    def rect(self, x, y, w, h, color, r=0, alpha=1.0, edge=None, z=1):
        if w <= 0 or h <= 0:
            return
        if r:
            r = min(r, w / 2, h / 2)
            p = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", facecolor=color,
                               edgecolor=edge or "none", lw=1 if edge else 0, alpha=alpha, zorder=z, mutation_aspect=1)
        else:
            p = Rectangle((x, y), w, h, facecolor=color, edgecolor=edge or "none", lw=1 if edge else 0, alpha=alpha, zorder=z)
        self.ax.add_patch(p)

    def text(self, x, y, s, size=13, color=INK, weight="normal", ha="left", va="baseline", alpha=1.0, z=5):
        self.ax.text(x, y, s, fontsize=size, color=color, weight=weight, ha=ha, va=va, alpha=alpha, zorder=z)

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
    return "$0" if v == 0 else f"${v / 1e6:.1f}M" if v >= 1e6 else f"${v / 1e3:.0f}K" if v >= 1e3 else f"${v:.0f}"


def _arrow(delta: float, cost: bool = False) -> tuple[str, str]:
    """Arrow and colour: up/down, green when the change is good for the business."""
    if abs(delta) < 1e-9:
        return "■", MUTED
    good = delta < 0 if cost else delta > 0
    return ("▲" if delta > 0 else "▼"), (GREEN if good else RED)


def _change(m: dict, cost: bool = False) -> str:
    if m.get("unit") == "pp":
        return f"{abs(m['delta']):.1f} pts"
    return f"{abs(m['pct']):.1f}%" if m.get("pct") is not None else fmt.money(abs(m["delta"]))


def _chrome(c: Canvas, report: dict, title: str, idx: int, total: int):
    c.rect(0, 0, W, 64, NAVY, z=0)
    c.text(36, 41, title, size=21, color="white", weight="bold")
    c.text(W - 36, 30, f"{report['entity']}", size=11.5, color="#c7d2e8", ha="right", weight="bold")
    c.text(W - 36, 48, f"{report['period_display']} vs {report['compare_display']}", size=10.5, color="#93a3c4", ha="right")
    for i in range(total):  # chapter dots
        c.rect(36 + i * 22, 74, 16, 4, BLUE if i < idx else "#cfd8e6", r=2)
    c.rect(0, CAPTION_TOP, W, H - CAPTION_TOP, CARD, z=0)
    c.rect(0, CAPTION_TOP, W, 1.5, LINE, z=0)


# ---------------------------------------------------------------- slides
def _kpis(c: Canvas, report: dict, d: dict, t: float):
    m, ar = d["metrics"], d["receivables"]
    cards = [("Revenue", "revenue", None), ("Gross profit", "gross_profit", f"{m['gross_margin']['current']:.1f}% margin"),
             ("Operating expenses", "operating_expenses", None),
             ("Net profit", "net_profit", f"{m['net_margin']['current']:.1f}% margin"), ("Receivables", None, None)]
    cw, gap, y0 = 228, 15, 100
    for i, (label, key, sub) in enumerate(cards):
        e = k(t, 0.08 * i)
        x, y = 36 + i * (cw + gap), y0 + (1 - e) * 24
        c.card(x, y, cw, 168, alpha=e)
        c.text(x + 18, y + 32, label, size=11.5, color=MUTED, alpha=e)
        if key:
            mm = m[key]
            c.text(x + 18, y + 78, fmt.money(mm["current"] * k(t, 0.08 * i, 0.8)), size=25, weight="bold", alpha=e)
            arrow, col = _arrow(mm["delta"], key in COST)
            c.text(x + 18, y + 108, f"{arrow} {_change(mm)} vs {('last year' if report['basis'] == 'yoy' else 'previous')}",
                   size=11.5, color=col, weight="bold", alpha=e)
            if sub:
                c.text(x + 18, y + 134, sub, size=11, color=MUTED, alpha=e)
        else:
            c.text(x + 18, y + 78, fmt.money(ar["total"] * k(t, 0.08 * i, 0.8)), size=25, weight="bold", alpha=e)
            c.text(x + 18, y + 108, f"{fmt.money(ar['overdue'])} overdue", size=11.5, color=RED, weight="bold", alpha=e)
            if ar.get("dso"):
                c.text(x + 18, y + 134, f"{ar['dso']:.0f} days to get paid", size=11, color=MUTED, alpha=e)

    # where each dollar of revenue went
    e = k(t, 0.3, 0.7)
    c.card(36, 292, W - 72, 300, alpha=min(1, e * 1.5))
    c.text(60, 332, "Where each dollar of revenue went", size=15, weight="bold")
    rev = m["revenue"]["current"] or 1
    colors = [TEAL, BLUE, "#94a3b8", GREEN]
    x, bw = 60, W - 120
    for i, part in enumerate(d["split"]):
        w = max(0.0, part["value"]) / rev * bw * e
        c.rect(x, 360, w, 64, colors[i], r=6 if i in (0, 3) else 0)
        x += w
    for i, part in enumerate(d["split"]):
        lx = 60 + i * 290
        c.rect(lx, 466, 14, 14, colors[i], r=3)
        share = 100 * part["value"] / rev
        c.text(lx + 24, 478, part["name"], size=12, color=MUTED)
        c.text(lx + 24, 514, f"{share * e:.0f}¢", size=24, weight="bold")
        c.text(lx + 24, 544, fmt.money(part["value"]), size=11.5, color=MUTED)


def _pnl(c: Canvas, report: dict, d: dict, t: float):
    months = d["months"]
    c.card(36, 100, 640, 492)
    c.text(60, 140, "Revenue and net profit by month", size=15, weight="bold")
    c.rect(60, 158, 12, 12, BLUE, r=2)
    c.text(78, 169, "Revenue", size=11, color=MUTED)
    c.rect(150, 158, 12, 12, GREEN, r=2)
    c.text(168, 169, "Net profit", size=11, color=MUTED)
    top = _nice(max(x["revenue"] for x in months) * 1.05)
    x0, y_base, ch, cw = 72, 540, 330, 600 / max(1, len(months))
    for g in range(5):
        gy = y_base - ch * g / 4
        c.rect(x0, gy, 590, 1, FAINT, z=0)
        c.text(x0 - 6, gy + 4, _short(top * g / 4), size=9, color=MUTED, ha="right")
    bw = min(34, cw * 0.32)
    for i, mo in enumerate(months):
        e = k(t, 0.04 * i, 0.6)
        cx = x0 + 10 + cw * i + cw / 2
        for j, (key, col) in enumerate((("revenue", BLUE), ("net_profit", GREEN))):
            v = max(0.0, mo[key]) / top * ch * e
            c.rect(cx - bw - 2 + j * (bw + 4), y_base - v, bw, v, col if mo["in_period"] else BLUE_L if j == 0 else "#bbe5c8", r=4)
        c.text(cx, y_base + 22, mo["label"], size=10, color=INK if mo["in_period"] else MUTED, ha="center")

    c.card(696, 100, 548, 492)
    names = {"revenue": "Income", "cost_of_sales": "Cost of sales", "gross_profit": "Gross profit",
             "operating_expenses": "Operating expenses", "net_profit": "Net profit", "gross_margin": "Gross margin",
             "net_margin": "Net margin"}
    c.text(720, 140, "Profit and loss summary", size=15, weight="bold")
    cols = [(990, d["current_label"]), (1090, d["compare_label"]), (1222, "Change")]
    for x, lab in cols:
        c.text(x, 176, lab, size=10.5, color=MUTED, ha="right", weight="bold")
    c.rect(720, 188, 502, 1, LINE)
    for i, (key, mm) in enumerate(d["rows"]):
        e = k(t, 0.1 + 0.07 * i, 0.45)
        y = 228 + i * 50 + (1 - e) * 10
        bold = key in ("gross_profit", "net_profit")
        pct_row = mm.get("unit") == "pp"
        val = (lambda v: f"{v:.1f}%") if pct_row else fmt.money
        c.text(720, y, names[key], size=12.5, weight="bold" if bold else "normal", alpha=e)
        c.text(990, y, val(mm["current"]), size=12.5, weight="bold", ha="right", alpha=e)
        c.text(1090, y, val(mm["previous"]), size=12.5, color=MUTED, ha="right", alpha=e)
        arrow, col = _arrow(mm["delta"], key in COST)
        c.text(1222, y, f"{arrow} {_change(mm)}", size=12, color=col, ha="right", weight="bold", alpha=e)
        if i < len(d["rows"]) - 1:
            c.rect(720, y + 20, 502, 1, FAINT, alpha=e)


def _breakdown(c: Canvas, report: dict, d: dict, t: float, color: str, heading: str):
    items = sorted(d["drivers"]["items"], key=lambda i: -i["current"])[:7]
    mm = d["metric"]
    c.card(36, 100, 760, 492)
    c.text(60, 140, heading, size=15, weight="bold")
    c.text(60, 164, f"{fmt.money(mm['current'])} this period · {d['share_of_revenue']:.1f}% of revenue", size=11.5, color=MUTED)
    mx = max((i["current"] for i in items), default=1) or 1
    for j, it in enumerate(items):
        e = k(t, 0.05 * j, 0.6)
        y = 204 + j * 54
        c.text(60, y, _clip(it["name"], 34), size=12.5)
        c.text(640, y, fmt.money(it["current"] * e), size=12.5, weight="bold", ha="right")
        arrow, col = _arrow(it["delta"], True)
        c.text(772, y, f"{arrow} {fmt.money(abs(it['delta']))}", size=10.5, color=col, ha="right", weight="bold")
        c.rect(60, y + 10, 580, 9, FAINT, r=4.5)
        c.rect(60, y + 10, 580 * it["current"] / mx * e, 9, color, r=4.5)

    lead = d["drivers"]["items"][0] if d["drivers"]["items"] else None
    e = k(t, 0.35, 0.6)
    c.card(816, 100 + (1 - e) * 20, 428, 492, alpha=e)
    if lead:
        arrow, col = _arrow(lead["delta"], True)
        y = 100 + (1 - e) * 20
        c.text(840, y + 40, "Biggest change", size=12, color=MUTED, alpha=e)
        c.text(840, y + 78, _clip(lead["name"], 26), size=19, weight="bold", alpha=e)
        c.text(840, y + 140, f"{arrow} {fmt.money(abs(lead['delta']) * e)}", size=32, color=col, weight="bold", alpha=e)
        if lead.get("pct") is not None:
            c.text(840, y + 172, f"{abs(lead['pct']):.1f}% vs {('last year' if report['basis'] == 'yoy' else 'previous')}",
                   size=12, color=col, alpha=e)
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
        c.text(840, 566, "Ask the AI analyst for the full drill-down", size=11, color=BLUE, alpha=e)


def _receivables(c: Canvas, report: dict, d: dict, t: float):
    ar = d["receivables"]
    total = ar["total"] or 1
    c.card(36, 100, W - 72, 200)
    c.text(60, 140, f"{fmt.money(ar['total'])} owed to us", size=17, weight="bold")
    c.text(60, 164, f"at the end of {ar['as_of_display']}", size=11.5, color=MUTED)
    x, bw, e = 60, W - 120 - 8, k(t, 0.0, 0.8)
    for i, b in enumerate(ar["buckets"]):
        w = b["amount"] / total * bw * e
        c.rect(x, 190, w, 44, AR_COLORS[i], r=6 if i in (0, 4) else 0)
        x += w + 2
    c.text(60, 268, f"{fmt.money(ar['overdue'])} overdue ({100 * ar['overdue'] / total:.0f}%)", size=13, color=RED, weight="bold")

    c.card(36, 320, 760, 272)
    for i, b in enumerate(ar["buckets"]):
        e = k(t, 0.15 + 0.07 * i, 0.45)
        y = 362 + i * 46
        c.rect(60, y - 13, 14, 14, AR_COLORS[i], r=3, alpha=e)
        c.text(86, y, b["name"], size=12.5, alpha=e)
        c.text(600, y, fmt.money(b["amount"]), size=12.5, weight="bold", ha="right", alpha=e)
        c.text(772, y, f"{b['pct']:.1f}%", size=12, color=MUTED, ha="right", alpha=e)

    e = k(t, 0.3, 0.6)
    c.card(816, 320, 428, 272, alpha=e)
    c.text(840, 360, "Average days to get paid", size=12, color=MUTED, alpha=e)
    if ar.get("dso"):
        c.text(840, 430, f"{ar['dso'] * e:.0f} days", size=40, weight="bold", alpha=e)
        prev = ar.get("previous")
        if prev and prev.get("dso"):
            diff = ar["dso"] - prev["dso"]
            col = RED if diff > 0.5 else GREEN if diff < -0.5 else MUTED
            word = "slower" if diff > 0.5 else "faster" if diff < -0.5 else "about the same"
            c.text(840, 470, f"{prev['dso']:.0f} days in {prev['as_of_display']} · {word}", size=12, color=col, alpha=e)
    top = ar["customers"][:2]
    if top:
        c.text(840, 518, "Owes the most", size=11, color=MUTED, alpha=e)
        for i, cu in enumerate(top):
            c.text(840, 546 + i * 24, _clip(_cust(cu["customer"]) if not report.get("company") else cu["customer"].rsplit(" (", 1)[0], 34),
                   size=11.5, alpha=e)
            c.text(1220, 546 + i * 24, fmt.money(cu["balance"]), size=11.5, weight="bold", ha="right", alpha=e)


def _customers(c: Canvas, report: dict, d: dict, t: float):
    top = d["top"]
    items = top["items"]
    c.card(36, 100, 800, 492)
    c.text(60, 140, "Top customers by revenue", size=15, weight="bold")
    mx = max((i["revenue"] for i in items), default=1) or 1
    for j, it in enumerate(items):
        e = k(t, 0.07 * j, 0.55)
        y = 196 + j * 76
        c.rect(60, y - 22, 34, 34, FAINT, r=17)
        c.text(77, y + 1, str(j + 1), size=13, weight="bold", ha="center", color=BLUE)
        c.text(110, y - 4, _clip(_cust(it["name"]), 46), size=13, weight="bold")
        c.text(110, y + 16, f"{it['share']:.1f}% of revenue · {fmt.money(it['open_balance'])} owed", size=10.5, color=MUTED)
        c.text(812, y + 1, fmt.money(it["revenue"] * e), size=14, weight="bold", ha="right")
        c.rect(110, y + 26, 702, 6, FAINT, r=3)
        c.rect(110, y + 26, 702 * it["revenue"] / mx * e, 6, BLUE, r=3)

    e = k(t, 0.25, 0.75)
    c.card(856, 100, 388, 492)
    c.text(880, 140, "Share of revenue", size=15, weight="bold")
    cx, cy, r = 1050, 340, 120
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


def _watch(c: Canvas, report: dict, d: dict, t: float):
    items = d["watch"] or [{"title": "Nothing unusual", "text": "Movements are in line with previous years.", "bad": False}]
    c.text(36, 126, "What needs attention", size=15, weight="bold")
    for i, w in enumerate(items[:3]):
        e = k(t, 0.1 * i, 0.5)
        y = 146 + i * 146 + (1 - e) * 18
        c.card(36, y, 640, 128, alpha=e)
        col = RED if w.get("bad") else GREEN if w.get("bad") is False else BLUE
        c.rect(36, y + 14, 5, 100, col, r=2, alpha=e)
        c.text(62, y + 46, _clip(w["title"], 44), size=15, weight="bold", alpha=e)
        txt = w["text"]
        lines = [txt[:68], txt[68:136]] if len(txt) > 68 else [txt]
        for j, ln in enumerate(lines):
            c.text(62, y + 78 + j * 22, ln.strip(), size=11.5, color=MUTED, alpha=e)

    e = k(t, 0.3, 0.6)
    c.rect(696, 100, 548, 492, "#eaf0ff", r=14, alpha=e, edge="#cbd8fb")
    c.text(724, 146, "Ask the AI analyst", size=18, color=BLUE, weight="bold", alpha=e)
    c.text(724, 174, "Type a question under this video, in English or your language", size=11, color=MUTED, alpha=e)
    for i, q in enumerate(d.get("followups", [])[:5]):
        ee = k(t, 0.4 + 0.06 * i, 0.4)
        y = 204 + i * 74
        c.rect(724, y, 492, 54, CARD, r=27, alpha=ee, edge="#cbd8fb")
        c.text(750, y + 33, _clip(q, 46), size=13, color=INK, alpha=ee)
        c.text(1192, y + 33, "→", size=14, color=BLUE, ha="right", alpha=ee)


DRAW = {
    "kpis": _kpis, "pnl": _pnl, "receivables": _receivables, "customers": _customers, "watch": _watch,
    "opex": lambda c, r, d, t: _breakdown(c, r, d, t, BLUE, "Operating expenses"),
    "cos": lambda c, r, d, t: _breakdown(c, r, d, t, TEAL, "Cost of sales"),
}


def draw(report: dict, slide: dict, idx: int, total: int, t: float, out: Path) -> Path:
    c = Canvas()
    _chrome(c, report, slide["title"], idx, total)
    DRAW[slide["key"]](c, report, slide["data"], t)
    c.save(out)
    return out


def render_slide(report: dict, slide: dict, idx: int, total: int, out_dir: Path, frames: int = ANIM_FRAMES) -> list[Path]:
    """Intro animation frames for one slide; the last frame is the finished slide (t = 1)."""
    paths = []
    for f in range(frames):
        t = f / (frames - 1)
        paths.append(draw(report, slide, idx, total, t, out_dir / f"s{idx:02d}_{f:03d}.png"))
    return paths
