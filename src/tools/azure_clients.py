"""Clients the tools use for AI Search and the Foundry embedding model, with Entra tokens (D-037).

WHAT: `SearchClient.query(body)` runs one query on the rules index; `Embedder.embed(text)` turns a
      question into a vector. Both go through src/tools/http.py, so they get the tools' timeout,
      bounded retries and typed errors (T12).
WHY:  the Phase 2 helpers (src/common/azure_ai.py) are built for long batch jobs: 120 s timeouts,
      exceptions with service messages. A tool must answer fast and fail politely, so it gets its own
      thin clients.
Where the addresses come from:
      In Azure, the Function App's settings (SEARCH_ENDPOINT, SEARCH_RULES_INDEX from Bicep;
      FOUNDRY_ENDPOINT to be added at step A6). On the laptop, infra/outputs-dev.json (written by the
      Bicep deployment), so nothing has to be set by hand.
Sign-in: DefaultAzureCredential: your `az login` locally (Search Index Data Reader, D-051), the managed
      identity `id-func-tools-dev` in Azure (Search reader; OpenAI User from D-055).
TESTS: no unit test of these thin clients; the tool tests use FakeSearch instead.
  Checked live: A1 (2026-12-07, one semantic query: v1 "300 m" vs v2 "500 m" by case date) and PB-002 (2026-12-08,
  find_precedents on 20 gold cases).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from azure.identity import DefaultAzureCredential

from src.tools.http import call_json

ROOT = Path(__file__).resolve().parents[2]
SEARCH_API = "2025-09-01"     # AI Search REST API version (same as the index build)
OPENAI_API = "2024-10-21"     # Azure OpenAI data-plane version (same as the index build)
SEARCH_SCOPE = "https://search.azure.com/.default"
AI_SCOPE = "https://cognitiveservices.azure.com/.default"


def _setting(env_name: str, output_name: str) -> str:
    """An app setting if present (Azure), else the Bicep output file (laptop)."""
    if os.environ.get(env_name):
        return os.environ[env_name]
    outputs = json.loads((ROOT / "infra" / "outputs-dev.json").read_text())
    return outputs[output_name]["value"]


class _Tokens:
    """Caches one token per scope until 5 minutes before it expires (tokens last about an hour)."""

    def __init__(self):
        self._cred = DefaultAzureCredential(exclude_interactive_browser_credential=True)
        self._cache: dict[str, object] = {}

    def header(self, scope: str) -> dict:
        t = self._cache.get(scope)
        if t is None or t.expires_on < time.time() + 300:
            t = self._cache[scope] = self._cred.get_token(scope)
        return {"Authorization": f"Bearer {t.token}"}


_tokens = _Tokens()


class SearchClient:
    """Queries one index: POST {endpoint}/indexes/{index}/docs/search."""

    def __init__(self, endpoint: str | None = None, index: str | None = None):
        self.endpoint = (endpoint or _setting("SEARCH_ENDPOINT", "searchEndpoint")).rstrip("/")
        self.index = index or os.environ.get("SEARCH_RULES_INDEX", "rules-dev")

    def query(self, body: dict) -> list[dict]:
        url = f"{self.endpoint}/indexes/{self.index}/docs/search"
        return call_json("POST", url, params={"api-version": SEARCH_API}, json=body,
                         headers=_tokens.header(SEARCH_SCOPE))["value"]


class Embedder:
    """One question → one vector (3,072 numbers) from the `embedding` deployment.
    Needed because AI Search Free can't call the model itself with keys off (R-10)."""

    def __init__(self, endpoint: str | None = None, deployment: str = "embedding"):
        base = (endpoint or _setting("FOUNDRY_ENDPOINT", "foundryEndpoint")).rstrip("/")
        self.url = f"{base}/openai/deployments/{deployment}/embeddings"

    def embed(self, text: str) -> list[float]:
        res = call_json("POST", self.url, params={"api-version": OPENAI_API}, json={"input": [text]},
                        headers=_tokens.header(AI_SCOPE))
        return res["data"][0]["embedding"]
