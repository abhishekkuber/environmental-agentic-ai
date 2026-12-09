"""Where `extract_document` gets an application document's bytes (D-058; §3.8 Intake "SharePoint read").

WHAT: two interchangeable sources with the same two methods, `list(case)` and `read(case, file_name)`:
        SharePointDocuments  Microsoft Graph with the tools' managed identity. Files live in the Applications
                             library at  <department>/<case_id>/<file_name>  (D-033 department folders).
                             The grant is list-level read on Applications only (Lists.SelectedOperations.Selected);
                             it is made and tested with the deploy at the start of Part D (D-059).
        LocalDocuments       the same PDFs from data/output/packs/<pack>/ (what the generator rendered), for tests
                             and laptop runs. Case UC1-P2-004 → folder P2-004.
      `documents_from_env()` picks one from DOCUMENT_SOURCE (local | sharepoint).
WHY:  the path is built from trusted case facts (department, case ID) plus a bare file name that can't contain
      a folder (pattern checked in the tool's input), so neither the model nor a document can point the tool at
      another case's or another department's files (T4, D-033). The path comes from a fixed convention rather
      than work.submissions.sharepoint_path, so the tools never need the storage column (D-052 view).
      Note for Part B: the intake API must store files at exactly this path.
TESTS (tests/tools/test_extract_document.py, tests/intake/test_intake.py):
  - local source: lists a case's PDFs; a file that isn't there → 404;
  - SharePoint source (fake Graph): the address is <department>/<case_id>/<file>; 403 → forbidden,
    404 → not_found, 503 → retryable;
  - the read address equals the address the intake API writes to.
Exercise content: fictional data.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import requests

from src.common.case_paths import case_folder
from src.tools.contracts import CaseContext, ToolFailure

PACKS_DIR = Path(__file__).resolve().parents[2] / "data" / "output" / "packs"
GRAPH = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"
MAX_BYTES = 20 * 1024 * 1024          # a pack document is a few MB at most; refuse anything far larger


class LocalDocuments:
    def __init__(self, folder: Path = PACKS_DIR):
        self.folder = folder

    def _dir(self, case: CaseContext) -> Path:
        d = self.folder / case.case_id.removeprefix("UC1-")
        if not d.is_dir():
            raise ToolFailure.not_found("No documents are stored for this case.")
        return d

    def list(self, case: CaseContext) -> list[dict]:
        return [{"file_name": p.name, "size_bytes": p.stat().st_size} for p in sorted(self._dir(case).glob("*.pdf"))]

    def read(self, case: CaseContext, file_name: str) -> bytes:
        p = self._dir(case) / file_name
        if not p.is_file():
            raise ToolFailure.not_found("That document isn't in this case's folder.")
        return p.read_bytes()


class SharePointDocuments:
    """Graph over REST. `token` returns an Authorization header; `session` is injectable for tests (T13)."""

    def __init__(self, drive_id: str | None = None, token=None, session=None, timeout_s: float = 30):
        self.drive_id = drive_id or os.environ.get("APPLICATIONS_DRIVE_ID", "")
        self._token, self._http, self.timeout_s = token, session or requests, timeout_s

    def _header(self) -> dict:
        if self._token:
            return self._token()
        from src.tools.azure_clients import _tokens
        return _tokens.header(GRAPH_SCOPE)

    def _folder(self, case: CaseContext) -> str:
        return case_folder(case.department, case.case_id)   # the same rule the intake API writes with

    def _get(self, url: str) -> requests.Response:
        if not self.drive_id:
            raise ToolFailure.unavailable("The documents library isn't configured (APPLICATIONS_DRIVE_ID).")
        try:
            r = self._http.get(url, headers=self._header(), timeout=self.timeout_s)
        except (requests.Timeout, requests.ConnectionError):
            raise ToolFailure.unavailable("SharePoint didn't answer in time; try again shortly.") from None
        if r.status_code in (401, 403):
            raise ToolFailure("forbidden", "The tool's identity may not read this document library.")
        if r.status_code == 404:
            raise ToolFailure.not_found("That document isn't in this case's folder.")
        if r.status_code == 429 or r.status_code >= 500:
            raise ToolFailure.unavailable("SharePoint is busy; try again shortly.")
        if r.status_code >= 400:
            raise ToolFailure.unavailable(f"SharePoint returned an error ({r.status_code}).")
        return r

    def list(self, case: CaseContext) -> list[dict]:
        url = f"{GRAPH}/drives/{self.drive_id}/root:/{quote(self._folder(case))}:/children?$select=name,size,file"
        items = self._get(url).json().get("value", [])
        return [{"file_name": i["name"], "size_bytes": i.get("size", 0)} for i in items
                if "file" in i and i["name"].lower().endswith(".pdf")]

    def read(self, case: CaseContext, file_name: str) -> bytes:
        url = f"{GRAPH}/drives/{self.drive_id}/root:/{quote(self._folder(case) + '/' + file_name)}:/content"
        body = self._get(url).content
        if len(body) > MAX_BYTES:
            raise ToolFailure("invalid_input", "The document is larger than the tool accepts (20 MB).")
        return body


def documents_from_env():
    source = os.environ.get("DOCUMENT_SOURCE", "local")
    if source == "sharepoint":
        return SharePointDocuments()
    if source == "local":
        return LocalDocuments()
    raise ValueError(f"DOCUMENT_SOURCE must be 'local' or 'sharepoint', not {source!r}")
