"""Build the GitHub Pages demo: the real dashboard (web/index.html) running on pre-computed data.

GitHub Pages only serves static files, so this script calls the same API functions the server
uses and saves their answers as JSON. The page then reads those files instead of the server.

    python scripts/build_pages.py        # writes docs/index.html, docs/data/, docs/reports/
"""
from __future__ import annotations

import json
import os
import shutil
import unicodedata
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CFO_LLM"] = "off"  # deterministic answers; the demo never calls an API

from cfo_agent import api, chat  # noqa: E402
from cfo_agent.report import REPORTS_DIR, list_reports  # noqa: E402

DOCS = ROOT / "docs"
DATA = DOCS / "data"
NAMES = {"cost_of_sales": "cost of sales", "operating_expenses": "overheads",
         "gross_margin": "gross margin", "net_profit": "net profit"}
# Keep in sync with UI.*.sugg and VFOLLOW in web/index.html
SUGGESTIONS = ["Why did overheads rise last quarter?", "Which customers drove revenue vs last year?",
               "Anything unusual in November 2026?", "How did Company D do last quarter?",
               "पिछली तिमाही में खर्च क्यों बढ़ा?", "पिछले साल के मुकाबले किन ग्राहकों ने राजस्व बढ़ाया?",
               "नवंबर 2026 में कुछ असामान्य?", "कंपनी डी का पिछली तिमाही में प्रदर्शन कैसा रहा?",
               "ਪਿਛਲੀ ਤਿਮਾਹੀ ਵਿੱਚ ਖਰਚ ਕਿਉਂ ਵਧਿਆ?", "ਪਿਛਲੇ ਸਾਲ ਦੇ ਮੁਕਾਬਲੇ ਕਿਹੜੇ ਗਾਹਕਾਂ ਨੇ ਆਮਦਨ ਵਧਾਈ?",
               "ਨਵੰਬਰ 2026 ਵਿੱਚ ਕੁਝ ਅਸਾਧਾਰਨ?", "ਕੰਪਨੀ ਡੀ ਦਾ ਪਿਛਲੀ ਤਿਮਾਹੀ ਵਿੱਚ ਹਾਲ ਕਿਵੇਂ ਰਿਹਾ?",
               "গত ত্রৈমাসিকে খরচ কেন বাড়ল?", "গত বছরের তুলনায় কোন গ্রাহকরা আয় বাড়িয়েছে?",
               "নভেম্বর 2026-এ অস্বাভাবিক কিছু?", "কোম্পানি ডি গত ত্রৈমাসিকে কেমন করেছে?"]
VID_TEMPLATE = ("Make a video for the board on Q1 FY2027 with these points:\n- Revenue growth came from new advisory clients\n"
                "- Wages went up after the July hiring\n- We must chase overdue invoices")  # VID_TEMPLATE in web/index.html
VFOLLOW = ["What drove revenue?", "Why did overheads move?", "Which customers drove revenue?", "What drove net profit?",
           "Anything unusual?"]


def key(q: str) -> str:
    """Same as qkey() in web/index.html: lowercase, letters and digits of any script, single spaces."""
    return " ".join("".join(ch if unicodedata.category(ch)[0] in "LMN" else " " for ch in q.lower()).split())


def dump(name: str, obj) -> None:
    (DATA / name).write_text(json.dumps(obj, separators=(",", ":"), default=str))


def main() -> None:
    shutil.rmtree(DATA, ignore_errors=True)
    shutil.rmtree(DOCS / "reports", ignore_errors=True)
    DATA.mkdir(parents=True)

    reports = list_reports()
    if not reports:
        sys.exit("No reports found. Run `python -m cfo_agent report` first.")
    for r in reports:
        shutil.copytree(REPORTS_DIR / r["id"], DOCS / "reports" / r["id"])
    dump("reports.json", reports)

    meta = api.meta()
    meta["llm"], meta["model"] = False, None  # the demo answers are pre-computed, not live Claude
    meta["images"] = False  # saved answers can't read images; a live engine that can says so in its own meta
    dump("meta.json", meta)

    # In the demo, "make a video" points at a briefing that already exists instead of rendering one.
    def video_hook(period, basis, company, source, prompt=None, points=None):
        p = api.get_engine().period(period)
        hit = next((r for r in reports if bool(r.get("points")) == bool(points) and r["period"] == p.label
                    and r["basis"] == basis and not company), None) or (next((r for r in reports if r.get("points")), None) if points else None)
        return {"status": "done" if hit else "unavailable", "period_display": p.display,
                "report_id": hit["id"] if hit else None}
    chat.VIDEO_HOOK = video_hook

    questions = list(SUGGESTIONS) + [VID_TEMPLATE]
    for r in reports:  # follow-up chips under each video, sent with the video's period and company
        rep = json.loads((REPORTS_DIR / r["id"] / "report.json").read_text())
        ctx = r["period_display"] + (" vs last year" if r["basis"] == "yoy" else "") + (f" for company {r['company']}" if r.get("company") else "")
        questions += [f"{q} ({ctx})" for q in (rep.get("followups") or VFOLLOW)[:5]]
    for grain in ("month", "quarter"):
        for basis in ("prior", "yoy"):
            for co in [None, *meta["companies"]]:
                o = api.overview(grain, basis, co)
                dump(f"overview_{grain}_{basis}_{co or 'all'}.json", o)
                # The same question text the page builds for its buttons (see loadOverview in web/index.html)
                q = o["period_display"] + (" vs last year" if basis == "yoy" else "") + (f" for company {co}" if co else "")
                questions += [f"What drove {n} in {q}?" for n in NAMES.values()]
                questions += [f"What drove net profit in {q}?", f"What drove overheads in {q}?"]
                questions += [f"Why did {f['group']} move in {q}? Break it down by account." for f in o["flags"]]

    answers = {}
    for q in dict.fromkeys(questions):
        r = chat.answer([{"role": "user", "content": q}])
        reply = r["reply"]
        if any(t["name"] == "generate_video_report" for t in r["tool_calls"]):
            reply = ("**Here is a custom briefing made from talking points like yours.** On the live site the assistant builds a "
                     "presentation from your exact points; the full version renders it as a video."
                     if chat.extract_points(q)[1] else "**Here is the briefing.** It is playing now, with chapters and a live transcript.")
        answers[key(q)] = {"q": q, "reply": reply, "tool_calls": [{"name": t["name"]} for t in r["tool_calls"]],
                           "video": {"report_id": r["video"]["report_id"]} if r.get("video") and r["video"].get("report_id") else None}
    dump("chat.json", answers)

    html = (ROOT / "web" / "index.html").read_text()
    live = os.environ.get("CFO_PAGES_API", "https://cfo-ai-video-agent.vercel.app")  # hosted engine; "" = saved answers only
    html = html.replace("<script>\nconst $ =", f"<script>window.CFO_STATIC = true; window.CFO_API = {json.dumps(live)};</script>\n<script>\nconst $ =", 1)
    assert "CFO_STATIC = true" in html, "web/index.html script tag changed; update build_pages.py"
    (DOCS / "index.html").write_text(html)
    (DOCS / ".nojekyll").write_text("")
    print(f"Pages demo built: {len(reports)} briefings, {len(answers)} chat answers, "
          f"{len(list(DATA.glob('overview_*')))} dashboard views")


if __name__ == "__main__":
    main()
