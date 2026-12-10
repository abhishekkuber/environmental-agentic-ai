"""Write one row to the audit ledger `audit.agent_steps` (FR-1.19; D-015, D-066).

WHAT: `AuditStep` is one row: which case, which step, who acted, and pointers to what went in and out.
      `write_step(cursor, step)` adds it with one parameterised INSERT. It never updates or deletes: the
      table is an append-only ledger, so SQL itself would refuse (D-015).
WHY:  every step of a case, from intake to the officer's decision, lands in the same table in the same shape,
      so a case can be replayed and audited end to end (brief §3.7 FR-1.19, §2.4 observability).
      Part B (intake) needs it first, so it was built here, small (D-066). Part C (D-070, D-071) adds the
      size limits below; the four row kinds the agent runtime writes are built in `audit_trail.py`.
      Content rule (D-071, A-37): rows can never be deleted, so the JSON columns hold IDs, hashes and
      pointers only, never document text or applicant data; each is capped at 4,096 characters, which
      no pointer needs and a pasted document would exceed.
Who calls it: the intake API (role `intake_api`) and, from Part D, the agent runtime (role `agent_writer`)
      through `audit_trail.AuditTrail`.
      The tools never do (they're read-only, D-053).

FLOW (intake, case UC1-PT1-000001):
  AuditStep(case_id="UC1-PT1-000001", step_name="intake.received", actor_type="system",
            actor_id="func-intake", input_hash="<sha256 of the pack>",
            output_ref='{"channel":"portal_api","files":[{"file_name":"site_plan.pdf","sha256":"…"}]}')
  → INSERT INTO audit.agent_steps (case_id, run_id, step_name, …) VALUES (?, ?, ?, …)
  → a row with step_seq and occurred_at filled in by SQL.

TESTS (tests/intake/test_intake.py):
  - the intake row: step intake.received, actor system / func-intake, input_hash = the pack's fingerprint,
    the files listed with their hashes, no applicant names;
  - the INSERT sends its values as parameters (checked with a fake SQL connection);
  - if this insert fails, the case row written in the same transaction is rolled back.
  tests/audit/test_audit.py (Part C):
  - a JSON column over 4,096 characters, or one that isn't valid JSON, is refused before SQL sees it;
  - every intake row of the 105 packs stays under the limit (the 105-pack replay in tests/intake builds them all).
Exercise content: fictional data.
"""
from __future__ import annotations

from typing import Literal
from uuid import UUID

import json

from pydantic import BaseModel, ConfigDict, Field, field_validator

ActorType = Literal["agent", "tool", "human", "system"]
MAX_JSON_CHARS = 4096   # D-071: pointers and hashes fit easily; document text would not


class AuditStep(BaseModel):
    """One row of audit.agent_steps (docs/schema.sql). Column names and sizes match the table, so a value
    that wouldn't fit is refused here rather than by SQL halfway through a case."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str = Field(max_length=20)
    step_name: str = Field(max_length=60, pattern=r"^[a-z0-9_.]+$")   # intake.received, compliance.assess, …
    actor_type: ActorType
    actor_id: str = Field(max_length=256)        # agent name, tool name, service name or officer UPN
    run_id: UUID | None = None                   # empty before a run exists (intake)
    prompt_id: str | None = Field(None, max_length=40)
    prompt_version: str | None = Field(None, max_length=20)
    model_deployment: str | None = Field(None, max_length=60)
    input_hash: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    retrieved_chunk_ids: str | None = None       # JSON array
    tool_calls: str | None = None                # JSON
    output_ref: str | None = None                # JSON or a pointer to work.* rows
    safety_result: str | None = Field(None, max_length=400)
    human_action: str | None = Field(None, max_length=20)
    human_reason: str | None = Field(None, max_length=1000)
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None

    @field_validator("retrieved_chunk_ids", "tool_calls", "output_ref")
    @classmethod
    def _small_json(cls, v: str | None) -> str | None:
        """The JSON columns must be valid JSON and small (D-071)."""
        if v is None:
            return v
        if len(v) > MAX_JSON_CHARS:
            raise ValueError(f"over {MAX_JSON_CHARS} characters: store a pointer to work.* rows, not the content (D-071)")
        json.loads(v)   # raises ValueError if it isn't JSON
        return v


COLUMNS = tuple(AuditStep.model_fields)
INSERT_SQL = (f"INSERT INTO audit.agent_steps ({', '.join(COLUMNS)}) "
              f"VALUES ({', '.join('?' for _ in COLUMNS)})")


def params(step: AuditStep) -> list:
    """The values in column order; UUIDs as text (what the ODBC driver expects)."""
    return [str(v) if isinstance(v, UUID) else v for v in (getattr(step, c) for c in COLUMNS)]


def write_step(cursor, step: AuditStep) -> None:
    """Append one row. The caller owns the connection and the transaction (intake writes the case row
    and its audit row together, so neither exists without the other)."""
    cursor.execute(INSERT_SQL, params(step))
