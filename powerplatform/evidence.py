"""Save what lives only in the Power Platform tenant before the trials end (R-20): the Dataverse rows and the flow
run history, as JSON evidence in eval/results/ (D-112: the ledger's approval rows point at the Dataverse decisions).

WHAT: `python -m powerplatform.evidence dataverse | runs` (read-only; the admin's Azure CLI sign-in, `az login`).
        dataverse  every row of tm_permitcase, tm_reviewdecision, tm_reviewfeedback (with the display text of choice
                   columns) → eval/results/dataverse-<date>.json
        runs       every run still in the 28-day history of the three flows (Case ready, Review and approval, Send to
                   approval): start, end, status, and for a failed run the failed step and its error code
                   → eval/results/flow-runs-<date>.json
      Every value is cleaned before it is saved (`clean`): a sign-in name is cut at "@" (reviewer.air@… → reviewer.air,
      BF-H02: the tenant domain stays out of the repo) and a web address keeps only its path (the SharePoint and
      Dataverse host names are tenant-specific). OData bookkeeping (etags, "@odata." keys) is dropped.
WHY:  once the Microsoft 365 and Power Platform trials end, the cases' decisions, the officers' feedback and the flow
      runs that prove the walkthroughs (WF-001, ACC-001, DEMO-002) are gone with the environment. The ledger in SQL
      keeps a pointer to each decision; this keeps what it points to.
FLOW (real example, 2026-12-25): dataverse → 84 case rows, 10 decisions, 47 feedback rows; runs → Case ready
      (paged, one run every 5 minutes while it was on), Review and approval 24, Send to approval 11.
TESTS (tests/test_pp_evidence.py, offline): `clean` cuts sign-in names at "@" inside any text, keeps only the path
      of a web address, drops OData keys, keeps the display text of a choice column, and leaves other values alone;
      `run_summary` keeps the fields above and the failed step. The export itself is read-only and checked by its
      counts against the portal (06 Evaluation Log).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval/results"
TABLES = ("tm_permitcases", "tm_reviewdecisions", "tm_reviewfeedbacks")
FLOWS = {"Case ready": "559a9741-fef5-f111-a2d0-70a8a5681652",
         "Review and approval": "4439d32b-2ef6-f111-a2d0-70a8a5681652",
         "Send to approval": "7aa3fca3-5cf8-f111-a2d0-70a8a5681652"}
FLOW_API = "https://api.flow.microsoft.com/providers/Microsoft.ProcessSimple/environments"
DISPLAY = "@OData.Community.Display.V1.FormattedValue"

_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-]+)@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_URL = re.compile(r"https?://[^/\s\"']+(/[^\s\"']*)?")


def clean(value):
    """A value made safe for the repo: names cut at "@", web addresses reduced to their path, OData keys dropped."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k.endswith(DISPLAY):
                out[k[: -len(DISPLAY)] + "_display"] = clean(v)
            elif k.startswith("@odata") or "@odata." in k or "@Microsoft." in k:
                continue
            else:
                out[k] = clean(v)
        return out
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, str):
        value = _URL.sub(lambda m: m.group(1) or "/", value)
        return _EMAIL.sub(lambda m: m.group(1), value)
    return value


def run_summary(run: dict, failed_step: str | None = None) -> dict:
    p = run.get("properties", {})
    err = p.get("error") or {}
    return clean({"run": run.get("name"), "start": p.get("startTime"), "end": p.get("endTime"),
                  "status": p.get("status"), "trigger": (p.get("trigger") or {}).get("name"),
                  "error_code": err.get("code"), "failed_step": failed_step})


def _token(resource: str) -> str:
    return subprocess.run(["az", "account", "get-access-token", "--resource", resource, "--query", "accessToken",
                           "-o", "tsv"], capture_output=True, text=True, check=True).stdout.strip()


def _env_url() -> str:
    from dotenv import dotenv_values
    return dotenv_values(ROOT / ".env")["POWERPLATFORM_ENV_URL"].rstrip("/")


def dataverse() -> Path:
    import requests
    url = _env_url()
    h = {"Authorization": f"Bearer {_token(url)}", "Accept": "application/json",
         "Prefer": 'odata.include-annotations="OData.Community.Display.V1.FormattedValue",odata.maxpagesize=500'}
    out = {}
    for es in TABLES:
        rows, nxt = [], f"{url}/api/data/v9.2/{es}"
        while nxt:
            j = requests.get(nxt, headers=h, timeout=120).json()
            rows += j["value"]
            nxt = j.get("@odata.nextLink")
        out[es] = clean(rows)
        print(es, len(rows))
    path = RESULTS / f"dataverse-{date.today().isoformat()}.json"
    path.write_text(json.dumps({"date": date.today().isoformat(), "tables": out}, indent=1, default=str))
    return path


def runs() -> Path:
    import requests
    url = _env_url()
    h = {"Authorization": f"Bearer {_token('https://service.flow.microsoft.com/')}"}
    envs = requests.get(f"{FLOW_API}?api-version=2016-11-01", headers=h, timeout=60).json()["value"]
    env = next(e["name"] for e in envs
               if (e["properties"].get("linkedEnvironmentMetadata") or {}).get("instanceUrl", "").rstrip("/") == url)
    out = {}
    for flow, fid in FLOWS.items():
        rows, nxt = [], f"{FLOW_API}/{env}/flows/{fid}/runs?api-version=2016-11-01"
        while nxt:
            j = requests.get(nxt, headers=h, timeout=120).json()
            for r in j.get("value", []):
                step = None
                if r["properties"].get("status") == "Failed":
                    acts = requests.get(f"{FLOW_API}/{env}/flows/{fid}/runs/{r['name']}/actions?api-version=2016-11-01",
                                        headers=h, timeout=120).json().get("value", [])
                    step = next((a["name"] for a in acts if a.get("properties", {}).get("status") == "Failed"), None)
                rows.append(run_summary(r, step))
            nxt = j.get("nextLink")
        out[flow] = rows
        print(flow, len(rows), {s: sum(r["status"] == s for r in rows) for s in {r["status"] for r in rows}})
    path = RESULTS / f"flow-runs-{date.today().isoformat()}.json"
    path.write_text(json.dumps({"date": date.today().isoformat(), "flows": out}, indent=1, default=str))
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("dataverse", "runs"))
    a = ap.parse_args(argv)
    path = dataverse() if a.what == "dataverse" else runs()
    print(f"saved {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
