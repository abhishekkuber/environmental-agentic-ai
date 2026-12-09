"""Where the intake API puts a pack's files: SharePoint, or a local folder for laptop runs (Part B; D-064).

WHAT: two interchangeable stores with one method, `put(department, case_id, file_name, data)`:
        SharePointStore  Microsoft Graph with the intake identity (`id-func-intake-dev`, write on the
                         `Applications` library only, D-064): PUT .../root:/<department>/<case_id>/<file>:/content.
                         Graph creates the missing folders on the way. Sending the same file again replaces it,
                         so a retried submission is harmless.
        LocalStore       the same layout under data/output/intake_store/ (git-ignored), for tests and `func start`.
      `store_from_env()` picks one from INTAKE_STORE (local | sharepoint).
WHY:  the files must land exactly where `extract_document` reads them (src/common/case_paths.py, D-058), and inside
      the department folder, whose permissions already limit who can open them (D-033). Errors become typed:
      Graph busy → upstream_unavailable (retry later); Graph says we may not write → misconfigured (a grant is
      missing: a platform problem, not the sender's).

FLOW: put("air_industrial", "UC1-PT1-000001", "site_plan.pdf", b"%PDF-…")
      → PUT https://graph.microsoft.com/v1.0/drives/<APPLICATIONS_DRIVE_ID>/root:/air_industrial/UC1-PT1-000001/site_plan.pdf:/content
      → 201 Created (or 200 when replacing).

TESTS (tests/intake/test_intake.py, with a fake Graph):
  - the address intake writes a file to is exactly the address extract_document reads it from;
  - Graph says "not allowed" (403) → misconfigured; busy (429) or down (503) → retryable; no case row in either case;
  - the local store puts files in <department>/<case_id>/<file>;
  - the replay stores all 105 packs' files byte for byte.
Exercise content: fictional data.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import requests

from src.common.case_paths import case_folder
from src.intake.contracts import IntakeFailure

ROOT = Path(__file__).resolve().parents[2]
LOCAL_DIR = ROOT / "data" / "output" / "intake_store"
GRAPH = "https://graph.microsoft.com/v1.0"
GRAPH_SCOPE = "https://graph.microsoft.com/.default"


class LocalStore:
    def __init__(self, folder: Path = LOCAL_DIR):
        self.folder = folder

    def put(self, department: str, case_id: str, file_name: str, data: bytes) -> None:
        p = self.folder / case_folder(department, case_id) / file_name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


class SharePointStore:
    """`token` returns an Authorization header and `session` does the HTTP; both injectable for tests (T13)."""

    def __init__(self, drive_id: str | None = None, token=None, session=None, timeout_s: float = 60):
        self.drive_id = drive_id or os.environ.get("APPLICATIONS_DRIVE_ID", "")
        self._token, self._http, self.timeout_s = token, session or requests, timeout_s

    def _header(self) -> dict:
        if self._token:
            return self._token()
        from src.tools.azure_clients import _tokens       # one token cache per process, shared with the tools code
        return _tokens.header(GRAPH_SCOPE)

    def url(self, department: str, case_id: str, file_name: str) -> str:
        path = quote(f"{case_folder(department, case_id)}/{file_name}")
        return f"{GRAPH}/drives/{self.drive_id}/root:/{path}:/content"

    def put(self, department: str, case_id: str, file_name: str, data: bytes) -> None:
        if not self.drive_id:
            raise IntakeFailure("misconfigured", "The documents library isn't configured (APPLICATIONS_DRIVE_ID).")
        headers = {**self._header(), "Content-Type": "application/pdf"}
        try:
            r = self._http.put(self.url(department, case_id, file_name), data=data, headers=headers,
                               timeout=self.timeout_s)
        except (requests.Timeout, requests.ConnectionError):
            raise IntakeFailure("upstream_unavailable", "SharePoint didn't answer in time; send the pack again shortly.") from None
        if r.status_code in (200, 201):
            return
        if r.status_code in (401, 403):
            raise IntakeFailure("misconfigured", "The intake service may not write to the documents library.")
        if r.status_code == 429 or r.status_code >= 500:
            raise IntakeFailure("upstream_unavailable", "SharePoint is busy; send the pack again shortly.")
        raise IntakeFailure("misconfigured", f"SharePoint refused the file ({r.status_code}).")


def store_from_env():
    kind = os.environ.get("INTAKE_STORE", "local")
    if kind == "sharepoint":
        return SharePointStore()
    if kind == "local":
        return LocalStore()
    raise ValueError(f"INTAKE_STORE must be 'local' or 'sharepoint', not {kind!r}")
