"""The intake API's contract: what the portal sends, what it gets back, and the errors (Part B; FR-1.1).

WHAT: - SubmissionRequest: the portal's request = the generator's `portal_payload` (minus `contact_email`)
        plus each file's bytes as base64. Strict: an unknown field is refused, not ignored.
      - SubmissionResponse: the case the pack became, and each stored file's SHA-256.
      - IntakeError / IntakeFailure: typed errors with an HTTP status, like the tools' (T11).
WHY:  the request is the only way into the system (both channels end here, D-063, D-067), so its rules are the
      first line of defence: the department and the case ID are NOT inputs (D-018, D-061); IDs and file names
      must match patterns; the file name pattern is the same one `extract_document` accepts, so every stored
      file can later be read by the tools.
      The OpenAPI document (func-intake/openapi.json) is generated from these models (brief §3.7 FR-1.1).
TESTS (tests/intake/test_intake.py):
  - a field the contract doesn't know is refused: contact_email, department, case_id (D-018, D-061);
  - malformed IDs are refused: submission ID, applicant ID, site ID; permit type PT-3; language "ar" (D-020);
  - 0 documents or more than 15 are refused;
  - file names with a folder ("../…") or not ending .pdf are refused;
  - an error names the field and the rule but never repeats what was sent ("APP-<script>" doesn't come back).
Exercise content: fictional data.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from src.tools.contracts import ApplicantId, CaseId, Department, PermitType, SiteId, Strict

# Bump when the request or response shape changes; the OpenAPI writer refuses a changed contract otherwise.
INTAKE_VERSION = "0.2.0"   # 0.2.0 (B4): 401 and 403 `forbidden` added

MAX_FILE_BYTES = 20 * 1024 * 1024        # same cap as extract_document reads (src/tools/document_source.py)
MAX_PACK_BYTES = 100 * 1024 * 1024       # well under the platform's 210 MB request limit (B0)
MAX_DOCUMENTS = 15

SubmissionId = Annotated[str, StringConstraints(pattern=r"^SUB-[A-Z0-9-]{3,30}$"),
                         Field(description="The portal's reference for this submission, also the idempotency key: "
                                           "sending the same one again returns the same case.",
                               examples=["SUB-P1-001"])]
# The same pattern extract_document accepts (src/tools/extract_document.py): no folders, no "..", PDF only.
FileName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_\-. ]{0,79}\.pdf$"),
                     Field(description="File name only (no folders), ending in .pdf.", examples=["site_plan.pdf"])]
DocCode = Literal["C1", "C2", "C3", "C4", "P1-1", "P2-1", "P2-2"]   # checklist codes (config.checklist_items)
Channel = Literal["portal_api", "sharepoint_drop"]


class DocumentIn(Strict):
    file_name: FileName
    declared_type: DocCode = Field(description="What the applicant says this document is. Checked against the "
                                               "permit's checklist here; the agents classify it independently later.")
    content_base64: str = Field(min_length=8, max_length=(MAX_FILE_BYTES // 3 + 1) * 4,
                                description="The PDF's bytes, base64-encoded.")


class SubmissionRequest(Strict):
    submission_id: SubmissionId
    permit_type: PermitType
    applicant_id: ApplicantId
    site_id: SiteId
    application_date: date = Field(description="When the applicant submitted, as recorded by the portal (D-060). "
                                               "Selects the rule versions in force. Can't be in the future.")
    language: Literal["en"] = Field("en", description="English only for now (D-020).")
    parent_case_id: CaseId | None = Field(None, description="For a resubmission after an RFI: the earlier case.")
    documents: list[DocumentIn] = Field(min_length=1, max_length=MAX_DOCUMENTS)


class StoredDocument(Strict):
    file_name: str
    declared_type: DocCode
    sha256: str
    size_bytes: int


class SubmissionResponse(Strict):
    case_id: CaseId
    submission_id: str
    department: Department
    status: Literal["received"] = "received"
    duplicate: bool = Field(False, description="True when this submission ID was already received with the same "
                                               "content: the existing case is returned and nothing is stored again.")
    documents: list[StoredDocument]
    intake_version: str = INTAKE_VERSION


# ---------- errors ----------
ErrorCode = Literal[
    "invalid_input",          # the pack breaks a rule              -> fix it, don't resend as is
    "conflict",               # same submission ID, different pack  -> use a new submission ID
    "upstream_unavailable",   # SQL or SharePoint didn't answer     -> resend later (safe: idempotent)
    "misconfigured",          # our side can't store (e.g. a permission is missing) -> tell the platform team
    "forbidden",              # signed in, but without the Submission.Submit role (B4) -> ask the platform team
]
HTTP_STATUS = {"invalid_input": 400, "forbidden": 403, "conflict": 409, "misconfigured": 500, "upstream_unavailable": 503}
RETRYABLE = frozenset({"upstream_unavailable"})


class IntakeError(Strict):
    """Short, safe text only: no stack traces, server names or document content (T11, §3.11)."""
    code: ErrorCode
    message: str = Field(max_length=500)
    retryable: bool
    details: list[str] = Field(default_factory=list, max_length=30)


class IntakeFailure(Exception):
    def __init__(self, code: str, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.error = IntakeError(code=code, message=message, retryable=code in RETRYABLE, details=details or [])

    @property
    def status(self) -> int:
        return HTTP_STATUS[self.error.code]
