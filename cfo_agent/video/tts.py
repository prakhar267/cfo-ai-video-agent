"""Text-to-speech providers.

  kokoro  Kokoro 82M neural voice (default English narrator, af_heart). Free, open source (Apache 2.0),
          runs locally on Mac or Linux: pip install -r requirements-voice.txt (and espeak-ng).
  say     macOS built-in voices (Indian English and Hindi narrators; fallback when Kokoro is missing)
  espeak  espeak-ng (Linux / Docker / GitHub Actions)
  silent  no audio, timed by word count (CI smoke tests)

Kokoro reads a whole slide in one pass (natural flow between sentences) and reports when each sentence
starts and ends, so captions and on-screen reveals stay in sync (``synth_slide``).
"""
from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import wave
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


_MONEY = re.compile(r"([+\-]?)\$(\d[\d,]*(?:\.\d+)?)(?:\s?([KMB])\b)?")  # the space after "$32" stays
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


# Narrator choices for the video. "english" is the default: Kokoro's af_heart voice, or the best system voice
# where Kokoro is not installed. A Hindi voice reading English gives Hindi-accented English.
DEFAULT_NARRATOR = "english"
NARRATORS = {
    "english": {"voice": os.environ.get("CFO_KOKORO_VOICE", "af_heart"), "label": "English", "provider": "kokoro"},
    "indian_english": {"voice": "Aman (English (India))", "label": "Indian English", "provider": "say"},
    "hindi": {"voice": "Lekha", "label": "हिन्दी", "lang": "hi", "provider": "say"},  # narrative_hi.translate
}


def kokoro_available() -> bool:
    return importlib.util.find_spec("kokoro") is not None and bool(shutil.which("espeak-ng") or shutil.which("espeak"))


def narrator_voice(narrator: str | None) -> tuple[str | None, str | None]:
    """(provider, voice) for a narrator; falls back to the system voice when its provider is not installed."""
    n = NARRATORS[narrator or DEFAULT_NARRATOR]
    if n.get("provider") == "kokoro":
        return ("kokoro", n["voice"]) if kokoro_available() else (None, None)
    if n.get("provider") == "say" and not shutil.which("say"):
        return None, None
    return n.get("provider"), n["voice"]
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


# ---------------------------------------------------------------- Kokoro (neural, local)
KOKORO_SR = 24000
_PIPES: dict = {}


def spoken_full(text: str) -> str:
    """Every figure written out in words for the neural voice: '$3.98M' -> 'three point nine eight million
    dollars', 'Q1 FY2027' -> 'quarter one, F Y twenty twenty seven', '8.2%' -> 'eight point two percent'."""
    t = re.sub(r"\bQ([1-4])\b", lambda m: "quarter " + _ONES[int(m.group(1))] + ",", text)
    t = _speakable(t).replace("&", "and")
    t = re.sub(r"(\d)\s?%", r"\1 percent", t)
    t = _num_words(t)
    return re.sub(r",\s*,", ",", re.sub(r"\s+", " ", t)).strip()


def _kokoro_pipe(voice: str):
    from kokoro import KPipeline  # imported lazily: heavy, and optional
    lang = voice[0] if voice[:1] in "abefhijpz" else "a"  # af_heart -> 'a' (US English), bf_* -> 'b' (UK), hf_* -> Hindi
    if lang not in _PIPES:
        _PIPES[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    return _PIPES[lang]


def _kokoro_runs(spoken: str, voice: str):
    """Yield (audio, tokens) per chunk Kokoro makes (one chunk unless the text is very long)."""
    for r in _kokoro_pipe(voice)(spoken, voice=voice, split_pattern=None):
        yield r.audio.numpy(), list(r.tokens or [])


def _write_pcm(audio, path: Path) -> Path:
    import numpy as np
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(KOKORO_SR)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    return path


def synth_slide(sentences: list[str], voice: str | None = None):
    """Read a whole slide in one pass. Returns (audio at 24 kHz, [(start, end) seconds per caption line]),
    or None when the boundaries cannot be matched (the caller then reads line by line).
    A caption line may hold more than one sentence ("Not quite. Net profit fell 4.4%.")."""
    import numpy as np
    voice = voice or NARRATORS[DEFAULT_NARRATOR]["voice"]
    spoken = [spoken_full(x) for x in sentences]
    # sentences per caption line: one per . ? ! (figures are already words, so no decimal points remain)
    counts = [len(re.findall(r"[.!?…]+", x)) + (0 if re.search(r"[.!?…]$", x) else 1) for x in spoken]
    chunks, segs, offset, cur = [], [], 0.0, None
    for audio, tokens in _kokoro_runs(" ".join(spoken), voice):
        for tk in tokens:
            if tk.start_ts is None or tk.end_ts is None:
                continue
            if cur is None and re.search(r"\w", tk.text):
                cur = offset + tk.start_ts
            if cur is not None and re.search(r"[.!?…]$", tk.text):  # "." or a word with it attached ("A.")
                segs.append((cur, offset + tk.end_ts))
                cur = None
        if cur is not None and tokens:  # a chunk that ends without punctuation
            last = [t for t in tokens if t.end_ts is not None]
            if last:
                segs.append((cur, offset + last[-1].end_ts))
                cur = None
        chunks.append(audio)
        offset += len(audio) / KOKORO_SR
    if sum(counts) != len(segs):
        return None
    spans, i = [], 0
    for c in counts:
        spans.append((segs[i][0], segs[i + c - 1][1]))
        i += c
    return np.concatenate(chunks).astype(np.float32), spans


def synth(text: str, out_base: Path, provider: str | None = None, voice: str | None = None) -> Path:
    provider = provider or pick_provider()
    if provider == "kokoro":
        import numpy as np
        voice = voice if voice and re.fullmatch(r"[a-z][fm]_\w+", voice) else NARRATORS[DEFAULT_NARRATOR]["voice"]
        audio = np.concatenate([a for a, _ in _kokoro_runs(spoken_full(text), voice)])
        return _write_pcm(audio, out_base.with_suffix(".wav"))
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
