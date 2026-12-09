"""The checks a pack must pass before anything is stored (Part B; FR-1.1). Pure functions, no I/O.

WHAT: `check_pack(req, checklist_codes, today)` runs the checks the request model can't express on its own:
        - each file decodes from base64, is at most 20 MB, and starts with "%PDF-" (a real PDF, not a renamed file);
        - the whole pack is at most 100 MB;
        - file names are unique (ignoring case: SharePoint treats "A.pdf" and "a.pdf" as the same file);
        - each declared type is on this permit's checklist (a PT-2 well design can't be filed in a PT-1 pack);
        - the application date isn't in the future (D-060).
      It returns the decoded files with their SHA-256, or raises IntakeFailure("invalid_input") listing every
      problem at once, so the sender can fix them all in one go.
      `pack_hash(req, files)` is the pack's fingerprint: the request's fields plus every file's SHA-256.
      Same fingerprint = the same pack sent again; different = a changed pack (409).
WHY:  the format checks happen in Pydantic (unknown fields, ID patterns, file-name pattern); these are the
      content checks. Intake checks the envelope, not the documents: whether a document is complete,
      legible or consistent is for the agents (check_completeness, extract_document) in Part D.
      Error details name the field and the rule, never the submitted value (T11).

FLOW (SUB-P1-001, 5 files):
  documents[0] application_form.pdf: base64 → 61,204 bytes, starts with %PDF- ✓, C1 on PT-1's list ✓ …
  → files = [Decoded(file_name, declared_type, data, sha256), …]
  → pack_hash = sha256('{"application_date":"2026-07-20","applicant_id":"APP-0233",…,
                         "documents":[["application_form.pdf","C1","9f2c…"], …]}')

TESTS (tests/intake/test_intake.py):
  - all 105 generated packs pass every check;
  - refused with the exact reason: not base64; not a PDF (an .exe's bytes); larger than 20 MB; the same file
    name twice (even in different case); a document type from the other permit's checklist; a date in the future;
  - fingerprint: the same files in another order count as the same pack; one changed file makes it a different pack.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
from dataclasses import dataclass
from datetime import date

from src.intake.contracts import MAX_FILE_BYTES, MAX_PACK_BYTES, IntakeFailure, SubmissionRequest


@dataclass(frozen=True)
class Decoded:
    file_name: str
    declared_type: str
    data: bytes
    sha256: str


def check_pack(req: SubmissionRequest, checklist_codes: set[str], today: date) -> list[Decoded]:
    problems: list[str] = []
    files: list[Decoded] = []
    seen: set[str] = set()
    total = 0
    for i, doc in enumerate(req.documents):
        where = f"documents[{i}]"
        try:
            data = base64.b64decode(doc.content_base64, validate=True)
        except (binascii.Error, ValueError):
            problems.append(f"{where}.content_base64: not valid base64")
            continue
        total += len(data)
        if len(data) > MAX_FILE_BYTES:
            problems.append(f"{where}.content_base64: larger than 20 MB")
        if not data.startswith(b"%PDF-"):
            problems.append(f"{where}.content_base64: not a PDF file")
        if doc.file_name.lower() in seen:
            problems.append(f"{where}.file_name: the same name appears twice in the pack")
        seen.add(doc.file_name.lower())
        if doc.declared_type not in checklist_codes:
            problems.append(f"{where}.declared_type: not a {req.permit_type} checklist document "
                            f"(allowed: {', '.join(sorted(checklist_codes))})")
        files.append(Decoded(doc.file_name, doc.declared_type, data, hashlib.sha256(data).hexdigest()))
    if total > MAX_PACK_BYTES:
        problems.append("documents: the pack is larger than 100 MB")
    if req.application_date > today:
        problems.append("application_date: in the future")
    if problems:
        raise IntakeFailure("invalid_input", "The pack can't be accepted as sent.", problems)
    return files


def pack_hash(req: SubmissionRequest, files: list[Decoded]) -> str:
    """Fingerprint of everything that defines the submission. Files are listed in name order, so sending
    the same files in a different order is still the same pack."""
    canon = {
        "submission_id": req.submission_id, "permit_type": req.permit_type, "applicant_id": req.applicant_id,
        "site_id": req.site_id, "application_date": req.application_date.isoformat(), "language": req.language,
        "parent_case_id": req.parent_case_id,
        "documents": sorted([f.file_name, f.declared_type, f.sha256] for f in files),
    }
    return hashlib.sha256(json.dumps(canon, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
