"""P10 acceptance walkthrough: fresh cases for the brief's §3.13 scenarios, and the read-back afterwards
(Phase 4 P10; handoff 2026-12-17-phase4-evaluation; script eval/test-pane/P10 Acceptance Walkthrough Script.md).

WHAT: `python -m eval.acceptance --plan | --prepare [--round 1] [--tag P10] [--scenarios A1,A2] | --check FILE`
        --plan     offline: the 7 submissions (A1 to A6 and A8, one fresh copy of each scenario's pack, each with its
                   own submission ID SUB-ACC<round>-A<n>, so intake makes a NEW case: duplicates are found by
                   submission ID), the pages, semantic queries and a cost estimate. Nothing is sent.
        --scenarios  only these scenarios (for the demo: a fresh A1 in a new round gives another A1 case).
        --prepare  one scenario at a time (this is acceptance, not load): POST the pack to the live intake API (as
                   the portal would), then run the hosted agent `uc1-agent` on the new case in its own session (A8 with
                   the document service switched off, the runner's fault switch), then the runner's label checks
                   (eval/agent_runs.py `score`), the ledger timings (eval/perf_report.py) and the cost. A1's "within
                   the target time" (§3.13) is judged on the brief's §3.12 targets: completeness within 90 s,
                   decision pack within 5 minutes.
        --check    free, after the user's walkthrough: per case, the run's status now and every human step in the
                   ledger (copilot.* and workflow.* rows: who, what, the reason given), read from Azure SQL. Sign-in
                   names are cut to the part before "@" (BF-H02: the tenant domain stays out of the repo).
      Results: eval/results/acceptance-<date>-<tag>.json (IDs, statuses, checks, times, costs; no document content).
WHY:  §3.13 lists 8 acceptance scenarios (A1 to A8) as Given / When / Then, and §3.12 asks for a scripted
      walkthrough. Every earlier run of A1 to A8 used the cases from the intake replay (IN-001) and older versions
      (agent v5, tools 0.12, copilot instructions 1.0.2). Fresh submissions show the whole chain as it is now:
      intake, agent v7, tools 0.13.2, copilot 1.0.3, approval flows, from "the pack is submitted" onwards.
      A7 needs no new case: reviewer.air asks for the fresh A2 case, which belongs to Groundwater.
Cost: at most about $1 for the 7 (54 pages read at D-132 prices, about $0.10 a run; A8 reads nothing); 5 semantic
      queries (one per complete pack). Leaves 7 extra cases in Azure named by their submission IDs (SUB-ACC…).
TESTS: tests/test_acceptance.py (offline): the 7 submissions cover A1 to A6 and A8 with each scenario's own pack,
      IDs unique and matching the intake contract's pattern; --scenarios keeps only the named ones (an unknown
      name is refused); a request keeps the pack's facts and changes only the
      submission ID; A1's target-time judgement (90 s and 300 s, a missing time is not met); the human-step
      filter keeps copilot and workflow rows only and cuts sign-in names at "@". The live run IS the evaluation,
      logged in docs/logs/06 Evaluation Log.md (ACC-001).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
SCENARIOS = ("A1", "A2", "A3", "A4", "A5", "A6", "A8")     # A7 is the copilot access check on the A2 case
TARGETS_S = {"completeness_s": 90, "total_s": 300}         # brief §3.12, for A1's "within the target time"
SUBMISSION_ID = re.compile(r"^SUB-[A-Z0-9-]{3,30}$")       # the intake contract (src/intake)


def submissions(round_: int = 1, only: tuple[str, ...] | None = None) -> list[dict]:
    from eval.agent_runs import trajectories
    unknown = set(only or ()) - set(SCENARIOS)
    if unknown:
        raise ValueError(f"unknown scenarios: {sorted(unknown)}")
    t = trajectories()
    return [{"scenario": s, "pack": t[s]["pack_id"], "submission_id": f"SUB-ACC{round_}-{s}"}
            for s in SCENARIOS if only is None or s in only]


def request(item: dict) -> dict:
    """The pack's own intake request (send_packs.request_for), with the walkthrough's submission ID."""
    from src.intake.send_packs import request_for
    body = request_for(item["pack"])
    body["submission_id"] = item["submission_id"]
    return body


def within_target(timings: dict | None) -> dict:
    """A1's "within the target time": each §3.12 target met; a missing time is not met."""
    t = timings or {}
    met = {k: (t.get(k) is not None and t[k] <= limit) for k, limit in TARGETS_S.items()}
    return {"met": all(met.values()), **{k: {"s": t.get(k), "limit_s": TARGETS_S[k], "ok": ok} for k, ok in met.items()}}


