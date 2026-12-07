"""Tests for `get_applicant_history` and `buffer_check` (Phase 3 Part A, step A2).
Oracle: the 105 labelled packs (data/output/labels/), which were computed from the same registry and rules.
No network: case facts from the labels, registry from the CSVs, rules from the fake index (real clause texts).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from datetime import date

import pytest

from src.tools.buffer_check import read_limit
from src.tools.case_context import LABELS_DIR, LabelsProvider
from src.tools.contracts import ToolFailure
from src.tools.fakes import FakeSearch
from src.tools.registry import BY_NAME, Deps
from src.tools.registry_source import CsvRegistry, SqlRegistry
from src.tools.runner import run_tool

LABELS = [json.loads(p.read_text()) for p in sorted(LABELS_DIR.glob("*.json"))]
CASES, REG = LabelsProvider(), CsvRegistry()


def deps(search=None):
    return Deps(cases=CASES, registry=REG, search=search or FakeSearch())


def call(tool, body, d=None):
    status, text = run_tool(BY_NAME[tool], json.dumps(body), d or deps())
    return status, json.loads(text)


def form(label):
    return next(x for x in label["documents"] if x["true_type"] == "C1")["fields"]


# ---------- get_applicant_history ----------
def test_history_for_every_labelled_case_matches_the_risk_factors():
    """prior_refusal / open_enforcement in the labels (A-16) ↔ the tool's counts, for all 105 cases."""
    for lab in LABELS:
        status, out = call("get_applicant_history", {"call_context": {"case_id": lab["case_id"]}})
        assert status == 200, (lab["case_id"], out)
        assert (out["counts"]["prior_refusals"] > 0) == ("prior_refusal" in lab["expected_risk_factors"]), lab["case_id"]
        assert (out["counts"]["open_enforcement_cases"] > 0) == ("open_enforcement" in lab["expected_risk_factors"]), lab["case_id"]


def test_licence_days_match_the_labels():
    """'Trade licence expires on 2027-06-04 (291 days after the application date)' → days_valid_after_application."""
    checked = 0
    for lab in LABELS:
        lic_doc = next((x for x in lab["documents"] if x["true_type"] == "C3"), None)
        f = next((x for x in lab["expected_findings"] if x["requirement"] == "licence_validity"), None)
        m = re.search(r"\((-?\d+) days after", f["rationale"]) if f else None
        if not (lic_doc and m):
            continue
        _, out = call("get_applicant_history", {"call_context": {"case_id": lab["case_id"]}})
        by_no = {l["licence_number"]: l for l in out["licences"]}
        number = lic_doc["fields"]["licence_number"]
        if number not in by_no:                      # the two licences seeded as absent from the registry
            assert lab["case_id"] in ("UC1-RS-003", "UC1-RS-011")
            continue
        assert by_no[number]["days_valid_after_application"] == int(m.group(1)), lab["case_id"]
        checked += 1
    assert checked >= 80


def test_prior_refusal_example_and_no_hindsight():
    _, out = call("get_applicant_history", {"call_context": {"case_id": "UC1-P1-001"}})
    assert [(d["decision_date"], d["outcome"]) for d in out["prior_decisions"]] == [("2026-02-16", "refused")]
    assert all(d["decision_date"] < "2026-07-20" for d in out["prior_decisions"])


def test_no_personal_fields_beyond_the_views():
    _, out = call("get_applicant_history", {"call_context": {"case_id": "UC1-P1-001"}})
    text = json.dumps(out)
    for forbidden in ("nationality", "national_id", "email", "phone", "company_reg_no"):
        assert forbidden not in text


def test_cannot_ask_for_another_applicant():
    status, out = call("get_applicant_history", {"call_context": {"case_id": "UC1-P1-001"}, "applicant_id": "APP-0001"})
    assert status == 400 and out["code"] == "invalid_input"


