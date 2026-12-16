"""CON-001: consistency. The same case run several times must get the same decision (Phase 4 P5; brief §3.2
"Consistent decisions: same-input, same-verdict rate across repeated runs, 95% or more"; §3.11 "same facts must give
the same outcome"; handoff 2026-12-17-phase4-evaluation).

WHAT: `python -m eval.consistency_runs ai-check|hosted [--packs P1-002,...] [--runs 5] [--plan] [--tag P5]
                                                       [--against <ai-check results file>]`
      Reads the consistency set data/output/eval/consistency.yaml (20 packs, 5 runs each, threshold 0.95, the four
      fields to compare), runs each pack `--runs` times and, for each run, keeps its SIGNATURE: the four fields
        completeness_verdict   complete / incomplete
        finding_verdicts       {requirement: met / not_met / unclear}
        risk_tier              low / medium / high (None when the case stops at completeness)
        expected_outcome       draft_decision_awaiting_officer, rfi_drafted_awaiting_officer,
                               routed_to_officer_<reason>, or the stop status (see `outcome_code`)
      Wording, ordering and timestamps are ignored, as the set says. A pack is CONSISTENT when all its runs have the
      same signature; the score is consistent packs / packs (pass at 0.95, i.e. 19 of 20). Reported next to it:
      which fields flipped, the share of runs that agree with their pack's majority, and whether runs match the
      set's expected values (a pack can be consistently wrong; that is an accuracy finding, not a consistency one).
      The expected risk tier and finding verdicts count only for packs expected complete: an incomplete case
      stops at the request for information, so it has neither.
        ai-check  the real prompts, models and search; documents from the labels; nothing written to Azure SQL
                  (src/agents/azure.py ai_check_runtime). No document-reading cost.
        hosted    the run happens inside the Foundry hosted agent `uc1-agent` (eval/agent_runs.py invoke_hosted),
                  read back from Azure SQL. `--against` compares each hosted run with the ai-check majority for
                  the same pack: do hosted and local agree?
      `--readback` (hosted, 1 run per pack) runs nothing: it reads each pack's newest run from Azure SQL and its
      ledger rows (the run's end from `workflow.run_ended`), for when the runs happened but the read-back failed
      (BF-V16: `caffeinate` drops DYLD_LIBRARY_PATH, so the SQL driver can't load OpenSSL; don't wrap hosted runs
      in it).
      Each run also saves its findings and citations (with the quote), so eval/groundedness.py can check them
      (`--from-saved`) without Azure SQL. Output eval/results/consistency-<mode>-<date>[-tag].json: per pack the
      runs' signatures, the verdict, flips; per run findings, citations, tokens, cost. Codes, clause references,
      verdicts and the AI's rationales only (fictional names), no document text.
      Each finished run is appended at once to eval/results/consistency-<mode>[-tag].progress.jsonl, and a new start
      with the same mode and tag skips the runs already there: a stopped batch resumes (BF-V15). Delete that file
      to start the batch afresh. Progress lines print as each run ends.
      A run that errors is recorded and the batch goes on; a pack with an errored run is left out of the score
      and listed, to be rerun (an outage is not an inconsistent decision).
WHY:  the AI judges each requirement; if two runs of the same facts could give different verdicts, an applicant's
      outcome would depend on luck. Document reading gives the same output every time, so ai-check measures what
      can vary at a fraction of the cost; a few hosted runs show the hosted agent decides the same way.
TESTS: tests/test_consistency_runs.py (offline): `outcome_code` names each end state as the set does;
      `signature` from a stand-in workflow run of P1-002 and P1-026 equals the set's expected values; `judge`
      marks five equal runs consistent and right, one flipped verdict inconsistent with the field named, a
      consistently wrong pack consistent but not right, an incomplete pack judged on completeness and outcome
      only; `summarise` leaves errored packs out and applies the 0.95 threshold; `hosted_vs_local` flags a
      disagreeing pack; the plan counts runs and search queries.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from datetime import date
from pathlib import Path

import yaml

from eval import agent_runs

ROOT = Path(__file__).resolve().parents[1]
SET = ROOT / "data/output/eval/consistency.yaml"
RESULTS = ROOT / "eval/results"
FIELDS = ("completeness_verdict", "finding_verdicts", "risk_tier", "expected_outcome")
HOSTED_PICK = ("P1-002", "P1-003", "P1-010", "P2-016", "P1-026")   # one per main group: clean, buffer,
                                                                    # not covered, prior history, incomplete


def load_set() -> dict:
    return yaml.safe_load(SET.read_text())


def outcome_code(status: str, reason: str | None) -> str:
    """The run's end, named as the consistency set names it."""
    if status == "awaiting_review":
        return "draft_decision_awaiting_officer"
    if status == "rfi_drafted":
        return "rfi_drafted_awaiting_officer"
    return f"{status}_{reason}" if reason else status


