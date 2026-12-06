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
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests
from azure.identity import AuthenticationRecord, InteractiveBrowserCredential, TokenCachePersistenceOptions

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "infra" / "entra" / "outputs-entra.json"
RECORD = Path.home() / ".permits" / "graph-auth-record.json"
GRAPH = "https://graph.microsoft.com/v1.0"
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
        self.scopes = [f"https://graph.microsoft.com/{s}" for s in scopes]
        record = AuthenticationRecord.deserialize(RECORD.read_text()) if RECORD.exists() else None
        self.cred = InteractiveBrowserCredential(
            client_id=cfg["clientId"],
            tenant_id=cfg["tenant"],
            # No redirect_uri: the library listens on http://localhost at a free port, and Entra accepts
            # any port for the http://localhost redirect registered on the app.
            cache_persistence_options=TokenCachePersistenceOptions(name="permits-ingest"),
            authentication_record=record,
        )
        if record is None:  # first run: browser sign-in, then remember the account
            print(">>> Your browser will open: sign in as the admin (with MFA). Waiting ...", flush=True)
            record = self.cred.authenticate(scopes=self.scopes)
            RECORD.parent.mkdir(exist_ok=True)
            RECORD.write_text(record.serialize())
        self._token = None

    def request(self, method: str, path: str, **kwargs):
        if self._token is None or self._token.expires_on < time.time() + 300:
            self._token = self.cred.get_token(*self.scopes, claims=_FRESH)  # fresh, silent (refresh token)
        token = self._token.token
        url = path if path.startswith("https://") else GRAPH + path
        headers = {"Authorization": f"Bearer {token}", **kwargs.pop("headers", {})}
        r = requests.request(method, url, headers=headers, timeout=60, **kwargs)
        if not r.ok:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
        return r.json() if r.content and "json" in r.headers.get("Content-Type", "") else r.content

    def site_id(self) -> str:
        """The Permits site's Graph ID, looked up from its address."""
        cfg = config()
        return self.request("GET", f"/sites/{cfg['siteHost']}:{cfg['sitePath']}")["id"]