def human_steps(rows: list[dict]) -> list[dict]:
    """The ledger rows people caused (the copilot and the approval flows), names cut at "@"."""
    keep = [r for r in rows if str(r["step_name"]).startswith(("copilot.", "workflow.decision", "workflow.review"))]
    return [{"seq": r["step_seq"], "step": r["step_name"], "who": str(r.get("actor_id") or "").split("@")[0],
             "action": r.get("human_action"), "reason": r.get("human_reason"), "at": str(r["occurred_at"])}
            for r in keep]


def prepare(round_: int, tag: str, only: tuple[str, ...] | None = None) -> Path:
    import requests

    from eval.agent_runs import run_one
    from eval.perf_report import read_run, run_timings
    from src.agents.azure import sql_connect
    from src.intake.send_packs import token, url
    tok, done = token(), []
    for item in submissions(round_, only):
        out = dict(item)
        r = requests.post(url(), json=request(item), timeout=300,
                          headers={"Authorization": f"Bearer {tok}"})
        res = r.json() if r.headers.get("Content-Type", "").startswith("application/json") else {}
        out.update(intake_status=r.status_code, case_id=res.get("case_id"), duplicate=res.get("duplicate"))
        print(f"{item['scenario']} intake {r.status_code} {out['case_id']}", flush=True)
        if r.status_code != 201 or not out["case_id"]:
            done.append(out)
            continue
        try:
            run = asyncio.run(run_one(item["scenario"], "hosted", None, case_id=out["case_id"],
                                      session_id=f"acc-{uuid.uuid4().hex[:20]}"))
            out.update({k: run[k] for k in ("run_id", "status", "passed", "checks", "cost")})
            started, rows, pages = read_run(sql_connect()().cursor(), run["run_id"])
            out["timings"] = {k: v for k, v in run_timings(started, rows, pages).items()
                              if k in ("completeness_s", "total_s", "pages", "steps_s")}
            if item["scenario"] == "A1":
                out["within_target"] = within_target(out["timings"])
        except (Exception, SystemExit) as e:              # recorded, and the next scenario still runs
            out.update(passed=False, error=f"{type(e).__name__}: {e}"[:400])
        bad = [k for k, c in out.get("checks", {}).items() if not c["ok"]]
        print(f"   {out.get('status')} {'PASS' if out.get('passed') else 'FAIL ' + (', '.join(bad) or out.get('error', ''))}"
              f"  {out.get('timings', {}).get('total_s')} s  ${out.get('cost', {}).get('list_price_usd', 0):.4f}", flush=True)
        done.append(out)
    path = RESULTS / f"acceptance-{date.today().isoformat()}-{tag}.json"
    n = 2
    while path.exists():
        path = RESULTS / f"acceptance-{date.today().isoformat()}-{tag}-{n}.json"
        n += 1
    path.write_text(json.dumps({"part": tag, "date": date.today().isoformat(), "round": round_, "cases": done},
                               indent=1, default=str))
    return path


def check(path: Path) -> dict:
    """After the walkthrough: each case's run status now and its human steps (free, Azure SQL)."""
    from eval.case_trail import read_trail
    from src.agents.azure import sql_connect
    report = json.loads(path.read_text())
    conn = sql_connect()()
    cur = conn.cursor()
    for c in report["cases"]:
        if not c.get("case_id"):
            continue
        row = cur.execute("SELECT TOP 1 status FROM work.case_runs WHERE case_id = ? ORDER BY started_at DESC",
                          c["case_id"]).fetchone()
        c["after"] = {"run_status": row[0] if row else None, "human_steps": human_steps(read_trail(conn, c["case_id"]))}
    report["checked"] = date.today().isoformat()
    path.write_text(json.dumps(report, indent=1, default=str))
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", action="store_true")
    g.add_argument("--prepare", action="store_true")
    g.add_argument("--check", metavar="FILE")
    ap.add_argument("--round", type=int, default=1, help="part of the submission IDs: a new round makes new cases")
    ap.add_argument("--tag", default="P10")
    ap.add_argument("--scenarios", help="comma-separated subset, e.g. A1,A2,A6 (default: all 7)")
    a = ap.parse_args(argv)
    if a.check:
        for c in check(Path(a.check))["cases"]:
            print(c["scenario"], c.get("case_id"), (c.get("after") or {}).get("run_status"))
            for h in (c.get("after") or {}).get("human_steps", []):
                print("   ", h["seq"], h["step"], h["who"], h["action"] or "", (h["reason"] or "")[:80])
        return 0
    only = tuple(x.strip() for x in a.scenarios.split(",")) if a.scenarios else None
    items = submissions(a.round, only)
    if a.plan:
        from eval.agent_runs import plan
        p = plan([i["scenario"] for i in items])
        for i in items:
            print(i["submission_id"], i["scenario"], i["pack"])
        print(json.dumps(p))
        print("at most about $1 (about $0.10 a run; A8 reads nothing)")
        return 0
    path = prepare(a.round, a.tag, only)
    print(f"saved {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
