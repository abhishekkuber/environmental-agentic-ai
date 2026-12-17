"""P8c load test: 20 applications at once, end to end (Phase 4 P8c; brief §3.12 "20 concurrent applications
without errors"; handoff 2026-12-17-phase4-evaluation, option A).

WHAT: `python -m eval.load_test --plan | --run [--copies 4] [--round 1] [--tag P8c]`
        --plan  offline: the 20 submissions (4 copies of each 30-page performance pack PF-001 to PF-005, each
                with its own submission ID SUB-LT<round>-PF-00n-0k, so intake makes a NEW case for each: duplicates
                are found by submission ID) and what they would use. Nothing is sent.
        --run   20 workers, released together by a barrier. Each one, at the same moment as the others:
                  1. POSTs its pack to the live intake API (as the portal would; src/intake/send_packs.py);
                  2. as soon as intake answers 201, starts the hosted agent `uc1-agent` on the new case, in a
                     session of its own (`agent_session_id`): hosted agents "scale per session", one sandbox each.
                Then, for every run: the label checks (eval/agent_runs.py `score`, the pack's trajectory from
                `pack_trajectory`), the ledger timings (eval/perf_report.py `run_timings`), the cost
                (eval/cost_model.py), and every tool call that failed or was retried. Across the batch: how many
                runs were really in flight at once (`max_overlap`), the time from submission to decision pack,
                throughput, and the P8b no-load baseline for comparison.
      Results: eval/results/load-test-<date>-<tag>.json (IDs, statuses, times, costs; no document content).
WHY:  the brief asks to "demonstrate 20 concurrent applications without errors" and document the path to 10× that
      load, with a load-test report (§3.12). P8b (PERF-002) gave the no-load times of the same packs; this run shows
      what 20 at once does to them, and which service gives way first. It leaves 20 extra cases in Azure, named
      by their submission IDs (SUB-LT…), so they're easy to tell apart from the test packs' own cases.
Cost: about $0.31 a run (D-132 prices), about $6.20 for 20; 20 semantic queries; hosted sandboxes for a few
      minutes (not in the price book; see the cost model's "not included").
TESTS: tests/test_load_test.py (offline): the 20 submission IDs are unique and match the intake contract's
      pattern, 4 per pack; a request keeps the pack's facts and changes only the submission ID; `max_overlap`
      counts runs in flight at once (touching ends don't overlap); `summarise` counts a run whose only
      failed check is the tool route (a retried call) as a correct outcome, not an error, and finds the slowest run. The live run IS the evaluation, logged in docs/logs/06 Evaluation Log.md (LOAD-001).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"


def submissions(copies: int = 4, round_: int = 1) -> list[dict]:
    """The batch: `copies` of each performance pack, each with its own submission ID."""
    from eval.agent_runs import PERF_PACKS
    return [{"pack": p, "copy": k, "submission_id": f"SUB-LT{round_}-{p}-{k:02d}"}
            for k in range(1, copies + 1) for p in PERF_PACKS]


def request(item: dict) -> dict:
    """The pack's own intake request (send_packs.request_for), with the load test's submission ID."""
    from src.intake.send_packs import request_for
    body = request_for(item["pack"])
    body["submission_id"] = item["submission_id"]
    return body


def max_overlap(intervals: list[tuple[float, float]]) -> int:
    """The most intervals open at the same moment (an end and a start at the same instant don't overlap)."""
    events = sorted([(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals], key=lambda x: (x[0], x[1]))
    now = best = 0
    for _, d in events:
        now += d
        best = max(best, now)
    return best


def _now() -> float:
    return time.time()


def worker(item: dict, barrier: threading.Barrier, intake_token: str, agent_token: str) -> dict:
    """One application, end to end. Never raises: every failure is recorded on the item."""
    import requests

    from eval.agent_runs import invoke_hosted
    from src.intake.send_packs import url
    out = dict(item)
    body = json.dumps(request(item))                     # built before the barrier: reading PDFs isn't load
    barrier.wait()
    out["t_submit"] = _now()
    try:
        r = requests.post(url(), data=body, timeout=300, headers={"Content-Type": "application/json",
                                                                  "Authorization": f"Bearer {intake_token}"})
        out["t_intake_done"] = _now()
        out["intake_status"] = r.status_code
        res = r.json() if r.headers.get("Content-Type", "").startswith("application/json") else {}
        out["case_id"], out["intake_code"] = res.get("case_id"), res.get("code")
        out["duplicate"] = res.get("duplicate")
    except Exception as e:                                # noqa: BLE001 (recorded, not hidden)
        out["t_intake_done"], out["intake_status"], out["intake_code"] = _now(), None, f"{type(e).__name__}"
        return out
    if out["intake_status"] != 201 or not out["case_id"]:
        return out
    out["session_requested"] = f"lt-{uuid.uuid4().hex[:20]}"
    out["t_agent_start"] = _now()
    try:
        s = invoke_hosted(out["case_id"], {}, session_id=out["session_requested"], token=agent_token)
        out.update(agent_http=200, run_id=str(s.run_id), status=s.status, work_queue_reason=s.work_queue_reason,
                   session=s.session, outcome=s.outcome)
    except BaseException as e:                            # SystemExit from a non-200 answer, timeouts, …
        out.update(agent_http=None, agent_error=f"{type(e).__name__}: {e}"[:400])
    out["t_agent_done"] = _now()
    return out


def score_run(item: dict, cur) -> dict:
    """Label checks, ledger timings and cost for one finished run (read back from Azure SQL)."""
    from types import SimpleNamespace

    from eval import cost_model, prices
    from eval.agent_runs import label, pack_trajectory, read_back, score
    from eval.perf_report import read_run, run_timings
    findings, citations, trail = read_back(item["run_id"], item["case_id"])
    out = SimpleNamespace(status=item["status"], work_queue_reason=item["work_queue_reason"], outcome=item["outcome"])
    checks = score(pack_trajectory(item["pack"]), label(item["pack"]), out, findings, citations, trail)
    started, rows, pages = read_run(cur, item["run_id"])
    errors = [{"step": r["step_name"], "error": json.loads(r.get("output_ref") or "{}").get("error")}
              for r in trail if str(r["step_name"]).endswith(".finished")
              and "error" in json.loads(r.get("output_ref") or "{}")]
    return {"passed": all(c["ok"] for c in checks.values()), "failed_checks": [k for k, c in checks.items() if not c["ok"]],
            "run_started_at": str(started), "timings": run_timings(started, rows, pages),
            "cost": cost_model.run_cost(cost_model.facts_from_azure(item["run_id"]), prices.load()),
            "tool_errors": errors}


def summarise(items: list[dict]) -> dict:
    """Across the batch: errors, times, in-flight overlap, throughput. Can be rerun on a saved file
    (`--summarise <file>`), as it was for LOAD-001 when the first summary counted retried runs as failed."""
    from eval.perf_report import stats
    # outcome correct: every label check passed except, at most, the tool route (a retried call adds a call, so
    # a run that recovered from a timeout fails `tools` but its decision pack is right); the retries are counted
    # apart in tool_errors
    correct = [i for i in items if i.get("run_id") and set(i.get("failed_checks") or []) <= {"tools"}
               and "failed_checks" in i]
    ok = [i for i in items if i.get("passed")]
    errors = [{k: i.get(k) for k in ("submission_id", "intake_status", "intake_code", "agent_error", "status",
                                     "work_queue_reason", "failed_checks")}
              for i in items if i not in correct]
    t0 = min(i["t_submit"] for i in items)
    ran = [i for i in items if i.get("t_agent_done")]
    e2e = [i["t_agent_done"] - i["t_submit"] for i in ran]
    wall = max(i.get("t_agent_done") or i["t_intake_done"] for i in items) - t0
    return {
        "applications": len(items), "outcome_correct": len(correct), "passed_every_check": len(ok),
        "errors": errors, "only_tool_route_differs": sum(1 for i in correct if i not in ok),
        "tool_errors": sum(len(i.get("tool_errors", [])) for i in items),
        "intake_s": stats([i["t_intake_done"] - i["t_submit"] for i in items]),
        "agent_call_s": stats([i["t_agent_done"] - i["t_agent_start"] for i in ran]),
        "completeness_s": stats([i["timings"]["completeness_s"] for i in items if i.get("timings")]),
        "run_total_s": stats([i["timings"]["total_s"] for i in items if i.get("timings")]),
        "submit_to_pack_s": stats(e2e),
        "in_flight_max": max_overlap([(i["t_agent_start"], i["t_agent_done"]) for i in ran]) if ran else 0,
        "distinct_sessions": len({i.get("session") for i in ran if i.get("session")}),
        "wall_clock_s": round(wall, 1),
        "throughput_per_min": round(len(correct) / wall * 60, 2) if wall else None,
        "cost_usd": stats([i["cost"]["list_price_usd"] for i in items if i.get("cost")]),
        "cost_total_usd": round(sum(i["cost"]["list_price_usd"] for i in items if i.get("cost")), 4),
        "reader_retries": sum(i["cost"].get("components", {}).get("reader_retries", {}).get("calls", 0) or 0
                              for i in items if i.get("cost")),
    }


def baseline() -> dict | None:
    """P8b's no-load times for the same packs (PERF-002), to compare with."""
    f = RESULTS / "perf-report-2026-12-17-P8b.json"
    if not f.exists():
        return None
    g = json.loads(f.read_text())["groups"]["30 pages"]
    return {"source": f.name, "runs": g["runs"], "completeness_s": g["completeness_s"], "total_s": g["total_s"],
            "cost_usd": g["cost_usd"]}


def run(copies: int, round_: int, tag: str) -> Path:
    from azure.identity import AzureCliCredential

    from src.agents.azure import sql_connect
    from src.intake.send_packs import token
    items = submissions(copies, round_)
    intake_token = token()
    agent_token = AzureCliCredential().get_token("https://ai.azure.com/.default").token
    barrier = threading.Barrier(len(items))
    started = datetime.now(timezone.utc).isoformat()
    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        done = list(pool.map(lambda it: worker(it, barrier, intake_token, agent_token), items))
    print(f"all {len(done)} back; reading the runs from Azure SQL")
    cur = sql_connect()().cursor()
    for i in done:
        if i.get("run_id"):
            try:
                i.update(score_run(i, cur))
            except Exception as e:                        # noqa: BLE001
                i["score_error"] = f"{type(e).__name__}: {e}"[:300]
        i.pop("outcome", None)
    report = {"part": tag, "date": date.today().isoformat(), "started_utc": started, "copies": copies,
              "round": round_, "summary": summarise(done), "baseline_no_load": baseline(), "runs": done}
    path = RESULTS / f"load-test-{date.today().isoformat()}-{tag}.json"
    n = 2
    while path.exists():
        path = RESULTS / f"load-test-{date.today().isoformat()}-{tag}-{n}.json"
        n += 1
    path.write_text(json.dumps(report, indent=1, default=str))
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan", action="store_true")
    g.add_argument("--run", action="store_true")
    g.add_argument("--summarise", metavar="FILE", help="recompute the summary of a saved load-test file (no Azure calls)")
    ap.add_argument("--copies", type=int, default=4, help="copies of each of the 5 packs (4 → 20 applications)")
    ap.add_argument("--round", type=int, default=1, help="part of the submission IDs: a new round makes new cases")
    ap.add_argument("--tag", default="P8c")
    a = ap.parse_args(argv)
    if a.summarise:
        f = Path(a.summarise)
        report = json.loads(f.read_text())
        report["summary"] = summarise(report["runs"])
        f.write_text(json.dumps(report, indent=1, default=str))
        print(json.dumps({k: v for k, v in report["summary"].items() if k != "errors"}, indent=1))
        return 0
    items = submissions(a.copies, a.round)
    if a.plan:
        for i in items:
            print(i["submission_id"], i["pack"])
        print(f"{len(items)} applications, {len(items) * 30} pages, about {len(items)} semantic queries, "
              f"about ${0.31 * len(items):.2f}")
        return 0
    path = run(a.copies, a.round, a.tag)
    s = json.loads(path.read_text())["summary"]
    print(json.dumps(s, indent=1))
    print(f"saved {path.relative_to(ROOT)}")
    return 0 if s["outcome_correct"] == s["applications"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
