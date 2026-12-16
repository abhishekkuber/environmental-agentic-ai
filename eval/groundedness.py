"""GR-001: groundedness and citations of every finding the agents wrote (Phase 4 P4; brief §3.12 "Groundedness and
citation: quotes exist and support the finding; automated check plus sampled human review"; FR-1.9: 98% or more of
findings carry a valid citation, none to a superseded clause; handoff 2026-12-17-phase4-evaluation).

WHAT: `python -m eval.groundedness [results files ...] [--sample 20] [--from-saved]`
      Reads the runs named in agent-run results files (default: Phase 4's hosted and recorded files; a later file
      replaces an earlier run of the same scenario), then each run's findings and citations from Azure SQL, and
      checks every finding in code (no model, no cost):
        1 cited     a met or not_met finding cites a clause (an unclear one may not: it is an abstention)
        2 quote     the quote is word for word in that clause version's text, re-read from the rules corpus
                    (data/output/rules/chunks.jsonl), independently of the runtime's own check (quote_verified)
        3 in_force  the cited version was in force on the application date for the case's permit type
        4 clause    the cited clause is one the requirement's catalogue lists (config.requirements; the activity
                    question cites a scope clause) AND the one the answer key expects
        5 verdict   the verdict equals the answer key's
        6 numbers   for a number rule (PM10, waste storage, abstraction, grout depth, pumping test, licence days),
                    the limit written in the cited clause appears in the finding's rationale (not applicable when
                    the clause states no number, e.g. RD-01 Art.4 v1 before the 1 July 2026 cutover)
      Output eval/results/groundedness-<date>[-tag].json: per finding the 6 results, totals per check and per
      requirement, FR-1.9's two numbers, a per-run groundedness share (checks 1-4 all pass; the number the P9
      dashboard samples), and `--sample` findings for the human review (all not_met and unclear, every failure,
      then met findings spread over the requirements). Case IDs, clause references, verdicts and rationales only:
      fictional data, no document text beyond the quote from the public rules.
      `--from-saved`: the files are consistency results (eval/consistency_runs.py, P5), whose runs carry their own
      findings and citations; ai-check runs write nothing to Azure SQL, so this is how their findings are checked.
WHY:  the runtime already refuses a quote that isn't word for word (D-089), but nothing checked after the fact that
      the right clause was cited (V20, BF-V11), that it was in force, or that the reasoning uses the clause's own
      number. A person still has to judge "does this quote support this finding": hence the sample.
TESTS: tests/test_groundedness.py (offline: the A3 scenario's findings from the stand-in workflow, the real rules
      corpus, catalogue and labels): every check passes on a correct run; a superseded version fails in_force; a
      changed quote fails quote; the coastal clause for an inland site fails clause (V20's case); a wrong verdict
      fails verdict; a rationale without the clause's limit fails numbers, a clause with no number is n/a; an
      unclear finding without a citation
      passes cited; the per-run share and the sample's make-up; `saved_runs` reads a consistency file's runs
      (skipping errored ones) and they evaluate as the Azure rows do.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "output" / "rules" / "chunks.jsonl"
LABELS = ROOT / "data" / "output" / "labels"
RESULTS = ROOT / "eval" / "results"
DEFAULT_FILES = ("agent-runs-hosted-2026-12-15.json", "agent-runs-hosted-2026-12-15-A2.json",
                 "agent-runs-hosted-2026-12-16-P3.json", "agent-runs-recorded-2026-12-16-P3.json",
                 "agent-runs-hosted-2026-12-16-D129.json")
CHECKS = ("cited", "quote", "in_force", "clause", "verdict", "numbers")
COVERAGE = "activity_coverage"
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _norm(s: str | None) -> str:
    return " ".join((s or "").split()).lower()


def corpus() -> dict:
    """(clause_id, version) → chunk row."""
    rows = [json.loads(l) for l in CHUNKS.read_text().splitlines() if l.strip()]
    return {(r["clause_id"], r["clause_ref"].rsplit(" ", 1)[1]): r for r in rows}


def label_by_case() -> dict:
    """Both case-ID forms → label: the local `UC1-P1-003` and Azure's `UC1-PT1-000014` (intake replay IN-001)."""
    labels = {p.stem: json.loads(p.read_text()) for p in LABELS.glob("*.json")}
    out = {l["case_id"]: l for l in labels.values()}
    replay = RESULTS / "intake-replay-2026-12-09.json"
    if replay.exists():
        for pack, case in json.loads(replay.read_text())["cases"].items():
            if pack in labels:
                out[case] = labels[pack]
    return out


def allowed_clauses(catalogue, permit_type: str) -> dict[str, set[str]]:
    return {r.requirement_code: set(r.clause_ids) for r in catalogue.for_permit(permit_type)}


