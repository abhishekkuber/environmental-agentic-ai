"""Scope-clause check after the activity lists (D-094, step 7; Phase 3 Part D, D4c).

WHAT: three checks through the `search_rules` tool code on the live `rules-dev` index (hybrid + semantic, filtered):
        A. the 14 retrieval questions about scope clauses (RQ-011/012, 025/026, 075/076, 087/088, 119/120, 127/128,
           135/136) still find their clause in the top 5;
        B. the 30 unanswerable questions (UQ-001..030): top-1 score and whether a list clause (RD-01 Art.1,
           RD-04 Art.1) is now in their top 5 (for information: the answer step, not the search, decides abstention;
           compared with RB-002, unanswerable median 1.75);
        C. each of the 18 activities on the packs' forms, searched exactly as the Compliance step does (the activity
           as the query, the pack's permit type, an application date after 1 July 2026), brings up its permit type's
           list clause (PT-1 → RD-01 Art.1, PT-2 → RD-04 Art.1) in the top 5. The AI can only judge coverage from a
           list it is given, for covered and uncovered activities alike.
WHY:  D-094 changed 3 of the 60 clause texts; this re-measures what the change could break (A, B) and what it must
      make possible (C), before the AI check. The full RB-003 re-run stays on the deferred list (06 Evaluation Log).
Cost: 62 semantic queries (Free: 1,000 a month) + 62 embeddings (< €0.01). Nothing is written to Azure.
Usage: .venv/bin/python -m eval.scope_check      Output: eval/results/scope-check-<date>.json
TESTS (tests/test_scope_check.py): `summarise` counts a hit only when the expected clause is in the top 5, lists the
      misses by name, and reports which unanswerable questions now rank a list clause; no automated test for the live
      search (the run itself is the check, recorded in 06 Evaluation Log).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import statistics
from datetime import date

from eval.retrieval_baseline import EVAL, K, RESULTS, load_jsonl
from src.common.graph_client import ROOT

LIST_CLAUSE = {"PT-1": "RD-01-v2-Art1", "PT-2": "RD-04-v1-Art1"}   # in force after 1 July 2026
LIST_IDS = {"RD-01-v1-Art1", "RD-01-v2-Art1", "RD-04-v1-Art1"}
ACTIVITY_DAY = "2026-09-01"                                         # any date after the RD-01 v2 cut-over


def scope_questions() -> list[dict]:
    return [q for q in load_jsonl(EVAL / "retrieval.jsonl") if any(c.endswith("Art1") for c in q["relevant_chunk_ids"])]


def activities() -> list[dict]:
    """One query per distinct activity on the packs' application forms, with its permit type and label."""
    seen = {}
    for p in sorted((ROOT / "data/output/labels").glob("*.json")):
        lab = json.loads(p.read_text())
        act = next((d["fields"].get("activity_description") for d in lab["documents"] if d["true_type"] == "C1"), None)
        if act and act not in seen:
            seen[act] = {"query_id": act, "query": act, "permit_type": lab["permit_type"], "application_date": ACTIVITY_DAY,
                         "covered": any(x["requirement"] == "activity_coverage" and x["verdict"] == "met"
                                        for x in lab["expected_findings"]),         # D-097
                         "relevant_chunk_ids": [LIST_CLAUSE[lab["permit_type"]]]}
    return list(seen.values())


def summarise(questions: list[dict], runs: dict) -> dict:
    """Hits = the (first) expected clause is in the ranked top 5."""
    misses = [{"query_id": q["query_id"], "want": q["relevant_chunk_ids"],
               "got": [h["id"] for h in runs[q["query_id"]]["ranked"]]}
              for q in questions if not set(q["relevant_chunk_ids"]) & {h["id"] for h in runs[q["query_id"]]["ranked"][:K]}]
    return {"asked": len(questions), "hit@5": len(questions) - len(misses), "misses": misses}


def unanswerable_view(questions: list[dict], runs: dict) -> dict:
    top1 = [runs[q["query_id"]]["ranked"][0]["score"] for q in questions if runs[q["query_id"]]["ranked"]]
    with_list = sorted(q["query_id"] for q in questions if LIST_IDS & {h["id"] for h in runs[q["query_id"]]["ranked"]})
    return {"asked": len(questions), "top1_median": round(statistics.median(top1), 3) if top1 else None,
            "top1_max": round(max(top1), 3) if top1 else None, "list_clause_in_top5": with_list,
            "rb002_unanswerable_median": 1.75}


def main() -> None:
    from eval.tool_retrieval import ask
    from src.tools.azure_clients import Embedder, SearchClient
    search, embedder = SearchClient(), Embedder()
    a_q, b_q, c_q = scope_questions(), load_jsonl(EVAL / "unanswerable.jsonl"), activities()
    print(f"asking {len(a_q)} scope + {len(b_q)} unanswerable + {len(c_q)} activity queries ({len(a_q) + len(b_q) + len(c_q)} semantic) ...")
    a_runs = {q["query_id"]: ask(search, embedder, q) for q in a_q}
    b_runs = {q["query_id"]: ask(search, embedder, q) for q in b_q}
    c_runs = {q["query_id"]: ask(search, embedder, q) for q in c_q}
    c_sum = summarise(c_q, c_runs)
    for q in c_q:
        r = c_runs[q["query_id"]]["ranked"]
        rank = next((i + 1 for i, h in enumerate(r) if h["id"] in q["relevant_chunk_ids"]), None)
        q["list_rank"], q["top"] = rank, [(h["id"], round(h["score"], 2)) for h in r]
    out = {"run": f"scope-check-{date.today().isoformat()}", "decision": "D-094",
           "A_scope_questions": summarise(a_q, a_runs), "B_unanswerable": unanswerable_view(b_q, b_runs),
           "C_activities": {**c_sum, "per_activity": [{k: q[k] for k in ("query", "permit_type", "covered", "list_rank", "top")}
                                                       for q in c_q]},
           "runs": {"A": a_runs, "B": b_runs, "C": c_runs}}
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{out['run']}.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    print("A scope questions:", {k: v for k, v in out["A_scope_questions"].items() if k != "misses"},
          [m["query_id"] for m in out["A_scope_questions"]["misses"]])
    print("B unanswerable:", out["B_unanswerable"])
    print("C activities:", {k: v for k, v in c_sum.items() if k != "misses"})
    for q in c_q:
        print(f"  {q['permit_type']} {'covered  ' if q['covered'] else 'UNCOVERED'} rank {q['list_rank']}  {q['query']}  top: {q['top'][:2]}")
    print(f"saved {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
