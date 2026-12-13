"""Where `generate_pack` reads its Word templates and writes its drafts (Part E; D-103, D-105).

WHAT: two interchangeable stores with the same four methods:
        template(name)              → the template's bytes (decision_pack / rfi_letter / decision_letter .docx)
        save(case, file_name, data) → (path inside the library, web address or None)
        pdf(path)                   → (PDF path or None, a note): a PDF copy if SharePoint converts it for the
                                      tools identity (D-104), best effort; the laptop store makes none
        links                       → where a finding's clause and evidence links point (None = plain text)
      SharePointStore   Microsoft Graph with the tools' managed identity: templates from the `Templates`
                        library (TEMPLATES_DRIVE_ID, list grant **read**), drafts into the `Drafts` library
                        (DRAFTS_DRIVE_ID, list grant **write**) at  <department>/<case_id>/<file_name>.
                        Links go to the rule PDFs in `Rules` (RULES_WEB_URL) and to the case's documents in
                        `Applications` (APPLICATIONS_WEB_URL).
      LocalStore        templates from data/output/templates/word/, drafts into data/output/drafts/, no links;
                        for tests and laptop runs.
      `store_from_env()` picks one from DRAFTING_STORE (local | sharepoint).
WHY:  the folder comes from trusted case facts (department, case ID; D-052) and the file name is built by the
      tool, so neither the model nor a document can make the tool write into another case's or department's
      folder (T4, D-033). A draft is never overwritten: Graph is told to fail if the file exists
      (conflictBehavior=fail); a re-run is a new run with a new file. This module only writes to `Drafts`:
      there is no send, mail or issue call anywhere in the tools (§3.8).

TESTS (tests/tools/test_generate_pack.py):
  - local store: template read, draft written under <department>/<case_id>/, an existing draft refused;
  - SharePoint store (fake Graph): the template address in `Templates`, the upload address in `Drafts` with
    conflictBehavior=fail; 403 → forbidden, 404 → not_found, 409 → refused (no overwrite), 429/503 → retryable;
  - link addresses: RD-01 Art.4 v2 → Rules/RD-01_v2.pdf; evidence → Applications/<department>/<case_id>/<file>;
  - PDF copy: GET …:/content?format=pdf; 403 → Word only with a note; 200 → PUT <file>.pdf (conflictBehavior=fail);
    another status → Word only. Live check: E6 (DR-001), the tools identity in Azure.
Exercise content: fictional data.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import requests

from src.common.case_paths import case_folder
from src.tools.contracts import CaseContext, ToolFailure

ROOT = Path(__file__).resolve().parents[2]
LOCAL_TEMPLATES = ROOT / "data" / "output" / "templates" / "word"
LOCAL_DRAFTS = ROOT / "data" / "output" / "drafts"
GRAPH = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MAX_TEMPLATE_BYTES = 5 * 1024 * 1024
TEMPLATES = ("decision_pack", "rfi_letter", "decision_letter")


class Links:
    """Web addresses for a finding's clause (a rule PDF in `Rules`) and evidence (a file in `Applications`)."""

    def __init__(self, rules_base: str, applications_base: str):
        self.rules_base, self.applications_base = rules_base.rstrip("/"), applications_base.rstrip("/")

    def clause(self, clause_ref: str) -> str:
        """'RD-01 Art.4 v2' → <Rules>/RD-01_v2.pdf (the rule documents are stored one PDF per version)."""
        doc, _, version = clause_ref.split(" ")
        return f"{self.rules_base}/{quote(doc)}_{quote(version)}.pdf"

    def evidence(self, case: CaseContext, file_name: str) -> str:
        return f"{self.applications_base}/{quote(case_folder(case.department, case.case_id))}/{quote(file_name)}"


class LocalStore:
    links: Links | None = None

    def __init__(self, templates: Path = LOCAL_TEMPLATES, drafts: Path = LOCAL_DRAFTS):
        self.templates, self.drafts = templates, drafts

    def template(self, name: str) -> bytes:
        p = self.templates / f"{name}.docx"
        if name not in TEMPLATES or not p.is_file():
            raise ToolFailure.not_found("The template isn't available.")
        return p.read_bytes()

    def save(self, case: CaseContext, file_name: str, data: bytes) -> tuple[str, str | None]:
        rel = f"{case_folder(case.department, case.case_id)}/{file_name}"
        p = self.drafts / rel
        if p.exists():
            raise ToolFailure("invalid_input", "A draft with this name already exists; drafts are never overwritten.")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return rel, None

    def pdf(self, rel: str) -> tuple[str | None, str]:
        return None, "No PDF on the laptop (Word only)."


