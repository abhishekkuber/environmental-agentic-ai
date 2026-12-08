"""Tests for `find_precedents` (Phase 3 Part A, step A4; D-057).
Offline: case facts from the labels, registry from the CSVs, precedents from FakePrecedents (the 60 real
records with the typed fields). The search ranking itself is measured live (PB-002), not here.
Exercise content: fictional data.
"""
from __future__ import annotations

import json

import pytest

from src.common.precedent_facts import distance_band, drivers_from_findings
from src.tools.case_context import LABELS_DIR, LabelsProvider
from src.tools.contracts import ToolFailure
from src.tools.fakes import FakeEmbedder, FakePrecedents
from src.tools.registry import BY_NAME, Deps
from src.tools.registry_source import CsvRegistry
from src.tools.runner import run_tool

LABELS = {l["pack_id"]: l for l in (json.loads(p.read_text()) for p in sorted(LABELS_DIR.glob("*.json")))}
GOLD = [json.loads(l) for l in (LABELS_DIR.parent / "eval" / "precedents_gold.jsonl").read_text().splitlines()]
CASES, REG = LabelsProvider(), CsvRegistry()


def body_for(pack_id, **extra):
    lab = LABELS[pack_id]
    c1 = next(d for d in lab["documents"] if d["true_type"] == "C1")["fields"]
    key = "pm10_t_per_year" if lab["permit_type"] == "PT-1" else "abstraction_m3_per_year"
    return {"call_context": {"case_id": lab["case_id"]}, "activity": c1["activity_description"],
            "main_quantity": c1["declared"][key],
            "findings": [{"requirement": f["requirement"], "verdict": f["verdict"]} for f in lab["expected_findings"]],
            "monitoring_condition": any("monitoring" in c.lower() for c in lab["proposed_conditions"]), **extra}


def call(body, prec=None):
    d = Deps(cases=CASES, registry=REG, precedents=prec or FakePrecedents(), embedder=FakeEmbedder())
    status, text = run_tool(BY_NAME["find_precedents"], json.dumps(body), d)
    return status, json.loads(text)


# ---------- the worked example (D-057) ----------
def test_p2_004_close_match_then_same_reason_wins_the_tie():
    status, out = call(body_for("P2-004"))
    assert status == 200
    assert [p["id"] for p in out["precedents"]] == ["PREC-0056", "PREC-0042", "PREC-0045"]
    assert [p["score"] for p in out["precedents"]] == [12, 7, 7]
    assert all(p["outcome"] == "refused" for p in out["precedents"])
    assert out["case_facts"]["distance_band"] == "far" and out["case_facts"]["land_use"] == "coastal"


def test_tie_break_puts_same_reason_before_search_order():
    """Even if search ranks the approvals (tied at 7) first, the refused 'cap' decisions win the tie."""
    prec = FakePrecedents(order=["PREC-0053", "PREC-0079", "PREC-0042", "PREC-0045"])
    _, out = call(body_for("P2-004"), prec)
    assert [p["id"] for p in out["precedents"]][1:] == ["PREC-0042", "PREC-0045"]


# ---------- no hindsight, same permit type ----------
def test_never_a_later_decision_or_another_permit_type():
    for g in GOLD:
        _, out = call(body_for(g["pack_id"]))
        for p in out["precedents"]:
            assert p["decision_date"] < g["application_date"], g["pack_id"]
        assert all(p["id"] in FakePrecedents().docs for p in out["precedents"])


def test_second_lock_drops_what_the_index_should_not_have_returned():
    """PREC-0001 is PT-1; a leak into a PT-2 search must not come out of the tool (T5)."""
    _, out = call(body_for("P2-004", top=5), FakePrecedents(leak=["PREC-0001"]))
    assert "PREC-0001" not in [p["id"] for p in out["precedents"]]


def test_search_request_shape():
    prec = FakePrecedents()
    _, out = call(body_for("P2-004"), prec)
    sent = prec.bodies[0]
    assert sent["filter"] == "permit_type eq 'PT-2' and decision_date lt 2026-10-16T00:00:00Z"
    assert "quantity above the limit" in sent["search"] and "Saltmarsh" not in sent["search"]   # issue in, district out
    assert "queryType" not in sent                                                              # no semantic ranker
    assert sent["vectorQueries"][0]["fields"] == "summary_vector"


# ---------- reasons ----------
@pytest.mark.parametrize("findings, monitoring, expected", [
    ([("abstraction_cap", "not_met"), ("survey_age", "not_met")], False, ["cap", "survey update"]),
    ([("buffer_distance", "met"), ("secondary_containment", "unclear")], False, ["monitoring"]),
    ([("activity_not_covered:solar_farm", "unclear")], False, ["monitoring"]),
    ([("pm10_cap", "met")], True, ["monitoring"]),
    ([("pm10_cap", "met")], False, ["all met"]),
])
def test_findings_to_reasons(findings, monitoring, expected):
    assert drivers_from_findings(findings, monitoring) == expected


@pytest.mark.parametrize("metres, band", [(-5, "inside"), (299.9, "inside"), (300, "between"), (650, "near"), (700, "far")])
def test_distance_bands(metres, band):
    assert distance_band(metres) == band


# ---------- output ----------
def test_every_result_is_context_only_and_explained():
    _, out = call(body_for("P1-003"))
    assert out["usage"] == "context_only_not_a_rule"
    for p in out["precedents"]:
        assert p["usage"] == "context_only_not_a_rule" and p["why_similar"]


def test_superseded_citation_is_flagged():
    flagged = [d for d in FakePrecedents().docs.values() if d["cites_superseded"]]
    p = flagged[0]
    prec = FakePrecedents(order=[p["id"]])
    body = {"call_context": {"case_id": "UC1-P1-012"}, "activity": p["activity"], "main_quantity": p["main_quantity"], "top": 5}
    _, out = call(body, prec)
    hit = next(x for x in out["precedents"] if x["id"] == p["id"])
    assert hit["cites_superseded"] and any("no longer in force" in w for w in hit["why_similar"])


# ---------- contract and failures ----------
@pytest.mark.parametrize("change", [
    {"findings": [{"requirement": "abstraction_cap", "verdict": "probably"}]},
    {"activity": ""},
    {"district": "Saltmarsh Reach"},
    {"top": 9},
])
def test_bad_input_is_refused(change):
    status, out = call({**body_for("P2-004"), **change})
    assert status == 400 and out["code"] == "invalid_input"


class DownSearch:
    def query(self, body):
        raise ToolFailure.unavailable("Search didn't answer.")


def test_search_down_is_retryable():
    status, out = call(body_for("P2-004"), DownSearch())
    assert (status, out["code"], out["retryable"]) == (503, "upstream_unavailable", True)


# ---------- the 20 gold cases: reported, not asserted (D-057: the proxy shares the criteria) ----------
def test_gold_cases_all_run_and_overlap_is_reported(capsys):
    overlaps = []
    for g in GOLD:
        status, out = call(body_for(g["pack_id"]))
        assert status == 200, g["pack_id"]
        overlaps.append(len({p["id"] for p in out["precedents"]} & set(g["expected_top3"])))
    with capsys.disabled():
        print(f"\n  offline proxy (fake search, record order): ≥2 of 3 in {sum(o >= 2 for o in overlaps)}/20 gold cases")
