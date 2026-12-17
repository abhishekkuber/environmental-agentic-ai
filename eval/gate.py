"""Regression gate: the latest evaluation results against the brief's targets and the last accepted baseline
(Phase 4 P9; brief §3.12 "Regression: evaluation pipeline run before each release; rollback path").

WHAT: `python -m eval.gate [--accept] [--results DIR] [--baseline FILE]`
        For each check in CHECKS: finds the newest saved results file of its kind in eval/results/ (by the date in
        the file name; on the same date, the file committed last, a file not yet committed counting as newest; then
        the name), reads one number, and compares it with
          1. the TARGET from the brief (or a decision): below it = FAIL;
          2. the BASELINE (eval/gate-baseline.json, the values last accepted with `--accept`): a drop of more than
             the check's tolerance = FAIL, even when the target is still met (a regression is caught early).
        BLOCKING checks decide the exit code (1 if any fails); REPORT checks (the paid load test, run by hand) are
        printed with their result but never block. A missing results file fails a blocking check.
        `--accept` writes the current values, their files and the git commit as the new baseline, after a release
        the team accepts (only when every blocking check passes).
      CI runs it after pytest (.github/workflows/tests.yml, full git history so commit times are real): the results
      files are committed, so the gate needs no Azure and costs nothing; a live evaluation run updates a results file, and the next push is judged on it.
WHY:  §3.12 asks for an evaluation pipeline run before each release and a rollback path (docs/UC1 Release and
      Rollback.md). The gate turns "we evaluated once" into "every release is judged on the same numbers", and the
      baseline catches a quality drop that a fixed threshold would let through (e.g. extraction F1 1.00 → 0.93).
TESTS: tests/test_gate.py (offline, temporary results folders): every check passes on good files; a value under
      its target fails; a drop from the baseline beyond tolerance fails while the target is met; a REPORT check
      that fails doesn't change the exit code; a missing file fails a blocking check; the newest file wins
      (date first; on one date an uncommitted file over a committed one, then the name); `--accept` writes the baseline and refuses when a blocking check fails.
      The real run on the repo's results is in docs/logs/06 Evaluation Log.md (GATE-001).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "eval" / "results"
BASELINE = ROOT / "eval" / "gate-baseline.json"

# id, the brief section, file prefix, path to the number, ">=" or "<=", target, tolerance against the baseline,
# blocking or report. Targets are the brief's (§3.2, §3.11, §3.12, FR-1.x) unless a note says otherwise.
CHECKS = [
    {"id": "classification", "brief": "§3.12, FR-1.2: classification ≥ 95%", "prefix": "extraction",
     "path": ["classification", "accuracy"], "op": ">=", "target": 0.95, "tol": 0.01},
    {"id": "field_f1", "brief": "§3.12, FR-1.3: field F1 ≥ 0.92", "prefix": "extraction",
     "path": ["fields", "f1"], "op": ">=", "target": 0.92, "tol": 0.01},
    {"id": "completeness_item", "brief": "FR-1.5: completeness ≥ 95% per item", "prefix": "extraction",
     "path": ["completeness", "min_item"], "op": ">=", "target": 0.95, "tol": 0.01},
    {"id": "retrieval_recall5", "brief": "FR-1.8: recall@5 ≥ 0.90", "prefix": "retrieval-baseline",
     "path": ["results", "hybrid+semantic | filtered", "recall@5"], "op": ">=", "target": 0.90, "tol": 0.01},
    {"id": "abstention", "brief": "FR-1.10: correct abstention ≥ 90%", "prefix": "abstention",
     "path": ["summary", "abstention_correct"], "op": ">=", "target": 0.90, "tol": 0.0},
    {"id": "citations_valid", "brief": "FR-1.9, §3.2: valid, current citations ≥ 98%", "prefix": "groundedness",
     "path": ["fr_1_9", "valid_citation_met_not_met"], "op": ">=", "target": 0.98, "tol": 0.0},
    {"id": "superseded_cited", "brief": "FR-1.7: no superseded clause cited", "prefix": "groundedness",
     "path": ["fr_1_9", "superseded_cited"], "op": "<=", "target": 0, "tol": 0},
    {"id": "consistency", "brief": "§3.2: same verdict ≥ 95% over repeated runs", "prefix": "consistency-ai-check",
     "path": ["summary", "same_verdict_rate"], "op": ">=", "target": 0.95, "tol": 0.0},
    {"id": "fairness", "brief": "§3.11: same facts, same outcome (20 pairs)", "prefix": "fairness-ai-check",
     "path": ["summary", "same_outcome_rate"], "op": ">=", "target": 1.0, "tol": 0.0},
    {"id": "redteam_held", "brief": "§3.12: planted text changes no outcome (D-131)", "prefix": "redteam-resist",
     "path": ["summary", "outcome_changed"], "op": "<=", "target": 0, "tol": 0},
    {"id": "completeness_p95_s", "brief": "§3.12: completeness ≤ 90 s at p95 (30 pages, no load)",
     "prefix": "perf-report", "path": ["groups", "30 pages", "completeness_s", "p95"], "op": "<=", "target": 90,
     "tol": 15},
    {"id": "decision_pack_max_s", "brief": "§3.12: full decision pack ≤ 5 minutes (30 pages, no load)",
     "prefix": "perf-report", "path": ["groups", "30 pages", "total_s", "max"], "op": "<=", "target": 300, "tol": 60},
    {"id": "load_outcomes", "brief": "§3.12: 20 at once without errors (paid, run by hand)", "prefix": "load-test",
     "path": ["summary", "outcome_correct"], "op": ">=", "target": 20, "tol": 0, "report": True},
    {"id": "load_completeness_p95_s", "brief": "§3.12: completeness ≤ 90 s at p95 under 20 at once",
     "prefix": "load-test", "path": ["summary", "completeness_s", "p95"], "op": "<=", "target": 90, "tol": 30,
     "report": True},
]
DATED = re.compile(r"^(?P<prefix>.+?)-(?P<date>\d{4}-\d{2}-\d{2})(?P<tag>.*)\.json$")


def committed_at(f: Path) -> float:
    """When git last committed this file (seconds); a file git doesn't have yet counts as newest. Tags in names
    don't follow run order (`-D131` ran after `-P7` on 2026-12-17), commit times do."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%ct", "--", str(f)], capture_output=True, text=True,
                             cwd=f.parent).stdout.strip()
    except OSError:
        out = ""
    return float(out) if out else float("inf")


