"""The shared contract every tool follows (Phase 3 Part A, step A0; tool design standard T1–T17).

WHAT: the building blocks all tools share:
      - ID types with patterns (CaseId, ApplicantId, ...): a malformed ID is refused before any code runs (T1);
      - CallContext: which case / run / step a call belongs to (T4, T15);
      - CaseContext: the trusted facts about a case (date, permit type, department), looked up by the
        tool itself, never passed in by the model (T4, D-052);
      - ToolMeta: provenance stamped on every result (T9, T16);
      - ToolError / ToolFailure: typed errors instead of crashes (T11).
WHY:  the agents (Part D) and the copilot (Part G; its two extra error codes: not_your_department, not_ready) only see tools through these models and the
      OpenAPI document generated from them (T2). One strict contract means a wrong or invented argument
      is rejected with a clear message, and every result can be cited and audited (FR-1.9, FR-1.19).
TESTS (tests/tools/test_contracts.py, and every tool's tests):
  - an unknown field is refused, even one that looks useful (e.g. "application_date");
  - malformed case IDs are refused (several bad shapes);
  - error details never repeat the submitted value;
  - every tool's input starts with call_context.
Exercise content: fictional data.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

# Bump when any tool's input or output shape changes (T16). The OpenAPI writer refuses to write a
# changed contract under an unchanged version (see src/tools/openapi.py).
TOOL_VERSION = "0.13.3"


class Strict(BaseModel):
    """Base for every tool model.
    extra="forbid": an unknown field is an error, not silently ignored (a model that invents
                    `"override_date": ...` gets told so, instead of the field being dropped quietly).
    frozen=True:    results can't be changed after they're built (what was returned is what is audited).
    str_strip_whitespace: " PT-1 " and "PT-1" are the same value."""
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


# ---------- ID and value types (T1, T6) ----------
# Each is a plain string with a pattern. Patterns do two jobs: catch the model's typos and invented IDs,
# and guarantee that an ID can be put into an OData filter or a log line without escaping surprises.
CaseId = Annotated[str, StringConstraints(pattern=r"^UC1-[A-Z0-9]{2,4}-\d{2,6}$"),
                   Field(description="Case ID created at intake, e.g. UC1-P1-012.", examples=["UC1-P1-012"])]
ApplicantId = Annotated[str, StringConstraints(pattern=r"^APP-\d{4}$"),
                        Field(description="Registry applicant ID, e.g. APP-0136.", examples=["APP-0136"])]
SiteId = Annotated[str, StringConstraints(pattern=r"^SITE-\d{4}$"),
                   Field(description="Registry site ID, e.g. SITE-0412.", examples=["SITE-0412"])]
ClauseId = Annotated[str, StringConstraints(pattern=r"^RD-\d{2} Art\.\d{1,3}$"),
                     Field(description="Rule clause without version, e.g. 'RD-01 Art.6'.", examples=["RD-01 Art.6"])]
StepId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_.-]{1,40}$"),
                   Field(description="The caller's step name, e.g. 'compliance.buffer'.")]
PermitType = Literal["PT-1", "PT-2"]                 # PT-1 Environmental NOC, PT-2 Groundwater well permit
Department = Literal["air_industrial", "groundwater"]  # D-018: departments by permit type
Language = Literal["en", "ar", "mixed"]              # schema.sql work.submissions.language


class CallContext(Strict):
    """Who is calling, for which case. Every tool input starts with this (T4, T15).
    The tool trusts only `case_id`, and only to look the case up; nothing else about the case is
    taken from the caller."""
    case_id: CaseId
    run_id: UUID | None = Field(None, description="The agent run (work.case_runs.run_id). Empty for local or copilot calls.")
    step_id: StepId | None = None


class CaseContext(Strict):
    """Trusted facts about a case, read from the case record (D-052), never from the model or the pack.
    `application_date` drives the in-force rule filter (A-12, FR-1.7)."""
    case_id: CaseId
    permit_type: PermitType
    department: Department
    application_date: date
    applicant_id: ApplicantId | None = None
    site_id: SiteId | None = None
    language: Language = "en"


class ToolMeta(Strict):
    """Provenance on every result (T9, T16): which tool and contract version answered, and when.
    The agent runtime copies it into the audit row (D-053)."""
    tool: str
    tool_version: str = TOOL_VERSION
    retrieved_at: datetime

    @classmethod
    def now(cls, tool: str) -> "ToolMeta":
        return cls(tool=tool, retrieved_at=datetime.now(timezone.utc))


# ---------- Errors (T11) ----------
ErrorCode = Literal[
    "invalid_input",         # the arguments don't match the contract          -> fix the call, don't retry as is
    "not_found",             # e.g. no such case                                -> don't retry
    "forbidden",             # the caller may not see this (other applicant / department) -> don't retry
    "upstream_unavailable",  # Search / SQL / a model didn't answer in time     -> retry later
    "rate_limited",          # a service said "slow down" (429)                 -> retry later
    "rule_unreadable",       # a rule's text couldn't be read as expected (D-056, R-11) -> human work queue
    "not_your_department",   # copilot: the case belongs to another department (A7; D-123) -> don't retry, logged
    "not_ready",             # copilot: the run isn't the case's latest, or isn't waiting for review -> don't retry
]
RETRYABLE: frozenset[str] = frozenset({"upstream_unavailable", "rate_limited"})

# HTTP status per error code, used by the Functions layer and documented in the OpenAPI file.
HTTP_STATUS: dict[str, int] = {
    "invalid_input": 400, "forbidden": 403, "not_found": 404,
    "rule_unreadable": 422, "rate_limited": 429, "upstream_unavailable": 503,
    "not_your_department": 403, "not_ready": 409,
}


class ToolError(Strict):
    """What a caller gets back instead of a result. Short, safe text only: no stack traces, no
    internal server names, no document content (T11, §3.11)."""
    code: ErrorCode
    message: str = Field(max_length=500)
    retryable: bool
    details: list[str] = Field(default_factory=list, max_length=20,
                               description="For invalid_input: which fields were wrong and why.")


class ToolFailure(Exception):
    """Raised inside a tool's core code; the runner turns it into a ToolError response.
    Using an exception keeps the tool code readable (`raise ToolFailure.not_found(...)`)."""

    def __init__(self, code: str, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.error = ToolError(code=code, message=message, retryable=code in RETRYABLE, details=details or [])

    # Small constructors, so call sites read like sentences.
    @classmethod
    def not_found(cls, message: str) -> "ToolFailure":
        return cls("not_found", message)

    @classmethod
    def forbidden(cls, message: str) -> "ToolFailure":
        return cls("forbidden", message)

    @classmethod
    def unavailable(cls, message: str) -> "ToolFailure":
        return cls("upstream_unavailable", message)
