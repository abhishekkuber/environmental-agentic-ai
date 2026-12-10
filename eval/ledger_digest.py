"""Save a digest of the audit ledger, and verify the ledger against a saved one (Part C step C4; D-074, D-077).

WHAT: `python eval/ledger_digest.py save [--local]` runs `sys.sp_generate_database_ledger_digest` and saves its JSON
      (database, block ID, SHA-256 hash of the ledger up to that block, times) to
      `eval/results/ledger-digest[-local]-<date>.json`.
      `python eval/ledger_digest.py verify FILE [--local]` runs `sys.sp_verify_database_ledger` with that digest:
      SQL recomputes every hash in the ledger's chain up to the saved block and compares.
WHY:  a ledger's hash chain shows tampering only if a fingerprint is kept OUTSIDE the database: the digest is
      that fingerprint, saved in the repo (git history makes the saved copy itself hard to alter unnoticed).
      Automatic digest storage in locked immutable storage is the production setting (roadmap, D-074).
      Verification needs snapshot isolation (on in Azure, C3) and no open transaction (C2), and VIEW LEDGER
      CONTENT, which the auditor has (D-077): the auditor can check the ledger, not only the admin.
FLOW: save → {"database_name":"sqldb-permits-dev","block_id":12,"hash":"0x…","last_transaction_commit_time":…}
      verify eval/results/ledger-digest-2026-12-10.json → "verified: last verified block 12"
TESTS: no unit test; checked live: C4a on the local Docker database, C4b as the builder and C4c as platform.ops
      in Azure (AU-002). A failed verification exits 1 with SQL's message (the block whose hash doesn't match).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.ledger_check import RESULTS, connect, sql_error  # noqa: E402


def save(conn, local: bool) -> Path:
    digest = conn.cursor().execute("EXEC sys.sp_generate_database_ledger_digest").fetchone()[0]
    out = RESULTS / f"ledger-digest{'-local' if local else ''}-{date.today()}.json"
    out.write_text(json.dumps(json.loads(digest), indent=2) + "\n")
    return out


def verify(conn, digest_file: Path) -> dict:
    digest = json.loads(digest_file.read_text())
    cur = conn.cursor()
    try:
        cur.execute("EXEC sys.sp_verify_database_ledger ?", json.dumps([digest]))
        rows = []
        while True:
            try:
                rows += [list(map(str, r)) for r in cur.fetchall()]
            except pyodbc.ProgrammingError:
                pass
            if not cur.nextset():
                break
        return {"verified": True, "block_id": digest["block_id"], "result": rows}
    except pyodbc.Error as e:
        return {"verified": False, "block_id": digest["block_id"], **sql_error(e)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Save or verify a ledger digest.")
    ap.add_argument("action", choices=["save", "verify"])
    ap.add_argument("file", nargs="?", type=Path)
    ap.add_argument("--local", action="store_true")
    a = ap.parse_args()
    conn = connect(a.local)
    if a.action == "save":
        out = save(conn, a.local)
        print(f"saved {out.relative_to(ROOT)}:", out.read_text().strip().replace("\n", " "))
        return 0
    if not a.file:
        ap.error("verify needs the digest file")
    res = verify(conn, a.file)
    print(json.dumps(res))
    return 0 if res["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
