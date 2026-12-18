"""The dashboard figures each run reports (D-135): src/agents/run_metrics.py, offline with the stand-in runtime.

TESTS: see the TESTS section of src/agents/run_metrics.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import asyncio
import json
import logging

from eval.agent_runs import setup
from src.agents import run_metrics
from src.agents.workflow import start_run
from tests.agents.test_workflow import TRAJ, _rt


def _run(sid, caplog):
    t = TRAJ[sid]
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="uc1.metrics"):
        rt = _rt(t["case_id"], **setup(sid))
        out = asyncio.run(start_run(t["case_id"], rt))
    lines = [r.getMessage() for r in caplog.records if r.name == "uc1.metrics"]
    assert len(lines) == 1, lines
    return out, json.loads(lines[0])


def test_a1_complete_run_reports_every_figure(caplog):
    out, m = _run("A1", caplog)
    assert m["event"] == "uc1.run_metrics" and m["v"] == 1
    assert (m["case_id"], m["run_id"], m["status"]) == (out.case_id, str(out.run_id), "awaiting_review")
    assert m["recommendation"] == out.outcome["recommendation"] and m["work_queue_reason"] is None
    assert m["pages"] > 0 and m["documents"] > 0 and m["reader_attempts"] == m["documents"]
    assert m["semantic_queries"] == 1 and m["coverage_searched"] is True and m["coverage_hit"] is True
    assert m["lookups"] > 0 and m["lookups_complete"] == m["lookups"]
    assert m["citations"] > 0 and m["quotes_verified"] == m["citations"] and m["findings"] >= m["citations"]
    assert m["tool_failures"] == 0 and m["steps"] == out.steps_used


def test_a2_incomplete_run_is_counted_for_the_rfi_rate(caplog):
    out, m = _run("A2", caplog)
    assert m["status"] == "rfi_drafted" == out.status
    assert m["completeness"] == "incomplete" and m["findings"] == 0 and m["citations"] == 0
    assert m["lookups_complete"] == m["lookups"]          # the RFI letter looks its clauses up (drafting)
    assert m["coverage_searched"] is False and m["coverage_hit"] is None


def test_a5_not_covered_has_no_coverage_hit(caplog):
    out, m = _run("A5", caplog)
    assert m["status"] == "routed_to_officer" and m["work_queue_reason"] == "activity_not_covered"
    assert m["coverage_searched"] is True and m["coverage_hit"] is None


def test_a8_failed_run_counts_the_reader_attempts(caplog):
    out, m = _run("A8", caplog)
    assert m["status"] == "failed_to_queue" and m["work_queue_reason"] == "dependency_failure"
    assert m["reader_attempts"] == 3 and m["tool_failures"] == 3 and m["pages"] == 0
    assert m["recommendation"] is None and m["findings"] == 0


def test_the_line_holds_codes_and_counts_only(caplog):
    _, m = _run("A1", caplog)
    text_like = {k for k, v in m.items() if isinstance(v, str)}
    assert text_like == {"event", "case_id", "run_id", "status", "completeness", "recommendation", "risk_tier"}
    assert all(isinstance(v, (int, bool, type(None))) for k, v in m.items() if k not in text_like)


def test_a_reporting_fault_does_not_change_the_run(caplog, monkeypatch):
    t = TRAJ["A1"]
    baseline = asyncio.run(start_run(t["case_id"], _rt(t["case_id"])))
    def broken(*a, **k):
        raise RuntimeError("reporting down")
    monkeypatch.setattr(run_metrics, "run_metrics", broken)
    monkeypatch.setattr(run_metrics.Tally, "answer", broken)
    out = asyncio.run(start_run(t["case_id"], _rt(t["case_id"])))
    assert (out.status, out.outcome, out.steps_used) == (baseline.status, baseline.outcome, baseline.steps_used)


def test_emit_never_raises(caplog):
    run_metrics.emit({"not_json": object()})          # json.dumps fails inside: swallowed, a warning instead
    assert any("not reported" in r.getMessage() for r in caplog.records)


def test_a_lookup_missing_a_clause_is_not_complete():
    t = run_metrics.Tally()
    t.answer("search_rules", "compliance.x", {"clause_ids": ["RD-01 Art.4", "RD-01 Art.6"]},
             {"clauses": [{"clause_ref": "RD-01 Art.4 v2"}]})
    t.answer("search_rules", "compliance.y", {"clause_ids": ["RD-01 Art.4"]}, {"clauses": [{"clause_ref": "RD-01 Art.4 v2"}]})
    assert (t.lookups, t.lookups_complete) == (2, 1)
