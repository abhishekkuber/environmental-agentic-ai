"""Microsoft Graph client for the build scripts (D-048; handoff 2026-12-03, step G4).

WHAT: signs the builder in through the app `app-permits-ingest-dev` (a public client: no secret)
      in the browser, then calls Microsoft Graph with that delegated token.
WHY:  laptop scripts reach SharePoint through Graph (brief §3.10). The app acts as the signed-in
      user and can never exceed their rights (least privilege, §2.4 principle 3). No secret exists
      to store or leak (D-037, CLAUDE.md rule 1).

HOW (D-050): the script opens your browser; you sign in as the admin (with MFA); Entra sends the
token back to http://localhost, the only redirect the app allows. Device code sign-in was the first
plan, but security defaults block it in this tenant (error 530035).

Sign-in happens once: the token cache lives in the macOS keychain and the account record in
~/.permits/ (outside the repo; it names the account, it holds no token or password).
TESTS: no unit test; a Phase 2 build helper. Checked live in the SharePoint handoff (2026-12-06): 25 files
  uploaded and verified by SHA-256; the site grant refused the root site (403) and allowed Permits (200).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests  # plain HTTP library: Graph is just HTTPS + JSON, no Graph SDK needed
from azure.identity import AuthenticationRecord, InteractiveBrowserCredential, TokenCachePersistenceOptions

# Where things live. ROOT = the repo folder (this file is src/common/graph_client.py, two levels down).
ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "infra" / "entra" / "outputs-entra.json"  # written by app-ingest.sh: which app, tenant, site
RECORD = Path.home() / ".permits" / "graph-auth-record.json"  # "who signed in last" (no token inside)
GRAPH = "https://graph.microsoft.com/v1.0"  # one front door for all of M365 (SharePoint, users, mail ...)
# Asking for a client-capability claim makes the library skip its cached access token and fetch a new
# one. An access token keeps the scopes it was issued with until it expires (~1 h), even after consent
# is removed, so each run starts from a fresh token that reflects consent *now* (learned in G3).
_FRESH = json.dumps({"access_token": {"xms_cc": {"values": ["cp1"]}}})


def config() -> dict:
    """Client ID, tenant and site address written by infra/entra/app-ingest.sh (IDs only)."""
    return json.loads(CONFIG.read_text())


class Graph:
    """A thin wrapper: one delegated credential, plain JSON calls, errors raised with Graph's message."""

    def __init__(self, scopes: list[str]):
        cfg = config()
        # A scope = "which permission I want in this token", written as <API>/<permission>.
        # e.g. ["Sites.Selected"] -> ["https://graph.microsoft.com/Sites.Selected"].
        self.scopes = [f"https://graph.microsoft.com/{s}" for s in scopes]
        # If we signed in before, the record tells the library which cached account to reuse silently.
        record = AuthenticationRecord.deserialize(RECORD.read_text()) if RECORD.exists() else None
        # The credential = the object that knows how to get tokens. "Interactive browser" = sign in
        # through a real browser page, so MFA and the tenant's security defaults all apply (D-050).
        self.cred = InteractiveBrowserCredential(
            client_id=cfg["clientId"],  # which app is asking (app-permits-ingest-dev); an ID, not a secret
            tenant_id=cfg["tenant"],    # which directory to sign in to (single-tenant app)
            # No redirect_uri: the library listens on http://localhost at a free port, and Entra accepts
            # any port for the http://localhost redirect registered on the app.
            # Keep tokens in the macOS keychain (encrypted), so later runs need no browser.
            cache_persistence_options=TokenCachePersistenceOptions(name="permits-ingest"),
            authentication_record=record,
        )
        if record is None:  # first run: browser sign-in, then remember the account
            print(">>> Your browser will open: sign in as the admin (with MFA). Waiting ...", flush=True)
            record = self.cred.authenticate(scopes=self.scopes)
            RECORD.parent.mkdir(exist_ok=True)
            RECORD.write_text(record.serialize())
        self._token = None  # fetched on the first request(), not here

    def request(self, method: str, path: str, raw: bool = False, **kwargs):
        """Call Graph. JSON answers come back parsed; raw=True returns the bytes (file downloads)."""
        # Step 1: have a valid access token. Get one if we have none or ours expires within 5 minutes.
        # The first one each run is forced fresh (_FRESH), so it carries only the scopes consented *now*.
        if self._token is None or self._token.expires_on < time.time() + 300:
            self._token = self.cred.get_token(*self.scopes, claims=_FRESH)  # fresh, silent (refresh token)
        token = self._token.token
        # Step 2: build the call. Callers pass short paths ("/sites/..."); full URLs (e.g. paging links) pass through.
        url = path if path.startswith("https://") else GRAPH + path
        # The token goes in the Authorization header as "Bearer <token>": whoever holds it is let in, so never log it.
        headers = {"Authorization": f"Bearer {token}", **kwargs.pop("headers", {})}
        # Step 3: send it. kwargs carries the body: json=... for JSON, data=... for file bytes.
        r = requests.request(method, url, headers=headers, timeout=60, **kwargs)
        # Step 4: fail loudly with Graph's own message (401 = bad/missing token, 403 = no permission,
        # 404 = not found). Callers can catch "-> 404" to mean "doesn't exist yet".
        if not r.ok:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
        # Step 5: hand back the answer: bytes for file downloads, parsed JSON for everything else.
        if raw or not r.content or "json" not in r.headers.get("Content-Type", ""):
            return r.content
        return r.json()

    def site_id(self) -> str:
        """The Permits site's Graph ID, looked up from its address."""
        cfg = config()
        # Graph can find a site by "<host>:<path>" and returns its ID as "host,siteGuid,webGuid".
        # Other calls (/sites/{id}/drives ...) need that ID. With Sites.Selected, only Permits answers 200.
        return self.request("GET", f"/sites/{cfg['siteHost']}:{cfg['sitePath']}")["id"]