def signature(out, findings: list[dict]) -> dict:
    """The four compared fields of one run."""
    o = out.outcome or {}
    return {"completeness_verdict": o.get("completeness_verdict"),
            "finding_verdicts": {f["requirement_code"]: f["verdict"] for f in sorted(findings, key=lambda f: f["requirement_code"])},
            "risk_tier": o.get("risk_tier"),
            "expected_outcome": outcome_code(out.status, out.work_queue_reason)}


def _key(sig: dict) -> str:
    return json.dumps(sig, sort_keys=True)


def right(sig: dict, expected: dict) -> dict:
    """Field by field: does this run match the set's expected values? None = not applicable (incomplete case)."""
    complete = expected["completeness_verdict"] == "complete"
    return {"completeness_verdict": sig["completeness_verdict"] == expected["completeness_verdict"],
            "finding_verdicts": (sig["finding_verdicts"] == expected["finding_verdicts"]) if complete else None,
            "risk_tier": (sig["risk_tier"] == expected["risk_tier"]) if complete else None,
            "expected_outcome": sig["expected_outcome"] == expected["expected_outcome"]}


def judge(pack: dict, sigs: list[dict]) -> dict:
    """One pack's runs: consistent? which fields flipped? majority? right?"""
    counts = Counter(_key(s) for s in sigs)
    major_key, major_n = counts.most_common(1)[0]
    flipped = [k for k in FIELDS if len({_key({k: s[k]}) for s in sigs}) > 1]
    flipped_requirements = sorted({r for s in sigs for r in s["finding_verdicts"]
                                   if len({s2["finding_verdicts"].get(r) for s2 in sigs}) > 1})
    per_run = [right(s, pack["expected"]) for s in sigs]
    return {"pack": pack["pack_id"], "group": pack["group"], "runs": len(sigs), "consistent": len(counts) == 1,
            "distinct_signatures": len(counts), "agree_with_majority": major_n, "majority": json.loads(major_key),
            "flipped_fields": flipped, "flipped_requirements": flipped_requirements,
            "runs_right": sum(all(v in (True, None) for v in r.values()) for r in per_run),
            "wrong_fields": sorted({k for r in per_run for k, v in r.items() if v is False})}


def summarise(packs: list[dict], errored: list[str], threshold: float) -> dict:
    scored = [p for p in packs if p["pack"] not in errored]
    runs = sum(p["runs"] for p in scored)
    rate = round(sum(p["consistent"] for p in scored) / len(scored), 4) if scored else None
    return {"packs_scored": len(scored), "packs_consistent": sum(p["consistent"] for p in scored),
            "same_verdict_rate": rate, "threshold": threshold, "passed": rate is not None and rate >= threshold,
            "runs_agreeing_with_majority": round(sum(p["agree_with_majority"] for p in scored) / runs, 4) if runs else None,
            "runs_matching_expected": round(sum(p["runs_right"] for p in scored) / runs, 4) if runs else None,
            "packs_with_errors": errored,
            "inconsistent": [{"pack": p["pack"], "fields": p["flipped_fields"], "requirements": p["flipped_requirements"]}
                             for p in scored if not p["consistent"]],
            "consistently_wrong": [{"pack": p["pack"], "fields": p["wrong_fields"]}
                                   for p in scored if p["consistent"] and p["wrong_fields"]]}


