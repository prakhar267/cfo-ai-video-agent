"""Story-style page-4 briefing and custom videos: receivables maths, script, slides, custom points."""
import time

import pytest

from cfo_agent.analytics import get_engine
from cfo_agent.llm import check_numbers
from cfo_agent.narrative import build_report, match_point
from cfo_agent.report import report_id
from cfo_agent.video.render import render_slides_only
from cfo_agent.video.slides import draw, frames_for

BOARD = ["Revenue growth came from new advisory clients", "Wages went up after the July hiring",
         "We must chase overdue invoices", "Thank the team for a record quarter"]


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


def test_standard_story_covers_every_page4_section(e):
    rep = build_report(e, e.period("FY2027-YTD"), "yoy", "A")
    kinds = {s["key"]: s for s in rep["slides"]}
    m = kinds["kpis"]["data"]["metrics"]
    assert {"revenue", "gross_profit", "gross_margin", "operating_expenses", "net_profit", "net_margin"} <= set(m)
    assert {"total", "overdue", "dso"} <= set(kinds["kpis"]["data"]["receivables"])            # a. KPI cards
    months = kinds["pnl"]["data"]["months"]
    assert [x["label"] for x in months] == ["Jul", "Aug", "Sep", "Oct", "Nov"]                 # b. P&L chart view
    assert all({"revenue", "operating_expenses", "net_profit"} <= set(x) for x in months)
    opex = kinds["opex"]["data"]["lines"]
    assert opex[0]["name"] == "Wages and super" and all("share_of_revenue" in x for x in opex)  # c. accounts
    assert kinds["opex"]["data"]["lead"]["name"] == "Employee Costs"
    assert {x["name"] for x in kinds["cos"]["data"]["lines"]} >= {"Subcontractors", "Purchases"}  # d.
    assert len(kinds["receivables"]["data"]["receivables"]["buckets"]) == 5                     # e.
    assert len(kinds["customers"]["data"]["top"]["items"]) == 5                                  # f.
    total = sum(x["current"] for x in opex)
    assert total == pytest.approx(m["operating_expenses"]["current"])  # account lines reconcile to the total


@pytest.mark.parametrize("period,basis,company", [("FY2027-YTD", "yoy", "A"), ("FY2027-Q1", "prior", None),
                                                  ("2026-11", "yoy", None), ("FY2026", "prior", "D")])
def test_story_script_is_plain_and_sized(e, period, basis, company):
    rep = build_report(e, e.period(period), basis, company)
    words = sum(len(s.split()) for sl in rep["slides"] for s in sl["narration"])
    assert 330 < words < 560  # about 2.5 to 3.3 minutes of speech
    text = " ".join(s for sl in rep["slides"] for s in sl["narration"])
    for jargon in ("σ", "z-score", " pp", "EBITDA"):
        assert jargon not in text
    assert rep["slides"][0]["narration"][-1].endswith("Let's find out.")  # the hook asks, the story answers
    assert 4 <= len(rep["followups"]) <= 6 and all(q.endswith("?") for q in rep["followups"])
    assert len({s["key"] for s in rep["slides"]}) == len(rep["slides"])  # unique keys for the Claude polish step


def test_custom_story_one_chapter_per_point(e):
    rep = build_report(e, e.period("FY2027-Q1"), prompt="Board update on Q1: what went well", points=BOARD)
    keys = [s["key"] for s in rep["slides"]]
    assert keys == ["hook", "point1", "point2", "point3", "point4", "recap", "cta"]
    assert [s["title"] for s in rep["slides"][1:5]] == BOARD
    assert rep["title"] == "Board update on Q1" and rep["custom"] and rep["points"] == BOARD
    p1, p2, p3, p4 = rep["slides"][1:5]
    assert p1["data"]["group"] == "Advisory & Consulting" and p2["data"]["group"] == "Employee Costs"
    assert p3["kind"] == "receivables"
    assert p4["kind"] == "card" and p4["data"]["style"] == "message"      # no data match: the user's own words
    assert "highest revenue" in " ".join(p4["narration"])                # ...with the "record" claim checked
    assert any("actually came from" in s for s in p1["narration"])        # a claim the accounts contradict is corrected


def test_custom_point_number_that_disagrees_is_corrected(e):
    rep = build_report(e, e.period("FY2027-Q1"), points=["Wages went up 40% after hiring"])
    text = " ".join(rep["slides"][1]["narration"])
    assert "40%" not in text and "The accounts show 17.3%." in text


