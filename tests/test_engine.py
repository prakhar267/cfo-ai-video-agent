"""Core correctness tests: periods, KPI maths, driver reconciliation, guardrail."""
import pytest

from cfo_agent.analytics import get_engine
from cfo_agent.chat import answer, run_tool
from cfo_agent.llm import check_numbers
from cfo_agent.narrative import build_report
from cfo_agent.periods import parse_period, ym


@pytest.fixture(scope="module")
def e():
    return get_engine()


def test_period_parsing():
    last = ym(2026, 11)
    q = parse_period("FY2027-Q1", last)
    assert (q.start, q.end) == (ym(2026, 7), ym(2026, 9))
    assert q.prior().label == "FY2026-Q4"
    assert q.same_last_year().label == "FY2026-Q1"
    assert parse_period("Q2 FY2026", last).label == "FY2026-Q2"
    assert parse_period("2026-01", last).prior().label == "2025-12"
    assert parse_period("FY2027-YTD", last).end == last


def test_kpi_identities(e):
    k = e.kpis(e.period("FY2026"))
    assert k["gross_profit"] == pytest.approx(k["revenue"] - k["cost_of_sales"])
    assert k["ebitda"] == pytest.approx(k["gross_profit"] - k["operating_expenses"])
    assert k["net_profit"] == pytest.approx(k["ebitda"] - k["depreciation"] - k["interest"] - k["income_tax"])


def test_group_equals_sum_of_companies(e):
    p = e.period("FY2027-Q1")
    group = e.kpis(p)["revenue"]
    assert group == pytest.approx(sum(e.kpis(p, c)["revenue"] for c in e.wh.companies))


@pytest.mark.parametrize("metric", ["revenue", "cost_of_sales", "operating_expenses"])
@pytest.mark.parametrize("by", ["group", "account", "company"])
def test_drivers_reconcile_to_total(e, metric, by):
    d = e.drivers(metric, e.period("FY2027-Q1"), "prior", by, top=100)
    assert sum(i["delta"] for i in d["items"]) == pytest.approx(d["total_delta"], abs=0.01)
    assert sum(i["share_of_change"] for i in d["items"]) == pytest.approx(100, abs=0.01)
    assert d["total_delta"] == pytest.approx(e.compare(e.period("FY2027-Q1"))["metrics"][metric]["delta"], abs=0.01)


def test_customer_drivers_reconcile(e):
    d = e.drivers("revenue", e.period("FY2027-Q1"), "yoy", "customer", top=10_000)
    assert sum(i["delta"] for i in d["items"]) == pytest.approx(d["total_delta"], abs=0.01)


def test_net_profit_bridge(e):
    b = e.drivers("net_profit", e.period("FY2027-Q1"))
    assert b["start"] + sum(s["impact"] for s in b["steps"]) == pytest.approx(b["end"])


def test_injected_events_are_detected(e):
    flags = {f["group"] for f in e.anomalies(e.period("FY2027-Q1"))["flags"]}
    assert {"Marketing", "Employee Costs"} <= flags  # campaign + new hires seeded in the synthetic data


def test_history_rank(e):
    r = e.history_rank("revenue", e.period("FY2027-Q1"))
    assert r["of"] >= 30 and 1 <= r["rank"] <= r["of"]


def test_report_has_all_slides(e):
    rep = build_report(e, e.period("FY2027-Q1"))
    keys = [s["key"] for s in rep["slides"]]
    # hook, the six sections of dashboard page 4 in order, then twist, recap and next step
    assert keys == ["hook", "kpis", "pnl", "opex", "cos", "receivables", "customers", "twist", "recap", "cta"]
    assert all(s["narration"] for s in rep["slides"])


def test_numbers_guardrail():
    facts = "Revenue rose +$300.7K (+8.2%) to $3.98M."
    assert check_numbers("Revenue climbed 8.2% to $3.98M, adding $300.7K.", facts) == []
    assert check_numbers("Revenue climbed 9% to $4.0M.", facts) == ["$4.0M", "9%"]


def test_chat_offline(monkeypatch):
    monkeypatch.setenv("CFO_LLM", "off")
    r = answer([{"role": "user", "content": "Why did operating expenses rise last quarter?"}])
    assert r["mode"] == "offline" and "Employee Costs" in r["reply"]
    assert any(t["name"] == "get_drivers" for t in r["tool_calls"])


def test_tools_validate_inputs():
    with pytest.raises(ValueError):
        run_tool("get_kpis", {"period": "FY2035-Q1", "basis": "prior", "company": None})


def test_chat_offline_drills_into_named_driver(monkeypatch):
    monkeypatch.setenv("CFO_LLM", "off")
    r = answer([{"role": "user", "content": "Why did Marketing move in Q1 FY2027?"}])
    assert "Marketing (Operating Expenses)" in r["reply"] and "Company B" in r["reply"]


def test_overview_endpoint():
    from fastapi.testclient import TestClient

    from cfo_agent.api import app
    o = TestClient(app).get("/api/overview?grain=month&basis=yoy").json()
    assert o["period_display"] == "November 2026" and len(o["tiles"]) == 6 and o["companies"]
