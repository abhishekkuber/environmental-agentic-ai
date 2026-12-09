"""A pack in, a case out: the intake API's one procedure, shared by both channels (Part B; FR-1.1; D-017).

WHAT: `submit(req, channel, deps)` does, in this order:
        1. check the pack (src/intake/validate.py) and compute its fingerprint;
        2. look up the submission ID: same fingerprint → return the existing case (200, duplicate=true);
           different fingerprint → 409 conflict. Nothing is stored again;
        3. for a resubmission, check the parent case: it exists, same applicant, same permit type, not dated later;
        4. take the next case number for the permit type → UC1-PT1-000001 (D-061);
        5. upload every file to Applications/<department>/<case_id>/ (department from the permit type, D-018);
        6. insert the case row and its "intake.received" audit row in one transaction (the commit point).
      `run_intake(body, channel, deps)` wraps it: raw JSON in → (HTTP status, JSON text) out, with validation
      errors, typed failures, a safe 503 for anything unexpected, and one log line per call.
WHY:  both ways in (the portal's API call, D-062, and the drop folder's timer, D-067) call this same code, so a
      pack gets the same checks, numbering, storage and audit whichever way it came. No model and no document
      text is involved, so nothing inside a PDF can change how the case is created (D-017, §3.11).
Failure order: if an upload fails, no row is written and the sender resends (a folder left by the failed
      attempt has no case row, so no tool can reach it). If the row insert finds the submission ID already
      there (two identical requests at once), the answer is the same as for a resend.

FLOW (the portal sends pack P1-001):
  POST /api/submissions {"submission_id":"SUB-P1-001","permit_type":"PT-1","applicant_id":"APP-0233",
                         "site_id":"SITE-0292","application_date":"2026-07-20","documents":[5 × {file_name,
                         declared_type, content_base64}]}
  → checks pass; fingerprint 3b1e…; SUB-P1-001 not seen; no parent
  → case number 1 → UC1-PT1-000001, department air_industrial
  → 5 files → Applications/air_industrial/UC1-PT1-000001/
  → work.submissions row + audit row (intake.received, actor func-intake, input_hash = fingerprint)
  ← 201 {"case_id":"UC1-PT1-000001","department":"air_industrial","status":"received","duplicate":false,
         "documents":[{"file_name":"application_form.pdf","declared_type":"C1","sha256":"9f2c…","size_bytes":61204}, …]}
  Same request again ← 200, same body with "duplicate": true.   Same ID, one file changed ← 409 conflict.

TESTS (tests/intake/test_intake.py):
  - all 105 generated packs: one case each, department and case-number prefix from the permit type, numbering
    without gaps, each row equal to the pack's facts, every file stored byte for byte, one audit row per case,
    the 15 resubmissions linked to their parent;
  - the same pack twice → one case (second answer 200 "duplicate"); a changed pack under the same ID → 409;
  - two identical requests at the same moment → one case;
  - resubmissions: unknown parent, another applicant's parent, a date before the parent's → 400; a valid one → 201;
  - an upload failure leaves no case and the resend works;
  - an unexpected crash → 503 without internal details;
  - one log line per call, with IDs only (no names, no file content).
  Also run by hand with `func start` (2026-12-09): 201 → resend 200 duplicate → "../x.pdf" 400.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timezone
from functools import cached_property

from pydantic import ValidationError

from src.common.audit import AuditStep
from src.common.case_paths import case_folder
from src.intake.contracts import (Channel, IntakeError, IntakeFailure, StoredDocument, SubmissionRequest,
                                  SubmissionResponse)
from src.intake.ledger import AlreadyExists
from src.intake.validate import check_pack, pack_hash

log = logging.getLogger("intake")
DEPARTMENT = {"PT-1": "air_industrial", "PT-2": "groundwater"}   # D-018: department follows the permit type
CASE_PREFIX = {"PT-1": "UC1-PT1", "PT-2": "UC1-PT2"}              # D-061
ACTOR = "func-intake"


class IntakeDeps:
    """What submit() needs. Created from settings on first use (INTAKE_LEDGER, INTAKE_STORE, CONFIG_SOURCE);
    tests pass their own: IntakeDeps(ledger=MemoryLedger(), store=FakeStore(), today=lambda: date(…))."""

    def __init__(self, ledger=None, store=None, config=None, today=None):
        self._ledger, self._store, self._config = ledger, store, config
        self.today = today or (lambda: datetime.now(timezone.utc).date())

    @cached_property
    def ledger(self):
        if self._ledger is not None:
            return self._ledger
        from src.intake.ledger import ledger_from_env
        return ledger_from_env()

    @cached_property
    def store(self):
        if self._store is not None:
            return self._store
        from src.intake.store import store_from_env
        return store_from_env()

    @cached_property
    def config(self):
        """Checklist per permit type (config.checklist_items), the same source check_completeness uses."""
        if self._config is not None:
            return self._config
        from src.tools.config_source import config_from_env
        return config_from_env()


def _response(req: SubmissionRequest, case_id: str, department: str, files, duplicate: bool) -> SubmissionResponse:
    return SubmissionResponse(
        case_id=case_id, submission_id=req.submission_id, department=department, duplicate=duplicate,
        documents=[StoredDocument(file_name=f.file_name, declared_type=f.declared_type, sha256=f.sha256,
                                  size_bytes=len(f.data)) for f in files])


def _existing(req, fingerprint, found, files) -> SubmissionResponse:
    if found["pack_sha256"] != fingerprint:
        raise IntakeFailure("conflict", "This submission ID was already used for a different pack. "
                                        "Send changed documents under a new submission ID.")
    return _response(req, found["case_id"], found["department"], files, duplicate=True)


def _checklist_codes(deps: IntakeDeps, permit_type: str) -> set[str]:
    """The checklist comes through the tools' config reader, which raises the TOOLS error type. Turn it into intake's
    own: a sleeping serverless database (about a minute to wake, D-031) → upstream_unavailable, retry. Found in the
    B6 live test (2026-12-09): the drop timer only expected intake errors, so the tick crashed instead of waiting."""
    from src.tools.contracts import ToolFailure
    try:
        return {i["item_code"] for i in deps.config.items(permit_type)}
    except ToolFailure as f:
        code = "upstream_unavailable" if f.error.retryable else "misconfigured"
        raise IntakeFailure(code, "The checklist database didn't answer; send the pack again shortly."
                            if f.error.retryable else "The checklist couldn't be read; tell the platform team.") from None


def submit(req: SubmissionRequest, channel: Channel, deps: IntakeDeps) -> tuple[int, SubmissionResponse]:
    codes = _checklist_codes(deps, req.permit_type)
    files = check_pack(req, codes, deps.today())                                   # 1
    fingerprint = pack_hash(req, files)

    found = deps.ledger.find(req.submission_id)                                     # 2
    if found is not None:
        return 200, _existing(req, fingerprint, found, files)

    if req.parent_case_id:                                                          # 3
        p = deps.ledger.parent(req.parent_case_id)
        problems = []
        if p is None:
            problems.append("parent_case_id: no such case")
        else:
            if p["applicant_id"] != req.applicant_id:
                problems.append("parent_case_id: belongs to a different applicant")
            if p["permit_type"] != req.permit_type:
                problems.append("parent_case_id: is for a different permit type")
            if p["application_date"] > req.application_date:
                problems.append("application_date: earlier than the parent case's")
        if problems:
            raise IntakeFailure("invalid_input", "The resubmission doesn't match its earlier case.", problems)

    department = DEPARTMENT[req.permit_type]
    case_id = f"{CASE_PREFIX[req.permit_type]}-{deps.ledger.next_number(req.permit_type):06d}"   # 4

    for f in files:                                                                 # 5
        deps.store.put(department, case_id, f.file_name, f.data)

    row = {"submission_id": req.submission_id, "case_id": case_id, "channel": channel,
           "permit_type": req.permit_type, "department": department, "applicant_id": req.applicant_id,
           "site_id": req.site_id, "application_date": req.application_date, "language": req.language,
           "sharepoint_path": f"Applications/{case_folder(department, case_id)}",
           "parent_case_id": req.parent_case_id, "pack_sha256": fingerprint}
    audit = AuditStep(
        case_id=case_id, step_name="intake.received", actor_type="system", actor_id=ACTOR, input_hash=fingerprint,
        output_ref=json.dumps({"channel": channel, "submission_id": req.submission_id, "department": department,
                               "files": [{"file_name": f.file_name, "declared_type": f.declared_type,
                                          "sha256": f.sha256, "size_bytes": len(f.data)} for f in files]},
                              separators=(",", ":")))
    try:
        deps.ledger.create(row, audit)                                              # 6
    except AlreadyExists:
        found = deps.ledger.find(req.submission_id)
        return 200, _existing(req, fingerprint, found, files)
    return 201, _response(req, case_id, department, files, duplicate=False)


def run_intake(body: bytes | str, channel: Channel, deps: IntakeDeps) -> tuple[int, str]:
    """Raw JSON in → (HTTP status, JSON text) out. Never raises."""
    started = time.perf_counter()
    sub_id = case_id = code = None
    try:
        try:
            req = SubmissionRequest.model_validate_json(body)
        except ValidationError as e:
            raise IntakeFailure("invalid_input", "The request doesn't match the intake contract.",
                                _safe_details(e)) from None
        sub_id = req.submission_id
        status, res = submit(req, channel, deps)
        case_id, text = res.case_id, res.model_dump_json()
    except IntakeFailure as f:
        status, text, code = f.status, f.error.model_dump_json(), f.error.code
    except Exception:
        log.exception("intake crashed")
        err = IntakeError(code="upstream_unavailable", message="Intake failed unexpectedly; send the pack again shortly.",
                          retryable=True)
        status, text, code = 503, err.model_dump_json(), "upstream_unavailable"
    # One line per call, as JSON. IDs only: no names, no document content (T15).
    log.info(json.dumps({"api": "intake", "channel": channel, "submission_id": sub_id, "case_id": case_id,
                         "status": status, "error_code": code,
                         "duration_ms": round((time.perf_counter() - started) * 1000)}))
    return status, text


def _safe_details(e: ValidationError) -> list[str]:
    """Field and rule for each problem, never the submitted value (a document's base64 or a personal value
    must not be echoed back or logged)."""
    out = []
    for err in e.errors(include_url=False, include_input=False)[:30]:
        where = ".".join(str(p) for p in err["loc"]) or "(body)"
        out.append(f"{where}: {err['msg']}"[:300])
    return out
