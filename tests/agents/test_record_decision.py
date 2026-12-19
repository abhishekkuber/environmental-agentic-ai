"""audit.record_decision against the local SQL Server (Part F step F4, D-112, D-118): see infra/sql/record_decision.sql.
Runs A1 through the workflow into the local database (so the run exists), then calls the procedure as the flow will.
Ledger rows can't be deleted (append-only, Part C), so the test's rows stay in the laptop database, as earlier tests'.
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import json
import uuid

import pyodbc
import pytest

from src.agents.store import SqlStore
from tests.agents.test_plumbing import _local
from tests.agents.test_workflow import CLEANUP, run

CALL = "EXEC audit.record_decision ?, ?, ?, ?, ?, ?, ?, ?"
APPROVER = "reviewer.air@example.test"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-16-le")).hexdigest()         # NVARCHAR = UTF-16LE bytes


@pytest.fixture(scope="module")
def a1():
    connect = _local()
    if connect is None:
        pytest.skip("local SQL Server not running (make db-up)")
    out = run("UC1-P1-002", store=SqlStore(connect))[1]
    yield connect, out
    cur = connect().cursor()
    for sql in CLEANUP:
        try:
            cur.execute(sql, str(out.run_id))
        except pyodbc.Error:
            pass
    cur.connection.commit()


def call(connect, *args):
    cur = connect().cursor()
    seq = cur.execute(CALL, *args).fetchone()[0]
    cur.connection.commit()
    return cur.execute("SELECT case_id, run_id, step_name, actor_type, actor_id, input_hash, output_ref, human_action, "
                       "human_reason FROM audit.agent_steps WHERE step_seq = ?", seq).fetchone()


def test_approval_writes_one_human_row_with_hash_and_pointer(a1):
    connect, out = a1
    row_id = str(uuid.uuid4())
    r = call(connect, "UC1-P1-002", str(out.run_id), APPROVER, "approve", "Conditions 1–3 standard", row_id,
             "approve", 0)
    assert (r.case_id, str(r.run_id).lower(), r.step_name, r.actor_type, r.actor_id, r.human_action) == (
        "UC1-P1-002", str(out.run_id), "workflow.decision_recorded", "human", APPROVER, "approve")
    assert r.input_hash == sha("Conditions 1–3 standard") and r.human_reason is None        # hash only (D-112)
    ref = json.loads(r.output_ref)
    ref["row_id"] = ref["row_id"].lower()
    assert ref == {"store": "dataverse", "table": "tm_reviewdecision", "row_id": row_id,
                   "proposed_outcome": "approve", "escalated": False}


def test_return_and_empty_comment(a1):
    connect, out = a1
    r = call(connect, "UC1-P1-002", str(out.run_id), APPROVER, "return", None, str(uuid.uuid4()), "approve", 1)
    assert r.human_action == "return" and r.input_hash == sha("") and json.loads(r.output_ref)["escalated"] is True


def test_return_with_comment_and_row_left_out(a1):
    """As the flow sends it (F5 Run 2): the SQL connector omits empty parameters, so no @comment, no @decision_row_id."""
    connect, out = a1
    cur = connect().cursor()
    seq = cur.execute("EXEC audit.record_decision @case_id = ?, @run_id = ?, @approver = ?, @outcome = 'return', "
                      "@proposed_outcome = 'approve_with_conditions', @escalated = 0",
                      "UC1-P1-002", str(out.run_id), APPROVER).fetchone()[0]
    cur.connection.commit()
    r = cur.execute("SELECT human_action, input_hash, output_ref FROM audit.agent_steps WHERE step_seq = ?", seq).fetchone()
    assert r.human_action == "return" and r.input_hash == sha("")
    assert json.loads(r.output_ref) == {"store": "dataverse", "table": "tm_reviewdecision",
                                        "proposed_outcome": "approve_with_conditions", "escalated": False}


@pytest.mark.parametrize("change, code", [
    ({"run": str(uuid.uuid4())}, 50103),                     # unknown run
    ({"case": "UC1-P2-023"}, 50103),                         # a run of another case
    ({"outcome": "decide"}, 50101),
    ({"approver": "reviewer.air"}, 50102),
])
def test_refused_and_nothing_written(a1, change, code):
    connect, out = a1
    cur = connect().cursor()
    before = cur.execute("SELECT COUNT(*) FROM audit.agent_steps").fetchone()[0]
    args = ["UC1-P1-002", str(out.run_id), APPROVER, "approve", "ok", str(uuid.uuid4()), "approve", 0]
    for k, i in (("case", 0), ("run", 1), ("approver", 2), ("outcome", 3)):
        if k in change:
            args[i] = change[k]
    with pytest.raises(pyodbc.Error) as e:
        cur.execute(CALL, *args).fetchall()
    assert str(code) in str(e.value)
    cur.connection.rollback()
    assert cur.execute("SELECT COUNT(*) FROM audit.agent_steps").fetchone()[0] == before


def test_workflow_rw_has_only_the_view_and_the_two_procedures(a1):
    connect, _ = a1
    rows = connect().cursor().execute(
        "SELECT p.permission_name, p.state_desc, OBJECT_SCHEMA_NAME(p.major_id) + '.' + OBJECT_NAME(p.major_id) "
        "FROM sys.database_permissions p WHERE p.grantee_principal_id = DATABASE_PRINCIPAL_ID('workflow_rw')"
    ).fetchall()
    assert sorted(tuple(x) for x in rows) == [("EXECUTE", "GRANT", "audit.record_copilot_event"),   # refusals only, D-125 (copilot.sql)
                                              ("EXECUTE", "GRANT", "audit.record_decision"),
                                              ("SELECT", "GRANT", "work.v_review_queue")]
