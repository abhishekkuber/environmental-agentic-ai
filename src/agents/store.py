"""Where a run's results go: the work.* tables (Part D step D3b; schema.sql WORK section).

WHAT: one method per kind of result, the same on two stores:
        start_run / finish_run        work.case_runs (status, steps used, tokens, prompt bundle; cost NULL, D-099)
        add_document / add_fields     work.documents, work.extracted_fields (Intake)
        add_completeness              work.completeness_items (Intake)
        add_finding                   work.findings + work.citations (Compliance); `model_answer` only when code
                                      overrode the model (unchecked reference for the officer, D-089);
                                      `evidence_field_id` = the extracted field the finding rests on (E3, for
                                      Part G's evidence drill-down; found by `field_id`)
        add_condition                 work.proposed_conditions (Compliance; D-108)
        add_draft                     work.drafts (Draft step, after generate_pack saved the file; D-101)
        add_risk / add_outcome        work.risk_scores, work.case_outcomes (Risk)
        add_work_queue                work.work_queue (A8 failures, A4 injection)
        add_injection                 work.injection_events (A4)
        supersede_queue               closes the case's open work-queue items from EARLIER runs as 'superseded'
                                      (a rerun replaced them; BF-V34, D-136); returns how many
        close_stalled                 ends OTHER runs whose container died and queues their cases (BF-V27, D-138;
                                      work.close_stalled_runs); returns how many. MemoryStore: 0, it has no clock
      - SqlStore: parameterised INSERT/UPDATE only, through the connection it is given: the laptop database in
        development (D-084), Azure SQL as `agent_writer` in recorded runs. Each method is one transaction.
      - MemoryStore: the same rows in lists, for tests; it applies the tables' allowed values (status, verdict,
        reason, ...) and the lengths of the text columns code fills (MAX_LEN), so a wrong value fails a test
        instead of the database (D3e: the prompt bundle name was first longer than VARCHAR(20)).
WHY:  officers, Drafting (Part E) and Approval (Part F) read the case from these tables; the audit ledger only
      points at them (D-071). agent_writer may SELECT, INSERT and UPDATE work.* and nothing else (no DELETE): a
      retry adds rows, it never removes any (D2 check).

TESTS (tests/agents/test_plumbing.py): a whole run's rows in MemoryStore; the allowed values refused like the
      database's CHECKs; SqlStore sends only "?" parameters with fixed table and column names, and commits once per
      method; against the local database (make db-up), one run written and read back.
      (tests/agents/test_drafting.py): conditions and drafts rows; field_id finds the field a finding rests on.
      (tests/agents/test_queue_resolution.py): supersede_queue closes only earlier runs' open items, in memory and
      against the local database.
      (tests/agents/test_stalled_runs.py): close_stalled against the local database.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import Any

# The CHECK constraints of docs/schema.sql, so MemoryStore refuses what SQL would refuse.
ALLOWED = {
    ("case_runs", "status"): {"running", "awaiting_review", "rfi_drafted", "routed_to_officer", "completed",
                              "failed_to_queue"},
    ("completeness_items", "status"): {"present", "missing", "invalid"},
    ("findings", "verdict"): {"met", "not_met", "unclear"},
    ("case_outcomes", "completeness_verdict"): {"complete", "incomplete"},
    ("case_outcomes", "recommendation"): {None, "approve", "approve_with_conditions", "refuse", "request_information"},
    ("work_queue", "reason"): {"dependency_failure", "step_budget_exceeded", "validation_failure",
                               "injection_suspected", "activity_not_covered", "other"},
    ("injection_events", "source"): {"document", "officer_prompt"},
    ("extracted_fields", "validation_status"): {None, "valid", "invalid", "unchecked"},
    ("drafts", "draft_type"): {"decision_pack", "rfi_letter", "decision_letter"},
    ("drafts", "language"): {"en", "ar"},
}
# Text columns whose length a run fills from code (schema.sql), so MemoryStore refuses what SQL would truncate.
MAX_LEN = {("case_runs", "prompt_bundle_ver"): 20, ("findings", "requirement_code"): 60, ("findings", "rationale"): 2000,
           ("findings", "evidence_note"): 500, ("findings", "officer_note"): 500, ("findings", "model_answer"): 4000,
           ("citations", "quote"): 1000, ("citations", "chunk_id"): 80, ("documents", "file_name"): 260,
           ("extracted_fields", "raw_value"): 1000, ("proposed_conditions", "condition_text"): 500,
           ("proposed_conditions", "clause_id"): 30, ("proposed_conditions", "clause_version"): 10,
           ("drafts", "sharepoint_path"): 400, ("drafts", "template_version"): 20}
COLUMNS = {
    "case_runs": ("run_id", "case_id", "status", "prompt_bundle_ver"),
    "documents": ("document_id", "run_id", "file_name", "declared_type", "classified_type", "class_confidence",
                  "page_count", "language", "ocr_min_confidence", "injection_flag"),
    "extracted_fields": ("document_id", "field_name", "raw_value", "normalised_value", "confidence", "page",
                         "low_confidence", "validation_status", "validation_reason"),
    "completeness_items": ("run_id", "item_code", "status", "reason", "document_id"),
    "findings": ("finding_id", "run_id", "requirement_code", "verdict", "rationale", "evidence_field_id",
                 "evidence_note", "officer_note", "model_answer"),
    "citations": ("finding_id", "chunk_id", "doc_id", "clause_id", "clause_version", "quote", "quote_verified",
                  "in_force_on_app_date"),
    "risk_scores": ("run_id", "factor_code", "factor_value", "weighted_score"),
    "case_outcomes": ("run_id", "completeness_verdict", "risk_tier", "total_risk_score", "recommendation",
                      "route_to_role"),
    "work_queue": ("case_id", "run_id", "reason", "context"),
    "injection_events": ("run_id", "document_id", "source", "detector", "excerpt_masked"),
    "proposed_conditions": ("run_id", "condition_text", "clause_id", "clause_version"),
    "drafts": ("draft_id", "run_id", "draft_type", "language", "sharepoint_path", "template_version"),
}
FIELD_ID = "SELECT field_id FROM work.extracted_fields WHERE document_id = ? AND field_name = ?"
FINISH = ("UPDATE work.case_runs SET status = ?, ended_at = SYSUTCDATETIME(), steps_used = ?, tokens_in = ?, "
          "tokens_out = ?, cost_estimate_usd = ? WHERE run_id = ?")


def _check(table: str, row: dict) -> dict:
    for (t, col), allowed in ALLOWED.items():
        if t == table and col in row and row[col] not in allowed:
            raise ValueError(f"work.{table}.{col} can't be {row[col]!r}")
    for (t, col), n in MAX_LEN.items():
        if t == table and isinstance(row.get(col), str) and len(row[col]) > n:
            raise ValueError(f"work.{table}.{col} holds at most {n} characters, not {len(row[col])}")
    unknown = set(row) - set(COLUMNS[table])
    if unknown:
        raise ValueError(f"work.{table} has no column(s) {sorted(unknown)}")
    return row


class _Store:
    """The methods; subclasses provide `_insert(table, rows)` and `_finish(...)`."""

    def start_run(self, case_id: str, prompt_bundle_ver: str) -> uuid.UUID:
        run_id = uuid.uuid4()
        self._insert("case_runs", [{"run_id": run_id, "case_id": case_id, "status": "running",
                                    "prompt_bundle_ver": prompt_bundle_ver}])
        return run_id

    def finish_run(self, run_id, status: str, steps_used: int, tokens_in: int, tokens_out: int,
                   cost: float | None = None):
        """cost None = not estimated (D-099): the Phase 4 report works it out from tokens and pages."""
        _check("case_runs", {"status": status})
        self._finish(run_id, status, steps_used, tokens_in, tokens_out, cost)

    def add_document(self, run_id, **cols) -> uuid.UUID:
        doc_id = uuid.uuid4()
        self._insert("documents", [{"document_id": doc_id, "run_id": run_id, "injection_flag": False, **cols}])
        return doc_id

    def add_fields(self, document_id, fields: Iterable[dict]) -> None:
        rows = [{"document_id": document_id, "low_confidence": False, **f} for f in fields]
        if rows:
            self._insert("extracted_fields", rows)

    def add_completeness(self, run_id, items: Iterable[dict]) -> None:
        self._insert("completeness_items", [{"run_id": run_id, **i} for i in items])

    def add_finding(self, run_id, citations: Iterable[dict] = (), **cols) -> uuid.UUID:
        fid = uuid.uuid4()
        self._insert("findings", [{"finding_id": fid, "run_id": run_id, **cols}])
        cites = [{"finding_id": fid, **c} for c in citations]
        if cites:
            self._insert("citations", cites)
        return fid

    def add_risk(self, run_id, factors: Iterable[dict]) -> None:
        rows = [{"run_id": run_id, **f} for f in factors]
        if rows:
            self._insert("risk_scores", rows)

    def add_outcome(self, run_id, **cols) -> None:
        self._insert("case_outcomes", [{"run_id": run_id, **cols}])

    def add_work_queue(self, case_id: str, run_id, reason: str, context: dict) -> None:
        self._insert("work_queue", [{"case_id": case_id, "run_id": run_id, "reason": reason,
                                     "context": json.dumps(context, sort_keys=True, default=str)}])

    def add_injection(self, run_id, document_id, detector: str, excerpt_masked: str | None) -> None:
        self._insert("injection_events", [{"run_id": run_id, "document_id": document_id, "source": "document",
                                           "detector": detector, "excerpt_masked": excerpt_masked}])

    def add_condition(self, run_id, text: str, clause_id: str | None, clause_version: str | None) -> None:
        self._insert("proposed_conditions", [{"run_id": run_id, "condition_text": text, "clause_id": clause_id,
                                              "clause_version": clause_version}])

    def add_draft(self, run_id, draft_type: str, sharepoint_path: str, template_version: str,
                  language: str = "en") -> uuid.UUID:
        draft_id = uuid.uuid4()
        self._insert("drafts", [{"draft_id": draft_id, "run_id": run_id, "draft_type": draft_type, "language": language,
                                 "sharepoint_path": sharepoint_path, "template_version": template_version}])
        return draft_id


SUPERSEDE = ("UPDATE work.work_queue SET resolved_at = SYSUTCDATETIME(), resolution = 'superseded', "
             "resolved_by = 'agent-runtime' WHERE case_id = ? AND resolved_at IS NULL "
             "AND (run_id IS NULL OR run_id <> ?)")


class MemoryStore(_Store):
    def __init__(self) -> None:
        self.tables: dict[str, list[dict]] = defaultdict(list)

    def _insert(self, table: str, rows: list[dict]) -> None:
        for r in rows:
            row = dict(_check(table, r))
            if table == "extracted_fields":                     # the IDENTITY column SQL would number
                row["field_id"] = len(self.tables[table]) + 1
            self.tables[table].append(row)

    def field_id(self, document_id, field_name: str) -> int | None:
        return next((r["field_id"] for r in self.tables["extracted_fields"]
                     if r["document_id"] == document_id and r["field_name"] == field_name), None)

    def supersede_queue(self, case_id: str, run_id) -> int:
        n = 0
        for r in self.tables["work_queue"]:
            if r["case_id"] == case_id and r.get("resolved_at") is None and r["run_id"] != run_id:
                r.update(resolved_at="now", resolution="superseded", resolved_by="agent-runtime")
                n += 1
        return n

    def close_stalled(self) -> int:
        return 0

    def _finish(self, run_id, status, steps_used, tokens_in, tokens_out, cost) -> None:
        run = next(r for r in self.tables["case_runs"] if r["run_id"] == run_id)
        run.update(status=status, steps_used=steps_used, tokens_in=tokens_in, tokens_out=tokens_out,
                   cost_estimate_usd=cost)


class SqlStore(_Store):
    """`connect()` returns a pyodbc connection (laptop: sa from .env; Azure: Entra token as agent_writer)."""

    def __init__(self, connect: Callable[[], Any]):
        self._connect = connect

    def _run(self, statements: list[tuple[str, list[tuple]]]) -> None:
        conn = self._connect()
        conn.autocommit = False             # src/common/sql.connect opens Azure SQL in autocommit: one method = one transaction
        try:
            cur = conn.cursor()
            for sql, params in statements:
                cur.executemany(sql, params) if len(params) > 1 else cur.execute(sql, params[0])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _insert(self, table: str, rows: list[dict]) -> None:
        for r in rows:
            _check(table, r)
        cols = [c for c in COLUMNS[table] if any(c in r for r in rows)]
        sql = f"INSERT INTO work.{table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})"
        params = [tuple(str(r.get(c)) if isinstance(r.get(c), uuid.UUID) else r.get(c) for c in cols) for r in rows]
        self._run([(sql, params)])

    def _finish(self, run_id, status, steps_used, tokens_in, tokens_out, cost) -> None:
        self._run([(FINISH, [(status, steps_used, tokens_in, tokens_out, cost, str(run_id))])])

    def supersede_queue(self, case_id: str, run_id) -> int:
        conn = self._connect()
        conn.autocommit = False
        try:
            cur = conn.cursor()
            cur.execute(SUPERSEDE, (case_id, str(run_id)))
            n = cur.rowcount
            conn.commit()
            return max(n, 0)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def close_stalled(self) -> int:
        conn = self._connect()
        conn.autocommit = False
        try:
            n = len(conn.cursor().execute("EXEC work.close_stalled_runs").fetchall())
            conn.commit()
            return n
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def field_id(self, document_id, field_name: str) -> int | None:
        """The ID SQL gave the field (IDENTITY); agent_writer may SELECT work.*."""
        conn = self._connect()
        try:
            row = conn.cursor().execute(FIELD_ID, (str(document_id), field_name)).fetchone()
            return int(row[0]) if row else None
        finally:
            conn.close()
