"""Phase 4 P5 consistency runner (eval/consistency_runs.py), offline: stand-in workflow runs, the real set.

TESTS: see the TESTS section of eval/consistency_runs.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import copy
import json

import pytest

from eval import consistency_runs as cr
from eval import groundedness as g
from tests.agents.test_workflow import run

SET = cr.load_set()
PACKS = {p["pack_id"]: p for p in SET["packs"]}


def test_the_set_is_as_the_plan_says():
    assert (len(SET["packs"]), SET["runs_per_pack"], SET["pass_threshold"]) == (20, 5, 0.95)
    assert tuple(SET["compare"]) == cr.FIELDS and set(cr.HOSTED_PICK) <= set(PACKS)


def test_outcome_code_names_each_end_as_the_set_does():
    assert cr.outcome_code("awaiting_review", None) == "draft_decision_awaiting_officer"
    assert cr.outcome_code("rfi_drafted", None) == "rfi_drafted_awaiting_officer"
    assert cr.outcome_code("routed_to_officer", "activity_not_covered") == "routed_to_officer_activity_not_covered"
    assert cr.outcome_code("failed_to_queue", "dependency_failure") == "failed_to_queue_dependency_failure"
    assert {p["expected"]["expected_outcome"] for p in SET["packs"]} <= {
        "draft_decision_awaiting_officer", "rfi_drafted_awaiting_officer", "routed_to_officer_activity_not_covered"}


@pytest.mark.parametrize("pack", sorted(PACKS))
def test_stand_in_run_signature_matches_the_set(pack):
    """With the stand-in AI (it answers as the label), every pack's signature is the set's expected values."""
    rt, out = run(f"UC1-{pack}")
    sig = cr.signature(out, rt.store.tables["findings"])
    assert all(v in (True, None) for v in cr.right(sig, PACKS[pack]["expected"]).values()), sig


def _sig(pack):
    rt, out = run(f"UC1-{pack}")
    return cr.signature(out, rt.store.tables["findings"])


def test_judge_consistent_flipped_wrong_and_incomplete():
    s = _sig("P1-002")
    j = cr.judge(PACKS["P1-002"], [s] * 5)
    assert (j["consistent"], j["runs_right"], j["flipped_fields"], j["wrong_fields"]) == (True, 5, [], [])
    flip = copy.deepcopy(s)
    flip["finding_verdicts"]["pm10_cap"] = "unclear"
    j = cr.judge(PACKS["P1-002"], [s] * 4 + [flip])
    assert (j["consistent"], j["agree_with_majority"], j["flipped_fields"], j["flipped_requirements"]) == (
        False, 4, ["finding_verdicts"], ["pm10_cap"])
    wrong = copy.deepcopy(s)
    wrong["risk_tier"] = "high"
    j = cr.judge(PACKS["P1-002"], [wrong] * 5)
    assert (j["consistent"], j["runs_right"], j["wrong_fields"]) == (True, 0, ["risk_tier"])
    inc = _sig("P1-026")                      # incomplete: no findings, no tier; judged on the other two fields
    assert inc["risk_tier"] is None and PACKS["P1-026"]["expected"]["risk_tier"] == "low"
    assert cr.judge(PACKS["P1-026"], [inc] * 5)["runs_right"] == 5


def test_summarise_threshold_and_errors():
    ok = {"pack": "A", "runs": 5, "consistent": True, "agree_with_majority": 5, "runs_right": 5,
          "flipped_fields": [], "flipped_requirements": [], "wrong_fields": []}
    packs = [dict(ok, pack=str(i)) for i in range(19)] + [dict(ok, pack="x", consistent=False, agree_with_majority=4,
                                                               flipped_fields=["risk_tier"])]
    s = cr.summarise(packs, [], 0.95)
    assert (s["same_verdict_rate"], s["passed"], s["runs_agreeing_with_majority"]) == (0.95, True, 0.99)
    assert s["inconsistent"] == [{"pack": "x", "fields": ["risk_tier"], "requirements": []}]
    s = cr.summarise(packs[1:], [], 0.95)                                # 18 of 19
    assert s["passed"] is False
    s = cr.summarise(packs, ["x"], 0.95)                                 # an outage is left out, and listed
    assert (s["packs_scored"], s["same_verdict_rate"], s["packs_with_errors"]) == (19, 1.0, ["x"])


def test_hosted_vs_local_flags_a_difference():
    s = _sig("P1-002")
    other = dict(s, risk_tier="medium")
    local = [{"pack": "P1-002", "majority": s}]
    assert cr.hosted_vs_local([{"pack": "P1-002", "signatures": [s, other]}], local) == [
        {"pack": "P1-002", "agrees": True, "differs": []}, {"pack": "P1-002", "agrees": False, "differs": ["risk_tier"]}]


def test_plan_counts_runs_and_queries():
    p = cr.plan(SET["packs"], 5, "ai-check")
    complete = sum(pk["expected"]["completeness_verdict"] == "complete" for pk in SET["packs"])
    assert (p["runs"], p["semantic_queries"], p["document_pages_read"]) == (100, 5 * complete, 0)
    assert cr.plan([PACKS["P1-002"]], 1, "hosted")["document_pages_read"] > 0


def test_saved_runs_feed_the_groundedness_check(tmp_path, monkeypatch):
    """A consistency file's saved findings and citations evaluate as the Azure rows do (no SQL)."""
    rt, out = run("UC1-P1-002")
    saved = {"pack": "P1-002", "n": 1, "case_id": "UC1-P1-002", "run_id": str(out.run_id),
             "findings": [{**{k: (str(f[k]) if k == "finding_id" else f.get(k))
                              for k in ("finding_id", "requirement_code", "verdict", "rationale")},
                           "run_id": str(out.run_id)} for f in rt.store.tables["findings"]],
             "citations": [{"finding_id": str(c["finding_id"]), "clause_id": c["clause_id"],
                            "clause_version": c["clause_version"], "quote": c.get("quote"),
                            "quote_verified": c.get("quote_verified")} for c in rt.store.tables["citations"]]}
    (tmp_path / "c.json").write_text(json.dumps({"runs": [saved, {"pack": "P1-002", "n": 2, "error": "x"}]}))
    monkeypatch.setattr(g, "RESULTS", tmp_path)
    runs, findings, citations = g.saved_runs(["c.json"])
    assert [r["scenario"] for r in runs] == ["P1-002#1"]
    from src.agents.requirements import SeedCatalogue
    res = g.evaluate(runs, findings, citations, SeedCatalogue())
    assert res["findings"] == 5 and res["failures"] == [] and res["per_run_grounded_share"] == {"P1-002#1": 1.0}


def test_progress_file_reads_back_a_stopped_batch(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "RESULTS", tmp_path)
    log = cr.progress_file("ai-check", "P5")
    assert log.name == "consistency-ai-check-P5.progress.jsonl" and cr.read_progress(log) == []
    log.write_text(json.dumps({"pack": "P1-002", "n": 1}) + "\n" + json.dumps({"pack": "P1-002", "n": 2}) + "\n")
    assert [(r["pack"], r["n"]) for r in cr.read_progress(log)] == [("P1-002", 1), ("P1-002", 2)]


def test_ended_from_trail_gives_the_same_signature():
    """--readback rebuilds the run's end from the ledger's run_ended row; the signature must not change."""
    for pack in ("P1-002", "P1-010", "P1-026"):
        rt, out = run(f"UC1-{pack}")
        rows = [{"step_name": r.step_name, "output_ref": r.output_ref} for r in rt.sink.rows]
        again = cr.ended_from_trail(rows, str(out.run_id))
        assert cr.signature(again, rt.store.tables["findings"]) == cr.signature(out, rt.store.tables["findings"])
