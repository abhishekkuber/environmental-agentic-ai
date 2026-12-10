#!/usr/bin/env python
"""Seed the laptop database with one case per test pack, for agent development runs (Part D step D3a; D-084 update).

WHAT: inserts a row into work.submissions for each of the 105 packs, from its facts.json: the labels' case ID
      (UC1-P1-002), permit type, department, applicant, site, application date, language, parent case, and the
      same pack fingerprint the intake API computes (src/intake/validate.pack_hash over the real PDFs). A case that
      is already there is left alone, so it is safe to re-run. The local database only (sa from .env); never Azure.
WHY:  agent runs need a case row (work.case_runs refers to work.submissions). Development runs write to the
      laptop database, not to the Azure ledger, whose rows stay for ever (D-084). The labels' IDs are used because
      the in-process tools already find a case's facts and PDFs by them (D-084 update); Azure's case numbers
      (UC1-PT1-000013) appear only in D4's recorded runs.
TESTS: no automated test (it writes to the local database). Live check: run twice; 105 rows, then 0 added;
      every case is readable through work.v_case_context, the view get_case_context uses.

Usage: make db-seed-cases
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pyodbc
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import load_sql_local as L  # noqa: E402
from src.intake.validate import pack_hash  # noqa: E402

PACKS = ROOT / "data" / "output" / "packs"
INSERT = ("INSERT INTO work.submissions (submission_id, case_id, channel, permit_type, department, applicant_id, "
          "site_id, application_date, language, sharepoint_path, parent_case_id, pack_sha256) "
          "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")


def row(facts: dict, folder: Path) -> tuple:
    docs = [d for d in facts["documents"] if d["present"]]
    files = [SimpleNamespace(file_name=d["filename"], declared_type=d["code"],
                             sha256=hashlib.sha256((folder / d["filename"]).read_bytes()).hexdigest()) for d in docs]
    req = SimpleNamespace(submission_id=facts["submission_id"], permit_type=facts["permit_type"],
                          applicant_id=facts["applicant"]["applicant_id"], site_id=facts["site"]["site_id"],
                          application_date=date.fromisoformat(facts["application_date"]), language=facts["language"],
                          parent_case_id=facts["parent_case_id"])
    return (facts["submission_id"], facts["case_id"], facts["channel"], facts["permit_type"], facts["department"],
            req.applicant_id, req.site_id, req.application_date, facts["language"],
            f"local:data/output/packs/{folder.name}", facts["parent_case_id"], pack_hash(req, files))


def main() -> None:
    load_dotenv(ROOT / ".env")
    conn = pyodbc.connect(L.conn_str(os.getenv("MSSQL_DB", "uc1")), autocommit=True)
    cur = conn.cursor()
    have = {r[0] for r in cur.execute("SELECT case_id FROM work.submissions").fetchall()}
    added = 0
    for folder in sorted(p for p in PACKS.iterdir() if (p / "facts.json").is_file()):
        facts = json.loads((folder / "facts.json").read_text())
        if facts["case_id"] in have:
            continue
        cur.execute(INSERT, row(facts, folder))
        added += 1
    total = cur.execute("SELECT COUNT(*) FROM work.submissions").fetchone()[0]
    viewable = cur.execute("SELECT COUNT(*) FROM work.v_case_context").fetchone()[0]
    print(f"added {added}; work.submissions {total}; readable through work.v_case_context {viewable}")


if __name__ == "__main__":
    main()
