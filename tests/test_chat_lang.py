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
