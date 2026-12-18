"""BF-V35: the hosted runner reads a run back when the call to the agent drops (eval/agent_runs.py recover_run).
Offline: the database and ledger are stand-ins.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
from datetime import datetime

import pytest
import requests

from eval import agent_runs as ar

RUN = "a9a407b8-4ba3-4c83-ae95-964b6fb07248"
ENDED = {"step_name": "workflow.run_ended", "run_id": RUN.upper(), "output_ref": json.dumps({
    "status": "awaiting_review", "work_queue_reason": None, "completeness": "complete", "risk_tier": "low",
    "recommendation": "approve", "route_to_role": "technical_reviewer", "steps": ["intake", "records", "compliance",
                                                                                   "risk", "draft"]})}
OTHER = {"step_name": "workflow.run_ended", "run_id": "other", "output_ref": "{}"}


def test_a_finished_run_is_read_back():
    seen = iter([("x", "running"), (RUN, "awaiting_review")])     # first poll: still running
    naps = []
    out = ar.recover_run("UC1-PT1-000013", datetime(2026, 12, 18), find=lambda c, s: next(seen),
                         trail=lambda c: [OTHER, ENDED], sleep=naps.append)
    assert (out.run_id, out.status, out.work_queue_reason, out.steps_used, out.recovered) == (
        RUN, "awaiting_review", None, 5, True)
    assert out.outcome["recommendation"] == "approve" and out.case_id == "UC1-PT1-000013" and naps == [15]


@pytest.mark.parametrize("hit, words", [(None, "no run started"), (("x", "running"), "still running")])
def test_no_run_or_never_ending_is_an_error(hit, words):
    with pytest.raises(SystemExit, match=words):
        ar.recover_run("UC1-PT1-000013", datetime(2026, 12, 18), find=lambda c, s: hit, trail=lambda c: [],
                       sleep=lambda s: None, wait_s=30)


def test_invoke_hosted_falls_back_on_a_dropped_call(monkeypatch):
    def drop(*a, **k):
        raise requests.ConnectionError("Remote end closed connection without response")
    monkeypatch.setattr(requests, "post", drop)
    called = {}
    monkeypatch.setattr(ar, "recover_run", lambda case_id, since: called.setdefault("case", case_id) and "recovered")
    import sys
    sys.path.insert(0, str(ar.ROOT / "infra" / "agent"))
    import deploy_agent
    monkeypatch.setattr(deploy_agent, "outputs", lambda: {"foundryName": "f", "projectName": "p"})
    assert ar.invoke_hosted("UC1-PT1-000013", {}, token="t") == "recovered" and called["case"] == "UC1-PT1-000013"
