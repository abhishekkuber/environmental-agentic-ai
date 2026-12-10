"""Smoke test TS-001: every tool, deployed in Azure, answers for one real case (Part D, D1e; A6).

WHAT: calls all 8 tool routes on `func-tools` for case UC1-PT1-000013 with the builder's token, and two
      refused calls (no token, a fake token). Writes eval/results/tools-smoke-<date>.json: per call the HTTP
      status, time, and a short summary of the answer (keys and counts, never document text).
WHY:  the agents (Part D, D3–D5) call these tools over HTTP. Before that, each data path must work from Azure
      with the tools' own identities: SQL (case, registry, config), SharePoint (documents), AI Search (rules,
      precedents), Foundry (embeddings), Document Intelligence and Content Safety (extract_document)
      (brief §2.3, §3.10; D-054, D-055). The refused calls prove the door is shut to callers without a token.
      Which identity does what:
        - the builder's token is for the tools' APP REGISTRATION (app-permits-tools-api-dev) and carries
          Tools.Invoke: inbound, "may call the tools"; from D5 the hosted agents' identities hold the same role;
        - inside, the tools call SQL, SharePoint, Search, Foundry and Document Intelligence as the MANAGED
          IDENTITY id-func-tools-dev: outbound, "who the tools are"; this script never sees it;
        - func-tools is the FUNCTION APP: just where the code runs.
TESTS: no automated test (it calls Azure). Live check: TS-001 (06 Evaluation Log): 8 × 200, no token 401,
      fake token 401.

Usage: python -m eval.tools_smoke [--case UC1-PT1-000013]
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
import uuid
from datetime import date
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
API_APP = json.loads((ROOT / "infra" / "entra" / "outputs-tools-api.json").read_text())
OUTPUTS = json.loads((ROOT / "infra" / "outputs-dev.json").read_text())
RESULTS = ROOT / "eval" / "results"


def base_url() -> str:
    return f"https://{OUTPUTS['toolsFunctionApp']['value']}.azurewebsites.net/api"


def token() -> str:
    return subprocess.run(["az", "account", "get-access-token", "--resource", API_APP["identifierUri"],
                           "--query", "accessToken", "-o", "tsv"], check=True, capture_output=True,
                          text=True).stdout.strip()


def summary(body: dict) -> dict:
    """Keys with counts or short scalars; no document text (untrusted_text is reduced to its length)."""
    out = {}
    for k, v in body.items():
        if k == "untrusted_text":
            out[k] = f"<{len(v)} chars>"
        elif isinstance(v, list):
            out[k] = f"list[{len(v)}]"
        elif isinstance(v, dict):
            out[k] = sorted(v)
        else:
            out[k] = v if not isinstance(v, str) or len(v) <= 80 else v[:80] + "…"
    return out


def calls(case_id: str) -> list[tuple[str, dict]]:
    cc = {"case_id": case_id, "run_id": str(uuid.uuid4()), "step_id": "smoke"}
    return [
        ("get_case_context", {"call_context": cc}),
        ("list_case_documents", {"call_context": cc}),
        ("get_applicant_history", {"call_context": cc}),
        ("search_rules", {"call_context": cc, "query": "stack emission limits for concrete batching", "top": 3}),
        ("find_precedents", {"call_context": cc, "activity": "concrete batching plant", "top": 3}),
        ("buffer_check", {"call_context": cc, "latitude": 25.038055, "longitude": 54.787638}),
        ("check_completeness", {"call_context": cc, "documents": [{"doc_type": "C1", "fields": {}}]}),
        ("extract_document", {"call_context": cc, "file_name": "trade_licence.pdf"}),
    ]


def post(name: str, body: dict, auth: str | None) -> dict:
    headers = {"Authorization": f"Bearer {auth}"} if auth else {}
    started = time.perf_counter()
    r = requests.post(f"{base_url()}/tools/{name}", json=body, headers=headers, timeout=180)
    row = {"tool": name, "status": r.status_code, "seconds": round(time.perf_counter() - started, 2)}
    try:
        data = r.json()
        row["answer"] = summary(data) if r.ok else {"code": data.get("code"), "message": data.get("message")}
    except ValueError:
        row["answer"] = None
    return row


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--case", default="UC1-PT1-000013")
    a = ap.parse_args()
    tok = token()
    rows = [post(n, b, tok) for n, b in calls(a.case)]
    first = calls(a.case)[0]
    refused = [dict(post(*first, None), probe="no token"),
               dict(post(*first, "abc.def.ghi"), probe="fake token")]
    ok = all(r["status"] == 200 for r in rows) and all(r["status"] == 401 for r in refused)
    result = {"id": "TS-001", "date": date.today().isoformat(), "case_id": a.case, "caller": "builder",
              "function_app": OUTPUTS["toolsFunctionApp"]["value"], "calls": rows, "refused": refused, "passed": ok}
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"tools-smoke-{result['date']}.json"
    out.write_text(json.dumps(result, indent=2) + "\n")
    for r in rows + refused:
        print(f"{r.get('probe', r['tool']):22} {r['status']}  {r['seconds']}s")
    print(f"passed={ok}  wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