def check_finding(f: dict, cites: list[dict], label: dict, chunks: dict, allowed: dict) -> dict:
    """The 6 checks for one finding: {check: True | False | None (not applicable)}."""
    from src.agents.compliance import NUMBER_RULES
    from src.agents.requirements import PARAM_PATTERNS
    code, verdict = f["requirement_code"], f["verdict"]
    want = next((x for x in label["expected_findings"] if x["requirement"] == code), None)
    day, permit = label["application_date"], label["permit_type"]
    c = cites[0] if cites else None
    chunk = chunks.get((c["clause_id"], c["clause_version"])) if c else None
    r = {"cited": bool(c) if verdict in ("met", "not_met") else True}
    r["quote"] = (_norm(c["quote"]) in _norm(chunk["text"]) and len(_norm(c["quote"])) >= 20) if chunk else (None if not c else False)
    r["in_force"] = (chunk["effective_from"] <= day and (chunk["effective_to"] is None or day < chunk["effective_to"])
                     and permit in chunk["permit_types"]) if chunk else (None if not c else False)
    if c:
        ref = f"{c['clause_id']} {c['clause_version']}"
        in_catalogue = code == COVERAGE or c["clause_id"] in allowed.get(code, set())
        r["clause"] = in_catalogue and (want is None or want["clause"] in (None, ref))
    else:
        r["clause"] = None
    r["verdict"] = (verdict == want["verdict"]) if want else None
    if code in NUMBER_RULES and chunk and verdict in ("met", "not_met"):
        limits = {float(x.replace(",", "")) for x in PARAM_PATTERNS[NUMBER_RULES[code][0]].findall(chunk["text"])}
        said = {float(x.replace(",", "")) for x in NUM.findall(f.get("rationale") or "")}
        r["numbers"] = bool(limits & said) if limits else None     # a clause with no number (RD-01 Art.4 v1): n/a
    else:
        r["numbers"] = None
    return r


def evaluate(runs: list[dict], findings: list[dict], citations: list[dict], catalogue, labels: dict | None = None,
             chunks: dict | None = None) -> dict:
    """runs: [{scenario, run_id, case_id}]; findings/citations: rows as work.findings / work.citations."""
    labels, chunks = labels or label_by_case(), chunks or corpus()
    by_finding = defaultdict(list)
    for c in citations:
        by_finding[str(c["finding_id"]).lower()].append(c)
    rows, per_run = [], {}
    for run in runs:
        label = labels[run["case_id"]]
        allowed = allowed_clauses(catalogue, label["permit_type"])
        fs = [f for f in findings if str(f["run_id"]).lower() == str(run["run_id"]).lower()]
        ok = 0
        for f in fs:
            cites = by_finding[str(f["finding_id"]).lower()]
            res = check_finding(f, cites, label, chunks, allowed)
            grounded = all(res[k] in (True, None) for k in ("cited", "quote", "in_force", "clause"))
            ok += grounded
            c = cites[0] if cites else {}
            rows.append({"scenario": run["scenario"], "case_id": run["case_id"], "run_id": str(run["run_id"]),
                         "requirement": f["requirement_code"], "verdict": f["verdict"],
                         "expected": next((x["verdict"] for x in label["expected_findings"]
                                           if x["requirement"] == f["requirement_code"]), None),
                         "cited": f"{c['clause_id']} {c['clause_version']}" if c else None,
                         "expected_clause": next((x["clause"] for x in label["expected_findings"]
                                                  if x["requirement"] == f["requirement_code"]), None),
                         "quote": c.get("quote"), "rationale": f.get("rationale"),
                         "runtime_quote_verified": bool(c.get("quote_verified")) if c else None,
                         "checks": res, "grounded": grounded})
        per_run[run["scenario"]] = round(ok / len(fs), 4) if fs else None
    totals = {k: {"pass": sum(r["checks"][k] is True for r in rows), "fail": sum(r["checks"][k] is False for r in rows),
                  "n_a": sum(r["checks"][k] is None for r in rows)} for k in CHECKS}
    decided = [r for r in rows if r["verdict"] in ("met", "not_met")]
    valid = lambda r: r["checks"]["cited"] and r["checks"]["quote"] and r["checks"]["in_force"]
    per_req = defaultdict(Counter)
    for r in rows:
        per_req[r["requirement"]]["n"] += 1
        per_req[r["requirement"]]["grounded"] += r["grounded"]
        per_req[r["requirement"]]["verdict_right"] += r["checks"]["verdict"] is True
    return {
        "findings": len(rows), "runs": len(runs), "verdicts": dict(Counter(r["verdict"] for r in rows)),
        "fr_1_9": {"valid_citation_all_findings": round(sum(bool(valid(r)) for r in rows) / len(rows), 4) if rows else None,
                   "valid_citation_met_not_met": round(sum(bool(valid(r)) for r in decided) / len(decided), 4) if decided else None,
                   "superseded_cited": totals["in_force"]["fail"], "target": 0.98},
        "totals": totals, "grounded_share": round(sum(r["grounded"] for r in rows) / len(rows), 4) if rows else None,
        "per_run_grounded_share": per_run, "per_requirement": {k: dict(v) for k, v in sorted(per_req.items())},
        "failures": [r for r in rows if any(r["checks"][k] is False for k in CHECKS)], "rows": rows}


