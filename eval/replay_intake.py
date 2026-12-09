"""IN-001: replay all 105 generated packs through the live intake API and check what Azure stored (Part B, B7).

WHAT: --plan    offline: the send order and the request for every pack (nothing is sent).
      --send    pass 1: every pack, parents before resubmissions, each resubmission's parent label
                (UC1-P2-029) mapped to the real case ID its parent got. Pass 2: everything again → expect only
                200 duplicates. Saves the map pack → case to eval/results/intake-replay-<date>.json.
      --verify  reads Azure back: each row equals its facts.json (permit type, department, applicant, site,
                application date, language, parent); one `intake.received` audit row per case; every stored file's
                SHA-256 equals the pack's; no case folder without a row ("orphans"); case numbers without gaps.
WHY:  the brief's acceptance scenarios (§3.13 A1–A3) and every later Part need real cases made by the real path
      (FR-1.1, D-059). The 45 offline tests replayed the same packs against fakes; this run proves Azure stores
      exactly the same thing, at volume. Pass 2 proves resending is safe (idempotent).
      Expected totals: P1-001 and P2-001 already exist from B5 (pass 1 gives 200 duplicate for them), so
      103 new cases; P1-002 also has a drop-folder case from B6 (different submission, so not a duplicate).

FLOW: P1-001 → 200 duplicate UC1-PT1-000001 · P1-002 → 201 UC1-PT1-000003 · … · RS-005 (parent label
      UC1-P2-029 → map → UC1-PT2-0000xx) → 201 · pass 2: 105 × 200 duplicate · verify: 105/105 rows, files, audit.

TESTS: no automated test; it is the evaluation. Its request builder is send_packs.request_for (same request as
       the offline tests' payload()). Results go to 06 Evaluation Log as IN-001.
Usage: .venv/bin/python -m eval.replay_intake --plan | --send | --verify
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import date
from pathlib import Path

from src.intake.send_packs import PACKS, request_for, send, token

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval" / "results" / f"intake-replay-{date.today().isoformat()}.json"
FACTS = {p.name: json.loads((p / "facts.json").read_text()) for p in sorted(PACKS.iterdir()) if (p / "facts.json").exists()}


def order() -> list[str]:
    parent = lambda k: FACTS[k]["portal_payload"]["parent_case_id"]   # noqa: E731
    return sorted(FACTS, key=lambda k: (bool(parent(k)), k))


def label_to_pack(label: str) -> str:
    return label.removeprefix("UC1-")           # UC1-P2-029 → P2-029


def plan() -> None:
    seq = order()
    for k in seq:
        req = request_for(k, parent_case_id="(mapped at send time)")
        print(k, req["permit_type"], len(req["documents"]), "files", "parent=" + label_to_pack(FACTS[k]["portal_payload"]["parent_case_id"])
              if FACTS[k]["portal_payload"]["parent_case_id"] else "")
    print(f"{len(seq)} packs; {sum(1 for k in seq if FACTS[k]['portal_payload']['parent_case_id'])} resubmissions last")


def send_all() -> None:
    cases, results = {}, {"pass1": {}, "pass2": {}}
    tok, t0 = token(), time.time()
    for pas in ("pass1", "pass2"):
        for i, k in enumerate(order()):
            if i % 40 == 0:
                tok = token()                    # tokens last about an hour; refresh now and then
            parent_label = FACTS[k]["portal_payload"]["parent_case_id"]
            parent = cases.get(label_to_pack(parent_label)) if parent_label else None
            for attempt in range(5):             # 503 = retryable (e.g. the serverless DB waking, ~1 min): wait, resend
                status, res = send(k, tok=tok, parent_case_id=parent)
                if status != 503:
                    break
                print(f"{pas} {k}: 503 {res.get('code')}, retry {attempt + 1} in 20 s", flush=True)
                time.sleep(20)
            results[pas][k] = {"status": status, "case_id": res.get("case_id"), "duplicate": res.get("duplicate"),
                               "code": res.get("code")}
            if res.get("case_id"):
                cases[k] = res["case_id"]
            print(f"{pas} {k}: {status} {res.get('case_id') or res.get('code')}{' dup' if res.get('duplicate') else ''}",
                  flush=True)
    summary = {p: {str(s): sum(1 for r in results[p].values() if r["status"] == s)
                   for s in sorted({r["status"] for r in results[p].values()})} for p in results}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"run": "IN-001", "date": date.today().isoformat(), "seconds": round(time.time() - t0),
                               "summary": summary, "cases": cases, "results": results}, indent=1))
    print("summary", summary, "→", OUT)


def verify() -> None:
    sys.path.insert(0, str(ROOT / "data" / "loaders"))
    from load_sql_azure import connect                                           # admin's Entra token
    from src.common.graph_client import Graph
    run = json.loads(OUT.read_text())
    cases = run["cases"]
    outputs = json.loads((ROOT / "infra" / "outputs-dev.json").read_text())
    server = next(v["value"] for v in outputs.values() if "database.windows.net" in str(v["value"]))
    db = connect(server, "sqldb-permits-dev")
    rows = {r[0]: r for r in db.execute(
        "SELECT case_id, submission_id, permit_type, department, applicant_id, site_id, application_date, "
        "RTRIM(language), parent_case_id, channel FROM work.submissions")}
    audit = {}
    for cid, n in db.execute("SELECT case_id, COUNT(*) FROM audit.agent_steps WHERE step_name='intake.received' "
                             "GROUP BY case_id"):
        audit[cid] = n
    problems, checked_files = [], 0
    for k, cid in cases.items():
        p, r = FACTS[k]["portal_payload"], rows.get(cid)
        if r is None:
            problems.append(f"{k}: no row for {cid}")
            continue
        parent = cases.get(label_to_pack(p["parent_case_id"])) if p["parent_case_id"] else None
        want = (p["submission_id"], p["permit_type"], FACTS[k]["department"], p["applicant_id"], p["site_id"],
                p["application_date"], p["language"], parent)
        got = (r[1], r[2].strip(), r[3], r[4], r[5], r[6].isoformat(), r[7], r[8])
        if want != got:
            problems.append(f"{k}: row differs {want} vs {got}")
        if audit.get(cid) != 1:
            problems.append(f"{k}: {audit.get(cid, 0)} audit rows")
    g = Graph(["Sites.Selected"])
    drive = {d["name"]: d["id"] for d in g.request("GET", f"/sites/{g.site_id()}/drives")["value"]}["Applications"]
    folders = set()
    for dept in ("air_industrial", "groundwater"):
        for it in g.request("GET", f"/drives/{drive}/root:/{dept}:/children", params={"$top": "999"})["value"]:
            if it["name"].startswith("UC1-"):
                folders.add(it["name"])
    for k, cid in cases.items():
        dept = FACTS[k]["department"]
        for d in FACTS[k]["portal_payload"]["documents"]:
            r = g.request("GET", f"/drives/{drive}/root:/{dept}/{cid}/{d['filename']}:/content", raw=True)
            data = r.content if hasattr(r, "content") else r
            checked_files += 1
            if hashlib.sha256(data).digest() != hashlib.sha256((PACKS / k / d["filename"]).read_bytes()).digest():
                problems.append(f"{k}: {d['filename']} differs")
    orphans = sorted(folders - set(rows))
    nums = {pt: sorted(int(c.rsplit("-", 1)[1]) for c in rows if c.startswith(f"UC1-{pt}-")) for pt in ("PT1", "PT2")}
    gaps = {pt: [n for n in range(1, (max(v) if v else 0) + 1) if n not in v] for pt, v in nums.items()}
    report = {"cases_checked": len(cases), "rows_in_sql": len(rows), "files_checked": checked_files,
              "orphan_folders": orphans, "number_gaps": gaps, "problems": problems}
    run["verify"] = report
    OUT.write_text(json.dumps(run, indent=1))
    print(json.dumps({k: v for k, v in report.items() if k != "problems"}), f"problems={len(problems)}")
    for p in problems[:20]:
        print("  ", p)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    m = a.add_mutually_exclusive_group(required=True)
    m.add_argument("--plan", action="store_true")
    m.add_argument("--send", action="store_true")
    m.add_argument("--verify", action="store_true")
    args = a.parse_args()
    plan() if args.plan else send_all() if args.send else verify()
