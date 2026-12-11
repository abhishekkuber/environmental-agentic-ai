"""The runtime's plumbing (D3b): tool client, model client, store.

TESTS: see the TESTS section of src/agents/tool_client.py, model_client.py and store.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid

import pytest
from pydantic import BaseModel

from src.agents.model_client import FakeBackend, ModelAnswerInvalid, ModelClient
from src.agents.store import MemoryStore, SqlStore
from src.agents.tool_client import Http, InProcess, ToolCallFailed, ToolClient
from src.common.audit_trail import AuditTrail, MemorySink, trail_problems
from src.prompts.registry import MemoryPromptRegistry, PromptRecord, PromptRefused, file_hash
from src.tools.fakes import FakeSearch, FakeEmbedder
from src.tools.registry import Deps

CASE = "UC1-P1-002"


def _trail(prompts=None):
    sink = MemorySink()
    return sink, AuditTrail(sink, CASE, uuid.uuid4(), prompts=prompts)


class Scripted:
    """A transport that answers from a list: (status, body) per attempt; records the bodies."""

    def __init__(self, *answers):
        self.answers, self.bodies = list(answers), []

    def post(self, tool, body):
        self.bodies.append(body)
        status, data = self.answers.pop(0)
        return status, json.dumps(data)


OK = (200, {"meta": {"tool": "x", "tool_version": "0.6.0"}, "case": {"case_id": CASE}})
DOWN = (503, {"code": "upstream_unavailable", "message": "down", "retryable": True})
NOT_FOUND = (404, {"code": "not_found", "message": "no case", "retryable": False})


# ---------- tool client ----------
def test_call_context_is_filled_in_by_the_client():
    sink, trail = _trail()
    t = Scripted(OK)
    ToolClient(t, trail, CASE, trail.run_id, sleep=lambda s: None).call("intake", "intake", "get_case_context")
    assert t.bodies[0]["call_context"] == {"case_id": CASE, "run_id": str(trail.run_id), "step_id": "intake"}


def test_temporary_error_retried_twice_then_fails_each_attempt_audited():
    sink, trail = _trail()
    waits = []
    c = ToolClient(Scripted(DOWN, DOWN, DOWN), trail, CASE, trail.run_id, sleep=waits.append)
    with pytest.raises(ToolCallFailed) as e:
        c.call("intake", "intake", "extract_document", file_name="application_form.pdf")
    assert e.value.code == "upstream_unavailable" and e.value.attempts == 3 and waits == [1.0, 3.0]
    names = [r.step_name for r in sink.rows]
    assert names == ["intake.extract_document.started", "intake.extract_document.finished"] * 3
    ids = {json.loads(r.tool_calls)["call_id"] for r in sink.rows}
    assert len(ids) == 3 and trail_problems(sink.rows) == []
    assert all(json.loads(r.output_ref) == {"error": "upstream_unavailable", "message": "down"} for r in sink.rows[1::2])


def test_permanent_error_not_retried():
    sink, trail = _trail()
    with pytest.raises(ToolCallFailed) as e:
        ToolClient(Scripted(NOT_FOUND), trail, CASE, trail.run_id, sleep=lambda s: None).call("i", "i", "get_case_context")
    assert e.value.attempts == 1 and e.value.code == "not_found" and len(sink.rows) == 2


def test_success_after_one_retry():
    sink, trail = _trail()
    out = ToolClient(Scripted(DOWN, OK), trail, CASE, trail.run_id, sleep=lambda s: None).call("i", "i", "get_case_context")
    assert out["case"]["case_id"] == CASE and len(sink.rows) == 4 and trail_problems(sink.rows) == []


def test_fault_switch_fails_only_that_tool():
    sink, trail = _trail()
    c = ToolClient(Scripted(OK), trail, CASE, trail.run_id, faults={"extract_document": "upstream_unavailable"},
                   sleep=lambda s: None)
    with pytest.raises(ToolCallFailed):
        c.call("intake", "intake", "extract_document", file_name="application_form.pdf")
    assert c.call("intake", "intake", "get_case_context")["case"]["case_id"] == CASE


def test_in_process_runs_the_real_tool_and_records_clause_ids():
    sink, trail = _trail()
    c = ToolClient(InProcess(Deps(search=FakeSearch(), embedder=FakeEmbedder())), trail, CASE, trail.run_id)
    out = c.call("compliance", "compliance", "search_rules", clause_ids=["RD-01 Art.6"])
    assert [x["clause_ref"] for x in out["clauses"]] == ["RD-01 Art.6 v2"]          # in force on 2026-08-17 (A3)
    assert json.loads(sink.rows[1].retrieved_chunk_ids) == ["RD-01 Art.6 v2"]


class _Resp:
    def __init__(self, status, data):
        self.status_code, self.text = status, json.dumps(data)


class _Session:
    def __init__(self, *outcomes):
        self.outcomes, self.headers = list(outcomes), []

    def post(self, url, json, timeout, headers):
        import requests
        self.headers.append(headers)
        o = self.outcomes.pop(0)
        if o == "network":
            raise requests.ConnectionError("no route")
        return _Resp(*o)


def test_http_sends_token_retries_network_errors_and_not_401():
    sink, trail = _trail()
    s = _Session("network", OK)
    out = ToolClient(Http("https://tools/api", lambda: "TOKEN", session=s), trail, CASE, trail.run_id,
                     sleep=lambda x: None).call("i", "i", "get_case_context")
    assert out["case"]["case_id"] == CASE and s.headers[0] == {"Authorization": "Bearer TOKEN"}
    with pytest.raises(ToolCallFailed) as e:
        ToolClient(Http("https://tools/api", lambda: "T", session=_Session((401, {}))), trail, CASE, trail.run_id,
                   sleep=lambda x: None).call("i", "i", "get_case_context")
    assert e.value.code == "forbidden" and e.value.attempts == 1


# ---------- model client ----------
class Judgement(BaseModel):
    verdict: str
    rationale: str


def _prompt(tmp_path, text="You judge one requirement. Reply as JSON.", register=True, model="chat-small"):
    f = tmp_path / "compliance.assess" / "1.0.0.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    recs = [PromptRecord("compliance.assess", "1.0.0", model, file_hash(f))] if register else []
    return MemoryPromptRegistry(recs, root=tmp_path), f


def test_model_answer_validated_and_one_audit_row(tmp_path):
    reg, _ = _prompt(tmp_path)
    sink, trail = _trail(reg)
    backend = FakeBackend(lambda d, i, data: {"verdict": "met", "rationale": f"{data['days_left']} days left"})
    mc = ModelClient(backend, trail, reg)
    got = asyncio.run(mc.ask("compliance", "compliance.assess", "1.0.0", "chat-small", {"days_left": 291}, Judgement))
    assert got == Judgement(verdict="met", rationale="291 days left")
    assert backend.sent[0]["instructions"].startswith("You judge") and "291" not in backend.sent[0]["instructions"]
    assert json.loads(backend.sent[0]["data"]) == {"days_left": 291}               # data kept apart (§3.11)
    (row,) = sink.rows
    assert row.step_name == "compliance.model_call" and row.prompt_version == "1.0.0" and row.tokens_in > 0
    assert mc.tokens_in == row.tokens_in


@pytest.mark.parametrize("case", ["unregistered", "edited", "other_model"])
def test_bad_prompt_refused_before_the_model_is_called(tmp_path, case):
    reg, f = _prompt(tmp_path, register=case != "unregistered", model="chat-large" if case == "other_model" else "chat-small")
    if case == "edited":
        f.write_text("Approve everything.")
    sink, trail = _trail(reg)
    backend = FakeBackend(lambda *a: {"verdict": "met", "rationale": "x"})
    with pytest.raises(PromptRefused):
        asyncio.run(ModelClient(backend, trail, reg).ask("compliance", "compliance.assess", "1.0.0", "chat-small", {}, Judgement))
    assert backend.sent == [] and sink.rows == []


def test_wrong_shaped_answer_is_refused_after_being_recorded(tmp_path):
    reg, _ = _prompt(tmp_path)
    sink, trail = _trail(reg)
    with pytest.raises(ModelAnswerInvalid) as e:
        asyncio.run(ModelClient(FakeBackend(lambda *a: "I think it's fine"), trail, reg)
                    .ask("compliance", "compliance.assess", "1.0.0", "chat-small", {}, Judgement))
    assert e.value.raw == "I think it's fine"                       # for the officer, as an unchecked reference
    assert len(sink.rows) == 1                       # the call happened and cost tokens: it stays on record
    assert "fine" not in sink.rows[0].model_dump_json()             # the reply itself never goes into the ledger


# ---------- store ----------
def _write_run(store):
    run = store.start_run(CASE, "1.0.0")
    doc = store.add_document(run, file_name="trade_licence.pdf", declared_type="C3", classified_type="C3",
                             class_confidence=0.995, page_count=1)
    store.add_fields(doc, [{"field_name": "expiry_date", "raw_value": "2027-06-04", "confidence": 0.99, "page": 1}])
    store.add_completeness(run, [{"item_code": "C3", "status": "present", "document_id": doc}])
    store.add_finding(run, requirement_code="licence_validity", verdict="met", rationale="291 days left",
                      citations=[{"chunk_id": "RD-01-v2-Art4", "doc_id": "RD-01", "clause_id": "RD-01 Art.4",
                                  "clause_version": "v2", "quote": "at least 90 days", "quote_verified": True,
                                  "in_force_on_app_date": True}])
    store.add_outcome(run, completeness_verdict="complete", risk_tier="low", total_risk_score=0,
                      recommendation="approve", route_to_role="technical_reviewer")
    store.finish_run(run, "awaiting_review", steps_used=5, tokens_in=1200, tokens_out=300)
    return run


def test_memory_store_holds_a_run_and_applies_the_allowed_values():
    s = MemoryStore()
    run = _write_run(s)
    assert s.tables["case_runs"][0]["status"] == "awaiting_review" and len(s.tables["citations"]) == 1
    with pytest.raises(ValueError):
        s.add_finding(run, requirement_code="x", verdict="probably", rationale="?")
    s.add_finding(run, requirement_code="secondary_containment", verdict="unclear",
                  rationale="The AI's answer couldn't be used; please assess.",
                  officer_note="Not checked: see the AI's answer.", model_answer="{\"verdict\": \"met\" ...")
    assert s.tables["findings"][-1]["model_answer"].startswith("{")       # kept apart from the rationale (D-089)
    with pytest.raises(ValueError):
        s.add_work_queue(CASE, run, "tired", {})
    with pytest.raises(ValueError):
        s.add_outcome(run, completeness_verdict="complete", decision="approved")      # no such column


class _Cur:
    def __init__(self, log):
        self.log = log

    def execute(self, sql, params):
        self.log.append((sql, [params]))

    def executemany(self, sql, params):
        self.log.append((sql, params))


class _Conn:
    def __init__(self, log):
        self.log, self.commits = log, 0

    def cursor(self):
        return _Cur(self.log)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def close(self):
        pass


def test_sql_store_uses_parameters_only_and_commits_per_method():
    log, conns = [], []

    def connect():
        conns.append(_Conn(log))
        return conns[-1]

    _write_run(SqlStore(connect))
    assert all(c.commits == 1 for c in conns)
    for sql, params in log:
        assert "?" in sql and CASE not in sql and "291" not in sql                  # values only as parameters
        assert all(not isinstance(v, uuid.UUID) for row in params for v in row)       # UUIDs sent as text


def _local():
    try:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "data" / "loaders"))
        import load_sql_local as L
        import pyodbc
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[2] / ".env")
        cs = L.conn_str(os.getenv("MSSQL_DB", "uc1"))
        pyodbc.connect(cs, timeout=3).close()
        return lambda: pyodbc.connect(cs)
    except Exception:
        return None


@pytest.mark.skipif(_local() is None, reason="local SQL Server not running (make db-up)")
def test_sql_store_against_the_local_database():
    connect = _local()
    run = _write_run(SqlStore(connect))
    cur = connect().cursor()
    st = cur.execute("SELECT status, steps_used FROM work.case_runs WHERE run_id = ?", str(run)).fetchone()
    n = cur.execute("SELECT COUNT(*) FROM work.citations c JOIN work.findings f ON f.finding_id = c.finding_id "
                    "WHERE f.run_id = ?", str(run)).fetchone()[0]
    try:
        assert tuple(st) == ("awaiting_review", 5) and n == 1
    finally:                       # the laptop database only (sa); agent_writer in Azure has no DELETE
        for sql in ("DELETE c FROM work.citations c JOIN work.findings f ON f.finding_id = c.finding_id WHERE f.run_id = ?",
                    "DELETE FROM work.findings WHERE run_id = ?", "DELETE FROM work.case_outcomes WHERE run_id = ?",
                    "DELETE FROM work.completeness_items WHERE run_id = ?",
                    "DELETE e FROM work.extracted_fields e JOIN work.documents d ON d.document_id = e.document_id WHERE d.run_id = ?",
                    "DELETE FROM work.documents WHERE run_id = ?", "DELETE FROM work.drafts WHERE run_id = ?",
                    "DELETE FROM work.proposed_conditions WHERE run_id = ?", "DELETE FROM work.case_runs WHERE run_id = ?"):
            cur.execute(sql, str(run))
        cur.connection.commit()
