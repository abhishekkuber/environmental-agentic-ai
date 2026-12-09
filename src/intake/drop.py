"""The drop folder: packs an intake officer puts in SharePoint become cases (Part B, B6; FR-1.1; D-063, D-067).

WHAT: `run_once(graph, deps)` is what the timer runs every 10 minutes. For each department it lists the folders
      in `Applications/<department>/_drop/` whose Ready column is Yes. If none, it stops (SQL is never touched).
      For each ready folder:
        1. reads the folder's columns (Permit type, Applicant ID, Site ID) and each file's Document type;
        2. refuses a permit type that doesn't belong to this department's drop folder (see WHY);
        3. builds the same request the portal sends and calls the same `submit()` (channel "sharepoint_drop");
        4. writes Intake status ("Submitted: UC1-PT1-000002" or a plain-language reason) and sets Ready to No;
        5. after a successful submission, deletes the PDFs from the drop folder ("copy, then clear", B6 choice 1a):
           the case folder now holds the stored copies; the empty folder stays as the officer's receipt.
WHY:  the officer never writes a file or leaves SharePoint (D-063); the pack gets the same checks, numbering,
      storage and audit as a portal pack because it runs the same code (D-017).
      Department guard: the department comes from the permit type (D-018). Without the check, an air officer
      could drop a pack marked PT-2 and create a Groundwater case. Only that department's group can write in
      its `_drop` (D-033), so "drop folder's department = permit type's department" keeps isolation (A7).
      Submission ID = "SUB-DROP-" + 16 hex characters of the folder's SharePoint ID, so a second tick on the same
      folder is a duplicate, never a second case. Application date = the day the folder was last changed,
      i.e. marked Ready (D-060).
      Order of writes: status first, then delete. If the status write fails, the next tick resubmits the same
      files → 200 duplicate → status written. Deleting first would change the pack, and the retry would be a 409.
      Errors SharePoint or SQL may recover from (upstream_unavailable) keep Ready = Yes, so the next tick retries.

FLOW (real example, the B6 live test, pack P1-002 dropped by intake.air):
      Applications/air_industrial/_drop/Bray water/  Permit type PT-1 · Applicant ID APP-… · Site ID SITE-… ·
      Ready Yes; 5 PDFs with Document type "C1 Application form" … "P1-1 Emissions and waste summary"
      → submit(SUB-DROP-1A2B…, PT-1, …, channel sharepoint_drop) → 201 UC1-PT1-000002
      → folder: Intake status "Submitted: UC1-PT1-000002 (5 files)", Ready No → the 5 PDFs deleted from _drop
      Missing a Document type → "Not submitted: site_plan.pdf has no Document type." Ready No, nothing stored.

TESTS (tests/intake/test_drop.py, with a fake SharePoint):
  - a ready folder becomes one case in the right department, files byte-identical, status written, Ready No,
    files cleared from the drop folder; channel recorded as sharepoint_drop;
  - folders not marked Ready, and loose files in _drop, are left alone; with nothing ready the ledger is never asked;
  - a missing column, a file without a Document type, a PT-2 pack in the air drop folder, an unknown permit
    type → readable "Not submitted: …" status, Ready No, no case;
  - a second tick on an already-submitted folder (status write had failed) → no second case;
  - SharePoint/SQL unavailable → status says it will be retried, Ready stays Yes; a sleeping checklist
    database (the tools' error type) is handled the same way; an unexpected error on one folder doesn't stop
    the others;
  - a too-large file is refused from the listing, without downloading it.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from urllib.parse import quote

import requests
from pydantic import ValidationError

from src.common.case_paths import DROP_FOLDER
from src.intake.contracts import MAX_FILE_BYTES, IntakeFailure, SubmissionRequest
from src.intake.submit import DEPARTMENT, IntakeDeps, submit

log = logging.getLogger("intake")
GRAPH = "https://graph.microsoft.com/v1.0"
# SharePoint column internal names (created by src/sharepoint/drop_columns.py)
F_PERMIT, F_APPLICANT, F_SITE, F_READY, F_STATUS, F_DOCTYPE = (
    "PermitType", "ApplicantID", "SiteID", "Ready", "IntakeStatus", "DocumentType")


class DropGraph:
    """The few Graph calls the drop folder needs, on the Applications drive, as the app's managed identity."""

    def __init__(self, drive_id: str, token=None, session=None, timeout_s: float = 60):
        self.drive_id, self._token, self._http, self.timeout_s = drive_id, token, session or requests, timeout_s

    def _h(self) -> dict:
        if self._token:
            return self._token()
        from src.tools.azure_clients import _tokens
        return _tokens.header("https://graph.microsoft.com/.default")

    def _call(self, method, path, **kw):
        try:
            r = self._http.request(method, f"{GRAPH}/drives/{self.drive_id}{path}", headers=self._h(),
                                   timeout=self.timeout_s, **kw)
        except (requests.Timeout, requests.ConnectionError):
            raise IntakeFailure("upstream_unavailable", "SharePoint didn't answer in time.") from None
        if r.status_code in (429, 500, 502, 503, 504):
            raise IntakeFailure("upstream_unavailable", "SharePoint is busy.")
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise IntakeFailure("misconfigured", f"SharePoint refused the drop-folder call ({r.status_code}).")
        return r

    def children(self, path: str | None = None, item_id: str | None = None) -> list[dict]:
        """Folder contents with their columns: [{id, name, folder?, size, lastModifiedDateTime, fields}]."""
        where = f"/items/{item_id}" if item_id else f"/root:/{quote(path)}:"
        r = self._call("GET", f"{where}/children", params={"$expand": "listItem($expand=fields)", "$top": "200"})
        if r is None:
            return []
        out = []
        for it in r.json().get("value", []):
            out.append({"id": it["id"], "name": it["name"], "folder": "folder" in it, "size": it.get("size", 0),
                        "modified": it.get("lastModifiedDateTime", ""),
                        "fields": (it.get("listItem") or {}).get("fields", {})})
        return out

    def content(self, item_id: str) -> bytes:
        return self._call("GET", f"/items/{item_id}/content").content

    def set_fields(self, item_id: str, fields: dict) -> None:
        self._call("PATCH", f"/items/{item_id}/listItem/fields", json=fields)

    def delete(self, item_id: str) -> None:
        self._call("DELETE", f"/items/{item_id}")


