"""Small clients for Azure AI Search and the Foundry embedding model, signed in with Entra ID (D-037).

WHAT: `Search` calls the AI Search REST API (indexes, documents, queries); `embed()` turns text into
      vectors with the `embedding` deployment (text-embedding-3-large, 3072 numbers per text, D-042).
WHY:  keys are switched off on both services (disableLocalAuth), so every call carries an Entra token
      for whoever runs it. On this laptop that is the admin through `az login` (DefaultAzureCredential);
      later, the tools Function App's managed identity runs the same code with no change.
      Roles needed: Search Service Contributor (create indexes) + Search Index Data Contributor (load
      documents), both temporary for the admin (D-045); Foundry User on the Foundry account (embeddings).
Plain REST + requests instead of the SDKs: fewer packages, and every call is visible.
TESTS: no unit test; a Phase 2 build helper. Checked by the live index builds (rules-dev and
  precedents-dev built and verified, 2026-12-07 and 2026-12-08) and the retrieval baselines (RB-001, PB-001).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import time

import requests
from azure.identity import DefaultAzureCredential

from src.common.graph_client import ROOT

OUTPUTS = ROOT / "infra" / "outputs-dev.json"   # written by the Bicep deployment: endpoints, names
SEARCH_API = "2025-09-01"                      # AI Search REST API version (GA)
OPENAI_API = "2024-10-21"                      # Azure OpenAI data-plane API version (GA)

# DefaultAzureCredential tries several sign-in methods in turn and uses the first that works:
# environment variables, managed identity (in Azure), then the Azure CLI login (on this laptop).
_cred = DefaultAzureCredential(exclude_interactive_browser_credential=True)
_tokens: dict[str, object] = {}


def outputs() -> dict:
    """Bicep outputs as a plain dict: {"searchEndpoint": "...", ...}."""
    return {k: v["value"] for k, v in json.loads(OUTPUTS.read_text()).items()}


def _bearer(scope: str) -> dict:
    """An Authorization header for one service, reusing the token until 5 minutes before it expires."""
    t = _tokens.get(scope)
    if t is None or t.expires_on < time.time() + 300:
        t = _tokens[scope] = _cred.get_token(scope)
    return {"Authorization": f"Bearer {t.token}"}


class Search:
    """AI Search over REST. Every path is relative to the service, e.g. "/indexes/rules-dev"."""

    SCOPE = "https://search.azure.com/.default"   # "a token for AI Search"

    def __init__(self):
        self.endpoint = outputs()["searchEndpoint"].rstrip("/")

    def call(self, method: str, path: str, body: dict | None = None, ok404: bool = False):
        """Every Search request: <endpoint><path>?api-version=..., Bearer token, JSON body."""
        sep = "&" if "?" in path else "?"
        r = requests.request(method, f"{self.endpoint}{path}{sep}api-version={SEARCH_API}",
                             headers={**_bearer(self.SCOPE), "Content-Type": "application/json"},
                             json=body, timeout=120)
        if ok404 and r.status_code == 404:
            return None
        if not r.ok:   # 403 = missing role; 400 = bad index definition or query (message says which)
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else None

    def put_index(self, definition: dict) -> None:
        # PUT = "create or update". Adding fields is allowed in place; changing an existing field's
        # type or analyzer is refused (the index would have to be dropped and rebuilt).
        self.call("PUT", f"/indexes/{definition['name']}", definition)

    def upload(self, index: str, docs: list[dict], action: str = "mergeOrUpload") -> None:
        # One batch of up to 1000 documents. mergeOrUpload = insert, or overwrite the fields we send.
        for i in range(0, len(docs), 1000):
            batch = [{"@search.action": action, **d} for d in docs[i:i + 1000]]
            res = self.call("POST", f"/indexes/{index}/docs/index", {"value": batch})
            failed = [x for x in res["value"] if not x["status"]]
            if failed:
                raise RuntimeError(f"{len(failed)} document(s) rejected, e.g. {failed[0]}")

    def delete(self, index: str, keys: list[str]) -> None:
        # Deleting is an upload too: the same endpoint with action "delete" and only the key.
        if keys:
            self.upload(index, [{"id": k} for k in keys], action="delete")

    def query(self, index: str, body: dict) -> list[dict]:
        # POST .../docs/search. The body holds the whole query: search text, vectorQueries, filter,
        # queryType "semantic", top, select. Answers come back best first.
        return self.call("POST", f"/indexes/{index}/docs/search", body)["value"]

    def get(self, index: str, key: str) -> dict | None:
        # One document by its key (the `id` field), or None if it doesn't exist.
        return self.call("GET", f"/indexes/{index}/docs/{key}", ok404=True)

    def count(self, index: str) -> int:
        # The count lags a few seconds behind uploads (documents are indexed asynchronously).
        return int(requests.get(f"{self.endpoint}/indexes/{index}/docs/$count?api-version={SEARCH_API}",
                                headers=_bearer(self.SCOPE), timeout=60).text.lstrip("﻿"))

    def stats(self) -> dict:
        # Service-wide counters: documents, indexes, storage used, and the Free tier's limits.
        return self.call("GET", "/servicestats")["counters"]


def embed(texts: list[str], batch: int = 16) -> list[list[float]]:
    """Vectors for texts, in the same order. Small batches stay under the deployment's rate limit."""
    o = outputs()
    # The Foundry account serves the Azure OpenAI API; "embedding" is our deployment name (Bicep).
    url = f"{o['foundryEndpoint'].rstrip('/')}/openai/deployments/embedding/embeddings?api-version={OPENAI_API}"
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        for attempt in range(5):
            r = requests.post(url, json={"input": texts[i:i + batch]}, timeout=120,
                              headers=_bearer("https://cognitiveservices.azure.com/.default"))
            if r.status_code != 429:   # 429 = "too many requests": wait as told, then retry
                break
            time.sleep(int(r.headers.get("retry-after", "10")))
        if not r.ok:
            raise RuntimeError(f"embeddings -> {r.status_code}: {r.text[:300]}")
        # Answer: {"data": [{"index": 0, "embedding": [3072 numbers]}, ...]}. Sorting by index keeps
        # vector n paired with text n.
        out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
    return out
