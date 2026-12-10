"""Tests for the audit ledger writer (Phase 3 Part C, step C1; FR-1.19; D-070 to D-072, D-075).
Offline: an in-memory sink, a fake SQL connection, prompt files in a temporary folder. The live checks are C2 (local
SQL in Docker: UPDATE and DELETE refused) and C3/C4 (Azure).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import uuid

import pytest
from pydantic import ValidationError

from src.common.audit import INSERT_SQL, MAX_JSON_CHARS, AuditStep
from src.common.audit_trail import (AuditTrail, AuditWriteFailed, MemorySink, SqlSink, canonical, mask_args, sha256,
                                    trail_problems)
from src.prompts import register
from src.prompts.registry import (SELECT_SQL, MemoryPromptRegistry, PromptRecord, PromptRefused, SqlPromptRegistry,
                                  file_hash)
from src.tools.contracts import ToolFailure

CASE = "UC1-PT2-000014"
RUN = uuid.UUID("6f1c2a52-0d7e-4c55-9a43-2b8e8d0f6a11")


@pytest.fixture
def prompts(tmp_path):
    """One registered test prompt, compliance.assess 1.0.0 for chat-large."""
    f = tmp_path / "compliance.assess" / "1.0.0.md"
    f.parent.mkdir()
    f.write_text("You assess a groundwater permit against the rules in force. Exercise content: fictional data.\n")
    rec = PromptRecord("compliance.assess", "1.0.0", "chat-large", file_hash(f))
    return MemoryPromptRegistry([rec], root=tmp_path)


@pytest.fixture
def trail(prompts):
    return AuditTrail(MemorySink(), CASE, RUN, prompts=prompts)


def tc(row):
    return json.loads(row.tool_calls)


# ---------- the row itself ----------
def test_json_columns_must_be_small_and_valid():
    with pytest.raises(ValidationError, match="pointer"):
        AuditStep(case_id=CASE, step_name="x.y", actor_type="system", actor_id="t",
                  output_ref=json.dumps({"text": "a" * MAX_JSON_CHARS}))
    with pytest.raises(ValidationError):
        AuditStep(case_id=CASE, step_name="x.y", actor_type="system", actor_id="t", tool_calls="not json")


# ---------- the four row kinds ----------
def test_model_call_row(trail):
    row = trail.model_call("compliance", "compliance.assess", "1.0.0", "chat-large", input_text="messages…",
                           tokens_in=5120, tokens_out=410, latency_ms=2300, safety_result="prompt_shields:clean",
                           requested=[("call_9f2", "search_rules")])
    assert (row.step_name, row.actor_type, row.actor_id) == ("compliance.model_call", "agent", "compliance")
    assert (row.prompt_id, row.prompt_version, row.model_deployment) == ("compliance.assess", "1.0.0", "chat-large")
    assert row.input_hash == sha256("messages…".encode()) and row.run_id == RUN
    assert tc(row) == {"requested": [{"call_id": "call_9f2", "name": "search_rules"}]}


def test_tool_call_writes_started_before_the_tool_and_finished_after(trail):
    seen_during_call = []
    args = {"call_context": {"case_id": CASE, "run_id": str(RUN)}, "query": "minimum distance to a protected area?", "top": 5}
    with trail.tool_call("compliance", "search_rules", args, call_id="call_9f2") as call:
        seen_during_call = [r.step_name for r in trail.sink.rows]
        call.done({"meta": {"tool": "search_rules", "tool_version": "0.3.0"}, "clauses": []},
                  retrieved=["RD-02 Art.4 v1"], output_ref={"table": "work.findings", "ids": []})
    assert seen_during_call == ["compliance.search_rules.started"]
    started, finished = trail.sink.rows
    assert (started.actor_type, started.actor_id) == ("tool", "search_rules")
    assert tc(started)["call_id"] == tc(finished)["call_id"] == "call_9f2"
    assert tc(finished)["tool_version"] == "0.3.0" and len(tc(finished)["result_hash"]) == 64
    assert json.loads(finished.retrieved_chunk_ids) == ["RD-02 Art.4 v1"]
    assert json.loads(finished.output_ref) == {"table": "work.findings", "ids": []}
    assert finished.latency_ms is not None


@pytest.mark.parametrize("exc, code, message", [
    (ToolFailure("upstream_unavailable", "Document Intelligence didn't answer in time; try again shortly."),
     "upstream_unavailable", "Document Intelligence didn't answer in time; try again shortly."),
    (ToolFailure("rule_unreadable", "x" * 300), "rule_unreadable", "x" * 200),          # capped at 200
    (RuntimeError("boom"), "unexpected", None)])
def test_a_failing_tool_still_gets_its_finished_row(trail, exc, code, message):
    with pytest.raises(type(exc)):
        with trail.tool_call("compliance", "search_rules", {"top": 5}, call_id="c1"):
            raise exc
    finished = trail.sink.rows[-1]
    assert finished.step_name == "compliance.search_rules.finished"
    assert json.loads(finished.output_ref) == ({"error": code, "message": message} if message else {"error": code})
    assert "boom" not in finished.model_dump_json()   # an unexpected crash's text is never stored, only "unexpected"


def test_tool_does_not_run_if_the_started_row_cannot_be_written(prompts):
    class Broken:
        def append(self, step):
            raise ConnectionError("SQL asleep")
    t = AuditTrail(Broken(), CASE, RUN, prompts=prompts)
    ran = []
    with pytest.raises(AuditWriteFailed):
        with t.tool_call("records", "get_applicant_history", {"call_context": {"case_id": CASE}}):
            ran.append(True)
    assert ran == []


def test_human_action_and_system_event(trail):
    h = trail.human_action("review.decision", "reviewer.gw@example.test", "edit", reason="Condition 3 wording")
    s = trail.system_event("tools.refused", "func-tools", {"code": "forbidden", "tool": "get_case_context"})
    assert (h.actor_type, h.human_action, h.human_reason) == ("human", "edit", "Condition 3 wording")
    assert (s.actor_type, json.loads(s.output_ref)["code"]) == ("system", "forbidden")
    with pytest.raises(ValueError):
        trail.human_action("review.decision", "reviewer.gw@example.test", "delete")


def test_model_and_tool_rows_need_a_run(prompts):
    t = AuditTrail(MemorySink(), CASE, None, prompts=prompts)
    with pytest.raises(ValueError, match="run_id"):
        t.model_call("intake", "compliance.assess", "1.0.0", "chat-large")
    with pytest.raises(ValueError, match="run_id"):
        with t.tool_call("intake", "list_case_documents", {}):
            pass
    assert t.sink.rows == []


# ---------- content rules (D-071) ----------
def test_arguments_keep_ids_and_hash_free_text():
    m = mask_args({"call_context": {"case_id": CASE, "run_id": str(RUN)}, "query": "Is APP-0233 near the wadi?",
                   "activity": "Concrete batching", "latitude": 24.41, "top": 5, "clause_ids": ["RD-01 Art.6"]})
    assert m["call_context"] == {"case_id": CASE, "run_id": str(RUN)}
    assert m["top"] == 5 and m["clause_ids"] == ["RD-01 Art.6"]
    for k in ("query", "activity", "latitude"):
        assert set(m[k]) == {"sha256"}
    assert "wadi" not in json.dumps(m)


def test_equal_content_gives_equal_hash_whatever_the_key_order():
    assert sha256({"a": 1, "b": [1, 2]}) == sha256({"b": [1, 2], "a": 1})
    assert canonical({"b": 1, "a": 2}) == '{"a":2,"b":1}'


# ---------- prompts (D-072) ----------
def test_prompt_checks(prompts, tmp_path):
    prompts.check("compliance.assess", "1.0.0", "chat-large")
    with pytest.raises(PromptRefused, match="isn't registered"):
        prompts.check("compliance.assess", "1.0.1", "chat-large")
    with pytest.raises(PromptRefused, match="registered for chat-large"):
        prompts.check("compliance.assess", "1.0.0", "chat-small")
    with pytest.raises(PromptRefused, match="allowed"):
        prompts.check("../secrets", "1.0.0", "chat-large")
    (tmp_path / "compliance.assess" / "1.0.0.md").write_text("Edited without a new version.\n")
    with pytest.raises(PromptRefused, match="changed"):
        prompts.check("compliance.assess", "1.0.0", "chat-large")
    (tmp_path / "compliance.assess" / "1.0.0.md").unlink()
    with pytest.raises(PromptRefused, match="not found"):
        prompts.check("compliance.assess", "1.0.0", "chat-large")


def test_model_call_refused_with_an_edited_prompt(trail, tmp_path):
    (tmp_path / "compliance.assess" / "1.0.0.md").write_text("Edited.\n")
    with pytest.raises(PromptRefused):
        trail.model_call("compliance", "compliance.assess", "1.0.0", "chat-large")
    assert trail.sink.rows == []


def test_register_dry_run_prints_the_real_hash(prompts, tmp_path):
    values = register.plan("compliance.assess", "1.0.0", "chat-large", "RB-004", root=tmp_path)
    assert values[3] == file_hash(tmp_path / "compliance.assess" / "1.0.0.md") and values[5] == "RB-004"
    with pytest.raises(PromptRefused):
        register.plan("compliance.assess", "9.9.9", "chat-large", None, root=tmp_path)
    with pytest.raises(PromptRefused):
        register.plan("compliance.assess", "v1", "chat-large", None, root=tmp_path)


# ---------- the completeness check (D-075) ----------
def test_complete_trail_with_parallel_calls_of_the_same_tool(trail):
    trail.model_call("compliance", "compliance.assess", "1.0.0", "chat-large",
                     requested=[("a", "search_rules"), ("b", "search_rules")])
    ca = trail.tool_call("compliance", "search_rules", {"top": 5}, call_id="a")
    cb = trail.tool_call("compliance", "search_rules", {"top": 5}, call_id="b")
    ca.__enter__(); cb.__enter__()             # both start, then finish in the other order
    cb.__exit__(None, None, None); ca.__exit__(None, None, None)
    assert [r.step_name.split(".")[-1] for r in trail.sink.rows] == ["model_call", "started", "started", "finished", "finished"]
    assert trail_problems(trail.sink.rows) == []


def test_incomplete_trails_are_reported(trail):
    trail.model_call("compliance", "compliance.assess", "1.0.0", "chat-large",
                     requested=[("a", "search_rules"), ("b", "find_precedents")])
    trail.sink.rows.append(AuditStep(case_id=CASE, run_id=RUN, step_name="compliance.search_rules.started",
                                     actor_type="tool", actor_id="search_rules",
                                     tool_calls='{"call_id":"a","name":"search_rules"}'))
    trail.sink.rows.append(AuditStep(case_id=CASE, run_id=RUN, step_name="compliance.buffer_check.finished",
                                     actor_type="tool", actor_id="buffer_check",
                                     tool_calls='{"call_id":"z","name":"buffer_check"}'))
    problems = trail_problems(trail.sink.rows)
    assert any("find_precedents (b) but it never started" in p for p in problems)
    assert any("search_rules a started but never finished" in p for p in problems)
    assert any("buffer_check z finished but never started" in p for p in problems)


# ---------- SQL (fake connection) ----------
class FakeCursor:
    def __init__(self, log, row=None):
        self.log, self.row = log, row

    def execute(self, sql, *params):
        self.log.append(("execute", sql, params))
        return self

    def fetchone(self):
        return self.row


class FakeConn:
    def __init__(self, log, row=None):
        self.log, self.row = log, row

    def cursor(self):
        return FakeCursor(self.log, self.row)

    def commit(self):
        self.log.append(("commit",))

    def rollback(self):
        self.log.append(("rollback",))

    def close(self):
        self.log.append(("close",))


def test_sql_sink_commits_each_row_with_parameters(prompts):
    log = []
    t = AuditTrail(SqlSink(lambda: FakeConn(log)), CASE, RUN, prompts=prompts)
    with t.tool_call("records", "get_case_context", {"call_context": {"case_id": CASE}}, call_id="c1"):
        pass
    kinds = [e[0] for e in log]
    assert kinds == ["execute", "commit", "execute", "commit"]
    assert all(e[1] == INSERT_SQL for e in log if e[0] == "execute")
    assert CASE in log[0][2][0]          # values travel as parameters, not inside the SQL text


def test_sql_prompt_register_reads_with_parameters_and_caches(tmp_path, prompts):
    rec = prompts.records[("compliance.assess", "1.0.0")]
    log = []
    reg = SqlPromptRegistry(lambda: FakeConn(log, row=(rec.prompt_id, rec.version, rec.model_deployment,
                                                       rec.content_hash, None, None)), root=tmp_path)
    reg.check("compliance.assess", "1.0.0", "chat-large")
    reg.check("compliance.assess", "1.0.0", "chat-large")
    executes = [e for e in log if e[0] == "execute"]
    assert len(executes) == 1 and executes[0][1] == SELECT_SQL and executes[0][2] == ("compliance.assess", "1.0.0")


def test_same_call_id_in_two_runs_does_not_hide_a_gap(prompts):
    first = AuditTrail(MemorySink(), CASE, RUN, prompts=prompts)
    with first.tool_call("intake", "list_case_documents", {}, call_id="c1"):
        pass
    second = AuditTrail(first.sink, CASE, uuid.uuid4(), prompts=prompts)
    second.sink.append(AuditStep(case_id=CASE, run_id=second.run_id, step_name="intake.list_case_documents.started",
                                 actor_type="tool", actor_id="list_case_documents",
                                 tool_calls='{"call_id":"c1","name":"list_case_documents"}'))
    assert trail_problems(first.sink.rows) == ["list_case_documents c1 started but never finished"]
