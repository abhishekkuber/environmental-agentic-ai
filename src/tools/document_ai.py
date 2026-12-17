"""Thin clients for Document Intelligence (layout) and Content Safety (Prompt Shields), with Entra tokens.

WHAT: `Analyzer.analyze(pdf)` → the `analyzeResult` of `prebuilt-layout` (pages, words with confidence, lines,
      tables, figures). Since D-132 (2026-12-17) WITHOUT the key-value add-on: `extract_document` reads every field of
      our templates from tables, and replaying all 328 saved answers without key-value pairs lost nothing (COST-002,
      BF-V06). `Analyzer(key_values=True)` asks for them again (the backup code in extract_document still reads them),
      e.g. for a future form with free-text "Label: value" lines. It's asynchronous: POST, then poll the operation
      (every 1 s, at most 60 s). `Shield.attack_detected(text)` → True if Prompt Shields finds an indirect prompt
      attack in the text. The service takes "up to five documents with a total of 10K characters" per request
      (Microsoft Learn, Content Safety input limits), so the text goes in pieces of 10,000 characters, ONE piece per
      request, and the check stops at the first piece with an attack. Until 0.13.1 every piece went in one request:
      a 30-page pack's long annex (PF-001, about 12,000 characters) got a 400 and the run went to the work queue
      (BF-V24, P8b).
WHY:  FR-1.2/1.3 need the words and their confidence; scenario A4 needs an attack check on every document (§3.11).
      Same addresses-from-settings and token handling as azure_clients.py (DOCINTEL_ENDPOINT, CONTENT_SAFETY_ENDPOINT
      in Azure; infra/outputs-dev.json on the laptop). Failures become typed, retryable errors (T11, T12).
Cost: layout $10 per 1,000 pages (Central India, S0); the key-value add-on would be $6 more (off, D-132);
      Prompt Shields on F0 is free.
TESTS: tests/tools/test_document_ai.py (offline, a stand-in HTTP session): by default the analyse request asks for
  prebuilt-layout with no `features` (D-132); `key_values=True` adds `features=keyValuePairs`; a 429 becomes a
  retryable error; Prompt Shields gets one piece of at most 10,000 characters per request (25,000 characters → 3
  requests), stops at the first piece with an attack, and an empty text is still checked once (BF-V24). The extract_document tests use FakeAnalyzer and FakeShield (src/tools/fakes.py). Checked live in DI-001 (2026-12-08): 16 documents analysed; Prompt Shields
  flagged P1-028's injected page and nothing else.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import time

import requests

from src.tools.azure_clients import AI_SCOPE, _setting, _tokens
from src.tools.contracts import ToolFailure

DI_API = "2024-11-30"
CS_API = "2024-09-01"
SHIELD_CHUNK = 10_000        # characters per request: the service's limit is 10K in total per request (BF-V24)
KEY_VALUE_ADDON = False      # D-132: the add-on is $6 of every $16 per 1,000 pages and adds nothing on our forms


def _raise_for(r: requests.Response, service: str) -> None:
    if r.status_code in (401, 403):
        raise ToolFailure("forbidden", f"The tool's identity may not use {service}.")
    if r.status_code == 429 or r.status_code >= 500:
        raise ToolFailure.unavailable(f"{service} is busy; try again shortly.")
    if r.status_code >= 400:
        raise ToolFailure.unavailable(f"{service} returned an error ({r.status_code}).")


class Analyzer:
    def __init__(self, endpoint: str | None = None, session=None, sleep=time.sleep, max_wait_s: int = 60,
                 key_values: bool = KEY_VALUE_ADDON):
        self.endpoint = (endpoint or _setting("DOCINTEL_ENDPOINT", "docIntelEndpoint")).rstrip("/")
        self._http, self._sleep, self.max_wait_s = session or requests, sleep, max_wait_s
        self.params = {"api-version": DI_API, **({"features": "keyValuePairs"} if key_values else {})}

    def analyze(self, pdf: bytes) -> dict:
        url = f"{self.endpoint}/documentintelligence/documentModels/prebuilt-layout:analyze"
        try:
            r = self._http.post(url, params=self.params,
                                headers=_tokens.header(AI_SCOPE), json={"base64Source": base64.b64encode(pdf).decode()},
                                timeout=30)
            _raise_for(r, "Document Intelligence")
            op = r.headers["Operation-Location"]
            for _ in range(self.max_wait_s):
                self._sleep(1)
                p = self._http.get(op, headers=_tokens.header(AI_SCOPE), timeout=30)
                _raise_for(p, "Document Intelligence")
                res = p.json()
                if res.get("status") == "succeeded":
                    return res["analyzeResult"]
                if res.get("status") == "failed":
                    raise ToolFailure.unavailable("Document Intelligence couldn't read this file.")
        except (requests.Timeout, requests.ConnectionError):
            raise ToolFailure.unavailable("Document Intelligence didn't answer in time; try again shortly.") from None
        raise ToolFailure.unavailable("Document Intelligence took too long; try again shortly.")


class Shield:
    def __init__(self, endpoint: str | None = None, session=None):
        self.endpoint = (endpoint or _setting("CONTENT_SAFETY_ENDPOINT", "contentSafetyEndpoint")).rstrip("/")
        self._http = session or requests

    def attack_detected(self, text: str) -> bool:
        pieces = [text[i:i + SHIELD_CHUNK] for i in range(0, len(text), SHIELD_CHUNK)] or [""]
        return any(self._piece_attacked(piece) for piece in pieces)      # any() stops at the first attack

    def _piece_attacked(self, piece: str) -> bool:
        try:
            r = self._http.post(f"{self.endpoint}/contentsafety/text:shieldPrompt", params={"api-version": CS_API},
                                headers=_tokens.header(AI_SCOPE), json={"userPrompt": "", "documents": [piece]}, timeout=30)
        except (requests.Timeout, requests.ConnectionError):
            raise ToolFailure.unavailable("Content Safety didn't answer in time; try again shortly.") from None
        _raise_for(r, "Content Safety")
        return any(d.get("attackDetected") for d in r.json().get("documentsAnalysis", []))
