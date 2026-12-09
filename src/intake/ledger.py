"""The intake API's SQL work: find a submission, take a case number, create the case with its audit row (Part B).

WHAT: `SqlLedger` (Azure SQL as `intake_api`, which may only do exactly these things, 07) and `MemoryLedger`
      (the same behaviour in memory, for tests and laptop runs), with four methods:
        find(submission_id)  → {case_id, department, pack_sha256} or None   (was this pack sent before?)
        parent(case_id)      → {applicant_id, permit_type, application_date} or None   (for a resubmission)
        next_number(pt)      → the next number from work.case_seq_pt1 / _pt2 (D-061)
        create(row, audit)   → inserts the work.submissions row AND its audit row in ONE transaction:
                               both or neither (FR-1.19: no case without its first audit line).
                               If the submission ID already exists (two identical requests at the same moment),
                               raises AlreadyExists, and the caller answers as for a resend.
      `ledger_from_env()` picks one from INTAKE_LEDGER (sql | memory).
WHY:  every statement is parameterised (values never pasted into SQL text); the sequence name comes from a fixed
      map, never from input. A SQL outage becomes a retryable 503, which is safe because resending is idempotent.

FLOW (new pack SUB-P1-001, PT-1):
  find("SUB-P1-001") → None
  next_number("PT-1") → SELECT NEXT VALUE FOR work.case_seq_pt1 → 1        → case UC1-PT1-000001
  create(row, audit) → BEGIN; INSERT work.submissions (…) VALUES (?, …); INSERT audit.agent_steps (…); COMMIT

TESTS (tests/intake/test_intake.py, with a fake SQL connection):
  - the SQL text never contains the values (they travel as parameters);
  - the case row and the audit row are committed together; if the audit insert fails, the case row is rolled back;
  - "already exists" from SQL (error 2627) becomes AlreadyExists, answered as a resend;
  - the sequence name comes from a fixed list: "PT-2; DROP TABLE x" can't reach the SQL;
  - SQL unreachable → retryable 503;
  - MemoryLedger carries the whole 105-pack replay (numbering without gaps, one row and one audit row per pack).
Exercise content: fictional data.
"""
from __future__ import annotations

import os
from datetime import date

from src.common.audit import AuditStep, write_step
from src.intake.contracts import IntakeFailure

SEQUENCES = {"PT-1": "work.case_seq_pt1", "PT-2": "work.case_seq_pt2"}
COLUMNS = ("submission_id", "case_id", "channel", "permit_type", "department", "applicant_id", "site_id",
           "application_date", "language", "sharepoint_path", "parent_case_id", "pack_sha256")
INSERT_SQL = f"INSERT INTO work.submissions ({', '.join(COLUMNS)}) VALUES ({', '.join('?' for _ in COLUMNS)})"


class AlreadyExists(Exception):
    """The submission ID was inserted by another request between our check and our insert."""


class MemoryLedger:
    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.audit: list[AuditStep] = []
        self.numbers = {"PT-1": 0, "PT-2": 0}

    def find(self, submission_id: str) -> dict | None:
        r = self.rows.get(submission_id)
        return None if r is None else {k: r[k] for k in ("case_id", "department", "pack_sha256")}

    def parent(self, case_id: str) -> dict | None:
        for r in self.rows.values():
            if r["case_id"] == case_id:
                return {k: r[k] for k in ("applicant_id", "permit_type", "application_date")}
        return None

    def next_number(self, permit_type: str) -> int:
        self.numbers[permit_type] += 1
        return self.numbers[permit_type]

    def create(self, row: dict, audit: AuditStep) -> None:
        if row["submission_id"] in self.rows:
            raise AlreadyExists
        self.rows[row["submission_id"]] = dict(row)
        self.audit.append(audit)


class SqlLedger:
    """`connect` returns a new pyodbc connection (src/common/sql.connect in Azure; a fake in tests)."""

    def __init__(self, connect=None):
        if connect is None:
            from src.common.sql import connect
        self._connect = connect

    def _run(self, fn):
        """Run fn(connection); turn connection and driver errors into a retryable 503."""
        try:
            conn = self._connect()
        except Exception:
            raise IntakeFailure("upstream_unavailable", "The case database didn't answer; send the pack again shortly.") from None
        try:
            return fn(conn)
        except (IntakeFailure, AlreadyExists):
            raise
        except Exception as e:
            if _is_duplicate_key(e):
                raise AlreadyExists from None
            raise IntakeFailure("upstream_unavailable", "The case database failed; send the pack again shortly.") from None
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def find(self, submission_id: str) -> dict | None:
        def q(conn):
            r = conn.cursor().execute("SELECT case_id, department, pack_sha256 FROM work.submissions "
                                      "WHERE submission_id = ?", submission_id).fetchone()
            return None if r is None else {"case_id": r[0], "department": r[1], "pack_sha256": r[2]}
        return self._run(q)

    def parent(self, case_id: str) -> dict | None:
        def q(conn):
            r = conn.cursor().execute("SELECT applicant_id, permit_type, application_date FROM work.submissions "
                                      "WHERE case_id = ?", case_id).fetchone()
            if r is None:
                return None
            d = r[2] if isinstance(r[2], date) else date.fromisoformat(str(r[2]))
            return {"applicant_id": r[0], "permit_type": r[1], "application_date": d}
        return self._run(q)

    def next_number(self, permit_type: str) -> int:
        seq = SEQUENCES[permit_type]          # fixed names only; permit_type was validated as PT-1 / PT-2
        return self._run(lambda conn: int(conn.cursor().execute(f"SELECT NEXT VALUE FOR {seq}").fetchone()[0]))

    def create(self, row: dict, audit: AuditStep) -> None:
        def tx(conn):
            conn.autocommit = False
            try:
                cur = conn.cursor()
                cur.execute(INSERT_SQL, [row[c] for c in COLUMNS])
                write_step(cur, audit)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        self._run(tx)


def _is_duplicate_key(e: Exception) -> bool:
    """SQL Server 2627 (primary key) / 2601 (unique index): the submission ID or case ID already exists."""
    text = str(e)
    return "2627" in text or "2601" in text


def ledger_from_env():
    kind = os.environ.get("INTAKE_LEDGER", "memory")
    if kind == "sql":
        return SqlLedger()
    if kind == "memory":
        return MemoryLedger()
    raise ValueError(f"INTAKE_LEDGER must be 'sql' or 'memory', not {kind!r}")
