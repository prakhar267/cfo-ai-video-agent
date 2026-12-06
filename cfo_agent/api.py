"""FastAPI app: web UI, chat endpoint, video-report jobs, management commentary.

Run: python -m cfo_agent serve   ->  http://127.0.0.1:8000
"""
from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from cfo_agent import chat, llm
from cfo_agent.analytics import get_engine
from cfo_agent.periods import Period, latest_complete
from cfo_agent.report import REPORTS_DIR, generate, list_reports, report_id

WEB = Path(__file__).resolve().parent.parent / "web"
app = FastAPI(title="CFO AI Video & Chat Agent (POC)")
# The GitHub Pages demo calls a hosted copy of this API from the browser.
app.add_middleware(CORSMiddleware, allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                   allow_origins=os.environ.get("CFO_CORS", "https://prakhar267.github.io").split(","))
# Serverless hosts (Vercel) have no ffmpeg or long-running workers, so rendering can be switched off there.
RENDER = os.environ.get("CFO_RENDER", "on") != "off"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/reports", StaticFiles(directory=REPORTS_DIR), name="reports")

_pool = ThreadPoolExecutor(max_workers=1)  # one render at a time keeps CPU predictable
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def start_job(period: str | None, basis: str = "prior", company: str | None = None, source: str = "ui",
              grain: str = "quarter") -> dict:
    e = get_engine()
    p = e.period(period, grain)  # validate early so errors return immediately
    e.kpis(p, company)
    rid = report_id(p.label, basis, company)
    with _lock:
        for j in _jobs.values():
            if j["report_id"] == rid and j["status"] in ("queued", "running"):
                return j
        jid = uuid.uuid4().hex[:8]
        job = {"id": jid, "report_id": rid, "status": "queued", "progress": 0.0, "message": "Queued",
               "period": p.label, "period_display": p.display, "basis": basis, "company": company, "source": source}
        _jobs[jid] = job

    def prog(f: float, msg: str):
        job.update(progress=round(f, 3), message=msg)

    def run():
        job["status"] = "running"
        try:
            job["result"] = generate(p.label, p.grain, basis, company, progress=prog)
            job.update(status="done", progress=1.0, message="Ready")
        except Exception as ex:  # report failure to UI rather than crash the worker
            job.update(status="error", message=f"{type(ex).__name__}: {ex}")

    _pool.submit(run)
    return job


def _video_hook(period, basis, company, source):
    if not RENDER:
        return {"status": "not rendered on this host",
                "message": "Rendering new videos is switched off on this hosted demo, so the closest ready-made briefing "
                           "opens instead. Run the agent locally to render any period."}
    return {k: v for k, v in start_job(period, basis, company, source).items()
            if k in ("id", "status", "period_display", "report_id")}


chat.VIDEO_HOOK = _video_hook


class ChatIn(BaseModel):
    messages: list[dict]


class ReportIn(BaseModel):
    period: str | None = None
    grain: str = "quarter"
    basis: str = "prior"
    company: str | None = None


class CommentIn(BaseModel):
    period: str
    note: str
    company: str | None = None
    account_group: str | None = None
    author: str = "Finance"


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/api/meta")
def meta():
    e = get_engine()
    lm = e.wh.last_month
    groups = sorted({m["group"] for m in e.wh.accounts.values() if m["category"] in ("income", "cost_of_sales", "operating_expenses")})
    periods = {"month": [], "quarter": []}
    for g in periods:
        p = latest_complete(g, lm)
        for _ in range(12 if g == "month" else 8):
            periods[g].append({"label": p.label, "display": p.display})
            p = p.prior()
    return {"companies": e.wh.companies, "latest": {g: latest_complete(g, lm).label for g in ("month", "quarter", "fy", "ytd")},
            "data_to": Period("month", lm, lm).display, "data_from": Period("month", e.wh.first_month, e.wh.first_month).display,
            "periods": periods, "account_groups": groups, "llm": llm.llm_enabled(), "model": llm.MODEL if llm.llm_enabled() else None}


@app.get("/api/overview")
def overview(grain: str = "quarter", basis: str = "prior", company: str | None = None):
    """KPI tiles + sparklines + 'needs attention' items for the home screen."""
    e = get_engine()
    p = latest_complete(grain, e.wh.last_month)
    try:
        cmp = e.compare(p, basis, company)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    tiles = []
    for k in ("revenue", "cost_of_sales", "operating_expenses", "gross_margin", "net_profit", "net_margin"):
        tr = e.trend(k, grain, 8, p, company)["points"]
        tiles.append({"key": k, **cmp["metrics"][k], "trend": [pt["value"] for pt in tr], "labels": [pt["label"] for pt in tr]})
    flags = e.anomalies(p, basis, company)["flags"][:4]
    comp = e.company_breakdown(p, basis) if not company else []
    n_hist = 0 if grain == "quarter" else 36
    hist = {k: e.trend(k, grain, n_hist, p, company)["points"] for k in ("revenue", "cost_of_sales", "gross_profit", "operating_expenses", "net_profit", "net_margin")}
    bridge = e.drivers("net_profit", p, basis, company=company)
    movers = {m: [{k: i[k] for k in ("name", "current", "previous", "delta", "pct", "share_of_change")}
                  for i in e.drivers(m, p, basis, "group", company)["items"][:6]]
              for m in ("revenue", "cost_of_sales", "operating_expenses")}
    return {"period": p.label, "period_display": p.display, "compare_display": cmp["compare_display"],
            "compare_name": cmp["compare_name"], "tiles": tiles, "flags": flags,
            "history": {"labels": [x["label"] for x in hist["revenue"]], **{k: [x["value"] for x in v] for k, v in hist.items()}},
            "bridge": {"start": bridge["start"], "end": bridge["end"], "steps": bridge["steps"]}, "movers": movers,
            "companies": [{"id": c["company"], "name": c["name"], "revenue": c["revenue"], "net_margin": c["net_margin"]} for c in comp]}


@app.post("/api/chat")
def chat_endpoint(body: ChatIn):
    return chat.answer(body.messages)


@app.post("/api/reports")
def create_report(body: ReportIn):
    if not RENDER:
        raise HTTPException(503, "Video rendering is switched off on this host. Run the agent locally to render.")
    try:
        return start_job(body.period, body.basis, body.company, "ui", body.grain)
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@app.get("/api/jobs")
def jobs():
    return sorted(_jobs.values(), key=lambda j: j["id"])


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in _jobs:
        raise HTTPException(404, "job not found")
    return _jobs[jid]


@app.get("/api/reports")
def reports():
    return list_reports()


@app.get("/api/commentary")
def get_commentary(period: str | None = None):
    return get_engine().wh.commentary(period)


@app.post("/api/commentary")
def add_commentary(body: CommentIn):
    e = get_engine()
    label = e.period(body.period).label
    cid = e.wh.add_commentary(label, body.note, body.company, body.account_group, body.author)
    return {"id": cid, "period": label}
