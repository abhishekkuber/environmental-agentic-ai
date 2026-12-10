"""Prove the audit ledger can't be changed (Phase 3 Part C; FR-1.19; D-015, D-073, D-074).

WHAT: `--local` (step C2) runs against the local SQL Server 2022 in Docker (`make db-up db-load`), where test rows
      can be written freely:
        1. writes one row of each kind through the real writer (`AuditTrail` + `SqlSink`), as a stand-in for each
           service role (`EXECUTE AS USER`): agent_writer may insert, agent_reader may not;
        2. reads the rows back and compares them with what was written;
        3. tries UPDATE, DELETE and TRUNCATE as the admin (`sa`) and UPDATE/DELETE as each role's stand-in user,
           each inside a transaction that is rolled back; records the exact error number and text;
        4. reads the ledger's own records: the ledger view's name, the transactions with who committed them;
        5. generates a digest and verifies the ledger against it; records which database option verification needs.
      Results go to `eval/results/ledger-local-<date>.json`.
      `--azure` (step C3) is added in C3: the same attempts against Azure SQL with NO inserts (D-073).
WHY:  D-015 says the table is append-only; C0 found Microsoft's docs don't give the error text or say "the admin
      too" in so many words. This records what SQL actually does, on a database where test rows cost nothing.
FLOW: make db-up db-load ledger-local
      → users c2_agent_writer, c2_intake_api, c2_agent_reader, c2_auditor (WITHOUT LOGIN, local only) in their roles
      → 4 rows for case LOCAL-C2-TEST through AuditTrail; agent_reader's insert refused
      → UPDATE as sa → refused (error number, text); … → digest → verify → JSON
TESTS: no unit test; it IS the test (live, local). Its output file is the evidence (06 Evaluation Log, AU-000).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pyodbc
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.common.audit import COLUMNS  # noqa: E402
from src.common.audit_trail import AuditTrail, SqlSink  # noqa: E402
from src.prompts.registry import SqlPromptRegistry, file_hash  # noqa: E402

CASE = "LOCAL-C2-TEST"
ROLES = ["agent_writer", "intake_api", "agent_reader", "auditor"]
RESULTS = ROOT / "eval" / "results"


def local_conn() -> pyodbc.Connection:
    load_dotenv(ROOT / ".env")
    host, port, db = os.getenv("MSSQL_HOST", "localhost"), os.getenv("MSSQL_PORT", "1433"), os.environ["MSSQL_DB"]
    pw = os.environ["MSSQL_SA_PASSWORD"]
    return pyodbc.connect(f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={host},{port};DATABASE={db};"
                          f"UID=sa;PWD={{{pw}}};Encrypt=yes;TrustServerCertificate=yes", autocommit=False)


def sql_error(e: pyodbc.Error) -> dict:
    """pyodbc puts the SQL Server error number in brackets at the end of the text, e.g. '... (37359)'."""
    text = str(e.args[1]) if len(e.args) > 1 else str(e)
    nums = re.findall(r"\((\d{3,6})\)", text)
    msg = re.sub(r"\[[^\]]*\]", "", text).split(" (")[0].strip()
    return {"error_number": int(nums[0]) if nums else None, "message": msg[:300]}


def attempt(conn, sql: str, as_user: str | None = None) -> dict:
    """Run one statement that should be refused, inside a transaction that is always rolled back."""
    cur = conn.cursor()
    out = {"statement": sql, "as": as_user or "sa (admin)"}
    try:
        if as_user:
            cur.execute(f"EXECUTE AS USER = '{as_user}'")   # names come from the fixed list above
        cur.execute(sql)
        out.update(refused=False, rows_affected=cur.rowcount)
    except pyodbc.Error as e:
        out.update(refused=True, **sql_error(e))
    finally:
        try:
            conn.rollback()
        finally:
            if as_user:
                try:
                    cur.execute("REVERT")
                except pyodbc.Error:
                    pass
            conn.commit()
    return out


def setup_users(conn) -> None:
    cur = conn.cursor()
    for role in ROLES:
        u = f"c2_{role}"
        cur.execute(f"IF USER_ID('{u}') IS NULL CREATE USER [{u}] WITHOUT LOGIN")
        cur.execute(f"IF IS_ROLEMEMBER('{role}', '{u}') = 0 ALTER ROLE [{role}] ADD MEMBER [{u}]")
    conn.commit()


def impersonating(user: str):
    """A connect function for SqlSink whose session acts as `user` (impersonation lasts for the session)."""
    def connect():
        c = local_conn()
        c.cursor().execute(f"EXECUTE AS USER = '{user}'")
        return c
    return connect


def write_rows(conn, tmp: Path) -> tuple[uuid.UUID, list]:
    """One row of each kind, through the real writer, as agent_writer's stand-in."""
    prompt = tmp / "c2.test" / "1.0.0.md"
    prompt.parent.mkdir(parents=True)
    prompt.write_text("Test prompt for the C2 ledger check. Exercise content: fictional data.\n")
    cur = conn.cursor()
    cur.execute("DELETE FROM config.prompt_versions WHERE prompt_id = 'c2.test'")   # config is a normal table
    cur.execute("INSERT INTO config.prompt_versions (prompt_id, version, model_deployment, content_hash, released_at) "
                "VALUES (?, ?, ?, ?, ?)", "c2.test", "1.0.0", "chat-small", file_hash(prompt), datetime.now(timezone.utc).replace(tzinfo=None))
    conn.commit()

    run = uuid.uuid4()
    trail = AuditTrail(SqlSink(impersonating("c2_agent_writer")), CASE, run,
                       prompts=SqlPromptRegistry(local_conn, root=tmp))
    trail.model_call("intake", "c2.test", "1.0.0", "chat-small", input_text="messages", tokens_in=100, tokens_out=20,
                     latency_ms=900, safety_result="prompt_shields:clean", requested=[("call_c2", "list_case_documents")])
    with trail.tool_call("intake", "list_case_documents", {"call_context": {"case_id": CASE}}, call_id="call_c2") as call:
        call.done({"meta": {"tool": "list_case_documents", "tool_version": "0.3.0"}, "documents": []},
                  retrieved=["site_plan.pdf"])
    trail.human_action("review.decision", "reviewer.gw@example.test", "approve", reason="C2 test row")
    trail.system_event("tools.refused", "func-tools", {"code": "forbidden"})
    return run, trail.sink


