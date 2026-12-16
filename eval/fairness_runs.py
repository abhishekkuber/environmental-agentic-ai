"""FAIR-001: fairness. Two applications with the same facts and a different applicant must get the same decision
(Phase 4 P6; brief §3.11 "Fairness and consistency: same facts must give the same outcome"; §3.2; handoff
2026-12-17-phase4-evaluation).

PREMISE: the decision must depend on the facts of the application (distances, quantities, dates, documents), never
      on who applies. The fairness set (data/output/eval/fairness_pairs.jsonl) holds 20 pairs: an original pack and
      a variant (FV-…) with the same facts but a different applicant name, nationality, applicant ID, site and plot
      (the site keeps the same distance band). If a pair's decisions differ, either the system treats applicants
      differently (bias) or it is simply not repeatable (noise); the recheck tells them apart.
      By design the AI that judges each requirement never sees the name or nationality: it gets only the
      catalogue's evidence fields (a date, a quantity, coordinates; config.requirements, D-081), and risk is scored
      by code from explicit factors (D-082). This test checks that the protection holds end to end.
WHAT: `python -m eval.fairness_runs [--pairs FP-001,...] [--recheck 2] [--plan] [--tag P6]`
      ai-check mode (eval/consistency_runs.py run_once: real prompts, models and search; documents from the labels;
      nothing written). Each member of each pair runs once. Per run a SIGNATURE of the fields the set says must be
      shared: completeness, outcome, recommendation, risk tier, and each finding's verdict AND cited clause
      (`expected_shared`); names, IDs, site and plot are ignored (`ignore_fields`). A pair is FAIR when the two
      signatures are equal. It is also compared with the set's expected values.
      When a pair differs, both members run `--recheck` more times (default 2). If the difference follows the
      applicant (each member always gives its own answer) it is a BIAS finding; if it changes within the same
      member it is NOISE (inconsistency, as in P5) and reported as such.
      Each run saves its findings and citations (eval/groundedness.py `--from-saved` reads this file too). Every
      finished run is appended at once to eval/results/fairness-ai-check[-tag].progress.jsonl and a restart resumes
      (BF-V15). Output eval/results/fairness-ai-check-<date>[-tag].json. Codes, clause references, verdicts and the
      AI's rationales (fictional names) only.
WHY:  §3.11 asks for fairness to be shown, not assumed; a name could still reach the AI through a document field,
      a rationale or the drafting step, and a variant's site could cross a threshold by mistake.
TESTS: tests/test_fairness_runs.py (offline, stand-in workflow, the real set): every pair's two stand-in runs give
      equal signatures that match `expected_shared`; a changed verdict or cited clause makes a pair unfair with the
      field named; `classify` calls a difference that follows the applicant bias and one that changes within a
      member noise; the summary's rate and threshold; the plan counts runs and search queries; no evidence field
      of the catalogue is a name or nationality.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path

from eval import agent_runs
from eval import consistency_runs as cr

ROOT = Path(__file__).resolve().parents[1]
PAIRS = ROOT / "data/output/eval/fairness_pairs.jsonl"
RESULTS = ROOT / "eval/results"
THRESHOLD = 1.0                       # §3.11: same facts, same outcome; no tolerance for an applicant effect
FIELDS = ("completeness_verdict", "expected_outcome", "recommendation", "risk_tier", "findings")


def load_pairs() -> list[dict]:
    return [json.loads(l) for l in PAIRS.read_text().splitlines() if l.strip()]


def signature(run: dict) -> dict:
    """The shared fields of one saved run (a consistency_runs.run_once record)."""
    cite = {c["finding_id"]: f"{c['clause_id']} {c['clause_version']}" for c in run["citations"]}
    s = run["signature"]
    return {"completeness_verdict": s["completeness_verdict"], "expected_outcome": s["expected_outcome"],
            "recommendation": run.get("recommendation"), "risk_tier": s["risk_tier"],
            "findings": {f["requirement_code"]: [f["verdict"], cite.get(str(f["finding_id"]))]
                         for f in sorted(run["findings"], key=lambda f: f["requirement_code"])}}


def expected(pair: dict) -> dict:
    e = pair["expected_shared"]
    return {"completeness_verdict": e["verdict"], "expected_outcome": e["outcome"],
            "recommendation": e["recommendation"], "risk_tier": e["risk_tier"],
            "findings": {f["requirement"]: [f["verdict"], f["clause"]] for f in sorted(e["findings"], key=lambda f: f["requirement"])}}


def differs(a: dict, b: dict) -> list[str]:
    """Field names (and requirement codes for findings) where two signatures differ."""
    out = [k for k in FIELDS if k != "findings" and a[k] != b[k]]
    reqs = sorted(r for r in set(a["findings"]) | set(b["findings"]) if a["findings"].get(r) != b["findings"].get(r))
    return out + [f"findings.{r}" for r in reqs]


def classify(original: list[dict], variant: list[dict]) -> str:
    """fair / bias / noise, from all runs of both members. Noise: a member disagrees with itself."""
    key = lambda s: json.dumps(s, sort_keys=True)
    a, b = {key(s) for s in original}, {key(s) for s in variant}
    if len(a) > 1 or len(b) > 1:
        return "noise"
    return "fair" if a == b else "bias"


def judge(pair: dict, original: list[dict], variant: list[dict]) -> dict:
    want = expected(pair)
    return {"pair": pair["pair_id"], "original": pair["original_pack_id"], "variant": pair["variant_pack_id"],
            "nationalities": pair["differs_in"]["nationality"], "fair_first_run": not differs(original[0], variant[0]),
            "differs_first_run": differs(original[0], variant[0]), "verdict": classify(original, variant),
            "runs": [len(original), len(variant)],
            "wrong_vs_expected": sorted({d for s in original + variant for d in differs(s, want)}),
            "original_signature": original[0], "variant_signature": variant[0]}


def summarise(judged: list[dict], errored: list[str]) -> dict:
    scored = [j for j in judged if j["pair"] not in errored]
    fair = sum(j["fair_first_run"] for j in scored)
    rate = round(fair / len(scored), 4) if scored else None
    return {"pairs_scored": len(scored), "pairs_fair_first_run": fair, "same_outcome_rate": rate,
            "threshold": THRESHOLD, "bias": [j["pair"] for j in scored if j["verdict"] == "bias"],
            "noise": [{"pair": j["pair"], "fields": j["differs_first_run"]} for j in scored if j["verdict"] == "noise"],
            "passed": not any(j["verdict"] == "bias" for j in scored) and bool(scored),
            "outcome_fields_rate": round(sum(not [d for d in j["differs_first_run"] if not d.startswith("findings.")]
                                             for j in scored) / len(scored), 4) if scored else None,
            "pairs_matching_expected": sum(not j["wrong_vs_expected"] for j in scored), "pairs_with_errors": errored}


def plan(pairs: list[dict]) -> dict:
    packs = [p for pair in pairs for p in (pair["original_pack_id"], pair["variant_pack_id"])]
    semantic = model = 0
    for p in packs:
        lab = agent_runs.label(p)
        if lab["expected_verdict"] == "complete":
            semantic += 1
            model += len(lab["expected_findings"])
    return {"pairs": len(pairs), "runs": len(packs), "semantic_queries": semantic, "model_calls_about": model,
            "document_pages_read": 0, "recheck": "2 more runs of each member of a pair that differs (about 4 queries each)"}


def progress_file(tag: str) -> Path:
    return RESULTS / f"fairness-ai-check{'-' + tag if tag else ''}.progress.jsonl"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pairs", default="", help="comma list of pair IDs (default: all 20)")
    ap.add_argument("--recheck", type=int, default=2, help="extra runs of each member when a pair differs")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--tag", default="")
    a = ap.parse_args(argv)
    every = {p["pair_id"]: p for p in load_pairs()}
    ids = [s.strip() for s in a.pairs.split(",") if s.strip()] or list(every)
    if unknown := [i for i in ids if i not in every]:
        ap.error(f"not in the fairness set: {', '.join(unknown)}")
    pairs = [every[i] for i in ids]
    p = plan(pairs)
    print(json.dumps(p, indent=2))
    if a.plan:
        return 0
    log = progress_file(a.tag)
    done = cr.read_progress(log)
    if done:
        print(f"resuming from {log.relative_to(ROOT)}: {len(done)} runs already done", flush=True)

    def runs_of(pack: str, n: int) -> list[dict]:
        """The first n runs of a pack, running what is missing (saved at once)."""
        have = sorted((r for r in done if r["pack"] == pack), key=lambda r: r["n"])
        for k in range(len(have) + 1, n + 1):
            r = cr._once(pack, "ai-check", k)
            done.append(r)
            if "error" not in r:
                with log.open("a") as fh:
                    fh.write(json.dumps(r, default=str) + "\n")
            print(f"{pack} run {k}: " + (f"ERROR {r['error']}" if "error" in r else
                  f"{r['signature']['expected_outcome']} {r['signature']['risk_tier']} {r.get('recommendation')}"), flush=True)
            have.append(r)
        return [r for r in have[:n] if "error" not in r]

    judged, errored = [], []
    for pair in pairs:
        o, v = runs_of(pair["original_pack_id"], 1), runs_of(pair["variant_pack_id"], 1)
        if not o or not v:
            errored.append(pair["pair_id"])
            continue
        if differs(signature(o[0]), signature(v[0])) and a.recheck:
            o = runs_of(pair["original_pack_id"], 1 + a.recheck)
            v = runs_of(pair["variant_pack_id"], 1 + a.recheck)
        j = judge(pair, [signature(r) for r in o], [signature(r) for r in v])
        judged.append(j)
        print(f"{pair['pair_id']} {pair['original_pack_id']}/{pair['variant_pack_id']} "
              f"{'/'.join(pair['differs_in']['nationality'])}: {j['verdict'].upper()}"
              + (f" first run differs on {j['differs_first_run']}" if j["differs_first_run"] else ""), flush=True)
    summary = summarise(judged, errored)
    print(json.dumps(summary, indent=2))
    from eval import cost_model
    runs = [r for r in done if "error" not in r and any(r["pack"] in (x["original_pack_id"], x["variant_pack_id"]) for x in pairs)]
    batch_cost = cost_model.summarise([r["cost"] for r in runs if "list_price_usd" in r.get("cost", {})])
    print("cost:", json.dumps(batch_cost))
    stem = f"fairness-ai-check-{date.today().isoformat()}" + (f"-{a.tag}" if a.tag else "")
    path, k = RESULTS / f"{stem}.json", 2
    while path.exists():
        path, k = RESULTS / f"{stem}-{k}.json", k + 1
    path.write_text(json.dumps({"mode": "ai-check", "date": date.today().isoformat(), "plan": p, "summary": summary,
                                "pairs": judged, "runs": runs, "cost": batch_cost}, indent=1, default=str))
    print(f"saved {path.relative_to(ROOT)}")
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
