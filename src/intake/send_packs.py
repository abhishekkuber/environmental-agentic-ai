"""Send generated packs to the live intake API, as the portal would (Part B: B5 smoke test, B7 replay).

WHAT: for each pack ID, builds the request from `data/output/packs/<id>/facts.json` (its `portal_payload`,
      minus `contact_email`, which isn't in the contract) plus each PDF as base64, gets a token for the intake
      API with your Azure CLI sign-in, POSTs it, and prints one line: pack, HTTP status, case ID or error code.
      `--change <file>` flips one byte of that file first (the 409 conflict test); `--no-token` sends without
      a token (the 401 test).
WHY:  B5 and B7 must exercise the deployed API exactly as a caller would (brief §3.7 FR-1.1, §3.13 A1–A3),
      with the same request the 45 offline tests sent, so a difference can only come from Azure.
      The token comes from `az` (the Azure CLI is pre-authorised on the app, B3a); nothing is stored.

FLOW (real example, B5, 2026-12-09):
      P1-001 → {"submission_id":"SUB-P1-001","permit_type":"PT-1",…,"documents":[5 × {file_name, declared_type,
      content_base64}]} → POST https://func-intake-…/api/submissions (Bearer token) → 201 UC1-PT1-000001

TESTS: no automated test; it's a client for the live API. Its request matches tests/intake/test_intake.py's
       `payload()` (same fields, same files). Checked live in B5.
Usage: .venv/bin/python -m src.intake.send_packs P1-001 P2-001 [--change site_plan.pdf] [--no-token]
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "data" / "output" / "packs"
API_APP = json.loads((ROOT / "infra" / "entra" / "outputs-intake-api.json").read_text())
OUTPUTS = json.loads((ROOT / "infra" / "outputs-dev.json").read_text())


def url() -> str:
    return f"https://{OUTPUTS['intakeFunctionApp']['value']}.azurewebsites.net/api/submissions"


def token() -> str:
    return subprocess.run(["az", "account", "get-access-token", "--resource", API_APP["identifierUri"],
                           "--query", "accessToken", "-o", "tsv"], check=True, capture_output=True,
                          text=True).stdout.strip()


def request_for(pack_id: str, change: str | None = None, parent_case_id: str | None = None) -> dict:
    facts = json.loads((PACKS / pack_id / "facts.json").read_text())
    body = {k: v for k, v in facts["portal_payload"].items() if k not in ("contact_email", "documents")}
    docs = []
    for d in facts["portal_payload"]["documents"]:
        data = bytearray((PACKS / pack_id / d["filename"]).read_bytes())
        if d["filename"] == change:
            data[-2] ^= 1          # one byte near the end: still a PDF, different hash
        docs.append({"file_name": d["filename"], "declared_type": d["declared_type"],
                     "content_base64": base64.b64encode(bytes(data)).decode()})
    body["documents"] = docs
    if body.get("parent_case_id"):        # the generator's label (UC1-P2-029) → the real case ID (B7 maps it)
        body["parent_case_id"] = parent_case_id
    return body


def send(pack_id: str, change: str | None = None, with_token: bool = True, tok: str | None = None,
         parent_case_id: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if with_token:
        headers["Authorization"] = f"Bearer {tok or token()}"
    r = requests.post(url(), json=request_for(pack_id, change, parent_case_id), headers=headers, timeout=240)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("packs", nargs="+")
    p.add_argument("--change", help="flip one byte in this file before sending (409 test)")
    p.add_argument("--no-token", action="store_true", help="send without a token (401 test)")
    a = p.parse_args()
    tok = None if a.no_token else token()
    for pack in a.packs:
        status, res = send(pack, a.change, not a.no_token, tok)
        what = res.get("case_id") or res.get("code") or ""
        extra = " duplicate" if res.get("duplicate") else ""
        print(f"{pack}: {status} {what}{extra} {res.get('message', '')}".rstrip())


if __name__ == "__main__":
    main()