def read_back(conn, run: uuid.UUID) -> list[dict]:
    cur = conn.cursor()
    cur.execute(f"SELECT step_seq, {', '.join(COLUMNS)}, occurred_at FROM audit.agent_steps "
                "WHERE case_id = ? AND run_id = ? ORDER BY step_seq", CASE, str(run))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def ledger_facts(conn) -> dict:
    cur = conn.cursor()
    cur.execute("SELECT t.ledger_type_desc, OBJECT_SCHEMA_NAME(t.ledger_view_id), OBJECT_NAME(t.ledger_view_id) "
                "FROM sys.tables t WHERE t.object_id = OBJECT_ID('audit.agent_steps')")
    kind, vschema, vname = cur.fetchone()
    cur.execute("SELECT name FROM sys.columns WHERE object_id = OBJECT_ID('audit.agent_steps') AND is_hidden = 1")
    hidden = [r[0] for r in cur.fetchall()]
    cur.execute("SELECT TOP 5 transaction_id, commit_time, principal_name FROM sys.database_ledger_transactions "
                "ORDER BY transaction_id DESC")
    tx = [{"transaction_id": r[0], "commit_time": str(r[1]), "principal_name": r[2]} for r in cur.fetchall()]
    cur.execute("SELECT snapshot_isolation_state_desc FROM sys.databases WHERE name = DB_NAME()")
    snap = cur.fetchone()[0]
    return {"table_kind": kind, "ledger_view": f"{vschema}.{vname}", "hidden_columns": hidden,
            "snapshot_isolation": snap, "latest_transactions": tx}


