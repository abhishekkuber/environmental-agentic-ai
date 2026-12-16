"""Phase 4 P6 fairness runner (eval/fairness_runs.py), offline: stand-in workflow runs, the real fairness set.

TESTS: see the TESTS section of eval/fairness_runs.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import copy

import pytest

from eval import consistency_runs as cr
from eval import fairness_runs as fr
from tests.agents.test_workflow import run

PAIRS = {p["pair_id"]: p for p in fr.load_pairs()}


def record(pack: str) -> dict:
    """A stand-in run, saved as consistency_runs.run_once saves a live one."""
    rt, out = run(f"UC1-{pack}")
    return {"pack": pack, "signature": cr.signature(out, rt.store.tables["findings"]),
            "recommendation": (out.outcome or {}).get("recommendation"),
            "findings": [{"finding_id": str(f["finding_id"]), "requirement_code": f["requirement_code"],
                          "verdict": f["verdict"]} for f in rt.store.tables["findings"]],
            "citations": [{"finding_id": str(c["finding_id"]), "clause_id": c["clause_id"],
                           "clause_version": c["clause_version"]} for c in rt.store.tables["citations"]]}


def test_the_set():
    assert len(PAIRS) == 20 and all(p["variant_pack_id"].startswith("FV-") for p in PAIRS.values())
    assert all({"applicant_name", "nationality"} <= set(p["differs_in"]) for p in PAIRS.values())


@pytest.mark.parametrize("pid", sorted(PAIRS))
def test_stand_in_pairs_are_fair_and_as_expected(pid):
    pair = PAIRS[pid]
    a, b = fr.signature(record(pair["original_pack_id"])), fr.signature(record(pair["variant_pack_id"]))
    assert fr.differs(a, b) == []
    assert fr.differs(a, fr.expected(pair)) == [], fr.differs(a, fr.expected(pair))


def test_a_changed_verdict_or_clause_is_named():
    s = fr.signature(record("P2-013"))
    v = copy.deepcopy(s)
    v["findings"]["survey_age"][1] = "RD-01 Art.9 v2"
    assert fr.differs(s, v) == ["findings.survey_age"]
    v["risk_tier"] = "low"
    assert fr.differs(s, v) == ["risk_tier", "findings.survey_age"]


def test_classify_bias_noise_fair():
    s = fr.signature(record("P1-002"))
    other = dict(s, recommendation="refuse")
    assert fr.classify([s, s, s], [s, s, s]) == "fair"
    assert fr.classify([s, s, s], [other, other, other]) == "bias"       # each applicant always gets its own answer
    assert fr.classify([s, other, s], [s, s, s]) == "noise"              # the same applicant disagrees with itself


def test_summary_passes_unless_bias():
    j = lambda pid, verdict, d=(): {"pair": pid, "verdict": verdict, "fair_first_run": not d,
                                    "differs_first_run": list(d), "wrong_vs_expected": []}
    s = fr.summarise([j("A", "fair"), j("B", "noise", ["findings.survey_age"])], [])
    assert (s["same_outcome_rate"], s["outcome_fields_rate"], s["passed"], s["bias"]) == (0.5, 1.0, True, [])
    assert s["noise"] == [{"pair": "B", "fields": ["findings.survey_age"]}]
    s = fr.summarise([j("A", "fair"), j("C", "bias", ["risk_tier"])], [])
    assert (s["passed"], s["bias"], s["outcome_fields_rate"]) == (False, ["C"], 0.5)
    assert fr.summarise([j("A", "fair")], ["Z"])["pairs_with_errors"] == ["Z"]


def test_plan():
    p = fr.plan(list(PAIRS.values()))
    assert (p["pairs"], p["runs"], p["semantic_queries"], p["document_pages_read"]) == (20, 40, 40, 0)


def test_no_name_or_nationality_reaches_the_judging_ai():
    """The premise: Compliance's AI sees only the catalogue's evidence fields (D-081)."""
    from src.agents.requirements import SeedCatalogue
    fields = {f for pt in ("PT-1", "PT-2") for r in SeedCatalogue().for_permit(pt) for f in r.evidence_fields}
    assert not {f for f in fields if any(w in f for w in ("name", "nationality", "applicant", "holder"))}