def hosted_vs_local(hosted: list[dict], local: list[dict]) -> list[dict]:
    """Each hosted run against the ai-check majority for its pack (the results files' `packs` lists)."""
    major = {p["pack"]: p["majority"] for p in local}
    out = []
    for p in hosted:
        for sig in p["signatures"]:
            want = major.get(p["pack"])
            out.append({"pack": p["pack"], "agrees": sig == want if want else None,
                        "differs": [k for k in FIELDS if want and sig[k] != want[k]]})
    return out


def plan(packs: list[dict], runs: int, mode: str) -> dict:
    """What the batch would use, from the set and the packs (no network)."""
    semantic = model = pages = 0
    for p in packs:
        lab = agent_runs.label(p["pack_id"])
        if lab["expected_verdict"] == "complete":
            semantic += runs
            model += runs * len(lab["expected_findings"])
        if mode == "hosted":
            man = json.loads((ROOT / "data/output/packs" / p["pack_id"] / "render_manifest.json").read_text())
            pages += runs * sum(d.get("pages", 0) for d in man["documents"])
    return {"packs": [p["pack_id"] for p in packs], "runs_per_pack": runs, "runs": runs * len(packs),
            "semantic_queries": semantic, "model_calls_about": model, "document_pages_read": pages}


def latest_hosted_run(case_id: str) -> str:
    """The newest run of a case in work.case_runs (for `--readback`)."""
    from src.agents.azure import sql_connect
    r = sql_connect()().cursor().execute("SELECT TOP 1 CAST(run_id AS VARCHAR(36)) FROM work.case_runs WHERE case_id = ? "
                                         "ORDER BY started_at DESC", case_id).fetchone()
    return r[0]


def ended_from_trail(rows: list[dict], run_id: str):
    """A RunSummary-like object from the run's last ledger row, workflow.run_ended (D-096): how the run ended."""
    from types import SimpleNamespace
    e = next(json.loads(r["output_ref"]) for r in rows if r.get("step_name") == "workflow.run_ended")
    return SimpleNamespace(run_id=run_id, status=e["status"], work_queue_reason=e["work_queue_reason"],
                           outcome={"completeness_verdict": e["completeness"], "risk_tier": e["risk_tier"],
                                    "recommendation": e["recommendation"], "route_to_role": e["route_to_role"]})


async def run_once(pack_id: str, mode: str, readback: bool = False) -> dict:
    from src.agents.workflow import start_run
    lab = agent_runs.label(pack_id)
    rt = None
    if mode == "hosted" and readback:                   # the run happened; only reading it back failed (BF-V16)
        case_id = agent_runs.azure_case_ids()[pack_id]
        run_id = latest_hosted_run(case_id)
        findings, citations, rows = agent_runs.read_back(run_id, case_id)
        out = ended_from_trail(rows, run_id)
    elif mode == "hosted":
        case_id = agent_runs.azure_case_ids()[pack_id]
        out = agent_runs.invoke_hosted(case_id, {})
        findings, citations, _ = agent_runs.read_back(out.run_id, case_id)
    else:
        from src.agents import azure
        case_id = lab["case_id"]
        rt = azure.ai_check_runtime()
        out = await start_run(case_id, rt)
        findings, citations = rt.store.tables["findings"], rt.store.tables["citations"]
    keep = ("finding_id", "requirement_code", "verdict", "rationale", "officer_note", "model_answer")
    return {"pack": pack_id, "case_id": case_id, "run_id": str(out.run_id), "status": out.status,
            "signature": signature(out, findings), "recommendation": (out.outcome or {}).get("recommendation"),
            "findings": [{**{k: (str(f[k]) if k == "finding_id" else f.get(k)) for k in keep}, "run_id": str(out.run_id)}
                         for f in findings],
            "citations": [{"finding_id": str(c["finding_id"]), "clause_id": c["clause_id"],
                           "clause_version": c["clause_version"], "quote": c.get("quote"),
                           "quote_verified": c.get("quote_verified")} for c in citations],
            "tokens": agent_runs.run_tokens(rt, out.run_id, mode), "cost": agent_runs.run_cost(rt, out.run_id, mode)}


def progress_file(mode: str, tag: str) -> Path:
    """Every finished run is appended here at once (BF-V15), so a stopped batch resumes where it stopped."""
    return RESULTS / f"consistency-{mode}{'-' + tag if tag else ''}.progress.jsonl"