class SharePointStore:
    """Graph over REST. `token` returns an Authorization header; `session` is injectable for tests (T13)."""

    def __init__(self, templates_drive: str | None = None, drafts_drive: str | None = None, links: Links | None = None,
                 token=None, session=None, timeout_s: float = 30):
        self.templates_drive = templates_drive or os.environ.get("TEMPLATES_DRIVE_ID", "")
        self.drafts_drive = drafts_drive or os.environ.get("DRAFTS_DRIVE_ID", "")
        self.links = links or Links(os.environ.get("RULES_WEB_URL", ""), os.environ.get("APPLICATIONS_WEB_URL", ""))
        self._token, self._http, self.timeout_s = token, session or requests, timeout_s

    def _header(self) -> dict:
        if self._token:
            return self._token()
        from src.tools.azure_clients import _tokens
        return _tokens.header(GRAPH_SCOPE)

    def _call(self, method: str, url: str, **kw) -> requests.Response:
        try:
            r = self._http.request(method, url, headers={**self._header(), **kw.pop("headers", {})},
                                   timeout=self.timeout_s, **kw)
        except (requests.Timeout, requests.ConnectionError):
            raise ToolFailure.unavailable("SharePoint didn't answer in time; try again shortly.") from None
        if r.status_code in (401, 403):
            raise ToolFailure.forbidden("The tool's identity may not use this SharePoint library.")
        if r.status_code == 404:
            raise ToolFailure.not_found("The template or folder isn't in SharePoint.")
        if r.status_code == 409:
            raise ToolFailure("invalid_input", "A draft with this name already exists; drafts are never overwritten.")
        if r.status_code == 429:
            raise ToolFailure("rate_limited", "SharePoint is busy; try again shortly.")
        if r.status_code >= 500:
            raise ToolFailure.unavailable("SharePoint is busy; try again shortly.")
        if r.status_code >= 400:
            raise ToolFailure.unavailable(f"SharePoint returned an error ({r.status_code}).")
        return r

    def template(self, name: str) -> bytes:
        if name not in TEMPLATES:
            raise ToolFailure.not_found("The template isn't available.")
        if not self.templates_drive:
            raise ToolFailure.unavailable("The templates library isn't configured (TEMPLATES_DRIVE_ID).")
        body = self._call("GET", f"{GRAPH}/drives/{self.templates_drive}/root:/{quote(name)}.docx:/content").content
        if len(body) > MAX_TEMPLATE_BYTES:
            raise ToolFailure.unavailable("The template is larger than expected.")
        return body

    def save(self, case: CaseContext, file_name: str, data: bytes) -> tuple[str, str | None]:
        if not self.drafts_drive:
            raise ToolFailure.unavailable("The drafts library isn't configured (DRAFTS_DRIVE_ID).")
        rel = f"{case_folder(case.department, case.case_id)}/{file_name}"
        url = (f"{GRAPH}/drives/{self.drafts_drive}/root:/{quote(rel)}:/content"
               "?@microsoft.graph.conflictBehavior=fail")
        item = self._call("PUT", url, data=data, headers={"Content-Type": DOCX}).json()
        return rel, item.get("webUrl")

    def pdf(self, rel: str) -> tuple[str | None, str]:
        """D-104: a PDF copy next to the Word draft, if SharePoint converts it for this identity. Best effort: the
        Word file is the draft, so a refusal or a failure is reported, never raised.
        GET …/root:/<rel>:/content?format=pdf (302 to a short-lived download link, followed) → PUT <rel>.pdf."""
        src = f"{GRAPH}/drives/{self.drafts_drive}/root:/{quote(rel)}:/content"
        try:
            r = self._http.request("GET", src, params={"format": "pdf"}, headers=self._header(),
                                   timeout=self.timeout_s * 2)
        except (requests.Timeout, requests.ConnectionError):
            return None, "PDF not made: SharePoint didn't answer in time (Word only)."
        if r.status_code in (401, 403):
            return None, "PDF not made: the tool's identity may not convert files (D-104; Word only)."
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            return None, f"PDF not made: conversion returned {r.status_code} (Word only)."
        pdf_rel = rel.rsplit(".", 1)[0] + ".pdf"
        try:
            self._call("PUT", f"{GRAPH}/drives/{self.drafts_drive}/root:/{quote(pdf_rel)}:/content"
                       "?@microsoft.graph.conflictBehavior=fail", data=r.content,
                       headers={"Content-Type": "application/pdf"})
        except ToolFailure as e:
            return None, f"PDF made but not saved ({e.code}; Word only)."
        return pdf_rel, "PDF copy saved next to the Word draft."


def store_from_env():
    source = os.environ.get("DRAFTING_STORE", "local")
    if source == "sharepoint":
        return SharePointStore()
    if source == "local":
        return LocalStore()
    raise ValueError(f"DRAFTING_STORE must be 'local' or 'sharepoint', not {source!r}")
