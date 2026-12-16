"""Tests for eval/groundedness.py (GR-001, Phase 4 P4). Offline: the A3 scenario run with the stand-in workflow
(tests/agents/test_workflow.py), the real rules corpus, catalogue and labels. TESTS: see eval/groundedness.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import copy

import pytest

from eval import groundedness as g
from src.agents.requirements import SeedCatalogue
from tests.agents.test_workflow import TRAJ, run


@pytest.fixture(scope="module")
def a3():
    t = TRAJ["A3"]
    rt, out = run(t["case_id"])
    runs = [{"scenario": "A3", "run_id": out.run_id, "case_id": t["case_id"]}]
    return runs, rt.store.tables["findings"], rt.store.tables["citations"]


def _eval(a3, findings=None, citations=None):
    runs, f, c = a3
    return g.evaluate(runs, findings or f, citations or c, SeedCatalogue())


def _changed(a3, code, **cite_or_finding):
    runs, f, c = copy.deepcopy(a3)
    fid = next(x["finding_id"] for x in f if x["requirement_code"] == code)
    for x in f:
        if x["finding_id"] == fid:
            x.update({k: v for k, v in cite_or_finding.items() if k in ("verdict", "rationale")})
    for x in c:
        if x["finding_id"] == fid:
            x.update({k: v for k, v in cite_or_finding.items() if k not in ("verdict", "rationale")})
    res = g.evaluate(runs, f, c, SeedCatalogue())
    return next(r["checks"] for r in res["rows"] if r["requirement"] == code)


def test_a_correct_run_passes_every_check(a3):
    res = _eval(a3)
    assert res["failures"] == [] and res["grounded_share"] == 1.0 and res["per_run_grounded_share"] == {"A3": 1.0}
    assert res["fr_1_9"]["valid_citation_met_not_met"] == 1.0 and res["fr_1_9"]["superseded_cited"] == 0
    assert res["totals"]["numbers"]["pass"] >= 2                       # PM10 and waste storage state their limit


def test_superseded_version_fails_in_force(a3):
    chk = _changed(a3, "buffer_distance", clause_version="v1",
                   quote="No activity subject to this Regulation shall be located within 300 m of the boundary of a protected area.")
    assert chk["in_force"] is False and chk["clause"] is False


def test_changed_quote_fails_quote(a3):
    assert _changed(a3, "buffer_distance", quote="No activity shall ever be located near a protected area at all.")["quote"] is False


def test_coastal_clause_for_an_inland_site_fails_clause():
    """V20's case (BF-V11): survey_age citing RD-01 Art.9 v2 where the key expects RD-05 Art.2 v1."""
    label = next(l for l in g.label_by_case().values() if l["pack_id"] == "PF-002")
    chunks = g.corpus()
    allowed = g.allowed_clauses(SeedCatalogue(), "PT-2")
    art9 = chunks[("RD-01 Art.9", "v2")]
    f = {"requirement_code": "survey_age", "verdict": "met", "rationale": "Survey is 7 months old."}
    chk = g.check_finding(f, [{"clause_id": "RD-01 Art.9", "clause_version": "v2", "quote": art9["text"][:120]}],
                          label, chunks, allowed)
    assert chk["quote"] is True and chk["in_force"] is True and chk["clause"] is False


def test_wrong_verdict_and_missing_limit(a3):
    assert _changed(a3, "buffer_distance", verdict="met")["verdict"] is False
    assert _changed(a3, "pm10_cap", rationale="Declared value is within the limit, so the clause is met.")["numbers"] is False


def test_unclear_without_citation_is_an_abstention():
    label = next(l for l in g.label_by_case().values() if l["pack_id"] == "P1-010")
    chk = g.check_finding({"requirement_code": "activity_coverage", "verdict": "unclear", "rationale": "No rule."},
                          [], label, g.corpus(), g.allowed_clauses(SeedCatalogue(), "PT-1"))
    assert chk["cited"] is True and chk["quote"] is None and chk["in_force"] is None and chk["verdict"] is True


def test_sample_puts_non_met_and_failures_first():
    rows = [{"requirement": r, "verdict": v, "checks": {k: True for k in g.CHECKS}}
            for r, v in [("a", "met")] * 10 + [("b", "met")] * 10 + [("c", "not_met"), ("d", "unclear")]]
    rows[0]["checks"]["clause"] = False
    s = g.sample(rows, 6)
    assert [r["verdict"] for r in s[:3]] == ["met", "not_met", "unclear"] and s[0]["checks"]["clause"] is False
    assert len(s) == 6 and {r["requirement"] for r in s[3:]} == {"a", "b"}


def test_a_clause_without_a_number_is_not_applicable():
    """RD-01 Art.4 v1 (before the cutover) states no minimum, so there is no limit to find in the rationale."""
    label = next(l for l in g.label_by_case().values() if l["pack_id"] == "P1-009")
    chunks = g.corpus()
    v1 = chunks[("RD-01 Art.4", "v1")]
    chk = g.check_finding({"requirement_code": "licence_validity", "verdict": "met", "rationale": "Valid licence."},
                          [{"clause_id": "RD-01 Art.4", "clause_version": "v1", "quote": v1["text"][:120]}],
                          label, chunks, g.allowed_clauses(SeedCatalogue(), "PT-1"))
    assert chk["numbers"] is None and chk["in_force"] is True
