"""Orchestrates one video report: engine -> narrative -> (LLM polish) -> slides -> TTS -> MP4."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path

from cfo_agent import llm
from cfo_agent.analytics import get_engine
from cfo_agent.narrative import build_report
from cfo_agent.video import tts
from cfo_agent.video.render import render_video

REPORTS_DIR = Path(os.environ.get("CFO_REPORTS", Path(__file__).resolve().parent.parent / "reports"))


def report_id(period: str, basis: str, company: str | None, points: list[str] | None = None,
              prompt: str | None = None, narrator: str | None = None) -> str:
    rid = f"{company or 'GROUP'}_{period}_{basis}"
    if narrator and narrator != tts.DEFAULT_NARRATOR:  # the same briefing read by another narrator
        rid += f"_{narrator}"
    if points:  # a custom video from a prompt and points gets its own folder
        rid += "_custom_" + hashlib.sha1(json.dumps([prompt or "", list(points)]).encode()).hexdigest()[:6]
    return rid


def generate(period: str | None = None, grain: str = "quarter", basis: str = "prior", company: str | None = None,
             polish: bool | None = None, tts_provider: str | None = None, progress=None, *,
             prompt: str | None = None, points: list[str] | None = None, narrator: str | None = None) -> dict:
    """Render one video. With ``points`` (and an optional ``prompt``) it is a custom story, one chapter per point."""
    engine = get_engine()
    p = engine.period(period, grain)
    points = [x for x in (points or []) if x and x.strip()] or None
    narrator = narrator or tts.DEFAULT_NARRATOR
    if narrator not in tts.NARRATORS:
        raise ValueError(f"Unknown narrator '{narrator}'. Use one of: {', '.join(tts.NARRATORS)}")
    tts_provider = tts_provider or os.environ.get("CFO_TTS") or None
    voice_provider, voice = tts.narrator_voice(narrator)
    if tts_provider and voice_provider and tts_provider != voice_provider:
        voice = None  # an explicit --tts engine reads with its own default voice
    else:
        tts_provider = tts_provider or voice_provider
    rid = report_id(p.label, basis, company, points, prompt, narrator)
    out = REPORTS_DIR / rid
    started = time.time()
    if progress:
        progress(0.02, "Computing KPIs and drivers")
    report = build_report(engine, p, basis, company, prompt=prompt, points=points)
    if voice:
        report["voice"] = voice
    if tts.NARRATORS[narrator].get("lang") == "hi":  # the same story, told in Hindi
        from cfo_agent.narrative_hi import translate
        report = translate(report)
    log: list[str] = []
    use_llm = llm.llm_enabled() if polish is None else polish
    if use_llm:
        if progress:
            progress(0.05, f"Polishing narration with {llm.MODEL}")
        report, log = llm.polish_narration(report)
    else:
        log.append("Narration: deterministic templates (no LLM credentials or CFO_LLM=off)")
    result = render_video(report, out, tts_provider, progress)
    meta = {"id": rid, "entity": report["entity"], "period": p.label, "period_display": p.display,
            "compare_display": report["compare_display"], "basis": basis, "company": company,
            "title": report["title"], "prompt": report["prompt"], "points": report["points"],
            "narrator": narrator, "narrator_label": tts.NARRATORS[narrator]["label"],
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds_to_build": round(time.time() - started, 1),
            "narration_log": log, **result}
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    notify(meta)
    return meta


def list_reports() -> list[dict]:
    if not REPORTS_DIR.exists():
        return []
    out = []
    for m in REPORTS_DIR.glob("*/meta.json"):
        try:
            out.append(json.loads(m.read_text()))
        except json.JSONDecodeError:
            continue
    return sorted(out, key=lambda r: r["generated_at"], reverse=True)


def notify(meta: dict) -> None:
    """Optional delivery: post a message to a Slack/Teams/Google Chat incoming webhook."""
    url = os.environ.get("CFO_NOTIFY_WEBHOOK")
    if not url:
        return
    base = os.environ.get("CFO_PUBLIC_URL", "http://localhost:8000")
    text = (f"New CFO video report: {meta['entity']} {meta['period_display']} vs {meta['compare_display']} "
            f"({meta['duration_s']:.0f}s) - {base}/reports/{meta['id']}/{meta['video']}")
    req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:  # delivery must never break generation
        meta.setdefault("narration_log", []).append(f"notify failed: {e}")
