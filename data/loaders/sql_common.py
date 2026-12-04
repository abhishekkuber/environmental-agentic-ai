"""Shared steps for loading docs/schema.sql and the registry CSVs into SQL Server / Azure SQL.

Used by load_sql_local.py (docker SQL Server 2022) and load_sql_azure.py (Azure SQL,
Entra token auth). Keeping one copy means both targets run the same schema, load order
and checks. Exercise content: fictional data.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pyodbc

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs" / "schema.sql"
REGISTRY_DIR = ROOT / "data" / "output" / "registry"
CONFIG_SEED = ROOT / "data" / "output" / "rules" / "config_seed.sql"
LOAD_ORDER = ["applicants", "protected_areas", "sites", "licences", "prior_decisions", "open_cases"]
CONFIG_TABLES = ("checklist_items", "risk_factors", "risk_tiers", "thresholds")
DATE_COLS = {"created_at", "issue_date", "expiry_date", "decision_date", "opened_date"}
DECIMAL_COLS = {"latitude", "longitude", "centre_latitude", "centre_longitude"}
INT_COLS = {"radius_m", "has_precedent_summary"}

Check = tuple[str, str, str, bool]  # (name, target, actual, passed)


def split_batches(sql_text: str) -> list[str]:
    """Split a T-SQL script on lines that are exactly GO (pyodbc can't run GO)."""
    batches, buf = [], []
    for line in sql_text.splitlines():
        if line.strip() == "GO":
            batches.append("\n".join(buf))
            buf = []
        else:
            buf.append(line)
    batches.append("\n".join(buf))
    return [b for b in batches if b.strip()]


def apply_schema(conn: pyodbc.Connection, schema: Path = SCHEMA) -> int:
    cur = conn.cursor()
    batches = split_batches(schema.read_text(encoding="utf-8"))
    for b in batches:
        cur.execute(b)
    return len(batches)


def typed(col: str, v: str):
    if v == "":
        return None
    if col in DATE_COLS:
        return date.fromisoformat(v)
    if col in DECIMAL_COLS:
        return Decimal(v)
    if col in INT_COLS:
        return int(v)
    return v


def load_table(conn: pyodbc.Connection, reg_dir: Path, table: str) -> int:
    df = pd.read_csv(reg_dir / f"{table}.csv", dtype=str, keep_default_na=False)
    cols = list(df.columns)
    rows = [tuple(typed(c, v) for c, v in zip(cols, rec)) for rec in df.itertuples(index=False)]
    sql = f"INSERT INTO registry.{table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
    cur = conn.cursor()
    cur.fast_executemany = True
    cur.executemany(sql, rows)
    conn.commit()
    return len(df)


def load_registry(conn: pyodbc.Connection, reg_dir: Path = REGISTRY_DIR) -> dict[str, int]:
    """Insert the six registry CSVs in foreign-key order, one transaction per table."""
    conn.autocommit = False
    counts = {}
    for t in LOAD_ORDER:
        counts[t] = load_table(conn, reg_dir, t)
        print(f"loaded {t:16s} {counts[t]}")
    conn.autocommit = True
    return counts


def csv_counts(reg_dir: Path = REGISTRY_DIR) -> dict[str, int]:
    return {t: len(pd.read_csv(reg_dir / f"{t}.csv", dtype=str, keep_default_na=False)) for t in LOAD_ORDER}


def seed_config(conn: pyodbc.Connection, seed: Path = CONFIG_SEED) -> dict[str, int] | None:
    if not seed.exists():
        print(f"config_seed.sql not found ({seed}); run `make rules` to seed config tables")
        return None
    conn.cursor().execute(seed.read_text(encoding="utf-8"))
    rows = {t: conn.cursor().execute(f"SELECT COUNT(*) FROM config.{t}").fetchval() for t in CONFIG_TABLES}
    print(f"config seeded: {rows}")
    return rows


def verify_registry(conn: pyodbc.Connection, counts: dict[str, int]) -> list[Check]:
    """Row counts == CSV counts; the 4 registry views return rows; view logic spot checks."""
    cur = conn.cursor()
    out: list[Check] = []
    for t, n in counts.items():
        got = cur.execute(f"SELECT COUNT(*) FROM registry.{t}").fetchval()
        out.append((f"rows registry.{t}", str(n), str(got), got == n))
    views = [r[0] for r in cur.execute(
        "SELECT name FROM sys.views WHERE schema_id = SCHEMA_ID('registry') ORDER BY name").fetchall()]
    out.append(("registry views found", "4", str(len(views)), len(views) == 4))
    for v in views:
        got = cur.execute(f"SELECT COUNT(*) FROM registry.{v}").fetchval()
        sample = cur.execute(f"SELECT TOP 1 * FROM registry.{v}").fetchone()
        out.append((f"view registry.{v} rows", ">0", str(got), got > 0 and sample is not None))
    n_ref = cur.execute("SELECT COUNT(*) FROM registry.v_applicant_history WHERE prior_refusals > 0").fetchval()
    n_enf = cur.execute("SELECT COUNT(*) FROM registry.v_applicant_history WHERE open_enforcement_cases > 0").fetchval()
    out.append(("v_applicant_history: applicants with refusal", "30", str(n_ref), n_ref == 30))
    out.append(("v_applicant_history: open enforcement", "12", str(n_enf), n_enf == 12))
    return out


def verify_masking(conn: pyodbc.Connection) -> list[Check]:
    """Dynamic data masking: a user without UNMASK sees masked email / national_id / phone.

    Creates a throwaway user WITHOUT LOGIN, impersonates it, then drops it.
    """
    cur = conn.cursor()
    cur.execute("IF USER_ID('mask_probe') IS NULL CREATE USER mask_probe WITHOUT LOGIN")
    try:
        cur.execute("GRANT SELECT ON registry.applicants TO mask_probe")
        cur.execute("EXECUTE AS USER = 'mask_probe'")
        masked = cur.execute("SELECT TOP 5 email, national_id, phone FROM registry.applicants "
                             "WHERE national_id IS NOT NULL ORDER BY applicant_id").fetchall()
        cur.execute("REVERT")
        real = cur.execute("SELECT TOP 5 email, national_id, phone FROM registry.applicants "
                           "WHERE national_id IS NOT NULL ORDER BY applicant_id").fetchall()
    finally:
        cur.execute("DROP USER IF EXISTS mask_probe")
    email_masked = all(m[0] != r[0] and re.fullmatch(r"\wXXX@XXXX\.com", m[0]) for m, r in zip(masked, real))
    nid_masked = all(m[1] != r[1] and m[1].startswith("XXXX") for m, r in zip(masked, real))
    phone_masked = all(m[2] == "xxxx" for m in masked)
    return [
        ("email masked without UNMASK", "e.g. aXXX@XXXX.com", masked[0][0], email_masked),
        ("national_id masked without UNMASK", "XXXX + last 4", masked[0][1], nid_masked),
        ("phone masked without UNMASK", "xxxx", masked[0][2], phone_masked),
        ("loader (UNMASK) sees real email", "@example.test", real[0][0].split("@")[1],
         real[0][0].endswith("@example.test")),
    ]


def verify_config(conn: pyodbc.Connection, config_rows: dict[str, int] | None, seed: Path = CONFIG_SEED) -> list[Check]:
    if config_rows is None:
        return []
    sql = seed.read_text(encoding="utf-8")
    out = []
    for t, n in config_rows.items():
        want = len(re.findall(rf"INSERT INTO config\.{t} ", sql))
        out.append((f"rows config.{t}", str(want), str(n), n == want))
    return out


def print_checks(rows: list[Check]) -> int:
    """Print a check table; return the number of failures."""
    w = max(len(r[0]) for r in rows)
    print(f"\n{'check':{w}}  {'target':18}  actual")
    for name, t, a, ok in rows:
        print(f"{name:{w}}  {t:18}  {a}  {'PASS' if ok else 'FAIL'}")
    failed = sum(not r[3] for r in rows)
    print(f"\n{len(rows) - failed}/{len(rows)} passed")
    return failed