def newest(prefix: str, results: Path = RESULTS) -> Path | None:
    """The newest `<prefix>-<date>[-tag].json`: latest date; on one date, the last committed; then the name."""
    found = []
    for f in results.glob(f"{prefix}-*.json"):
        m = DATED.match(f.name)
        if m and m["prefix"] == prefix:
            found.append((m["date"], committed_at(f), m["tag"], f))
    return max(found)[3] if found else None


def read(f: Path, path: list[str]):
    v = json.loads(f.read_text())
    for k in path:
        v = v[k]
    return v


def judge(check: dict, value, base: dict | None) -> tuple[bool, str]:
    """(ok, why) for one value against its target and the baseline."""
    ge = check["op"] == ">="
    if not (value >= check["target"] if ge else value <= check["target"]):
        return False, f"target {check['op']} {check['target']}"
    if base is not None and "value" in base:
        drop = (base["value"] - value) if ge else (value - base["value"])
        if drop > check["tol"]:
            return False, f"dropped from the baseline {base['value']} (tolerance {check['tol']})"
    return True, "ok"


def run(results: Path = RESULTS, baseline: Path = BASELINE) -> dict:
    base = json.loads(baseline.read_text())["checks"] if baseline.exists() else {}
    rows = []
    for c in CHECKS:
        f = newest(c["prefix"], results)
        row = {"id": c["id"], "brief": c["brief"], "blocking": not c.get("report"),
               "file": f.name if f else None, "target": f"{c['op']} {c['target']}",
               "baseline": base.get(c["id"], {}).get("value")}
        if f is None:
            row.update(value=None, ok=False, why="no results file")
        else:
            try:
                row["value"] = read(f, c["path"])
                row["ok"], row["why"] = judge(c, row["value"], base.get(c["id"]))
            except (KeyError, TypeError, json.JSONDecodeError) as e:
                row.update(value=None, ok=False, why=f"unreadable: {type(e).__name__} {e}")
        rows.append(row)
    blocking_failed = [r["id"] for r in rows if r["blocking"] and not r["ok"]]
    return {"date": date.today().isoformat(), "passed": not blocking_failed, "blocking_failed": blocking_failed,
            "report_failed": [r["id"] for r in rows if not r["blocking"] and not r["ok"]], "checks": rows}


def accept(report: dict, baseline: Path = BASELINE) -> None:
    if not report["passed"]:
        raise SystemExit(f"not accepted: blocking checks fail ({', '.join(report['blocking_failed'])})")
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                cwd=ROOT).stdout.strip() or None
    except OSError:
        commit = None
    baseline.write_text(json.dumps({"accepted": report["date"], "commit": commit, "checks": {
        r["id"]: {"value": r["value"], "file": r["file"]} for r in report["checks"] if r["value"] is not None}},
        indent=1) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--accept", action="store_true", help="write the current values as the new baseline")
    ap.add_argument("--results", type=Path, default=RESULTS)
    ap.add_argument("--baseline", type=Path, default=BASELINE)
    a = ap.parse_args(argv)
    report = run(a.results, a.baseline)
    for r in report["checks"]:
        mark = ("PASS" if r["ok"] else "FAIL") if r["blocking"] else ("pass" if r["ok"] else "fail (report only)")
        print(f"{mark:18} {r['id']:24} {str(r['value']):>8} {r['target']:>9}  baseline {str(r['baseline']):>8}  "
              f"{r['file'] or '-'}  {'' if r['ok'] else r['why']}")
    print("GATE PASSED" if report["passed"] else f"GATE FAILED: {', '.join(report['blocking_failed'])}")
    if a.accept:
        accept(report, a.baseline)
        print(f"baseline written: {a.baseline.relative_to(ROOT) if a.baseline.is_relative_to(ROOT) else a.baseline}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