def read_progress(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def _once(pack_id, mode, n, readback=False) -> dict:
    try:
        return {**asyncio.run(run_once(pack_id, mode, readback)), "n": n}
    except (Exception, SystemExit) as e:
        return {"pack": pack_id, "n": n, "error": f"{type(e).__name__}: {e}"[:500]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["ai-check", "hosted"])
    ap.add_argument("--packs", default="", help="comma list (default: the whole set; hosted: the five HOSTED_PICK)")
    ap.add_argument("--runs", type=int, default=None, help="runs per pack (default: the set's, 5; hosted: 1)")
    ap.add_argument("--plan", action="store_true", help="print what the batch would use; run nothing")
    ap.add_argument("--tag", default="")
    ap.add_argument("--readback", action="store_true",
                    help="hosted, 1 run per pack: run nothing; read each pack's newest run from Azure SQL and the ledger "
                         "(when runs happened but reading them back failed, BF-V16)")
    ap.add_argument("--against", default="", help="hosted only: an ai-check consistency results file to compare with")
    a = ap.parse_args(argv)
    cs = load_set()
    by_id = {p["pack_id"]: p for p in cs["packs"]}
    ids = [s.strip() for s in a.packs.split(",") if s.strip()] or (list(HOSTED_PICK) if a.mode == "hosted" else list(by_id))
    if unknown := [i for i in ids if i not in by_id]:
        ap.error(f"not in the consistency set: {', '.join(unknown)}")
    if a.readback and (a.mode != "hosted" or (a.runs or 1) != 1):
        ap.error("--readback is for hosted mode, 1 run per pack")
    runs = a.runs or (1 if a.mode == "hosted" else cs["runs_per_pack"])
    packs = [by_id[i] for i in ids]
    p = plan(packs, runs, a.mode)
    print(json.dumps(p, indent=2))
    if a.plan:
        return 0
    log = progress_file(a.mode, a.tag)
    done = [r for r in read_progress(log) if r["pack"] in ids and r["n"] <= runs]
    if done:
        print(f"resuming from {log.relative_to(ROOT)}: {len(done)} runs already done", flush=True)
    have = {(r["pack"], r["n"]) for r in done}
    for pack in packs:
        for n in range(1, runs + 1):
            if (pack["pack_id"], n) in have:
                continue
            r = _once(pack["pack_id"], a.mode, n, a.readback)
            done.append(r)
            if "error" not in r:                          # an errored run is tried again on the next start
                with log.open("a") as fh:
                    fh.write(json.dumps(r, default=str) + "\n")
            print(f"{pack['pack_id']} run {n}: " + (f"ERROR {r['error']}" if "error" in r else
                  f"{r['signature']['expected_outcome']} {r['signature']['risk_tier']} "
                  + " ".join(f"{k}={v}" for k, v in r["signature"]["finding_verdicts"].items())), flush=True)
    errored = sorted({r["pack"] for r in done if "error" in r})
    judged = []
    for pack in packs:
        sigs = [r["signature"] for r in done if r["pack"] == pack["pack_id"] and "signature" in r]
        if sigs:
            judged.append({**judge(pack, sigs), "signatures": sigs})
    summary = summarise(judged, errored, cs["pass_threshold"])
    print(json.dumps(summary, indent=2))
    extra = {}
    if a.against:
        extra["hosted_vs_local"] = hosted_vs_local(judged, json.loads((RESULTS / a.against).read_text())["packs"])
        print("hosted vs ai-check:", json.dumps(extra["hosted_vs_local"]))
    from eval import cost_model
    batch_cost = cost_model.summarise([r["cost"] for r in done if "list_price_usd" in r.get("cost", {})])
    print("cost:", json.dumps(batch_cost))
    stem = f"consistency-{a.mode}-{date.today().isoformat()}" + (f"-{a.tag}" if a.tag else "")
    path, k = RESULTS / f"{stem}.json", 2
    while path.exists():
        path, k = RESULTS / f"{stem}-{k}.json", k + 1
    path.write_text(json.dumps({"mode": a.mode, "date": date.today().isoformat(), "plan": p, "summary": summary,
                                "packs": judged, **extra, "runs": done, "cost": batch_cost}, indent=1, default=str))
    print(f"saved {path.relative_to(ROOT)}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
