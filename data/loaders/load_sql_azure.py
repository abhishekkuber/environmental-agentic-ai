#!/usr/bin/env python
"""Load docs/schema.sql, the registry CSVs and config into Azure SQL, then map identities.

WHAT
  Default:        apply schema.sql, load the 6 registry CSVs in FK order, seed config,
                  then verify (counts, views, masking, append-only ledger).
  --verify-only:  run the checks on an already loaded database.
  --identities:   create database users for the service identities and the platform group
                  from infra/sql/identities.sql, then list them with their roles.

WHY
  The registry is the "Azure SQL, read-only views for agents" source of brief §3.9 and
  FR-1.11; the audit ledger backs FR-1.19. Data-load handoff 2026-11-30, Part B.

HOW IT SIGNS IN
  Entra token only (D-037: SQL is Entra-only, no passwords). DefaultAzureCredential uses your
  `az login` on the laptop. The token goes to the ODBC driver as SQL_COPT_SS_ACCESS_TOKEN.

SAFETY
  Never drops or recreates the database (it is configured for the Azure SQL free offer).
  Refuses to load if any user table already exists.

Server and database names come from infra/outputs-dev.json. Your IP must be allowed in the
SQL firewall: run `make sql-allow-my-ip` first if your public IP has changed.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

import pyodbc
from azure.identity import DefaultAzureCredential

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sql_common as sc  # noqa: E402

OUTPUTS = sc.ROOT / "infra" / "outputs-dev.json"
IDENTITIES_SQL = sc.ROOT / "infra" / "sql" / "identities.sql"
SQL_COPT_SS_ACCESS_TOKEN = 1256  # ODBC pre-connect attribute for an Entra access token


def connect(server: str, database: str, wait_s: int = 180) -> pyodbc.Connection:
    """Connect with an Entra token; retry while a serverless database resumes from auto-pause."""
    token = DefaultAzureCredential().get_token("https://database.windows.net/.default").token
    raw = token.encode("utf-16-le")
    token_struct = struct.pack(f"<I{len(raw)}s", len(raw), raw)
    cs = (f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=tcp:{server},1433;DATABASE={database};"
          "Encrypt=yes;TrustServerCertificate=no;Connection Timeout=30")
    start, last = time.time(), None
    while time.time() - start < wait_s:
        try:
            return pyodbc.connect(cs, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct}, autocommit=True)
        except pyodbc.Error as e:
            msg = str(e)
            if "Client with IP address" in msg or "40615" in msg:
                raise SystemExit("SQL firewall blocked this machine's IP. Run `make sql-allow-my-ip`, then retry.")
            last = e  # 40613 = database resuming from auto-pause; retry
            code = re.search(r"\((\d{4,5})\)", msg)
            print(f"not connected yet ({code.group(1) if code else msg[:80]}); retrying in 10 s ...")
            time.sleep(10)
    raise SystemExit(f"Azure SQL not reachable after {wait_s}s: {last}")


def user_tables(conn: pyodbc.Connection) -> list[str]:
    return [f"{r[0]}.{r[1]}" for r in conn.cursor().execute(
        "SELECT s.name, t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id "
        "WHERE t.is_ms_shipped = 0 ORDER BY 1, 2").fetchall()]


def verify_ledger(conn: pyodbc.Connection) -> list[sc.Check]:
    kind = conn.cursor().execute(
        "SELECT ledger_type_desc FROM sys.tables WHERE object_id = OBJECT_ID('audit.agent_steps')").fetchval()
    return [("audit.agent_steps is an append-only ledger", "APPEND_ONLY_LEDGER_TABLE", str(kind),
             kind == "APPEND_ONLY_LEDGER_TABLE")]


def az(*args: str) -> str:
    return subprocess.run(["az", *args, "-o", "tsv"], check=True, capture_output=True, text=True).stdout.strip()


def identity_names(outputs: dict) -> dict[str, str]:
    """Entra display names that CREATE USER ... FROM EXTERNAL PROVIDER resolves."""
    names = {
        "TOOLS": outputs["toolsIdentityName"]["value"],
        "INTAKE": outputs["intakeIdentityName"]["value"],
        "PROJECT": az("ad", "sp", "show", "--id", outputs["projectPrincipalId"]["value"], "--query", "displayName"),
        "PLATFORM": "grp-role-platform",
    }
    for k, v in names.items():  # names go into T-SQL identifiers: allow only expected characters
        if not re.fullmatch(r"[A-Za-z0-9._/\-]+", v):
            raise SystemExit(f"unexpected identity name for {k}: {v!r}")
    return names


def map_identities(conn: pyodbc.Connection, names: dict[str, str]) -> list[sc.Check]:
    sql = IDENTITIES_SQL.read_text(encoding="utf-8")
    for k, v in names.items():
        sql = sql.replace(f"$({k})", v)
    left = re.findall(r"\$\([A-Z_]+\)", sql)
    if left:
        raise SystemExit(f"identities.sql has unfilled placeholders: {sorted(set(left))}")
    conn.cursor().execute(sql)
    want = {names["TOOLS"]: "agent_reader", names["INTAKE"]: "intake_api",
            names["PROJECT"]: "agent_writer", names["PLATFORM"]: "auditor"}
    rows = conn.cursor().execute(
        "SELECT u.name, u.type_desc, r.name FROM sys.database_role_members rm "
        "JOIN sys.database_principals r ON r.principal_id = rm.role_principal_id "
        "JOIN sys.database_principals u ON u.principal_id = rm.member_principal_id "
        "WHERE r.name IN ('agent_reader', 'agent_writer', 'intake_api', 'auditor')").fetchall()
    got = {(r[0], r[2]) for r in rows}
    types = {r[0]: r[1] for r in rows}
    return [(f"user {u} in {role}", role, types.get(u, "missing"), (u, role) in got) for u, role in want.items()]


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true", help="only run the checks")
    mode.add_argument("--identities", action="store_true", help="create database users for the identities")
    mode.add_argument("--apply", type=Path, help="run one idempotent change script (e.g. infra/sql/case_context_view.sql)")
    p.add_argument("--registry", type=Path, default=sc.REGISTRY_DIR)
    p.add_argument("--config-seed", type=Path, default=sc.CONFIG_SEED)
    args = p.parse_args()

    outputs = json.loads(OUTPUTS.read_text())
    server, database = outputs["sqlServerFqdn"]["value"], outputs["sqlDatabaseName"]["value"]
    conn = connect(server, database)
    print(f"connected to {server}/{database} as {conn.cursor().execute('SELECT SUSER_SNAME()').fetchval()}")

    if args.apply:
        # A small, re-runnable change to an existing database (the full load refuses to run twice).
        for batch in sc.split_batches(args.apply.read_text(encoding="utf-8")):
            conn.cursor().execute(batch)
        print(f"applied {args.apply}")
        sys.exit(0)

    if args.identities:
        sys.exit(1 if sc.print_checks(map_identities(conn, identity_names(outputs))) else 0)

    if not args.verify_only:
        existing = user_tables(conn)
        if existing:
            raise SystemExit(f"STOP: database already has {len(existing)} user tables (e.g. {existing[:3]}). "
                             "Not loading over existing data; use --verify-only, or ask before clearing it.")
        print(f"schema batches applied: {sc.apply_schema(conn)}")
        sc.load_registry(conn, args.registry)
        sc.seed_config(conn, args.config_seed)

    counts = sc.csv_counts(args.registry)
    config_rows = {t: conn.cursor().execute(f"SELECT COUNT(*) FROM config.{t}").fetchval() for t in sc.CONFIG_TABLES}
    rows = (sc.verify_registry(conn, counts) + sc.verify_masking(conn)
            + sc.verify_config(conn, config_rows, args.config_seed) + verify_ledger(conn))
    sys.exit(1 if sc.print_checks(rows) else 0)


if __name__ == "__main__":
    main()
