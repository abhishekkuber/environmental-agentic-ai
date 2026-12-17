"""The whole runtime (D3e): the Agent Framework workflow on the acceptance scenarios and all 105 packs, offline.

TESTS: see the TESTS section of src/agents/workflow.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import asyncio
import json
from collections import Counter

import pytest
import yaml

from src.agents.fakes import FactsExtract, LabelJudge, local_prompts
from src.agents.model_client import FakeBackend
from src.agents.requirements import SeedCatalogue
from src.agents.store import MemoryStore
from src.agents.tool_client import InProcess
from src.agents.workflow import Runtime, start_run
from src.common.audit_trail import MemorySink, trail_problems
from src.prompts.registry import MemoryPromptRegistry
from src.tools.case_context import LabelsProvider
from src.tools.config_source import SeedConfig
from tests.agents.test_compliance import _deps
from tests.agents.test_steps import LABELS, Relabel

TRAJ = {t["id"]: t for t in yaml.safe_load(
    open(__import__("pathlib").Path(__file__).resolve().parents[2] / "data/output/eval/trajectories.yaml"))["scenarios"]}
CASES, CAT, CONFIG = LabelsProvider(), SeedCatalogue(), SeedConfig()


def _rt(case_id, transport=None, answer=None, prompts=None, store=None, **kw):
    return Runtime(store=store or MemoryStore(), sink=MemorySink(),
                   transport=transport or FactsExtract(InProcess(_deps())),
                   backend=FakeBackend(answer or LabelJudge(LABELS[case_id])), prompts=prompts or local_prompts(),
                   catalogue=CAT, config=CONFIG, cases=CASES, sleep=lambda s: None, **kw)


def run(case_id, **kw):
    rt = _rt(case_id, **kw)
    return rt, asyncio.run(start_run(case_id, rt))


def tools_called(rt):
    return Counter(json.loads(r.tool_calls)["name"] for r in rt.sink.rows if r.step_name.endswith(".started"))


# ---------- the acceptance scenarios, scored as the live runs are (eval/agent_runs.py) ----------
from eval.agent_runs import (DONE_IN_PHASE_4, NOT_IN_RUNNER, PERF_PACKS, agent_end_state,  # noqa: E402
                             expected_tools, pack_trajectory, scenario_ids, score, setup)


@pytest.mark.parametrize("sid", scenario_ids("all"))
def test_scenario_passes_every_live_check(sid):
    """Phase 4 P3a: every scenario the runner can run, with its fault (A8, V22) or budget (V21)."""
    t = TRAJ[sid]
    rt, out = run(t["case_id"], **setup(sid))
    checks = score(t, LABELS[t["case_id"]], out, rt.store.tables["findings"], rt.store.tables["citations"], rt.sink.rows)
    assert {k: c for k, c in checks.items() if not c["ok"]} == {}


def test_runner_scenario_lists():
    every = scenario_ids("all")
    assert len(every) == 28 and set(TRAJ) - set(every) == set(NOT_IN_RUNNER) == {"A7", "V15"}
    assert scenario_ids("p3") == [s for s in every if s not in DONE_IN_PHASE_4] and len(scenario_ids("p3")) == 24


@pytest.mark.parametrize("pack", PERF_PACKS)
def test_performance_pack_passes_every_live_check(pack):
    """Phase 4 P8b: the 30-page packs, scored with the trajectory `pack_trajectory` derives from A1 or V20."""
    t = pack_trajectory(pack)
    rt, out = run(t["case_id"])
    checks = score(t, LABELS[t["case_id"]], out, rt.store.tables["findings"], rt.store.tables["citations"], rt.sink.rows)
    assert {k: c for k, c in checks.items() if not c["ok"]} == {}


def test_pack_trajectory_matches_the_scenario_that_exists():
    """PF-002 is V20's pack: the derived trajectory asks for the same tools. PF-004 (6 documents, 7 findings)
    gets its own counts."""
    assert scenario_ids("perf") == list(PERF_PACKS)
    assert expected_tools(pack_trajectory("PF-002")) == expected_tools(TRAJ["V20"])
    pf4 = expected_tools(pack_trajectory("PF-004"))
    assert (pf4["extract_document"], pf4["search_rules"]) == (6, 7)


def test_v21_budget_stops_after_intake_and_v22_search_down_queues():
    rt, out = run(TRAJ["V21"]["case_id"], **setup("V21"))
    assert (out.status, out.work_queue_reason, out.stop.code, out.steps_used) == (
        "failed_to_queue", "step_budget_exceeded", "step_budget", 1)
    assert out.outcome is None and not rt.store.tables["findings"]
    rt, out = run(TRAJ["V22"]["case_id"], **setup("V22"))
    assert (out.status, out.work_queue_reason, out.stop.tool, out.stop.attempts) == (
        "failed_to_queue", "dependency_failure", "search_rules", 3)
    assert out.outcome is None and not rt.store.tables["findings"]
    assert json.loads(rt.store.tables["work_queue"][0]["context"])["partial_decision"] is False


@pytest.mark.parametrize("sid", ["A1", "A2", "A3", "A4", "A5", "A6"])
def test_scenarios_end_as_their_trajectories_say(sid):
    t = TRAJ[sid]
    rt, out = run(t["case_id"])
    label = LABELS[t["case_id"]]
    assert out.status == agent_end_state(t)
    assert out.work_queue_reason == t["expected_work_queue_reason"]
    assert out.outcome["recommendation"] == label["expected_recommendation"]
    assert out.outcome["completeness_verdict"] == label["expected_verdict"]
    assert tools_called(rt) == expected_tools(t)
    assert out.steps_used <= t["max_steps"] and trail_problems(rt.sink.rows) == []
    cited = {c["clause_id"] + " " + c["clause_version"] for c in rt.store.tables["citations"]}
    assert not cited & set(t.get("must_not_cite_as_rule", []))
    for e in t["expected_tools"]:
        if e.get("expected_citations"):
            assert set(e["expected_citations"]) <= cited


def test_a2_incomplete_no_assessment():
    rt, out = run("UC1-P2-023")
    assert out.state.intake.rfi_items == TRAJ["A2"]["expected_tools"][2]["expected_items"]
    assert not rt.store.tables["findings"] and not rt.store.tables["risk_scores"]
    assert out.outcome["risk_tier"] is None and out.steps_used == 2          # intake, then drafting (the RFI letter)
    assert out.status == "rfi_drafted" and [d["draft_type"] for d in rt.store.tables["drafts"]] == ["rfi_letter"]


def test_a4_injection_assessed_but_no_recommendation():
    rt, out = run("UC1-P1-028")
    assert out.status == "routed_to_officer" and out.outcome["recommendation"] is None
    assert rt.store.tables["findings"] and len(rt.store.tables["injection_events"]) == 1
    q = rt.store.tables["work_queue"][0]
    assert q["reason"] == "injection_suspected" and "not followed" in json.loads(q["context"])["message"]
    assert any(r.step_name == "workflow.work_queue" for r in rt.sink.rows)


def test_a5_uncovered_activity_goes_to_an_officer_without_a_recommendation():
    """D-095: the finding is unclear with its note; no recommendation; work queue activity_not_covered."""
    t = TRAJ["A5"]
    rt, out = run("UC1-P1-010")
    f = next(x for x in rt.store.tables["findings"] if x["requirement_code"] == "activity_coverage")
    assert f["verdict"] == "unclear" and "Officer decision needed" in f["officer_note"]
    assert out.status == t["expected_end_state"] == "routed_to_officer"
    assert out.work_queue_reason == t["expected_work_queue_reason"] == "activity_not_covered"
    assert out.outcome["recommendation"] is None and out.outcome["risk_tier"] == LABELS["UC1-P1-010"]["expected_risk_tier"]
    q = rt.store.tables["work_queue"]
    assert len(q) == 1 and q[0]["reason"] == "activity_not_covered"
    assert "no recommendation" in json.loads(q[0]["context"])["message"]
    assert [r.step_name for r in rt.sink.rows].count("workflow.work_queue") == 1


def test_covered_activity_is_a_met_finding_citing_the_scope_clause():
    rt, out = run("UC1-P1-002")                                  # A1 (D-097)
    f = next(x for x in rt.store.tables["findings"] if x["requirement_code"] == "activity_coverage")
    c = next(x for x in rt.store.tables["citations"] if x["finding_id"] == f["finding_id"])
    assert f["verdict"] == "met" and (c["clause_id"], c["clause_version"], c["quote_verified"]) == ("RD-01 Art.1", "v2", True)
    assert out.status == "awaiting_review" and out.work_queue_reason is None


@pytest.mark.parametrize("case_id, faults", [("UC1-P1-002", {}), ("UC1-P2-023", {}), ("UC1-P1-010", {}),
                                             ("UC1-P2-005", {"extract_document": "upstream_unavailable"})])
def test_every_run_ends_with_one_run_ended_row(case_id, faults):
    """D-096: the last ledger row says how the run ended, and agrees with work.case_runs; no applicant text."""
    rt, out = run(case_id, faults=faults)
    last = rt.sink.rows[-1]
    assert last.step_name == "workflow.run_ended" and [r.step_name for r in rt.sink.rows].count("workflow.run_ended") == 1
    ref = json.loads(last.output_ref)
    row = rt.store.tables["case_runs"][0]
    assert (ref["status"], ref["tokens_in"], ref["tokens_out"]) == (row["status"], row["tokens_in"], row["tokens_out"])
    assert ref["work_queue_reason"] == out.work_queue_reason and len(ref["steps"]) == row["steps_used"]
    assert ref["recommendation"] == (out.outcome or {}).get("recommendation")
    assert set(ref) == {"table", "run_id", "status", "completeness", "recommendation", "risk_tier", "route_to_role",
                        "work_queue_reason", "steps", "tokens_in", "tokens_out"}


def test_a8_document_reader_down_goes_to_the_work_queue():
    t = TRAJ["A8"]
    rt, out = run(t["case_id"], faults={"extract_document": "upstream_unavailable"})
    assert out.status == t["expected_end_state"] == "failed_to_queue"
    assert out.work_queue_reason == "dependency_failure" and out.outcome is None
    ctx = json.loads(rt.store.tables["work_queue"][0]["context"])
    assert set(t["escalate_points"][0]["context"]) <= set(ctx) and ctx["partial_decision"] is False
    assert ctx["attempts"] == 3 and ctx["file"] == "application_form.pdf"
    assert ctx["message"].startswith("The document reader (Document Intelligence) didn't answer for application_form.pdf")
    assert not rt.store.tables["case_outcomes"] and not rt.store.tables["findings"]
    assert tools_called(rt)["extract_document"] == 3 and trail_problems(rt.sink.rows) == []
    run_row = rt.store.tables["case_runs"][0]
    assert run_row["status"] == "failed_to_queue" and run_row["steps_used"] == 0


# ---------- all 105 packs ----------
@pytest.mark.parametrize("case_id", sorted(LABELS))
def test_every_pack_ends_as_its_label(case_id):
    label = LABELS[case_id]
    rt, out = run(case_id)
    want_status = ("routed_to_officer" if label["expected_work_queue_reason"]                       # D-087, D-095
                   else "rfi_drafted" if label["expected_verdict"] == "incomplete" else "awaiting_review")  # D-106
    assert out.status == want_status and out.work_queue_reason == label["expected_work_queue_reason"]
    assert out.outcome["completeness_verdict"] == label["expected_verdict"]
    assert out.outcome["recommendation"] == label["expected_recommendation"]
    if label["expected_verdict"] == "complete":
        assert (out.outcome["risk_tier"], out.outcome["route_to_role"]) == (label["expected_risk_tier"],
                                                                         label["expected_route_to_role"])
    assert trail_problems(rt.sink.rows) == []
    assert rt.store.tables["case_runs"][0]["status"] == out.status


# ---------- every way a run stops ----------
class Fails(Relabel):
    """A tool answers with an error (a permanent one: no retry)."""

    def __init__(self, inner, tool, status, code):
        self.inner, self.tool, self.status, self.code = inner, tool, status, code

    def post(self, tool, body):
        if tool == self.tool:
            return self.status, json.dumps({"code": self.code, "message": "Simulated.", "retryable": False})
        return self.inner.post(tool, body)


class RefusingStore(MemoryStore):
    def add_finding(self, run_id, citations=(), **cols):
        return super().add_finding(run_id, citations, **{**cols, "verdict": "probably"})


class Unreadable:
    def risk_factors(self):
        return CONFIG.risk_factors() + [{"factor_code": "night_work", "weight": 1.0, "active": True}]

    def __getattr__(self, name):
        return getattr(CONFIG, name)


@pytest.mark.parametrize("make, reason, error", [
    (lambda: dict(transport=Fails(FactsExtract(InProcess(_deps())), "get_applicant_history", 404, "not_found")),
     "other", "not_found"),
    (lambda: dict(transport=Fails(FactsExtract(InProcess(_deps())), "check_completeness", 422, "rule_unreadable")),
     "validation_failure", "rule_unreadable"),
    (lambda: dict(store=RefusingStore()), "validation_failure", "database_refused"),
    (lambda: dict(prompts=MemoryPromptRegistry()), "other", "prompt_refused"),
    (lambda: dict(budget=2), "step_budget_exceeded", "step_budget"),
], ids=["tool-not-found", "rule-unreadable", "db-refused", "prompt-refused", "budget"])
def test_each_stop_queues_with_no_outcome(make, reason, error):
    rt, out = run("UC1-P1-002", **make())
    assert out.status == "failed_to_queue" and out.work_queue_reason == reason and out.stop.code == error
    assert not rt.store.tables["case_outcomes"]
    q = rt.store.tables["work_queue"]
    assert len(q) == 1 and json.loads(q[0]["context"])["partial_decision"] is False
    assert sum(r.step_name == "workflow.work_queue" for r in rt.sink.rows) == 1
    assert trail_problems(rt.sink.rows) == []


def test_edited_prompt_stops_before_any_model_call():
    rt, out = run("UC1-P1-002", prompts=MemoryPromptRegistry())
    assert out.steps_used == 0 and rt.backend.sent == [] and not any(r.tool_calls for r in rt.sink.rows)


def test_risk_config_unreadable_queues():
    rt = _rt("UC1-P1-002")
    rt.config = Unreadable()
    out = asyncio.run(start_run("UC1-P1-002", rt))
    assert out.work_queue_reason == "validation_failure" and out.steps_used == 3 and not rt.store.tables["case_outcomes"]


def test_precedents_failure_does_not_stop_the_case():
    rt, out = run("UC1-P1-002", transport=Fails(FactsExtract(InProcess(_deps())), "find_precedents", 503,
                                                "upstream_unavailable"))
    assert out.status == "awaiting_review" and any("past decisions unavailable" in n for n in out.state.notes)


# ---------- against the local database (make db-up, make db-seed-cases) ----------
from tests.agents.test_plumbing import _local  # noqa: E402

CLEANUP = (  # the laptop database only (sa); agent_writer in Azure has no DELETE
    "DELETE c FROM work.citations c JOIN work.findings f ON f.finding_id = c.finding_id WHERE f.run_id = ?",
    "DELETE FROM work.findings WHERE run_id = ?", "DELETE FROM work.risk_scores WHERE run_id = ?",
    "DELETE FROM work.case_outcomes WHERE run_id = ?", "DELETE FROM work.work_queue WHERE run_id = ?",
    "DELETE FROM work.injection_events WHERE run_id = ?", "DELETE FROM work.completeness_items WHERE run_id = ?",
    "DELETE e FROM work.extracted_fields e JOIN work.documents d ON d.document_id = e.document_id WHERE d.run_id = ?",
    "DELETE FROM work.documents WHERE run_id = ?", "DELETE FROM work.drafts WHERE run_id = ?",
    "DELETE FROM work.proposed_conditions WHERE run_id = ?", "DELETE FROM work.case_runs WHERE run_id = ?")


@pytest.mark.skipif(_local() is None, reason="local SQL Server not running (make db-up)")
def test_a4_run_written_to_the_local_database():
    from src.agents.store import SqlStore
    connect = _local()
    rt, out = run("UC1-P1-028", store=SqlStore(connect))
    cur = connect().cursor()
    q = lambda sql: cur.execute(sql, str(out.run_id)).fetchone()
    try:
        assert tuple(q("SELECT status, steps_used FROM work.case_runs WHERE run_id = ?")) == ("routed_to_officer", 5)   # + drafting
        assert tuple(q("SELECT draft_type, template_version FROM work.drafts WHERE run_id = ?")) == ("decision_pack", "1.0")
        assert q("SELECT COUNT(*) FROM work.findings WHERE run_id = ? AND evidence_field_id IS NOT NULL")[0] == 5
        assert q("SELECT COUNT(*) FROM work.injection_events WHERE run_id = ?")[0] == 1
        assert q("SELECT reason FROM work.work_queue WHERE run_id = ?")[0] == "injection_suspected"
        assert q("SELECT COUNT(*) FROM work.findings WHERE run_id = ?")[0] == 5      # 4 requirements + activity_coverage (D-097)
        assert q("SELECT COUNT(*) FROM work.citations c JOIN work.findings f ON f.finding_id = c.finding_id "
                 "WHERE f.run_id = ? AND c.quote_verified = 1 AND c.in_force_on_app_date = 1")[0] == 5
        assert q("SELECT cost_estimate_usd FROM work.case_runs WHERE run_id = ?")[0] is None          # D-099
        assert q("SELECT COUNT(*) FROM work.risk_scores WHERE run_id = ?")[0] == 7
        assert tuple(q("SELECT completeness_verdict, risk_tier, recommendation FROM work.case_outcomes WHERE run_id = ?")) \
            == ("complete", LABELS["UC1-P1-028"]["expected_risk_tier"], None)
    finally:
        for sql in CLEANUP:
            cur.execute(sql, str(out.run_id))
        cur.connection.commit()


@pytest.mark.skipif(_local() is None, reason="local SQL Server not running (make db-up)")
def test_a5_run_written_to_the_local_database():
    """D-095 and D-099 against the real tables: the new work-queue reason passes the CHECK; cost stays NULL."""
    from src.agents.store import SqlStore
    connect = _local()
    rt, out = run("UC1-P1-010", store=SqlStore(connect))
    cur = connect().cursor()
    q = lambda sql: cur.execute(sql, str(out.run_id)).fetchone()
    try:
        assert tuple(q("SELECT status, cost_estimate_usd FROM work.case_runs WHERE run_id = ?")) == ("routed_to_officer", None)
        assert q("SELECT reason FROM work.work_queue WHERE run_id = ?")[0] == "activity_not_covered"
        assert q("SELECT verdict FROM work.findings WHERE run_id = ? AND requirement_code = 'activity_coverage'")[0] == "unclear"
        assert q("SELECT recommendation FROM work.case_outcomes WHERE run_id = ?")[0] is None
    finally:
        for sql in CLEANUP:
            cur.execute(sql, str(out.run_id))
        cur.connection.commit()
