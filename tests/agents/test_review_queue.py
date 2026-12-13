"""work.v_review_queue against the local SQL Server (Part F step F1, D-109): see infra/sql/review_queue.sql.
Runs A1, A2, A5 and A8 through the workflow into the local database, then reads the view as the flow will.
Exercise content: fictional data.
"""
from __future__ import annotations

import pytest

from src.agents.store import SqlStore
from tests.agents.test_plumbing import _local
from tests.agents.test_workflow import CLEANUP, run

COLS = ("run_id", "case_id", "permit_type", "department", "status", "recommendation", "risk_tier", "route_to_role",
        "work_queue_reason", "pack_path", "letter_path", "letter_type")


@pytest.mark.skipif(_local() is None, reason="local SQL Server not running (make db-up)")
def test_the_view_shows_each_ready_run_once_with_its_drafts():
    connect = _local()
    runs = {sid: run(case, store=SqlStore(connect), faults=f)[1] for sid, case, f in [
        ("A1", "UC1-P1-002", {}), ("A2", "UC1-P2-023", {}), ("A5", "UC1-P1-010", {}),
        ("A8", "UC1-P2-005", {"extract_document": "upstream_unavailable"})]}
    again = run("UC1-P1-002", store=SqlStore(connect))[1]          # a re-run of A1 supersedes the first
    cur = connect().cursor()
    ids = [str(o.run_id) for o in [*runs.values(), again]]
    try:
        rows = {r[0].lower(): dict(zip(COLS, r)) for r in cur.execute(
            f"SELECT {', '.join(COLS)} FROM work.v_review_queue WHERE run_id IN ({', '.join('?' * len(ids))})",
            *ids).fetchall()}
        a1, a2, a5 = (rows.get(str(runs[s].run_id)) for s in ("A1", "A2", "A5"))
        assert a1 is None and rows[str(again.run_id)]["status"] == "awaiting_review"     # latest run only
        r1 = rows[str(again.run_id)]
        assert (r1["recommendation"], r1["route_to_role"], r1["department"]) == ("approve", "technical_reviewer",
                                                                                 "air_industrial")
        assert r1["pack_path"].startswith("Drafts/air_industrial/UC1-P1-002/decision_pack_")
        assert r1["letter_path"].startswith("Drafts/air_industrial/UC1-P1-002/decision_letter_")      # D-113
        assert r1["letter_type"] == "decision_letter"
        assert (a2["status"], a2["letter_type"], a2["pack_path"]) == ("rfi_drafted", "rfi_letter", None)
        assert a2["letter_path"].startswith("Drafts/groundwater/UC1-P2-023/rfi_letter_")
        assert (a5["status"], a5["recommendation"], a5["work_queue_reason"]) == ("routed_to_officer", None,
                                                                                "activity_not_covered")
        assert str(runs["A8"].run_id) not in rows                                         # failed_to_queue: no review
        role = cur.execute("SELECT p.permission_name, OBJECT_SCHEMA_NAME(p.major_id) + '.' + OBJECT_NAME(p.major_id) "
                           "FROM sys.database_permissions p WHERE p.grantee_principal_id = DATABASE_PRINCIPAL_ID('workflow_rw')"
                           ).fetchall()
        assert ("SELECT", "work.v_review_queue") in [tuple(x) for x in role]     # full grants: test_record_decision
    finally:
        for rid in ids:
            for sql in CLEANUP:
                cur.execute(sql, rid)
        cur.connection.commit()