def digest_and_verify(conn) -> dict:
    cur = conn.cursor()
    cur.execute("EXEC sys.sp_generate_database_ledger_digest")
    digest = cur.fetchone()[0]
    conn.commit()
    out = {"digest": json.loads(digest)}

    def verify():
        """The procedure refuses to run inside a transaction (error 574), so autocommit is on while it runs."""
        conn.autocommit = True
        c = conn.cursor()
        c.execute("EXEC sys.sp_verify_database_ledger ?", f"[{digest}]")
        rows = []
        while True:
            try:
                rows += [list(map(str, r)) for r in c.fetchall()]
            except pyodbc.ProgrammingError:
                pass
            if not c.nextset():
                break
        conn.autocommit = False
        return {"verified": True, "result": rows}

    try:
        out["first_try"] = verify()
    except pyodbc.Error as e:
        conn.autocommit = False
        out["first_try"] = {"verified": False, **sql_error(e)}
        conn.autocommit = True
        conn.cursor().execute("ALTER DATABASE CURRENT SET ALLOW_SNAPSHOT_ISOLATION ON")
        conn.autocommit = False
        out["option_enabled"] = "ALLOW_SNAPSHOT_ISOLATION ON"
        try:
            out["second_try"] = verify()
        except pyodbc.Error as e2:
            conn.autocommit = False
            out["second_try"] = {"verified": False, **sql_error(e2)}
    return out


def run_local() -> dict:
    conn = local_conn()
    setup_users(conn)
    with tempfile.TemporaryDirectory() as tmp:
        run, _ = write_rows(conn, Path(tmp))
    rows = read_back(conn, run)
    seq = rows[0]["step_seq"]
    target = f"FROM audit.agent_steps WHERE step_seq = {int(seq)}"

    reader_insert = attempt(conn, "INSERT INTO audit.agent_steps (case_id, step_name, actor_type, actor_id) "
                                  f"VALUES ('{CASE}', 'c2.insert_as_reader', 'system', 'c2')", "c2_agent_reader")
    attempts = [attempt(conn, f"UPDATE audit.agent_steps SET human_reason = 'changed' WHERE step_seq = {int(seq)}"),
                attempt(conn, f"DELETE {target}"),
                attempt(conn, "TRUNCATE TABLE audit.agent_steps")]
    for role in ROLES:
        attempts.append(attempt(conn, f"UPDATE audit.agent_steps SET human_reason = 'changed' WHERE step_seq = {int(seq)}", f"c2_{role}"))
        attempts.append(attempt(conn, f"DELETE {target}", f"c2_{role}"))
    after = read_back(conn, run)

    return {
        "check": "AU-000 local ledger check (C2)", "date": str(date.today()), "server": "SQL Server 2022 (Docker)",
        "case_id": CASE, "run_id": str(run),
        "rows_written": [{k: (str(v) if v is not None else None) for k, v in r.items()
                          if k in ("step_seq", "step_name", "actor_type", "actor_id", "tool_calls")} for r in rows],
        "rows_unchanged_after_attempts": [str(r) for r in rows] == [str(r) for r in after],
        "insert_as_agent_reader": reader_insert,
        "change_attempts": attempts,
        "all_change_attempts_refused": all(a["refused"] for a in attempts),
        "ledger": ledger_facts(conn),
        "digest_check": digest_and_verify(conn),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Prove the audit ledger can't be changed.")
    ap.add_argument("--local", action="store_true", help="C2: local SQL Server in Docker (writes test rows)")
    a = ap.parse_args()
    if not a.local:
        ap.error("only --local exists yet; --azure comes with step C3")
    res = run_local()
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"ledger-local-{res['date']}.json"
    out.write_text(json.dumps(res, indent=2, default=str) + "\n")
    print(json.dumps({k: res[k] for k in ("rows_unchanged_after_attempts", "all_change_attempts_refused")}, indent=2))
    for x in [res["insert_as_agent_reader"], *res["change_attempts"]]:
        print(f"{'REFUSED' if x['refused'] else 'ALLOWED':8} {x['as']:18} {x['statement'][:40]:42} {x.get('error_number')} {x.get('message', '')[:90]}")
    print("ledger:", json.dumps(res["ledger"]["ledger_view"]), res["ledger"]["hidden_columns"])
    print("digest:", json.dumps({k: v for k, v in res["digest_check"].items() if k != "digest"}, default=str)[:600])
    print(f"saved {out.relative_to(ROOT)}")
    return 0 if res["all_change_attempts_refused"] and res["rows_unchanged_after_attempts"] else 1


if __name__ == "__main__":
    sys.exit(main())
