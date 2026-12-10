#!/usr/bin/env python
"""Stage 3: load the registry into local SQL Server 2022 (docker).

1. Wait for the server, (re)create database MSSQL_DB.
2. Apply docs/schema.sql unchanged (split on lines that are exactly GO).
3. Bulk-insert the registry CSVs in FK order.
4. Verify: SQL row counts == CSV row counts; every registry.v_* view
   returns rows; email is masked for a user without UNMASK.
With --apply FILE: only run that idempotent change script on the existing database (no recreate).

Connection settings come from .env (MSSQL_SA_PASSWORD, MSSQL_HOST,
MSSQL_PORT, MSSQL_DB). The password is never printed.
Shared steps live in sql_common.py (also used by load_sql_azure.py).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

import pyodbc
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sql_common as sc  # noqa: E402


def conn_str(db: str = "master") -> str:
    host, port = os.getenv("MSSQL_HOST", "localhost"), os.getenv("MSSQL_PORT", "1433")
    pw = os.environ["MSSQL_SA_PASSWORD"]
    return (f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER={host},{port};DATABASE={db};"
            f"UID=sa;PWD={{{pw}}};Encrypt=yes;TrustServerCertificate=yes")


def wait_for_server(timeout_s: int = 240) -> pyodbc.Connection:
    start, last = time.time(), None
    while time.time() - start < timeout_s:
        try:
            return pyodbc.connect(conn_str(), autocommit=True, timeout=5)
        except pyodbc.Error as e:  # server still starting
            last = e
            time.sleep(3)
    raise SystemExit(f"SQL Server not reachable after {timeout_s}s: {last}")


def recreate_db(master: pyodbc.Connection, db: str):
    if not re.fullmatch(r"\w+", db):
        raise SystemExit(f"bad database name {db!r}")
    cur = master.cursor()
    cur.execute(f"IF DB_ID('{db}') IS NOT NULL BEGIN "
                f"ALTER DATABASE [{db}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{db}]; END")
    cur.execute(f"CREATE DATABASE [{db}]")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--registry", type=Path, default=sc.REGISTRY_DIR)
    p.add_argument("--config-seed", type=Path, default=sc.CONFIG_SEED)
    p.add_argument("--apply", type=Path, help="run one idempotent change script on the existing database "
                   "(e.g. infra/sql/requirements.sql); nothing is recreated")
    args = p.parse_args()
    load_dotenv(sc.ROOT / ".env")
    if not os.getenv("MSSQL_SA_PASSWORD"):
        raise SystemExit("MSSQL_SA_PASSWORD missing: copy .env.example to .env and set it")
    db = os.getenv("MSSQL_DB", "uc1")

    if args.apply:   # change script only: keep the database and its work rows (D-084)
        wait_for_server()
        conn = pyodbc.connect(conn_str(db), autocommit=True)
        for batch in sc.split_batches(args.apply.read_text(encoding="utf-8")):
            conn.cursor().execute(batch)
        print(f"applied {args.apply}")
        return

    master = wait_for_server()
    print(f"server up: {master.getinfo(pyodbc.SQL_DBMS_VER)}")
    recreate_db(master, db)
    conn = pyodbc.connect(conn_str(db), autocommit=True)
    print(f"schema batches applied: {sc.apply_schema(conn)}")
    counts = sc.load_registry(conn, args.registry)
    config_rows = sc.seed_config(conn, args.config_seed)

    rows = sc.verify_registry(conn, counts) + sc.verify_masking(conn) + sc.verify_config(conn, config_rows, args.config_seed)
    sys.exit(1 if sc.print_checks(rows) else 0)


if __name__ == "__main__":
    main()