class FakeCursor:
    def __init__(self, cols, rows):
        self.description = [(c,) for c in cols]
        self._rows, self.calls = rows, []

    def execute(self, sql, *params):
        self.calls.append((sql, params))
        return self

    def fetchall(self):
        return self._rows


def test_sql_registry_uses_parameters_and_the_views():
    cur = FakeCursor(["applicant_id", "applicant_type", "name_en"], [("APP-0001", "company", "Fox Trading LLC")])
    conn = type("C", (), {"cursor": lambda self: cur})()
    assert SqlRegistry(lambda: conn).applicant("APP-0001")["name_en"] == "Fox Trading LLC"
    sql, params = cur.calls[0]
    assert "registry.v_applicant_history" in sql and "?" in sql and "APP-0001" not in sql and params == ("APP-0001",)


def test_sql_outage_is_a_retryable_error():
    def down():
        raise OSError("timeout")
    with pytest.raises(ToolFailure) as e:
        SqlRegistry(down).protected_areas()
    assert e.value.error.code == "upstream_unavailable" and e.value.error.retryable


# ---------- buffer_check ----------
def test_buffer_matches_every_label():
    """For all 105 packs: same nearest-edge distance (±1 m), same clause version, same verdict."""
    for lab in LABELS:
        f = next(x for x in lab["expected_findings"] if x["requirement"] == "buffer_distance")
        c1 = form(lab)
        status, out = call("buffer_check", {"call_context": {"case_id": lab["case_id"]},
                                            "latitude": c1["site_lat"], "longitude": c1["site_lon"]})
        assert status == 200, (lab["case_id"], out)
        assert abs(out["edge_distance_m"] - f["evidence"]["edge_distance_m"]) <= 1.0, lab["case_id"]
        assert out["clause"]["clause_ref"] == f["clause"], lab["case_id"]
        assert out["within_buffer"] == (f["verdict"] == "not_met"), lab["case_id"]


@pytest.mark.parametrize("case_id, limit, within", [("UC1-P1-009", 300, False), ("UC1-P1-012", 500, True)])
def test_same_distance_different_date(case_id, limit, within):
    """D-056's example: ~447 m is fine under v1 (300 m) and too close under v2 (500 m)."""
    lab = next(l for l in LABELS if l["case_id"] == case_id)
    c1 = form(lab)
    _, out = call("buffer_check", {"call_context": {"case_id": case_id}, "latitude": c1["site_lat"], "longitude": c1["site_lon"]})
    assert (out["buffer_m"], out["within_buffer"]) == (limit, within)
    assert 440 < out["edge_distance_m"] < 450


def test_limit_read_from_both_versions_in_the_corpus():
    """R-11 check: every RD-01 Art. 6 version in the corpus states exactly one readable distance."""
    from src.tools.fakes import corpus
    versions = {r["version"]: read_limit(r["text"]) for r in corpus() if r["clause_id"] == "RD-01 Art.6"}
    assert versions == {"v1": 300.0, "v2": 500.0}


@pytest.mark.parametrize("new_text", [
    "No activity shall be located within three hundred metres of a protected area.",       # no number
    "No activity shall be located within 500 m of a protected area, or within 800 m of a wetland.",  # two
])
def test_unreadable_rule_goes_to_a_person(new_text):
    search = FakeSearch(edit_text={"RD-01-v2-Art6": new_text})
    lab = next(l for l in LABELS if l["case_id"] == "UC1-P1-012")
    c1 = form(lab)
    status, out = call("buffer_check", {"call_context": {"case_id": "UC1-P1-012"}, "latitude": c1["site_lat"],
                                        "longitude": c1["site_lon"]}, deps(search))
    assert (status, out["code"], out["retryable"]) == (422, "rule_unreadable", False)


@pytest.mark.parametrize("lat, lon", [(91, 55), (24.5, 181)])
def test_coordinates_out_of_range(lat, lon):
    status, out = call("buffer_check", {"call_context": {"case_id": "UC1-P1-012"}, "latitude": lat, "longitude": lon})
    assert status == 400 and out["code"] == "invalid_input"