def test_match_point_topics(e):
    assert match_point(e, "Chase overdue invoices") == ("receivables", None)
    assert match_point(e, "Company B had a great quarter") == ("company", "B")
    assert match_point(e, "Marketing spend paid off") == ("group", "Marketing")
    assert match_point(e, "Margins are under pressure") == ("profit", None)
    assert match_point(e, "Welcome our new CFO") == ("message", None)


def test_report_id_changes_with_points():
    base = report_id("FY2027-Q1", "prior", None)
    a = report_id("FY2027-Q1", "prior", None, BOARD)
    assert base == "GROUP_FY2027-Q1_prior" and a.startswith(base + "_custom_") and len(a) == len(base) + 14
    assert a != report_id("FY2027-Q1", "prior", None, BOARD[:2])


@pytest.mark.parametrize("custom", [False, True])
def test_slides_draw_at_start_middle_and_end(e, tmp_path, custom):
    rep = build_report(e, e.period("FY2027-Q1"), points=BOARD if custom else None)
    for i, s in enumerate(rep["slides"], 1):
        for t in (0.0, 0.3, 0.6, 1.0):
            assert draw(rep, s, i, len(rep["slides"]), t, tmp_path / f"{i}_{t}.png").stat().st_size > 5_000
        assert frames_for(s) >= 30


def test_render_slides_only_is_fast_and_contained(e, tmp_path):
    rep = build_report(e, e.period("FY2027-Q1"), points=BOARD)
    t = time.time()
    paths = render_slides_only(rep, tmp_path / "out")
    assert time.time() - t < 15 and len(paths) == len(rep["slides"])
    assert all(p.exists() and tmp_path in p.parents for p in paths) and (tmp_path / "out" / "report.json").exists()


def test_followups_are_answered_offline(e, monkeypatch):
    from cfo_agent.chat import answer
    monkeypatch.setenv("CFO_LLM", "off")
    rep = build_report(e, e.period("FY2027-Q1"))
    for q in rep["followups"]:
        r = answer([{"role": "user", "content": f"{q} ({rep['period_display']})"}])
        assert r["tool_calls"] and "$" in r["reply"]


def test_guardrail_still_accepts_template_numbers(e):
    for pts in (None, BOARD):
        rep = build_report(e, e.period("FY2027-Q1"), points=pts)
        for s in rep["slides"]:
            assert check_numbers(" ".join(s["narration"]), " ".join(s["narration"])) == []


# ------------------------------------------------------------------ motion-graphics engine (HyperFrames project)
@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="needs ffmpeg")
def test_motion_project_builds(tmp_path, monkeypatch):
    """The explainer-style composition: one timed scene per slide, word-by-word captions, a mixed audio track."""
    import json as _json
    import re as _re

    from cfo_agent.analytics import get_engine
    from cfo_agent.narrative import build_report
    from cfo_agent.video import motion

    monkeypatch.setenv("CFO_TTS", "silent")
    e = get_engine()
    rep = build_report(e, e.period("FY2027-Q1"), "prior", None, use_llm=False)
    plan = motion.build_project(rep, tmp_path, provider="silent")
    page = (tmp_path / "index.html").read_text()
    assert len(plan["scenes"]) == len(rep["slides"]) and page.count('class="scene clip"') == len(rep["slides"])
    assert len(plan["cues"]) == sum(len(s["narration"]) for s in rep["slides"])  # one cue per sentence, in order
    assert (tmp_path / "mix.wav").stat().st_size > 1000 and (tmp_path / "scenes.js").exists()
    p = _json.loads(_re.search(r"window.PLAN = (\{.*?\});</script>", page).group(1))
    starts = [s["start"] for s in p["scenes"]]
    assert starts == sorted(starts) and p["scenes"][-1]["end"] == p["total"]
    assert all(c["s"] < c["e"] and c["w"] == sorted(c["w"]) for c in p["caps"])


def test_hindi_narration_keeps_figures():
    """The Hindi video tells the same story with the same figures, in Devanagari."""
    from cfo_agent.analytics import get_engine
    from cfo_agent.narrative import build_report
    from cfo_agent.narrative_hi import speak, translate
    e = get_engine()
    en = build_report(e, e.period("FY2027-YTD"), "yoy", "A", use_llm=False)
    hi = translate(en)
    assert [s["key"] for s in hi["slides"]] == [s["key"] for s in en["slides"]]
    text = " ".join(" ".join(s["narration"]) for s in hi["slides"])
    assert any("ऀ" <= ch <= "ॿ" for ch in text) and "$2.72M" in text
    assert speak("Revenue $2.72M, 14.7%") == "Revenue 2.72 मिलियन डॉलर, 14.7 प्रतिशत"
