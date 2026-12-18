"""Closing work-queue items (BF-V34, D-136): the agent supersedes earlier runs' items when a case is run again
(src/agents/store.py, workflow.py), and people assign and close items through two procedures that always write the
ledger (infra/sql/queue_resolution.sql). Memory tests always run; the SQL tests need `make db-up` and the script
applied (`make sql-queue-resolution-local`). Ledger rows can't be deleted, so the SQL tests' rows stay locally.
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import json

import pyodbc
import pytest

from eval.agent_runs import setup
from src.agents.store import MemoryStore, SqlStore
from tests.agents.test_plumbing import _local
from tests.agents.test_workflow import CLEANUP, TRAJ, run

A8 = TRAJ["A8"]["case_id"]                                   # document reader down → dependency_failure


def test_a_rerun_supersedes_the_failed_runs_item_in_memory():
    store = MemoryStore()
    _, failed = run(A8, store=store, **setup("A8"))
    item = store.tables["work_queue"][0]
    assert failed.status == "failed_to_queue" and item.get("resolved_at") is None
    rt, again = run(A8, store=store)
    assert again.status != "failed_to_queue"
    assert (item["resolution"], item["resolved_by"]) == ("superseded", "agent-runtime")
    names = [r.step_name for r in rt.sink.rows]
    assert names[-1] == "workflow.run_ended" and names[-2] == "workflow.queue_superseded"
    assert json.loads(rt.sink.rows[-2].output_ref)["superseded"] == 1


def test_a_run_never_supersedes_its_own_item_and_a_quiet_run_writes_no_row():
    store = MemoryStore()
    rt, out = run(A8, store=store, **setup("A8"))
    assert store.tables["work_queue"][0].get("resolution") is None
    assert "workflow.queue_superseded" not in [r.step_name for r in rt.sink.rows]


def test_a_store_fault_does_not_change_the_run():
    class Broken(MemoryStore):
        def supersede_queue(self, case_id, run_id):
            raise RuntimeError("database refused")
    _, out = run(A8, store=Broken())
    assert out.status == "awaiting_review"


# ---------- against the local SQL Server ----------

@pytest.fixture(scope="module")
def db():
    connect = _local()
    if connect is None:
        pytest.skip("local SQL Server not running (make db-up)")
    cols = {r[0] for r in connect().cursor().execute(
        "SELECT name FROM sys.columns WHERE object_id = OBJECT_ID('work.work_queue')").fetchall()}
    if "resolution" not in cols:
        pytest.skip("run make sql-queue-resolution-local first")
    runs = []
    yield connect, runs
    cur = connect().cursor()
    for run_id in runs:
        for sql in CLEANUP:
            try:
                cur.execute(sql, run_id)
            except pyodbc.Error:
                pass
    cur.connection.commit()


def _failed(db) -> tuple[str, int]:
    connect, runs = db
    out = run(A8, store=SqlStore(connect), **setup("A8"))[1]
    runs.append(str(out.run_id))
    qid = connect().cursor().execute("SELECT queue_item_id FROM work.work_queue WHERE run_id = ?",
                                     str(out.run_id)).fetchone()[0]
    return str(out.run_id), qid


def _item(connect, qid):
    return connect().cursor().execute("SELECT assigned_to, resolved_at, resolution, resolved_by FROM work.work_queue "
                                      "WHERE queue_item_id = ?", qid).fetchone()


def _exec(connect, sql, *args):
    cur = connect().cursor()
    row = cur.execute(sql, *args).fetchone() if sql.startswith("EXEC work.resolve") else cur.execute(sql, *args)
    cur.connection.commit()
    return row


def _last_ledger(connect, case_id):
    return connect().cursor().execute("SELECT TOP 1 step_name, actor_type, actor_id, input_hash, output_ref, "
                                      "human_action FROM audit.agent_steps WHERE case_id = ? ORDER BY step_seq DESC",
                                      case_id).fetchone()


def test_sql_rerun_supersedes_the_earlier_item(db):
    connect, runs = db
    _, qid = _failed(db)
    again = run(A8, store=SqlStore(connect))[1]
    runs.append(str(again.run_id))
    a = _item(connect, qid)
    assert (a.resolution, a.resolved_by) == ("superseded", "agent-runtime") and a.resolved_at is not None


def test_sql_assign_then_resolve_write_the_ledger(db):
    connect, _ = db
    _, qid = _failed(db)
    _exec(connect, "EXEC work.assign_queue_item ?, ?", qid, "reviewer.gw@example.test")
    r = _last_ledger(connect, A8)
    assert (r.step_name, r.actor_type, r.human_action) == ("workflow.queue_item_assigned", "human", None)
    assert json.loads(r.output_ref) == {"queue_item_id": qid, "reason": "dependency_failure",
                                        "assigned_to": "reviewer.gw@example.test"}
    _exec(connect, "EXEC work.resolve_queue_item ?, ?, ?", qid, "handled", "Re-scanned and rerun")
    a = _item(connect, qid)
    assert (a.assigned_to, a.resolution) == ("reviewer.gw@example.test", "handled") and a.resolved_at is not None
    r = _last_ledger(connect, A8)
    assert (r.step_name, r.actor_type, r.actor_id, r.human_action) == (
        "workflow.queue_item_resolved", "human", a.resolved_by, "handled")
    assert r.input_hash == hashlib.sha256("Re-scanned and rerun".encode("utf-16-le")).hexdigest()   # hash only
    assert "Re-scanned" not in (r.output_ref or "")


@pytest.mark.parametrize("args, number", [
    (("handled",), 50134),                    # already closed (closed first below)
    (("superseded",), 50133),                 # only the agent runtime supersedes
])
def test_sql_refusals_write_nothing(db, args, number):
    connect, _ = db
    _, qid = _failed(db)
    if number == 50134:
        _exec(connect, "EXEC work.resolve_queue_item ?, ?, ?", qid, "dismissed", None)
    before = _last_ledger(connect, A8)
    with pytest.raises(pyodbc.Error, match=str(number)):
        _exec(connect, "EXEC work.resolve_queue_item ?, ?, ?", qid, *args, None)
    assert tuple(_last_ledger(connect, A8)) == tuple(before)


def test_sql_unknown_item_and_bad_assignee_are_refused(db):
    connect, _ = db
    with pytest.raises(pyodbc.Error, match="50134"):
        _exec(connect, "EXEC work.resolve_queue_item ?, ?, ?", -1, "handled", None)
    _, qid = _failed(db)
    with pytest.raises(pyodbc.Error, match="50131"):
        _exec(connect, "EXEC work.assign_queue_item ?, ?", qid, "not a sign-in name")


def test_list_lines_show_open_items_plainly():
    from eval.work_queue import rows_to_text
    (line,) = rows_to_text([(22, "UC1-PT2-000070", "dependency_failure", 41, None, None)])
    assert line.split() == ["22", "UC1-PT2-000070", "dependency_failure", "41", "h", "-", "open"]
