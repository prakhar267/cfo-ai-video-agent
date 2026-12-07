"""Regional-language chat: Hindi, Punjabi and Bengali questions get answers in the same language with the same figures."""
import pytest

from cfo_agent import i18n
from cfo_agent.chat import answer

OPEX_WHY = {
    "en": ("Why did overheads rise last quarter?", "rose"),
    "hi": ("पिछली तिमाही में खर्च क्यों बढ़ा?", "बढ़कर"),
    "pa": ("ਪਿਛਲੀ ਤਿਮਾਹੀ ਵਿੱਚ ਖਰਚ ਕਿਉਂ ਵਧਿਆ?", "ਵਧ ਕੇ"),
    "bn": ("গত ত্রৈমাসিকে খরচ কেন বাড়ল?", "বেড়ে"),
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("CFO_LLM", "off")


@pytest.mark.parametrize("lang", OPEX_WHY)
def test_same_answer_in_every_language(lang):
    q, verb = OPEX_WHY[lang]
    r = answer([{"role": "user", "content": q}])
    assert r["lang"] == lang and verb in r["reply"]
    assert "+$200.5K" in r["reply"] and "Employee Costs" in r["reply"]  # figures identical to the English answer


def test_detect_and_explicit_choice():
    assert i18n.detect("Why did revenue fall?") == "en"
    assert i18n.detect("राजस्व क्यों घटा?") == "hi"
    assert i18n.norm_lang("bn", "Why did revenue fall?") == "bn"  # the language picker wins


def test_native_digits_months_and_company():
    s = i18n.to_english("कंपनी डी का नवंबर २०२६ में मुनाफा", "hi")
    assert "company d" in s and "november 2026" in s and "profit" in s
    r = answer([{"role": "user", "content": "কোম্পানি ডি গত ত্রৈমাসিকে কেমন করেছে?"}])
    assert "Company D" in r["reply"] and "আয়" in r["reply"]


# ------------------------------------------------------------------ videos from a brief and points
from cfo_agent import chat  # noqa: E402


@pytest.mark.parametrize("text,n", [
    ("Make a video for the board on Q1 FY2027 with these points:\n- Revenue growth came from new clients\n- Wages went up after hiring", 2),
    ("Create a presentation for investors: revenue grew strongly; overheads need control; collections improved", 3),
    ("make a video 1. revenue up from new clients 2. wages rose after hiring 3. chase overdue invoices", 3),
])
def test_extract_points(text, n):
    prompt, points = chat.extract_points(text)
    assert len(points) == n and all(len(p.split()) >= 2 for p in points)


def test_plain_video_request_has_no_points():
    assert chat.extract_points("Make a video for November 2026 vs last year") == (None, None)


def test_custom_video_request_reaches_the_hook(monkeypatch):
    seen = {}
    monkeypatch.setattr(chat, "VIDEO_HOOK", lambda *a, **k: seen.update(args=a, **k) or {"status": "queued"})
    r = chat.answer([{"role": "user", "content": "Make a video for Q1 FY2027 with these points:\n- Revenue came from new clients this year\n- Chase overdue invoices"}])
    assert seen["args"][0] == "FY2027-Q1"  # "this year" inside a point does not change the period
    assert seen["points"] == ["Revenue came from new clients this year", "Chase overdue invoices"]
    assert r["video"]["status"] == "queued" and "2 chapters" in r["reply"]
