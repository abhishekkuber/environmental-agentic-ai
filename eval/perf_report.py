"""Performance report from the runs already made (Phase 4 P8a; brief §3.12 performance and cost; D-099).

WHAT: `python -m eval.perf_report [--tag P8a]` takes every HOSTED run listed in eval/results/agent-runs-hosted-*.json
      and consistency-hosted-*.json, reads each run's ledger rows (audit.agent_steps), its start time (work.case_runs)
      and its documents' page counts (work.documents) from Azure SQL (read only, the builder's sign-in), and reports:
        per run     completeness time = run start → `intake.check_completeness.finished` (the brief's "completeness
                    pass"); total time = run start → `workflow.run_ended` (the full decision pack); time spent in
                    each step (intake, records, compliance, risk, drafting: first to last ledger row of the step);
                    every tool call's latency; reading seconds per page; model calls with latency and tokens; cost
                    (eval/cost_model.py's own reader `facts_from_azure`, today's price book; BF-V25)
        per batch   by pack size (30 pages = the brief's performance packs; up to 15 = ordinary packs): count,
                    mean, p50, p95, max of completeness and total time; tool and model latency; tokens; cost; and
                    the 30-page targets: completeness p95 ≤ 90 s, total ≤ 300 s
      Runs that ended in failed_to_queue, or ran with a test fault (A8), are listed but left out of the time
      figures: their times measure a failure path, not processing. A run with no completeness check (none in the
      hosted runs so far) has completeness None and is left out of that figure only.
      Output eval/results/perf-report-<date>[-tag].json and a printed summary. Codes, timings, counts, run IDs; no
      document content.
WHY:  the brief asks for latency, throughput and cost per application against its targets (§3.12), and the load test
      (P8c) needs a no-load baseline to compare with. The ledger already times every step, so this costs nothing.
      Percentiles are nearest-rank, as in eval/cost_model.py; with few runs, p95 is close to the maximum.
TESTS: tests/test_perf_report.py (offline): today's hosted A1 run (b43db858…, real ledger timestamps) gives
      completeness 38.2 s and total 66.1 s, 5 reader calls taking 28.4 s over 9 pages, 6 model calls, intake as the
      longest step; nearest-rank percentiles; a run without a completeness check gives None; aggregate puts 30-page
      runs in their own group, flags a 30-page completeness p95 over 90 s, and leaves failed and fault runs out of
      the time figures while listing them.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import statistics
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
STEPS = ("intake", "records", "compliance", "risk", "drafting")
FAULT_SCENARIOS = {"A8"}                       # runs with a test fault injected on purpose (dependency failure)
EXCLUDED_STATUS = {"failed_to_queue"}
COMPLETENESS_TARGET_S, TOTAL_TARGET_S, BIG_PACK_PAGES = 90, 300, 25


def stats(xs: list[float]) -> dict:
    """Count, mean, p50, p95 (nearest rank), max; empty → count 0."""
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return {"n": 0}
    p95 = xs[min(len(xs) - 1, math.ceil(0.95 * len(xs)) - 1)]
    return {"n": len(xs), "mean": round(statistics.mean(xs), 2), "p50": round(statistics.median(xs), 2),
            "p95": round(p95, 2), "max": round(xs[-1], 2)}


def _t(v) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def _tool(row) -> str | None:
    tc = row.get("tool_calls")
    if not tc:
        return None
    try:
        return json.loads(tc).get("name")
    except (TypeError, ValueError):
        return None


def run_timings(started_at, rows: list[dict], pages: int) -> dict:
    """One run's times from its ledger rows (dicts with step_name, occurred_at, latency_ms, model_deployment,
    tokens_in, tokens_out, tool_calls), in ledger order. Copilot rows (copilot.*) are ignored."""
    start = _t(started_at)
    rows = [r for r in rows if not str(r["step_name"]).startswith("copilot.")]
    sec = lambda r: round((_t(r["occurred_at"]) - start).total_seconds(), 3)
    done = next((r for r in rows if r["step_name"] == "intake.check_completeness.finished"), None)
    end = next((r for r in rows if r["step_name"] == "workflow.run_ended"), rows[-1] if rows else None)
    steps = {}
    for s in STEPS:
        mine = [r for r in rows if str(r["step_name"]).startswith(s + ".")]
        if mine:
            steps[s] = round((_t(mine[-1]["occurred_at"]) - _t(mine[0]["occurred_at"])).total_seconds(), 3)
    tools = [(str(r["step_name"]).split(".")[1], r["latency_ms"]) for r in rows
             if str(r["step_name"]).endswith(".finished") and r.get("latency_ms") is not None]
    models = [{"deployment": r.get("model_deployment"), "latency_ms": r.get("latency_ms"),
               "tokens_in": r.get("tokens_in") or 0, "tokens_out": r.get("tokens_out") or 0}
              for r in rows if str(r["step_name"]).endswith(".model_call")]
    read_ms = sum(ms for t, ms in tools if t == "extract_document")
    started = sum(1 for r in rows if r["step_name"] == "intake.extract_document.started")
    return {"completeness_s": sec(done) if done else None, "total_s": sec(end) if end else None, "steps_s": steps,
            "tools": tools, "models": models, "pages": pages, "reader_calls": started,
            "read_s": round(read_ms / 1000, 3), "read_s_per_page": round(read_ms / 1000 / pages, 3) if pages else None,
            "tokens_in": sum(m["tokens_in"] for m in models), "tokens_out": sum(m["tokens_out"] for m in models)}


def aggregate(runs: list[dict]) -> dict:
    """runs: dicts with scenario, status, timings (run_timings) and cost (a cost block or None)."""
    used = [r for r in runs if r["status"] not in EXCLUDED_STATUS and r["scenario"] not in FAULT_SCENARIOS]
    left_out = [{k: r[k] for k in ("scenario", "run_id", "status")} for r in runs if r not in used]
    groups = {"30 pages": [r for r in used if r["timings"]["pages"] >= BIG_PACK_PAGES],
              "up to 15 pages": [r for r in used if r["timings"]["pages"] < BIG_PACK_PAGES]}
    out = {}
    for name, rs in groups.items():
        tool_ms: dict[str, list] = {}
        for r in rs:
            for t, ms in r["timings"]["tools"]:
                tool_ms.setdefault(t, []).append(ms / 1000)
        out[name] = {
            "runs": len(rs),
            "pages": stats([r["timings"]["pages"] for r in rs]),
            "completeness_s": stats([r["timings"]["completeness_s"] for r in rs]),
            "total_s": stats([r["timings"]["total_s"] for r in rs]),
            "steps_s": {s: stats([r["timings"]["steps_s"].get(s) for r in rs]) for s in STEPS},
            "tool_call_s": {t: stats(v) for t, v in sorted(tool_ms.items())},
            "read_s_per_page": stats([r["timings"]["read_s_per_page"] for r in rs]),
            "model_call_s": stats([m["latency_ms"] / 1000 for r in rs for m in r["timings"]["models"]
                                   if m["latency_ms"] is not None]),
            "model_calls_per_run": stats([len(r["timings"]["models"]) for r in rs]),
            "tokens_in": stats([r["timings"]["tokens_in"] for r in rs]),
            "tokens_out": stats([r["timings"]["tokens_out"] for r in rs]),
            "cost_usd": stats([r["cost"]["list_price_usd"] for r in rs if r.get("cost")]),
        }
    big = out["30 pages"]
    targets = {"completeness_p95_s": big["completeness_s"].get("p95"), "completeness_target_s": COMPLETENESS_TARGET_S,
               "completeness_met": (big["completeness_s"].get("p95") is not None
                                    and big["completeness_s"]["p95"] <= COMPLETENESS_TARGET_S),
               "total_max_s": big["total_s"].get("max"), "total_target_s": TOTAL_TARGET_S,
               "total_met": big["total_s"].get("max") is not None and big["total_s"]["max"] <= TOTAL_TARGET_S,
               "sample_30_page_runs": big["runs"]}
    return {"groups": out, "targets": targets, "left_out": left_out}


# ---------- Azure (read only) ----------
def hosted_runs() -> list[dict]:
    """Every hosted run in the saved results: scenario or pack, run ID, status, source file."""
    seen, out = set(), []
    for f in sorted(glob.glob(str(RESULTS / "agent-runs-hosted-*.json"))):
        for x in json.load(open(f)).get("results", []):
            if x.get("run_id") and x["run_id"].lower() not in seen:
                seen.add(x["run_id"].lower())
                out.append({"scenario": x.get("scenario"), "run_id": x["run_id"], "status": x.get("status"),
                            "source": Path(f).name})
    for f in sorted(glob.glob(str(RESULTS / "consistency-hosted-*.json"))):
        for x in json.load(open(f)).get("runs", []):
            if x.get("run_id") and x["run_id"].lower() not in seen:
                seen.add(x["run_id"].lower())
                out.append({"scenario": x.get("pack"), "run_id": x["run_id"], "status": x.get("status"),
                            "source": Path(f).name})
    return out


def read_run(cur, run_id: str) -> tuple:
    started = cur.execute("SELECT started_at FROM work.case_runs WHERE run_id = ?", run_id).fetchone()
    cols = ("step_name", "occurred_at", "latency_ms", "model_deployment", "tokens_in", "tokens_out", "tool_calls")
    rows = [dict(zip(cols, r)) for r in cur.execute(
        f"SELECT {', '.join(cols)} FROM audit.agent_steps WHERE run_id = ? ORDER BY step_seq", run_id).fetchall()]
    pages = sum(r[0] or 0 for r in cur.execute("SELECT page_count FROM work.documents WHERE run_id = ?",
                                               run_id).fetchall())
    return (started[0] if started else None), rows, pages


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    from eval import cost_model, prices
    from src.agents.azure import sql_connect
    book, cur = prices.load(), sql_connect()().cursor()
    runs = []
    for h in hosted_runs():
        started, rows, pages = read_run(cur, h["run_id"])
        if started is None or not rows:
            print(f"skip {h['scenario']} {h['run_id'][:8]}: not in Azure SQL")
            continue
        # the cost model's own reader (its columns and one page count per document): until 2026-12-17 this built the
        # facts from the timing rows above, which lack actor_type, so models went unpriced, the key-value add-on was
        # always on and every document after the first counted as a retry (BF-V25)
        cost = cost_model.run_cost(cost_model.facts_from_azure(h["run_id"]), book) if pages else None
        runs.append({**h, "timings": run_timings(started, rows, pages), "cost": cost})
    report = {"part": a.tag or "P8", "date": date.today().isoformat(), "runs": len(runs), **aggregate(runs),
              "per_run": [{k: r[k] for k in ("scenario", "run_id", "status", "source")}
                          | {k: r["timings"][k] for k in ("pages", "completeness_s", "total_s", "steps_s",
                                                         "reader_calls", "read_s_per_page", "tokens_in", "tokens_out")}
                          | {"cost_usd": r["cost"]["list_price_usd"] if r["cost"] else None} for r in runs]}
    out = RESULTS / f"perf-report-{date.today().isoformat()}{'-' + a.tag if a.tag else ''}.json"
    out.write_text(json.dumps(report, indent=1, default=str))
    for name, g in report["groups"].items():
        print(f"\n== {name}: {g['runs']} runs, pages {g['pages']}")
        for k in ("completeness_s", "total_s", "read_s_per_page", "model_call_s", "model_calls_per_run",
                  "tokens_in", "tokens_out", "cost_usd"):
            print(f"  {k:20} {g[k]}")
        print("  steps_s:", {s: v.get("p50") for s, v in g["steps_s"].items()})
        print("  tool p50/p95 s:", {t: (v["p50"], v["p95"]) for t, v in g["tool_call_s"].items()})
    print("\ntargets:", report["targets"])
    print("left out:", report["left_out"])
    print("saved", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
