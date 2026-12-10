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
      `--azure` (step C3) runs the same attempts against Azure SQL with NO inserts (D-073): signed in as the
      builder (database admin), on one existing row (case UC1-PT1-000001, `intake.received`):
        0. baseline: row count, highest step_seq, the target row's fingerprint, snapshot isolation, roles;
        1. UPDATE and DELETE as the admin, then as each real identity (`EXECUTE AS USER`): the tools, intake and
           Foundry project identities and the platform group (a group may not be impersonable: then recorded);
        2. INSERT as the tools identity (agent_reader): refused by permissions, and rolled back anyway;
        3. the baseline read again: must be identical. No TRUNCATE, no DROP on the real table.
      Results go to `eval/results/ledger-azure-<date>.json` (06 Evaluation Log, AU-001).
WHY:  D-015 says the table is append-only; C0 found Microsoft's docs don't give the error text or say "the admin
      too" in so many words. This records what SQL actually does, on a database where test rows cost nothing.
FLOW: make db-up db-load ledger-local
      → users c2_agent_writer, c2_intake_api, c2_agent_reader, c2_auditor (WITHOUT LOGIN, local only) in their roles
      → 4 rows for case LOCAL-C2-TEST through AuditTrail; agent_reader's insert refused
      → UPDATE as sa → refused (error number, text); … → digest → verify → JSON
      make ledger-azure → baseline → 10 refused changes + 1 refused insert → baseline again, identical → JSON
TESTS: no unit test; it IS the test (live). Its output files are the evidence (06 Evaluation Log, AU-000 local,
      AU-001 Azure).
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


def connect(local: bool) -> pyodbc.Connection:
    """Local Docker SQL (as sa) or Azure SQL (as whoever is signed in to the Azure CLI; with AZURE_CONFIG_DIR set,
    that can be a second profile, e.g. platform.ops). Autocommit on: the callers only read or run procedures."""
    if local:
        c = local_conn()
        c.autocommit = True
        return c
    sys.path.insert(0, str(ROOT / "data" / "loaders"))
    import load_sql_azure as azl   # noqa: E402
    outputs = json.loads(azl.OUTPUTS.read_text())
    return azl.connect(outputs["sqlServerFqdn"]["value"], outputs["sqlDatabaseName"]["value"])


def sql_error(e: pyodbc.Error) -> dict:
    """pyodbc puts the SQL Server error number in brackets at the end of the text, e.g. '... (37359)'."""
    text = str(e.args[1]) if len(e.args) > 1 else str(e)
    nums = re.findall(r"\((\d{3,6})\)", text)
    msg = re.sub(r"\[[^\]]*\]", "", text).split(" (")[0].strip()
    return {"error_number": int(nums[0]) if nums else None, "message": msg[:300]}


def attempt(conn, sql: str, as_user: str | None = None) -> dict:
    """Run one statement that should be refused, inside a transaction that is always rolled back."""
    cur = conn.cursor()
    out = {"statement": sql, "as": as_user or "admin"}
    if as_user:
        if "'" in as_user:
            raise ValueError("unexpected quote in a user name")
        try:
            cur.execute(f"EXECUTE AS USER = '{as_user}'")   # names come from a fixed list or Entra outputs
        except pyodbc.Error as e:
            conn.rollback(); conn.commit()
            out.update(refused=None, impersonation_failed=True, **sql_error(e))
            return out
    try:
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


# ---------- C3: Azure, no inserts ----------
AZ_CASE = "UC1-PT1-000001"


def baseline(conn, seq: int) -> dict:
    cur = conn.cursor()
    count, top = cur.execute("SELECT COUNT_BIG(*), MAX(step_seq) FROM audit.agent_steps").fetchone()
    cur.execute(f"SELECT {', '.join(COLUMNS)}, occurred_at FROM audit.agent_steps WHERE step_seq = ?", seq)
    row = cur.fetchone()
    conn.commit()
    return {"rows": int(count), "max_step_seq": int(top),
            "target_sha256": __import__("hashlib").sha256(repr(tuple(row)).encode()).hexdigest()}