def sample(rows: list[dict], n: int = 20) -> list[dict]:
    """For the human review: every not_met, unclear and failing finding first, then met findings spread over the
    requirements (round robin, in scenario order)."""
    first = [r for r in rows if r["verdict"] != "met" or any(r["checks"][k] is False for k in CHECKS)]
    rest = [r for r in rows if r not in first]
    by_req = defaultdict(list)
    for r in rest:
        by_req[r["requirement"]].append(r)
    spread, i = [], 0
    while len(first) + len(spread) < n and any(by_req.values()):
        for req in sorted(by_req):
            if by_req[req] and len(first) + len(spread) < n:
                spread.append(by_req[req].pop(0))
        i += 1
    return (first + spread)[:max(n, len(first))]


def runs_from(files: list[str]) -> list[dict]:
    """The latest run of each scenario across the results files (later files win)."""
    latest = {}
    for name in files:
        for r in json.loads((RESULTS / name).read_text())["results"]:
            if r.get("run_id"):
                latest[r["scenario"]] = {"scenario": r["scenario"], "run_id": r["run_id"], "case_id": r["case_id"]}
    return list(latest.values())


def saved_runs(files: list[str]) -> tuple[list[dict], list[dict], list[dict]]:
    """Runs, findings and citations saved in consistency results files (eval/consistency_runs.py): every run of
    every pack, named `<pack>#<n>` (`hosted:<pack>#<n>` from a hosted file), so ai-check runs (nothing in Azure SQL) can be checked too."""
    runs, findings, citations = [], [], []
    for name in files:
        d = json.loads((RESULTS / name).read_text())
        prefix = "hosted:" if d.get("mode") == "hosted" else ""      # the same pack and run number in both files
        for r in d["runs"]:
            if "error" in r:
                continue
            runs.append({"scenario": f"{prefix}{r['pack']}#{r['n']}", "run_id": r["run_id"], "case_id": r["case_id"]})
            findings += r["findings"]
            citations += r["citations"]
    return runs, findings, citations


def read_azure(runs: list[dict]) -> tuple[list[dict], list[dict]]:
    from src.agents.azure import sql_connect
    cur = sql_connect()().cursor()
    ids = [str(r["run_id"]) for r in runs]
    marks = ",".join("?" * len(ids))

    def q(sql):
        cur.execute(sql, *ids)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]
    findings = q("SELECT CAST(finding_id AS VARCHAR(36)) AS finding_id, CAST(run_id AS VARCHAR(36)) AS run_id, "
                 f"requirement_code, verdict, rationale FROM work.findings WHERE run_id IN ({marks})")
    citations = q("SELECT CAST(c.finding_id AS VARCHAR(36)) AS finding_id, c.clause_id, c.clause_version, c.quote, "
                  "c.quote_verified FROM work.citations c JOIN work.findings f ON f.finding_id = c.finding_id "
                  f"WHERE f.run_id IN ({marks})")
    return findings, citations


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*", default=list(DEFAULT_FILES), help="agent-run results files in eval/results")
    ap.add_argument("--sample", type=int, default=20)
    ap.add_argument("--tag", default="")
    ap.add_argument("--from-saved", action="store_true",
                    help="the files are consistency results files: read findings and citations saved in them, not Azure SQL")
    a = ap.parse_args(argv)
    from src.agents.requirements import SeedCatalogue
    if a.from_saved:
        runs, findings, citations = saved_runs(a.files)
    else:
        runs = runs_from(a.files)
        findings, citations = read_azure(runs)
    res = evaluate(runs, findings, citations, SeedCatalogue())
    res.update({"date": date.today().isoformat(), "files": a.files, "sample": sample(res["rows"], a.sample)})
    path = RESULTS / f"groundedness-{res['date']}{'-' + a.tag if a.tag else ''}.json"
    path.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: res[k] for k in ("runs", "findings", "verdicts", "fr_1_9", "grounded_share", "totals")}, indent=1))
    for r in res["failures"]:
        bad = [k for k in CHECKS if r["checks"][k] is False]
        print(f"FAIL {r['scenario']} {r['requirement']} {r['verdict']} cited {r['cited']} (key {r['expected_clause']}): {bad}")
    print(f"saved {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
