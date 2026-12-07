"""Page-4 briefing: receivables maths, short plain-English script, follow-up questions."""
import pytest

from cfo_agent.analytics import get_engine
from cfo_agent.llm import check_numbers
from cfo_agent.narrative import build_report
from cfo_agent.video.slides import ANIM_FRAMES, draw


@pytest.fixture(scope="module")
def e():
    return get_engine()


@pytest.mark.parametrize("company", [None, "A", "D"])
def test_receivable_buckets_sum_to_total(e, company):
    ar = e.receivables(e.period("FY2027-YTD"), "yoy", company)
    assert sum(b["amount"] for b in ar["buckets"]) == pytest.approx(ar["total"])
    assert sum(c["balance"] for c in ar["customers"]) == pytest.approx(ar["total"])
    assert ar["overdue"] == pytest.approx(ar["total"] - ar["buckets"][0]["amount"])
    assert 10 < ar["dso"] < 90


def test_group_receivables_equal_sum_of_companies(e):
    end = e.period("FY2027-Q1").end
    group = e.wh.aged_receivables(end)["total"]
    assert group == pytest.approx(sum(e.wh.aged_receivables(end, c)["total"] for c in e.wh.companies))


def test_top_customers_share(e):
    t = e.top_customers(e.period("FY2027-YTD"), "yoy", "A")
    assert len(t["items"]) == 5 and t["items"][0]["revenue"] >= t["items"][-1]["revenue"]
    assert t["top_share"] == pytest.approx(sum(i["share"] for i in t["items"]))


@pytest.mark.parametrize("period,basis,company", [("FY2027-YTD", "yoy", "A"), ("FY2027-Q1", "prior", None),
                                                  ("2026-11", "yoy", None), ("FY2026", "prior", "D")])
def test_script_is_short_plain_and_has_followups(e, period, basis, company):
    rep = build_report(e, e.period(period), basis, company)
    words = sum(len(s.split()) for sl in rep["slides"] for s in sl["narration"])
    assert words < 240  # about two minutes of speech
    text = " ".join(s for sl in rep["slides"] for s in sl["narration"])
    for jargon in ("σ", "z-score", " pp", "EBITDA"):
        assert jargon not in text
    assert 4 <= len(rep["followups"]) <= 6 and all(q.endswith("?") for q in rep["followups"])


def test_slides_draw_at_start_and_end(e, tmp_path):
    rep = build_report(e, e.period("FY2027-Q1"))
    for i, s in enumerate(rep["slides"], 1):
        for t in (0.0, 1.0):
            assert draw(rep, s, i, len(rep["slides"]), t, tmp_path / f"{i}_{t}.png").stat().st_size > 10_000
    assert ANIM_FRAMES >= 20


def test_followups_are_answered_offline(e, monkeypatch):
    from cfo_agent.chat import answer
    monkeypatch.setenv("CFO_LLM", "off")
    rep = build_report(e, e.period("FY2027-Q1"))
    for q in rep["followups"]:
        r = answer([{"role": "user", "content": f"{q} ({rep['period_display']})"}])
        assert r["tool_calls"] and "$" in r["reply"]


def test_guardrail_still_accepts_template_numbers(e):
    rep = build_report(e, e.period("FY2027-Q1"))
    for s in rep["slides"]:
        assert check_numbers(" ".join(s["narration"]), " ".join(s["narration"])) == []
