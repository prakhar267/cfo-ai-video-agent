"""The narrator's text normalisation, and (when Kokoro is installed) whole-slide timing."""
import pytest

from cfo_agent.video import tts


def test_spoken_full_writes_figures_as_words():
    s = tts.spoken_full("Revenue was $32 of every $100 & margin hit 8.2% in Q1.")
    assert "$" not in s and "%" not in s and "&" not in s
    assert "dollars of" in s  # the space after a money figure is kept
    assert "percent" in s and "quarter one" in s and " and " in s


def test_default_narrator_is_kokoro_af_heart():
    n = tts.NARRATORS[tts.DEFAULT_NARRATOR]
    assert n["provider"] == "kokoro" and n["voice"].startswith(("af_", "am_", "bf_", "bm_"))
    provider, voice = tts.narrator_voice(None)
    assert (provider, voice) == (("kokoro", n["voice"]) if tts.kokoro_available() else (None, None))


@pytest.mark.skipif(not tts.kokoro_available(), reason="Kokoro or espeak-ng not installed")
def test_synth_slide_times_every_caption_line():
    lines = ["Revenue came in at $1.2M. That's up 8%.", "Where did the money go?", "Let's find out."]
    got = tts.synth_slide(lines, "af_heart")
    assert got is not None
    audio, spans = got
    assert len(spans) == len(lines)
    total = len(audio) / tts.KOKORO_SR
    assert all(0 <= a < b <= total + 0.05 for a, b in spans)
    assert all(spans[i][1] <= spans[i + 1][0] + 1e-6 for i in range(len(spans) - 1))
