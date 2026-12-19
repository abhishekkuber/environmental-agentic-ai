"""The copilot tools against the local SQL Server (Part G step G1; D-121, D-124): see infra/sql/copilot.sql and
src/tools/copilot.py. Runs A1 (UC1-P1-002, air), A2 (UC1-P2-023, groundwater, incomplete) and A5 (UC1-P1-010, no rule
covers the activity) through the workflow into the local database, then calls the tools as the copilot will, through the
real views and audit.record_copilot_event. Ledger rows can't be deleted (append-only, Part C), so the test's rows stay in
the laptop database, as earlier tests' do. Apply the SQL first: `make sql-copilot-local`.
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import json

import pyodbc
import pytest

from src.agents.store import SqlStore
from src.tools.copilot import SqlCopilotSource
from src.tools.registry import COPILOT_BY_NAME, Deps
from src.tools.runner import run_tool
from tests.agents.test_plumbing import _local
from tests.agents.test_workflow import CLEANUP, run
from tests.tools.test_copilot import header

AIR = header(upn="reviewer.air@example.test", roles=("Review.Act", "Dept.AirIndustrial"))
GW = header(upn="reviewer.gw@example.test", roles=("Review.Act", "Dept.Groundwater"))


@pytest.fixture(scope="module")
def db():
    connect = _local()
    if connect is None:
        pytest.skip("local SQL Server not running (make db-up)")
    runs = {sid: run(case, store=SqlStore(connect))[1] for sid, case in
            [("A1", "UC1-P1-002"), ("A2", "UC1-P2-023"), ("A5", "UC1-P1-010")]}
    yield connect, runs
    cur = connect().cursor()
    for out in runs.values():
        for sql in CLEANUP:
            try:
                cur.execute(sql, str(out.run_id))
            except pyodbc.Error:
                pass
    cur.connection.commit()


def call(connect, name, body, hdr):
    status, text = run_tool(COPILOT_BY_NAME[name], json.dumps(body), Deps(copilot=SqlCopilotSource(connect)), hdr)
    return status, json.loads(text)


def last_rows(connect, case_id, n=1):
    cur = connect().cursor()
    rows = cur.execute("SELECT TOP (?) step_name, actor_type, actor_id, run_id, input_hash, output_ref, human_action "
                       "FROM audit.agent_steps WHERE case_id = ? ORDER BY step_seq DESC", n, case_id).fetchall()
    return [dict(zip(("step", "actor_type", "actor", "run_id", "hash", "note", "action"), r)) for r in rows]


def test_a1_summary_from_the_views_and_logged(db):
    connect, runs = db
    status, body = call(connect, "get_case_summary", {"case_id": "UC1-P1-002"}, AIR)
    assert status == 200, body
    assert body["run_id"] == str(runs["A1"].run_id) and body["review_ready"] is True
    assert body["review_state"] == "not_submitted"
    assert (body["recommendation"], body["department"], body["approver_role"]) == ("approve", "air_industrial",
                                                                                  "technical_reviewer")
    assert body["findings"] and all(f["clauses"] for f in body["findings"] if f["verdict"] != "unclear")
    assert body["risk_factors"] and {d["kind"] for d in body["drafts"]} == {"decision_pack", "decision_letter"}
    row = last_rows(connect, "UC1-P1-002")[0]
    assert (row["step"], row["actor_type"], row["actor"], str(row["run_id"]).lower(), row["action"]) == (
        "copilot.case_viewed", "human", "reviewer.air@example.test", str(runs["A1"].run_id), None)


def test_a1_evidence_has_quotes_checked_and_in_force(db):
    connect, _ = db
    summary = call(connect, "get_case_summary", {"case_id": "UC1-P1-002"}, AIR)[1]
    code = next(f["requirement_code"] for f in summary["findings"] if f["clauses"])
    status, body = call(connect, "get_finding_evidence", {"case_id": "UC1-P1-002", "requirement_code": code}, AIR)
    assert status == 200 and body["citations"]
    assert all(c["quote"] and c["quote_verified"] and c["in_force_on_application_date"] for c in body["citations"])
    row = last_rows(connect, "UC1-P1-002")[0]
    assert row["step"] == "copilot.evidence_viewed" and json.loads(row["note"]) == {"requirement_code": code}


def test_a7_other_department_refused_and_logged(db):
    connect, _ = db
    status, body = call(connect, "get_case_summary", {"case_id": "UC1-P1-002"}, GW)
    assert status == 403 and body["code"] == "not_your_department"
    row = last_rows(connect, "UC1-P1-002")[0]
    assert (row["step"], row["actor"], row["run_id"]) == ("copilot.access_denied", "reviewer.gw@example.test", None)
    assert json.loads(row["note"]) == {"officer_departments": ["groundwater"], "requested_department": "air_industrial"}


def test_a1_submit_logs_the_reason_as_a_hash(db):
    connect, runs = db
    summary = call(connect, "get_case_summary", {"case_id": "UC1-P1-002"}, AIR)[1]
    feedback = [{"requirement_code": f["requirement_code"], "action": "accept"} for f in summary["findings"]]
    status, body = call(connect, "submit_review", {"case_id": "UC1-P1-002", "run_id": summary["run_id"],
                                                   "outcome": "approve", "reason": "Standard", "feedback": feedback}, AIR)
    assert status == 200, body
    assert body["run_id"] == str(runs["A1"].run_id).upper() and len(json.loads(body["feedback_json"])) == len(feedback)
    row = last_rows(connect, "UC1-P1-002")[0]
    assert (row["step"], row["action"]) == ("copilot.review_submitted", "submit")
    assert row["hash"] == hashlib.sha256("Standard".encode("utf-16-le")).hexdigest()


def test_a1_review_state_follows_the_ledger(db):
    """not_submitted → submitted (copilot row, written by the submit test above) → decided (Part F's decision row)."""
    connect, runs = db
    run_id = str(runs["A1"].run_id)
    body = call(connect, "get_case_summary", {"case_id": "UC1-P1-002"}, AIR)[1]
    assert body["review_state"] == "submitted" and body["review_ready"] is True
    cur = connect().cursor()
    cur.execute("EXEC audit.record_decision @case_id = ?, @run_id = ?, @approver = ?, @outcome = 'approve', "
                "@comment = N'ok', @proposed_outcome = 'approve', @escalated = 0", "UC1-P1-002", run_id,
                "reviewer.air@example.test").fetchone()
    cur.connection.commit()
    body = call(connect, "get_case_summary", {"case_id": "UC1-P1-002"}, AIR)[1]
    assert (body["review_state"], body["review_ready"]) == ("decided", False)
    status, err = call(connect, "submit_review", {"case_id": "UC1-P1-002", "run_id": run_id, "outcome": "approve",
                                                  "reason": "again", "feedback": []}, AIR)
    assert status == 409 and "already been decided" in err["message"]


def test_a2_gaps_and_only_request_information(db):
    connect, runs = db
    hdr = header(upn="reviewer.gw@example.test", roles=("Review.Act", "Dept.Groundwater"))
    body = call(connect, "get_case_summary", {"case_id": "UC1-P2-023"}, hdr)[1]
    assert body["run_status"] == "rfi_drafted" and body["checklist_gaps"] and body["recommendation"] == "request_information"
    base = {"case_id": "UC1-P2-023", "run_id": body["run_id"], "reason": "Survey missing", "feedback": []}
    assert call(connect, "submit_review", {**base, "outcome": "approve"}, hdr)[0] == 400
    assert call(connect, "submit_review", {**base, "outcome": "request_information"}, hdr)[0] == 200


def test_a5_no_letter_so_no_submit(db):
    connect, _ = db
    body = call(connect, "get_case_summary", {"case_id": "UC1-P1-010"}, AIR)[1]
    assert body["recommendation"] is None and body["work_queue_reason"] == "activity_not_covered"
    assert body["work_queue_message"].startswith("No rule could be confirmed to cover the activity")   # BF-V30
    status, err = call(connect, "submit_review", {"case_id": "UC1-P1-010", "run_id": body["run_id"],
                                                  "outcome": "refuse", "reason": "Not covered", "feedback": []}, AIR)
    assert status == 409 and "no letter" in err["message"]


@pytest.mark.parametrize("args", [("unknown", "a@b.cd", "UC1-P1-002"), ("case_viewed", "not-a-name", "UC1-P1-002"),
                                  ("case_viewed", "a@b.cd", "XYZ"), ("case_viewed", "a@b.cd", "UC1-P1-002", None, None,
                                                                     "not json")])
def test_procedure_refuses_bad_calls_and_writes_nothing(db, args):
    connect, _ = db
    cur = connect().cursor()
    before = cur.execute("SELECT COUNT(*) FROM audit.agent_steps").fetchone()[0]
    padded = list(args) + [None] * (6 - len(args))
    with pytest.raises(pyodbc.Error):
        cur.execute("EXEC audit.record_copilot_event ?, ?, ?, ?, ?, ?", *padded).fetchone()
    cur.connection.rollback()
    assert cur.execute("SELECT COUNT(*) FROM audit.agent_steps").fetchone()[0] == before


def test_copilot_reader_has_exactly_its_grants(db):
    connect, _ = db
    rows = connect().cursor().execute(
        "SELECT p.permission_name, OBJECT_SCHEMA_NAME(p.major_id) + '.' + OBJECT_NAME(p.major_id) "
        "FROM sys.database_permissions p WHERE p.grantee_principal_id = DATABASE_PRINCIPAL_ID('copilot_reader')").fetchall()
    assert sorted(tuple(r) for r in rows) == [
        ("EXECUTE", "audit.record_copilot_event"), ("SELECT", "work.v_case_context"), ("SELECT", "work.v_copilot_case"),
        ("SELECT", "work.v_copilot_details"), ("SELECT", "work.v_copilot_findings")]
