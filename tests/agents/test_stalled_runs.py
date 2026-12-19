"""Runs whose container died are ended and handed to a person (BF-V27, D-138): infra/sql/stalled_runs.sql, called at
the start of every agent run (src/agents/workflow.py). The SQL tests need `make db-up` and `make sql-stalled-runs-local`. A dead run is imitated by a 'running' row with an old start time; ledger rows
can't be deleted, so the tests' rows stay locally.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import uuid

import pyodbc
import pytest

from src.agents.store import MemoryStore, SqlStore
from src.common.audit_trail import trail_problems
from tests.agents.test_plumbing import _local
from tests.agents.test_workflow import CLEANUP, TRAJ, run

CASE, OTHER = "UC1-P1-002", "UC1-P1-010"
LIVE = TRAJ["A8"]["case_id"]


# ---------- offline ----------

def test_a_failing_check_never_stops_a_run():
    class Broken(MemoryStore):
        def close_stalled(self):
            raise RuntimeError("no such procedure")
    assert run(CASE, store=Broken())[1].status == "awaiting_review"


# ---------- against the local SQL Server ----------

@pytest.fixture()
def db():
    connect = _local()
    if connect is None:
        pytest.skip("local SQL Server not running (make db-up)")
    if connect().cursor().execute("SELECT OBJECT_ID('work.close_stalled_runs')").fetchone()[0] is None:
        pytest.skip("run make sql-stalled-runs-local first")
    runs: list[str] = []
    yield connect, runs
    cur = connect().cursor()
    for run_id in runs:
        for sql in CLEANUP:
            cur.execute(sql, run_id)
    cur.connection.commit()


def _running(db, case=CASE, started_min_ago=30, rows=()) -> str:
    """A 'running' row; `rows` = (actor_type, step_name, minutes ago) ledger rows."""
    connect, runs = db
    run_id = str(uuid.uuid4())
    runs.append(run_id)
    cur = connect().cursor()
    cur.execute("INSERT INTO work.case_runs (run_id, case_id, status, started_at, prompt_bundle_ver) VALUES "
                "(?, ?, 'running', DATEADD(minute, ?, SYSUTCDATETIME()), 'test')", run_id, case, -started_min_ago)
    for actor, step, ago in rows:
        cur.execute("INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, occurred_at) "
                    "VALUES (?, ?, ?, ?, 'test', DATEADD(minute, ?, SYSUTCDATETIME()))", case, run_id, step, actor, -ago)
    cur.connection.commit()
    return run_id


def _close(connect, minutes=None) -> dict:
    cur = connect().cursor()
    cur.execute("EXEC work.close_stalled_runs" + (f" {int(minutes)}" if minutes else ""))
    out = {str(r[1]).lower(): bool(r[2]) for r in cur.fetchall()}
    cur.connection.commit()
    return out


def _status(connect, run_id):
    return connect().cursor().execute("SELECT status FROM work.case_runs WHERE run_id = ?", run_id).fetchone()[0]


def _ledger(connect, run_id):
    cur = connect().cursor()
    cur.execute("SELECT * FROM audit.agent_steps WHERE run_id = ? ORDER BY step_seq", run_id)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_a_dead_run_reaches_a_person_with_context_and_a_trail(db):
    connect, _ = db
    rid = _running(db, rows=[("agent", "workflow.run_started", 30), ("tool", "compliance.search_rules.finished", 28)])
    assert _close(connect)[rid] is True
    assert _status(connect, rid) == "failed_to_queue"
    item = connect().cursor().execute("SELECT reason, context, resolved_at FROM work.work_queue WHERE run_id = ?",
                                      rid).fetchall()
    assert len(item) == 1 and item[0].reason == "other" and item[0].resolved_at is None
    ctx = json.loads(item[0].context)
    assert (ctx["error"], ctx["last_step"], ctx["partial_decision"]) == ("run_stalled",
                                                                        "compliance.search_rules.finished", False)
    assert "stopped partway" in ctx["message"]
    rows = _ledger(connect, rid)
    assert [r["step_name"] for r in rows[-2:]] == ["workflow.work_queue", "workflow.run_ended"]
    assert {(r["actor_type"], r["actor_id"]) for r in rows[-2:]} == {("system", "stalled-run-check")}
    end = json.loads(rows[-1]["output_ref"])
    assert (end["run_id"], end["status"], end["work_queue_reason"], end["steps"], end["recommendation"]) == (
        rid, "failed_to_queue", "other", [], None)


def test_a_second_check_changes_nothing(db):
    connect, _ = db
    rid = _running(db)
    assert rid in _close(connect)
    before = len(_ledger(connect, rid))
    assert rid not in _close(connect) and len(_ledger(connect, rid)) == before


@pytest.mark.parametrize("started, rows", [
    (3, []),                                                        # just started
    (40, [("tool", "intake.extract_document.finished", 4)]),        # old and slow, but alive
])
def test_a_living_run_is_left_alone(db, started, rows):
    connect, _ = db
    rid = _running(db, started_min_ago=started, rows=rows)
    assert rid not in _close(connect) and _status(connect, rid) == "running"


def test_an_officer_opening_the_case_does_not_keep_a_dead_run_alive(db):
    connect, _ = db
    rid = _running(db, rows=[("tool", "intake.extract_document.started", 30), ("human", "copilot.case_viewed", 1)])
    assert rid in _close(connect)
    ctx = json.loads(connect().cursor().execute("SELECT context FROM work.work_queue WHERE run_id = ?", rid).fetchone()[0])
    assert ctx["last_step"] == "intake.extract_document.started"


def test_a_case_already_run_again_gets_no_queue_item(db):
    connect, _ = db
    old, new = _running(db, started_min_ago=60), _running(db, started_min_ago=1)
    assert _close(connect)[old] is False
    assert _status(connect, old) == "failed_to_queue" and _status(connect, new) == "running"
    assert connect().cursor().execute("SELECT COUNT(*) FROM work.work_queue WHERE run_id = ?", old).fetchone()[0] == 0
    (end,) = _ledger(connect, old)
    assert json.loads(end["output_ref"])["work_queue_reason"] is None


def test_the_next_agent_run_closes_it(db):
    connect, runs = db
    dead = _running(db, case=OTHER)
    _, out = run(LIVE, store=SqlStore(connect))
    runs.append(str(out.run_id))
    assert out.status == "awaiting_review" and _status(connect, dead) == "failed_to_queue"


def test_too_short_a_silence_is_refused(db):
    connect, _ = db
    rid = _running(db)
    with pytest.raises(pyodbc.Error, match="50141"):
        _close(connect, 4)
    assert _status(connect, rid) == "running"


def test_the_agents_role_may_run_it(db):
    """As in Azure, where the agent is not the database owner."""
    connect, _ = db
    rid, user = _running(db), f"t_{uuid.uuid4().hex[:8]}"
    cur = connect().cursor()                                          # one transaction, so the test user never stays
    cur.execute(f"CREATE USER {user} WITHOUT LOGIN")
    cur.execute(f"ALTER ROLE agent_writer ADD MEMBER {user}")
    cur.execute(f"EXECUTE AS USER = '{user}'")
    closed = [str(r[1]).lower() for r in cur.execute("EXEC work.close_stalled_runs").fetchall()]
    cur.execute("REVERT")                                              # a pooled connection would stay the test user
    cur.connection.rollback()
    assert rid in closed


def test_the_rows_it_writes_are_a_valid_trail(db):
    connect, _ = db
    rid = _running(db)
    _close(connect)
    assert trail_problems(_ledger(connect, rid)) == []
