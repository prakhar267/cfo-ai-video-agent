"""Text-to-speech providers.

POC providers work offline with no API keys:
  say     macOS built-in voices (default on a Mac)
  espeak  espeak-ng (Linux / Docker / GitHub Actions)
  silent  no audio, timed by word count (CI smoke tests)

Production: add a provider for Google Cloud Text-to-Speech (Neural2/Studio voices,
fits the existing GCP estate) or ElevenLabs - implement ``synth(text, path)`` returning a WAV/AIFF path.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path


def pick_provider() -> str:
    p = os.environ.get("CFO_TTS")
    if p:
        return p
    if shutil.which("say"):
        return "say"
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        return "espeak"
    return "silent"


_PREFERRED = ("Aman (English (India))",  # natural Indian-English narrator voice on recent macOS
              "Ava (Premium)", "Zoe (Premium)", "Evan (Premium)", "Matilda (Premium)", "Ava (Enhanced)",
              "Zoe (Enhanced)", "Evan (Enhanced)", "Matilda (Enhanced)", "Karen (Enhanced)", "Samantha (Enhanced)")
_VOICE: str | None = None


def _best_voice() -> str:
    """The most natural installed English voice (Premium / Enhanced if the user downloaded one), else Samantha."""
    global _VOICE
    if _VOICE is None:
        try:
            out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        names = {m.group(1).strip() for ln in out.splitlines() if (m := re.match(r"^(.+?)\s+[a-z]{2,3}_[A-Z0-9]{2,3}\s", ln))}
        _VOICE = next((v for v in _PREFERRED if v in names), "Samantha")
    return _VOICE


_MONEY = re.compile(r"([+\-]?)\$(\d[\d,]*(?:\.\d+)?)\s?([KMB])?")
_UNITS = {"K": " thousand", "M": " million", "B": " billion", None: ""}


def _speakable(text: str) -> str:
    """Make finance shorthand read naturally: '-$262.4K' -> 'minus 262.4 thousand dollars'."""
    def money(m):
        sign = {"+": "plus ", "-": "minus "}.get(m.group(1), "")
        return f"{sign}{m.group(2)}{_UNITS[m.group(3)]} dollars"
    # the verb already carries the direction: "fell -$262K" is spoken "fell 262 thousand dollars"
    t = re.sub(r"\b((?:(?:increased|decreased|rose|fell|grew|declined|expanding|reducing|down|up|improving|slipping) by)"
               r"|fell|rose|grew|declined|up|down|rising|falling)\s+[+\-]", r"\1 ", text)
    t = _MONEY.sub(money, t)
    t = re.sub(r"\+(\d)", r"plus \1", t)
    t = re.sub(r"(?<![\w])-(\d)", r"minus \1", t)
    t = re.sub(r"\bpp\b", "percentage points", t)
    t = re.sub(r"\bFY(\d{4})", r"F Y \1", t)
    return t.replace("EBITDA", "ee-bit-dah").replace(" vs ", " versus ")


# Narrator choices for the video (macOS voices). A Hindi voice reading English gives Hindi-accented English.
NARRATORS = {
    "indian_english": {"voice": "Aman (English (India))", "label": "Indian English"},
    "hindi": {"voice": "Lekha", "label": "हिन्दी", "lang": "hi"},  # Hindi narration (narrative_hi.translate)
}
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _int_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    if n < 1000:
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " and " + _int_words(n % 100))
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if n >= size:
            rest = n % size
            return _int_words(n // size) + " " + name + ("" if rest == 0 else (" and " if rest < 100 else " ") + _int_words(rest))
    return str(n)


def _num_words(text: str) -> str:
    """'14.7' -> 'fourteen point seven', '2026' -> 'twenty twenty-six' (years), so a non-English voice says English numbers."""
    def one(m):
        whole, frac = m.group(1).replace(",", ""), m.group(2)
        n = int(whole)
        w = (_int_words(n // 100) + " " + _int_words(n % 100)) if 1990 <= n <= 2099 and not frac else _int_words(n)
        return w + (" point " + " ".join(_ONES[int(d)] for d in frac) if frac else "")
    return re.sub(r"(\d+(?:,\d{3})*)(?:\.(\d+))?", one, text)


def synth(text: str, out_base: Path, provider: str | None = None, voice: str | None = None) -> Path:
    provider = provider or pick_provider()
    spoken = _speakable(text)
    if provider == "say":
        path = out_base.with_suffix(".aiff")
        voice = voice or os.environ.get("CFO_VOICE") or _best_voice()
        if any(n.get("lang") == "hi" and n["voice"] == voice for n in NARRATORS.values()):
            from cfo_agent.narrative_hi import speak
            spoken = speak(text)
        subprocess.run(["say", "-v", voice, "-r", os.environ.get("CFO_VOICE_RATE", "188"), "-o", str(path), spoken], check=True)
        return path
    if provider == "espeak":
        path = out_base.with_suffix(".wav")
        exe = shutil.which("espeak-ng") or "espeak"
        subprocess.run([exe, "-v", os.environ.get("CFO_VOICE", "en-us"), "-s", "160", "-w", str(path), spoken], check=True)
        return path
    # silent: ~2.6 words per second
    path = out_base.with_suffix(".wav")
    dur = max(1.5, len(spoken.split()) / 2.6)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", f"{dur:.2f}", str(path)], check=True)
    return path
