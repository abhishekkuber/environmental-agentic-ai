"""Print one case's audit trail in order and check it is complete (Part C step C4; FR-1.19, BR-1.5; D-075, D-077).

WHAT: `python eval/case_trail.py <case_id> [--local] [--json FILE] [--try-case-data]` reads `audit.v_case_trail`:
      every ledger row of the case, with when its transaction was committed and by which identity (`committed_by`,
      from the ledger itself) and whether its prompt is registered. Then it checks the trail:
        - every tool the model asked for started, every start finished, nothing finished without starting
          (`trail_problems`, D-070/D-075);
        - every prompt named is registered for the model used, and the repo's file still has the registered hash
          (D-072; "file not in this checkout" if the prompt file isn't here).
      `--try-case-data` also tries to read one case row from `work.submissions`: the auditor must be REFUSED
      (no case access, 07 Identity and Access Record).
WHY:  "any decision can be replayed from the audit" (FR-1.19): this is how the auditor (`platform.ops`, role
      `auditor`) reads a case without touching the case data, and how the evaluation proves the trail is complete.
FLOW: python eval/case_trail.py UC1-PT1-000002
      → 3  2026-12-09 14:30  intake.received  system/func-intake  committed by id-func-intake-dev
        (the ledger stores '<client ID>@<tenant ID>'; the script shows the identity's name, looked up in Entra)
      → checks: 0 problems
      As platform.ops: AZURE_CONFIG_DIR=~/.azure-platformops python eval/case_trail.py UC1-PT1-000002 --try-case-data
TESTS: the check logic (`trail_problems`) is unit-tested in tests/audit/test_audit.py; this script is checked live:
      C4a on the local Docker database (C2's test rows), C4b/C4c in Azure (AU-002).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.ledger_check import connect, sql_error  # noqa: E402
from src.common.audit_trail import trail_problems  # noqa: E402
from src.prompts.registry import PROMPTS_DIR, file_hash, prompt_path  # noqa: E402


@lru_cache(maxsize=None)
def who(principal: str | None) -> str | None:
    """The ledger names a managed identity as '<client ID>@<tenant ID>'. Show its name instead (looked up in Entra
    with the Azure CLI), and never keep the tenant ID in a saved file. Other names (e.g. 'sa') are kept as they are."""
    if not principal:
        return principal
    m = re.fullmatch(r"([0-9a-f-]{36})@[0-9a-f-]{36}", principal)
    if not m:
        return principal
    try:
        name = subprocess.run(["az", "ad", "sp", "show", "--id", m.group(1), "--query", "displayName", "-o", "tsv"],
                              capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        name = ""
    return name or f"client {m.group(1)}"


def read_trail(conn, case_id: str) -> list[dict]:
    cur = conn.cursor()
    cur.execute("SELECT * FROM audit.v_case_trail WHERE case_id = ? ORDER BY step_seq", case_id)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        r["committed_by"] = who(r["committed_by"])
    return rows


def prompt_problems(rows: list[dict], root: Path = PROMPTS_DIR) -> list[str]:
    out = []
    for r in rows:
        if not r["prompt_id"]:
            continue
        label = f"step {r['step_seq']} {r['prompt_id']} {r['prompt_version']}"
        if r["prompt_registered_hash"] is None:
            out.append(f"{label}: prompt not registered")
        elif r["prompt_registered_model"] != r["model_deployment"]:
            out.append(f"{label}: registered for {r['prompt_registered_model']}, used with {r['model_deployment']}")
        else:
            path = prompt_path(r["prompt_id"], r["prompt_version"], root)
            if path.is_file() and file_hash(path) != r["prompt_registered_hash"]:
                out.append(f"{label}: the repo's file differs from the registered hash")
    return out


def try_case_data(conn) -> dict:
    try:
        conn.cursor().execute("SELECT TOP 1 case_id FROM work.submissions").fetchone()
        return {"refused": False}
    except pyodbc.Error as e:
        return {"refused": True, **sql_error(e)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Print a case's audit trail and check it.")
    ap.add_argument("case_id")
    ap.add_argument("--local", action="store_true", help="the local Docker database")
    ap.add_argument("--json", type=Path, help="also save the result to this file")
    ap.add_argument("--try-case-data", action="store_true", help="try reading work.submissions (auditor: refused)")
    a = ap.parse_args()
    conn = connect(a.local)
    rows = read_trail(conn, a.case_id)
    for r in rows:
        prompt = f" prompt {r['prompt_id']} {r['prompt_version']} ({r['model_deployment']})" if r["prompt_id"] else ""
        print(f"{r['step_seq']:>6}  {str(r['occurred_at'])[:19]}  {r['step_name']:<40} {r['actor_type']}/{r['actor_id']:<24}"
              f" committed by {r['committed_by']}{prompt}")
    problems = trail_problems(rows) + prompt_problems(rows)
    print(f"{len(rows)} rows; checks: {len(problems)} problem(s)")
    for p in problems:
        print("  -", p)
    result = {"case_id": a.case_id, "rows": len(rows), "problems": problems,
              "steps": [{k: str(r[k]) for k in ("step_seq", "step_name", "actor_type", "actor_id", "committed_by",
                                                 "commit_time")} for r in rows]}
    if a.try_case_data:
        result["case_data_read"] = try_case_data(conn)
        print("read work.submissions:", "REFUSED" if result["case_data_read"]["refused"] else "ALLOWED",
              result["case_data_read"].get("error_number") or "", result["case_data_read"].get("message", "")[:90])
    if a.json:
        a.json.write_text(json.dumps(result, indent=2, default=str) + "\n")
        print(f"saved {a.json.relative_to(ROOT) if a.json.is_absolute() else a.json}")
    return 0 if rows and not problems else 1


if __name__ == "__main__":
    sys.exit(main())
