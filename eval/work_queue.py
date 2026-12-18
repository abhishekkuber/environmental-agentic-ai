"""List, assign and close work-queue items (BF-V34; D-136; docs/operations/01 Runbook.md "Handle the work queue").

WHAT: `python -m eval.work_queue list [--all] [--local]`            open items (or all), oldest first: ID, case, reason,
                                                                     age in hours, owner, resolution
      `python -m eval.work_queue show ID [--local]`                  one item with its context (the message for the
                                                                     officer, the failed tool and file)
      `python -m eval.work_queue assign ID UPN [--local]`            work.assign_queue_item: an owner, one ledger row
      `python -m eval.work_queue resolve ID handled|dismissed [--note TEXT] [--local]`
                                                                     work.resolve_queue_item: closed by YOU (the
                                                                     signed-in identity, never a name you type), one
                                                                     ledger row with the note's hash, not the note
      Signs in as whoever is signed in to the Azure CLI (the admin today), or the local Docker database with --local.
FLOW: list → 22  UC1-PT2-000070  dependency_failure  41 h  -  open
      resolve 22 handled --note "Reader back; case rerun" → "item 22 closed as handled; ledger row 4801"
WHY:  §3.11 resilience: an item handed to a person must be closable, and its closing on record (FR-1.19). Items a
      rerun replaced are closed by the agent runtime itself (`superseded`); this script is for the rest
      (injection_suspected and activity_not_covered cases an officer dealt with, test cases to dismiss).
TESTS: the procedures are tested in tests/agents/test_queue_resolution.py (local SQL Server); `rows_to_text`
      is tested in the same file's offline test. The script itself is checked live when first used.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LIST = ("SELECT queue_item_id, case_id, reason, DATEDIFF(hour, created_at, SYSUTCDATETIME()) AS age_h, assigned_to, "
        "resolution FROM work.work_queue {where} ORDER BY created_at")


def rows_to_text(rows) -> list[str]:
    return [f"{r[0]:>5}  {r[1]:<15} {r[2]:<21} {r[3]:>4} h  {r[4] or '-':<28} {r[5] or 'open'}" for r in rows]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=["list", "show", "assign", "resolve"])
    ap.add_argument("item", nargs="?", type=int)
    ap.add_argument("value", nargs="?", help="assign: the owner's sign-in name; resolve: handled or dismissed")
    ap.add_argument("--note", help="resolve: why (stored as a hash only)")
    ap.add_argument("--all", action="store_true", help="list: closed items too")
    ap.add_argument("--local", action="store_true", help="the local Docker database")
    a = ap.parse_args(argv)
    if a.action != "list" and a.item is None:
        ap.error("give the item ID")
    if a.action in ("assign", "resolve") and not a.value:
        ap.error("assign needs a sign-in name; resolve needs handled or dismissed")
    from eval.ledger_check import connect
    conn = connect(a.local)
    cur = conn.cursor()
    if a.action == "list":
        print("\n".join(rows_to_text(cur.execute(LIST.format(where="" if a.all else "WHERE resolved_at IS NULL")))))
    elif a.action == "show":
        r = cur.execute("SELECT case_id, run_id, reason, created_at, assigned_to, resolved_at, resolution, resolved_by, "
                        "context FROM work.work_queue WHERE queue_item_id = ?", a.item).fetchone()
        if r is None:
            raise SystemExit(f"no item {a.item}")
        print(json.dumps({**{k: str(v) if v is not None else None for k, v in zip(
            ("case_id", "run_id", "reason", "created_at", "assigned_to", "resolved_at", "resolution", "resolved_by"),
            r[:8])}, "context": json.loads(r[8])}, indent=2, ensure_ascii=False))
    elif a.action == "assign":
        cur.execute("EXEC work.assign_queue_item ?, ?", a.item, a.value)
        conn.commit()
        print(f"item {a.item} assigned to {a.value}")
    else:
        seq = cur.execute("EXEC work.resolve_queue_item ?, ?, ?", a.item, a.value, a.note).fetchone()[0]
        conn.commit()
        print(f"item {a.item} closed as {a.value}; ledger row {seq}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