def run_azure() -> dict:
    sys.path.insert(0, str(ROOT / "data" / "loaders"))
    import load_sql_azure as azl   # noqa: E402  (connect with your Entra sign-in; identity names from Entra)
    outputs = json.loads(azl.OUTPUTS.read_text())
    conn = azl.connect(outputs["sqlServerFqdn"]["value"], outputs["sqlDatabaseName"]["value"])
    conn.autocommit = False
    names = azl.identity_names(outputs)
    cur = conn.cursor()
    admin = cur.execute("SELECT SUSER_SNAME()").fetchval()
    seq = cur.execute("SELECT MIN(step_seq) FROM audit.agent_steps WHERE case_id = ? AND step_name = 'intake.received'",
                      AZ_CASE).fetchval()
    roles = [{"role": r, "member": m} for r, m in cur.execute(
        "SELECT r.name, u.name FROM sys.database_role_members rm "
        "JOIN sys.database_principals r ON r.principal_id = rm.role_principal_id "
        "JOIN sys.database_principals u ON u.principal_id = rm.member_principal_id "
        "WHERE r.name IN ('agent_reader','intake_api','agent_writer','auditor') ORDER BY 1, 2").fetchall()]
    snap = cur.execute("SELECT snapshot_isolation_state_desc FROM sys.databases WHERE name = DB_NAME()").fetchval()
    conn.commit()
    before = baseline(conn, int(seq))

    upd = f"UPDATE audit.agent_steps SET human_reason = 'C3 test' WHERE step_seq = {int(seq)}"
    dele = f"DELETE FROM audit.agent_steps WHERE step_seq = {int(seq)}"
    attempts = [attempt(conn, upd), attempt(conn, dele)]
    for key, role in (("TOOLS", "agent_reader"), ("INTAKE", "intake_api"), ("PROJECT", "agent_writer"), ("PLATFORM", "auditor")):
        for stmt in (upd, dele):
            a = attempt(conn, stmt, names[key])
            a["role"] = role
            attempts.append(a)
    ins = attempt(conn, "INSERT INTO audit.agent_steps (case_id, step_name, actor_type, actor_id) "
                        f"VALUES ('{AZ_CASE}', 'c3.insert_as_reader', 'system', 'c3')", names["TOOLS"])
    ins["role"] = "agent_reader"
    after = baseline(conn, int(seq))
    tested = [a for a in attempts if a["refused"] is not None]
    return {
        "check": "AU-001 Azure ledger refusal (C3)", "date": str(date.today()),
        "database": f"{outputs['sqlServerFqdn']['value']}/{outputs['sqlDatabaseName']['value']}",
        "signed_in_as": "builder (database admin)", "admin_principal_is_builder": bool(admin),
        "target": {"case_id": AZ_CASE, "step_name": "intake.received", "step_seq": int(seq)},
        "roles": roles, "snapshot_isolation": snap,
        "before": before, "after": after, "unchanged": before == after,
        "change_attempts": attempts, "insert_as_agent_reader": ins,
        "all_tested_change_attempts_refused": all(a["refused"] for a in tested) and bool(tested),
        "not_impersonable": [a["as"] for a in attempts if a.get("impersonation_failed")],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Prove the audit ledger can't be changed.")
    ap.add_argument("--local", action="store_true", help="C2: local SQL Server in Docker (writes test rows)")
    ap.add_argument("--azure", action="store_true", help="C3: Azure SQL, no inserts, every attempt rolled back")
    a = ap.parse_args()
    if a.azure == a.local:
        ap.error("choose --local or --azure")
    if a.azure:
        res = run_azure()
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"ledger-azure-{res['date']}.json"
        out.write_text(json.dumps(res, indent=2, default=str) + "\n")
        print(f"target step_seq {res['target']['step_seq']}  snapshot isolation {res['snapshot_isolation']}")
        print("before", res["before"]); print("after ", res["after"], "unchanged:", res["unchanged"])
        for x in [*res["change_attempts"], res["insert_as_agent_reader"]]:
            state = "NOT IMPERSONABLE" if x.get("impersonation_failed") else ("REFUSED" if x["refused"] else "ALLOWED")
            print(f"{state:16} {x['as'][:40]:42} {x['statement'][:24]:26} {x.get('error_number')} {x.get('message', '')[:80]}")
        print(f"saved {out.relative_to(ROOT)}")
        ok = res["unchanged"] and res["all_tested_change_attempts_refused"] and res["insert_as_agent_reader"]["refused"]
        return 0 if ok else 1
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
