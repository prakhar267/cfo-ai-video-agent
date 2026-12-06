"""Render 1920x1080 report slides with matplotlib (no browser / design tool needed).

Each slide is rendered once as a base PNG; captions are burnt in per sentence by
``render.py`` so the narration and on-screen text always match.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from cfo_agent import fmt  # noqa: E402

W, H = 1920, 1080
NAVY, SLATE, BG, CARD = "#09090b", "#09090b", "#09090b", "#131316"
BLUE, GREY, GREEN, RED, MUTED, INK = "#d4d4d8", "#34343b", "#c6f24e", "#ff8a4c", "#a1a1aa", "#fafafa"
ACCENT, PINK = "#c6f24e", "#ff8a4c"
CAPTION_TOP = 900  # px from top where the caption band starts (drawn later)

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 15, "axes.edgecolor": "#2e2e35", "text.color": "#eef1f8", "legend.labelcolor": "#c3c9d9",
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})


def _fx(x): return x / W
def _fy(y): return 1 - y / H


def _money_axis(ax, axis="y"):
    f = FuncFormatter(lambda v, _: fmt.money(v))
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(f)


def _panel(fig, x, y, w, h, color=CARD):
    fig.patches.append(FancyBboxPatch((_fx(x), _fy(y + h)), _fx(w), h / H, boxstyle="round,pad=0,rounding_size=0.006",
                                      transform=fig.transFigure, facecolor=color, edgecolor="#232328", lw=1.2, zorder=-2))


def _card(fig, x, y, w, h, label, value, sub="", delta="", good: bool | None = None):
    _panel(fig, x, y, w, h)
    fig.patches.append(Rectangle((_fx(x), _fy(y + 6)), _fx(w), 6 / H, transform=fig.transFigure,
                                 facecolor=ACCENT, edgecolor="none", zorder=-1))
    fig.text(_fx(x + 22), _fy(y + 40), label.upper(), fontsize=13, color=MUTED, weight="bold")
    fig.text(_fx(x + 22), _fy(y + 95), value, fontsize=34, color=INK, weight="bold")
    if sub:
        fig.text(_fx(x + 22), _fy(y + 128), sub, fontsize=13, color=MUTED)
    if delta:
        col = MUTED if good is None else (GREEN if good else RED)
        fig.text(_fx(x + 22), _fy(y + 158), delta, fontsize=15, color=col, weight="bold")


def _frame(report: dict, title: str, idx: int, total: int):
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    fig.patch.set_facecolor(BG)
    fig.patches.append(Rectangle((0, _fy(110)), 1, 110 / H, transform=fig.transFigure, facecolor=NAVY, zorder=-2))
    fig.text(_fx(40), _fy(38), report["entity"].upper(), fontsize=13, color="#c6f24e", weight="bold")
    fig.text(_fx(40), _fy(88), title, fontsize=34, color="white", weight="bold")
    fig.text(_fx(1880), _fy(55), f"{report['period_display']}  vs  {report['compare_display']}", fontsize=24,
             color="white", weight="bold", ha="right")
    fig.text(_fx(1880), _fy(88), f"{report['compare_name'][0].upper() + report['compare_name'][1:]} · Accrual basis", fontsize=14, color="#cbd5e1", ha="right")
    fig.patches.append(Rectangle((0, 0), 1, (H - CAPTION_TOP) / H, transform=fig.transFigure, facecolor=SLATE, zorder=-2))
    fig.text(_fx(40), _fy(1062), "Synthetic demo data · AUD · Accrual basis · EBITDA is illustrative · All figures computed "
             "by the KPI engine from the ledger", fontsize=11, color="#94a3b8")
    fig.text(_fx(1880), _fy(1062), f"{idx} / {total}", fontsize=11, color="#94a3b8", ha="right")
    return fig


def _bullets(fig, x, y, lines: list[str], width=48, size=15, gap=34):
    for ln in lines:
        wrapped = textwrap.wrap(ln, width)
        for j, w in enumerate(wrapped):
            fig.text(_fx(x), _fy(y), ("•  " if j == 0 else "    ") + w, fontsize=size, color=INK)
            y += gap - 6
        y += 8
    return y


def _axes(fig, x0, y0, x1, y1):
    """Axes from pixel box (left, top, right, bottom); transparent so the panel shows through."""
    ax = fig.add_axes([_fx(x0), _fy(y1), (x1 - x0) / W, (y1 - y0) / H])
    ax.patch.set_alpha(0)
    return ax


def _metric_card(fig, x, y, w, name, m, cost=False):
    if m["unit"] == "pp":
        val, sub, delta = fmt.pct(m["current"], False), f"vs {fmt.pct(m['previous'], False)}", fmt.pp(m["delta"])
    else:
        val, sub, delta = fmt.money(m["current"]), f"vs {fmt.money(m['previous'])}", fmt.delta_phrase(m["delta"], m["pct"])
    good = (m["delta"] < 0) if cost else (m["delta"] > 0)
    _card(fig, x, y, w, 180, name, val, sub, delta, good if abs(m["delta"]) > 1e-9 else None)


def _driver_chart(fig, drivers: dict, cost: bool):
    ax = _axes(fig, 900, 210, 1820, 840)
    items = drivers["items"][:7][::-1]
    names = [i["name"].replace(" Pty Ltd", "") for i in items]
    vals = [i["delta"] for i in items]
    cols = [(RED if v > 0 else GREEN) if cost else (GREEN if v > 0 else RED) for v in vals]
    bars = ax.barh(names, vals, color=cols, height=0.6)
    ax.axvline(0, color="#94a3b8", lw=1)
    _money_axis(ax, "x")
    span = max(abs(v) for v in vals) if vals else 1
    ax.set_xlim(-span * 1.45 if min(vals, default=0) < 0 else -span * 0.05, span * 1.45 if max(vals, default=0) > 0 else span * 0.05)
    for b, i in zip(bars, items):
        lab = fmt.delta_phrase(i["delta"], i["pct"]) if i["pct"] is not None else fmt.money(i["delta"], True)
        ax.text(b.get_width() + (span * 0.03 if i["delta"] >= 0 else -span * 0.03), b.get_y() + b.get_height() / 2, lab,
                va="center", ha="left" if i["delta"] >= 0 else "right", fontsize=13, color=INK)
    ax.set_title(f"Change by driver: {drivers['metric_name']}", loc="left", fontsize=17, color=INK, pad=14, weight="bold")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", labelsize=14, labelcolor=INK)


def render_slide(report: dict, slide: dict, idx: int, total: int, out: Path) -> Path:
    fig = _frame(report, slide["title"], idx, total)
    d, key = slide["data"], slide["key"]
    _panel(fig, 600, 130, 1280, 750)

    if key == "overview":
        names = {"revenue": "Revenue", "gross_profit": "Gross Profit", "gross_margin": "Gross Margin", "net_profit": "Net Profit"}
        for j, k in enumerate(d["cards"]):
            _metric_card(fig, 40 + (j % 2) * 275, 130 + (j // 2) * 200, 260, names[k], d["metrics"][k])
        m = d["metrics"]
        nm = m["net_margin"]
        _bullets(fig, 50, 570, [f"Net Margin {fmt.pct(nm['current'], False)} ({fmt.pp(nm['delta'])})",
                                f"Operating Expenses {fmt.delta_phrase(m['operating_expenses']['delta'], m['operating_expenses']['pct'])}",
                                f"EBITDA {fmt.delta_phrase(m['ebitda']['delta'], m['ebitda']['pct'])}"], width=40)
        ax = _axes(fig, 700, 210, 1840, 840)
        ks = ["revenue", "cost_of_sales", "gross_profit", "operating_expenses", "ebitda", "net_profit"]
        labels = ["Revenue", "Cost of Sales", "Gross Profit", "Operating Exp.", "EBITDA*", "Net Profit"]
        xs = range(len(ks))
        ax.bar([x - 0.2 for x in xs], [m[k]["previous"] for k in ks], 0.38, color=GREY, label=report["compare_display"])
        bars = ax.bar([x + 0.2 for x in xs], [m[k]["current"] for k in ks], 0.38, color=ACCENT, label=report["period_display"])
        for b, k in zip(bars, ks):
            ax.text(b.get_x() + b.get_width() / 2, b.get_height(), fmt.money(m[k]["current"]), ha="center", va="bottom", fontsize=12)
        ax.set_xticks(list(xs), labels, fontsize=13)
        _money_axis(ax)
        ax.legend(frameon=False, loc="upper right")
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    elif key in ("revenue", "cost_of_sales", "opex"):
        cost = key != "revenue"
        _metric_card(fig, 40, 130, 535, slide["title"].replace(" Performance", ""), d["metric"], cost)
        lines = []
        for i in d["drivers"]["items"][:5]:
            extra = f", {fmt.pp(i['margin_impact_pp'])} margin" if cost and "margin_impact_pp" in i else ""
            lines.append(f"{i['name']}: {fmt.delta_phrase(i['delta'], i['pct'])}{extra}")
        _bullets(fig, 50, 360, lines, width=44)
        _driver_chart(fig, d["drivers"], cost)

    elif key == "gross_profit":
        _metric_card(fig, 40, 130, 535, "Gross Profit", d["gp"])
        _metric_card(fig, 40, 330, 535, "Gross Margin", d["gm"])
        ax = _axes(fig, 720, 210, 1780, 820)
        pts, mpts = d["gp_trend"]["points"], d["gm_trend"]["points"]
        xs = range(len(pts))
        ax.bar(xs, [p["value"] for p in pts], color=[GREY] * (len(pts) - 1) + [ACCENT], width=0.65)
        _money_axis(ax)
        ax.set_xticks(list(xs), [p["label"] for p in pts], rotation=40, fontsize=11)
        ax2 = ax.twinx()
        ax2.plot(xs, [p["value"] for p in mpts], color=BLUE, marker="o", lw=2.5)
        ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.1f}%"))
        ax.set_title("Gross Profit (bars) and Gross Margin % (line)", loc="left", fontsize=17, color=INK, pad=14, weight="bold")
        for s in ("top",):
            ax.spines[s].set_visible(False)
            ax2.spines[s].set_visible(False)

    elif key == "profitability":
        _metric_card(fig, 40, 130, 535, "EBITDA (illustrative)", d["ebitda"])
        _metric_card(fig, 40, 330, 260, "Net Profit", d["np"])
        _metric_card(fig, 315, 330, 260, "Net Margin", d["nm"])
        b = d["bridge"]
        lines = [f"{s['name']}: {fmt.money(s['impact'], True)} to net profit" for s in sorted(b["steps"], key=lambda s: -abs(s["impact"]))[:4]]
        _bullets(fig, 50, 560, lines, width=44)
        ax = _axes(fig, 720, 210, 1840, 830)
        labels = [report["compare_display"]] + [s["name"] for s in b["steps"]] + [report["period_display"]]
        run = b["start"]
        ax.bar(0, b["start"], color="#3a3a42", width=0.6)
        for j, s in enumerate(b["steps"], start=1):
            v = s["impact"]
            ax.bar(j, v, bottom=run, color=GREEN if v >= 0 else RED, width=0.6)
            ax.text(j, max(run, run + v), fmt.money(v, True), ha="center", va="bottom", fontsize=12)
            run += v
        ax.bar(len(labels) - 1, b["end"], color="#3a3a42", width=0.6)
        peak = max([b["start"], b["end"]] + [b["start"] + sum(x["impact"] for x in b["steps"][:k]) for k in range(1, len(b["steps"]) + 1)])
        ax.set_ylim(0, peak * 1.15)
        ax.text(0, b["start"], fmt.money(b["start"]), ha="center", va="bottom", fontsize=12)
        ax.text(len(labels) - 1, b["end"], fmt.money(b["end"]), ha="center", va="bottom", fontsize=12)
        ax.set_xticks(range(len(labels)), [textwrap.fill(lab, 12) for lab in labels], fontsize=12)
        _money_axis(ax)
        ax.set_title("Net Profit bridge", loc="left", fontsize=17, color=INK, pad=14, weight="bold")
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    elif key == "companies":
        rows = d["companies"]
        y = 150
        fig.text(_fx(50), _fy(y + 10), "Company", fontsize=13, color=MUTED, weight="bold")
        fig.text(_fx(310), _fy(y + 10), "Revenue", fontsize=13, color=MUTED, weight="bold", ha="right")
        fig.text(_fx(420), _fy(y + 10), "Change", fontsize=13, color=MUTED, weight="bold", ha="right")
        fig.text(_fx(560), _fy(y + 10), "Net margin", fontsize=13, color=MUTED, weight="bold", ha="right")
        for r in rows:
            y += 52
            fig.text(_fx(50), _fy(y), r["name"].replace(" Pty Ltd", ""), fontsize=15, color=INK, weight="bold")
            fig.text(_fx(310), _fy(y), fmt.money(r["revenue"]["current"]), fontsize=15, color=INK, ha="right")
            fig.text(_fx(420), _fy(y), fmt.pct(r["revenue"]["pct"]), fontsize=15, ha="right",
                     color=GREEN if r["revenue"]["delta"] >= 0 else RED)
            fig.text(_fx(560), _fy(y), fmt.pct(r["net_margin"]["current"], False), fontsize=15, ha="right",
                     color=INK if r["net_margin"]["delta"] >= 0 else RED)
        _driver_chart(fig, d["drivers"], cost=False)

    elif key == "history":
        ranks = d["ranks"]
        lines = []
        for k, lab in (("revenue", "Revenue"), ("gross_profit", "Gross Profit"), ("operating_expenses", "Operating Expenses"), ("net_profit", "Net Profit")):
            r = ranks[k]
            lines.append(f"{lab} ranks {r['rank']} of {r['of']}" + (" (record high)" if r["is_record_high"] else ""))
        _bullets(fig, 50, 170, lines + ["Past patterns are context only, not a forecast."], width=44)
        ax = _axes(fig, 720, 210, 1840, 830)
        for k, col, lab in (("revenue", ACCENT, "Revenue"), ("gross_profit", BLUE, "Gross Profit"), ("net_profit", PINK, "Net Profit")):
            pts = d[k]["points"]
            ax.plot(range(len(pts)), [p["value"] for p in pts], color=col, lw=2.4, label=lab)
            ax.scatter([len(pts) - 1], [pts[-1]["value"]], color=col, s=70, zorder=5)
        pts = d["revenue"]["points"]
        step = max(1, len(pts) // 12)
        ax.set_xticks(range(0, len(pts), step), [p["label"] for p in pts][::step], rotation=40, fontsize=11)
        _money_axis(ax)
        ax.legend(frameon=False, loc="upper left")
        ax.set_title("History: every period analysed", loc="left", fontsize=17, color=INK, pad=14, weight="bold")
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)

    elif key == "highlights":
        fig.patches.clear()
        fig.patches.append(Rectangle((0, _fy(110)), 1, 110 / H, transform=fig.transFigure, facecolor=NAVY, zorder=-2))
        fig.patches.append(Rectangle((0, 0), 1, (H - CAPTION_TOP) / H, transform=fig.transFigure, facecolor=SLATE, zorder=-2))
        cols = [("Favourable movements", GREEN, [f"{x['name']}  {x['value']}" for x in d["favourable"]] or ["No material favourable movements."]),
                ("Adverse movements", RED, [f"{x['name']}  {x['value']}" for x in d["adverse"]] or ["No material adverse movements."]),
                ("For management review", BLUE, (d["review"] + [f"Commentary: {c['note']}" for c in d["commentary"]]) or ["Nothing unusual flagged."])]
        for j, (title, col, lines) in enumerate(cols):
            x = 40 + j * 620
            _panel(fig, x, 140, 600, 730)
            fig.patches.append(Rectangle((_fx(x), _fy(146)), _fx(600), 6 / H, transform=fig.transFigure, facecolor=col, zorder=-1))
            fig.text(_fx(x + 25), _fy(195), title, fontsize=20, color=INK, weight="bold")
            _bullets(fig, x + 25, 250, lines, width=50, size=15)

    path = out / f"slide_{idx:02d}.png"
    fig.savefig(path, dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path