def submission_id(folder_id: str) -> str:
    return "SUB-DROP-" + hashlib.sha256(folder_id.encode()).hexdigest()[:16].upper()


def doc_code(value) -> str | None:
    """'P1-1 Emissions and waste summary' → 'P1-1' (the choice shows the code and a plain name)."""
    return str(value).split(" ", 1)[0] if value else None


def _text(v) -> str:
    return str(v).strip() if v is not None else ""


def _reason(f: IntakeFailure) -> str:
    extra = "; ".join(f.error.details[:3])
    return f"Not submitted: {f.error.message}" + (f" ({extra})" if extra else "")


class NotReady(Exception):
    """A problem the officer can fix in SharePoint; becomes the Intake status."""


def build_request(department: str, folder: dict, files: list[dict], graph: DropGraph) -> SubmissionRequest:
    fx = folder["fields"]
    permit, applicant, site = _text(fx.get(F_PERMIT)), _text(fx.get(F_APPLICANT)), _text(fx.get(F_SITE))
    missing = [n for n, v in (("Permit type", permit), ("Applicant ID", applicant), ("Site ID", site)) if not v]
    if missing:
        raise NotReady(f"Not submitted: fill in {', '.join(missing)} on the folder, then set Ready to Yes again.")
    if DEPARTMENT.get(permit) != department:
        raise NotReady(f"Not submitted: {permit} packs don't belong in the {department} drop folder. "
                       "Use the drop folder of the department that owns this permit type.")
    pdfs = [f for f in files if not f["folder"]]
    if not pdfs:
        raise NotReady("Not submitted: the folder has no files.")
    untyped = [f["name"] for f in pdfs if not doc_code(f["fields"].get(F_DOCTYPE))]
    if untyped:
        raise NotReady(f"Not submitted: {', '.join(untyped[:5])} has no Document type.")
    big = [f["name"] for f in pdfs if f["size"] > MAX_FILE_BYTES]
    if big:
        raise NotReady(f"Not submitted: {', '.join(big[:5])} is larger than {MAX_FILE_BYTES // 2**20} MB.")
    docs = [{"file_name": f["name"], "declared_type": doc_code(f["fields"][F_DOCTYPE]),
             "content_base64": base64.b64encode(graph.content(f["id"])).decode()} for f in pdfs]
    body = {"submission_id": submission_id(folder["id"]), "permit_type": permit, "applicant_id": applicant,
            "site_id": site, "application_date": folder["modified"][:10], "language": "en",
            "parent_case_id": None, "documents": docs}
    try:
        return SubmissionRequest.model_validate(body)
    except ValidationError as e:
        problems = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                    for err in e.errors(include_url=False, include_input=False)[:3]]
        raise NotReady("Not submitted: " + "; ".join(problems)) from None


def process_folder(department: str, folder: dict, graph: DropGraph, deps: IntakeDeps) -> dict:
    files = graph.children(item_id=folder["id"])
    outcome = {"folder": folder["name"], "department": department, "case_id": None, "status": None}
    try:
        req = build_request(department, folder, files, graph)
        status, res = submit(req, "sharepoint_drop", deps)
        text = f"Submitted: {res.case_id} ({len(res.documents)} files)"
        outcome.update(case_id=res.case_id, status=status)
        graph.set_fields(folder["id"], {F_STATUS: text, F_READY: False})          # status first …
        for f in files:                                                          # … then clear (choice 1a)
            if not f["folder"]:
                graph.delete(f["id"])
    except NotReady as nr:
        outcome["status"] = 400
        graph.set_fields(folder["id"], {F_STATUS: str(nr)[:255], F_READY: False})
    except IntakeFailure as f:
        outcome["status"] = f.status
        if f.error.code == "upstream_unavailable":                               # retry next tick
            graph.set_fields(folder["id"], {F_STATUS: "Waiting: SharePoint or the database didn't answer; "
                                                      "it will be tried again in 10 minutes."})
        else:
            graph.set_fields(folder["id"], {F_STATUS: _reason(f)[:255], F_READY: False})
    except Exception:                                      # safety net: one folder never stops the whole tick
        log.exception("drop folder %s failed", folder["name"])
        outcome["status"] = 503
        graph.set_fields(folder["id"], {F_STATUS: "Waiting: something went wrong on our side; it will be tried "
                                                  "again in 10 minutes. If this stays, tell the platform team."})
    return outcome


def run_once(graph: DropGraph, deps: IntakeDeps) -> list[dict]:
    """One timer tick. Returns one outcome per ready folder (empty when nothing was ready)."""
    out = []
    for department in sorted(set(DEPARTMENT.values())):
        for item in graph.children(path=f"{department}/{DROP_FOLDER}"):
            if item["folder"] and item["fields"].get(F_READY) in (True, "true", "Yes", 1):
                try:
                    out.append(process_folder(department, item, graph, deps))
                except IntakeFailure as f:      # the status write itself failed: Ready stays Yes, next tick retries
                    out.append({"folder": item["name"], "department": department, "case_id": None,
                                "status": f.status})
    for o in out:
        log.info(json.dumps({"api": "intake", "channel": "sharepoint_drop", **o}))
    return out
