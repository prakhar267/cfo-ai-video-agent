"""Claude integration: client factory + narration polishing with a numbers guardrail.

Credentials (first match wins):
  * CFO_VERTEX_PROJECT set      -> Claude on Google Cloud Vertex AI (fits the existing GCP estate)
  * ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN / `ant auth login` profile -> Claude API
Set CFO_LLM=off to force the fully deterministic (no-LLM) mode.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

MODEL = os.environ.get("CFO_MODEL", "claude-opus-5-5")


_unusable = False  # set once Claude's credentials have failed, so later questions skip it


def mark_unusable() -> None:
    global _unusable
    _unusable = True


def llm_enabled() -> bool:
    if _unusable:
        return False
    mode = os.environ.get("CFO_LLM", "auto").lower()
    if mode == "off":
        return False
    if mode == "on":
        return True
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("CFO_VERTEX_PROJECT") or (Path.home() / ".config" / "anthropic").exists())


def is_vertex() -> bool:
    return bool(os.environ.get("CFO_VERTEX_PROJECT"))


_client = None


def get_client():
    global _client
    if _client is None:
        import anthropic
        if is_vertex():
            _client = anthropic.AnthropicVertex(project_id=os.environ["CFO_VERTEX_PROJECT"],
                                                region=os.environ.get("CFO_VERTEX_REGION", "global"))
        else:
            _client = anthropic.Anthropic()
    return _client


def create_message(**kwargs):
    """messages.create with refusal fallback enabled where the platform supports it."""
    client = get_client()
    if is_vertex():
        return client.messages.create(model=MODEL, **kwargs)
    return client.beta.messages.create(model=MODEL, betas=["server-side-fallback-2026-07-01"],
                                       fallbacks="default", **kwargs)


# --------------------------------------------------------------------------- guardrail
_NUM = re.compile(r"[+\-]?\$?\d[\d,]*(?:\.\d+)?\s?(?:pp|[KMB%])?")


def numbers_in(text: str) -> set[str]:
    out = set()
    for tok in _NUM.findall(text):
        t = tok.replace(" ", "").replace(",", "").lstrip("+")
        if t.startswith("-"):
            t = t[1:]
        out.add(t)
    return out


def check_numbers(candidate: str, allowed_text: str) -> list[str]:
    """Return numbers present in candidate that are NOT present in allowed_text."""
    allowed = numbers_in(allowed_text)
    return sorted(n for n in numbers_in(candidate) if n not in allowed)


POLISH_SYSTEM = """You are the script editor for a short executive video briefing for Finance leadership \
(CFO, financial controllers). You receive slide-by-slide draft narration generated from audited figures.

Rewrite each slide's narration as a storytelling explainer for busy leaders: conversational, second person ("you", "your business"), a hook, rhetorical questions answered straight away, contrasts ("but here's the catch"), and everyday analogies, while staying precise:
- Keep every figure exactly as written (same rounding, same sign, same units). Do not add, derive or round any number.
- You may reorder, merge or drop sentences, but keep the key movements and their drivers.
- Never speculate about business reasons (the "why"): the data shows which accounts moved, not why. Where the draft \
asks management to confirm a driver, keep that request.
- One idea per sentence, short punchy sentences (4-22 words), plain spoken English, no jargon, no bullet points, no markdown.
- Keep any quoted talking points from the user and any 'the accounts show' corrections.
- Keep roughly the same number of sentences per slide (the video shows one sentence per caption)."""


def polish_narration(report: dict) -> tuple[dict, list[str]]:
    """Ask Claude to improve narration; returns (report, log). Falls back per slide on any guardrail failure."""
    log: list[str] = []
    draft = [{"key": s["key"], "title": s["title"], "narration": s["narration"]} for s in report["slides"]]
    schema = {
        "type": "object",
        "properties": {"slides": {"type": "array", "items": {
            "type": "object",
            "properties": {"key": {"type": "string"}, "narration": {"type": "array", "items": {"type": "string"}}},
            "required": ["key", "narration"], "additionalProperties": False}}},
        "required": ["slides"], "additionalProperties": False,
    }
    try:
        resp = create_message(
            max_tokens=16000,
            system=POLISH_SYSTEM,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": f"Report: {report['entity']} - {report['period_display']} vs "
                                                  f"{report['compare_display']}.\n\nDraft slides (JSON):\n{json.dumps(draft, indent=1)}"}],
        )
    except Exception as e:  # network / auth / rate limit -> keep deterministic script
        log.append(f"LLM polish skipped: {type(e).__name__}: {e}")
        return report, log
    if resp.stop_reason == "refusal":
        log.append("LLM polish declined by model; using template narration")
        return report, log
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        new = {s["key"]: s["narration"] for s in json.loads(text)["slides"]}
    except (json.JSONDecodeError, KeyError) as e:
        log.append(f"LLM polish returned unparsable output ({e}); using template narration")
        return report, log
    for s in report["slides"]:
        cand = new.get(s["key"])
        if not cand:
            continue
        bad = check_numbers(" ".join(cand), " ".join(s["narration"]))
        if bad:
            log.append(f"slide '{s['key']}': rejected rewrite, unverified numbers {bad}")
            continue
        s["narration_template"] = s["narration"]
        s["narration"] = [c.strip() for c in cand if c.strip()]
        log.append(f"slide '{s['key']}': polished by {MODEL}")
    return report, log
