"""RB-003: the retrieval test run through the `search_rules` tool code (Phase 3 Part A, step A1).

WHAT: the same 150 questions and 30 unanswerable ones as RB-001, but answered by the tool's own functions
      (src/tools/search_rules.py: search_text + follow_references), so we measure what production runs.
      Two scores per question:
        ranked     the top 5 only: directly comparable with RB-001 (target: recall@5 >= 0.957, superseded 0);
        delivered  the top 5 plus clauses added through cross-references: what the agent actually receives.
WHY:  the handoff's rule for every fix: change one thing, re-measure against RB-001, recall must not drop
      and superseded must stay 0 (eval/README.md §9). Cross-references are the first fix (P1, P3).
Cost: 180 semantic queries (Free: 1,000 a month) + ~20 filter-only lookups (no semantic cost) + 180 embeddings (< €0.01).
Usage: .venv/bin/python -m eval.tool_retrieval     Output: eval/results/retrieval-tool-<date>.json / .md
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import statistics
from datetime import date

from eval.retrieval_baseline import CHUNKS, EVAL, K, RESULTS, in_force, load_jsonl, score, sha, top1_stats
from src.tools.azure_clients import Embedder, SearchClient
from src.tools.contracts import TOOL_VERSION
from src.tools.search_rules import follow_references, search_text

RB001 = {"recall@5": 0.957, "superseded_rate": 0.0}   # production mode in RB-001 (eval/README.md §4)


def ask(search, embedder, q: dict) -> dict:
    """One question through the tool code. Cross-cutting questions (permit_type 'any') get no permit filter."""
    day = date.fromisoformat(q["application_date"])
    permit = None if q["permit_type"] == "any" else q["permit_type"]
    ranked = search_text(search, embedder, query=q["query"], top=K, day=day, permit_type=permit)
    added = follow_references(search, ranked, day=day, permit_type=permit)
    to_id = lambda c: f"{c.doc_id}-{c.version}-Art{c.article}"           # index key, e.g. RD-01-v2-Art6
    return {"ranked": [{"id": to_id(c), "score": c.score} for c in ranked],
            "added": [{"id": to_id(c), "via": c.via_reference} for c in added]}


def delivered_metrics(questions: list[dict], runs: dict, chunks: dict) -> dict:
    """Recall, hit and superseded on everything the agent receives (top 5 + references)."""
    rec, hit, superseded, gained = [], [], 0, []
    for q in questions:
        r = runs[q["query_id"]]
        got = [h["id"] for h in r["ranked"] + r["added"]]
        want = set(q["relevant_chunk_ids"])
        found = want & set(got)
        rec.append(len(found) / len(want))
        hit.append(1.0 if found else 0.0)
        superseded += any(not in_force(chunks[g], q["application_date"]) for g in got)
        newly = want & {h["id"] for h in r["added"]} - {h["id"] for h in r["ranked"]}
        if newly:
            gained.append({"query_id": q["query_id"], "added": sorted(newly)})
    return {"recall": round(statistics.mean(rec), 4), "hit": round(statistics.mean(hit), 4),
            "superseded_rate": round(superseded / len(questions), 4), "found_only_via_reference": gained,
            "avg_clauses_delivered": round(statistics.mean(len(r["ranked"]) + len(r["added"]) for r in runs.values()), 2)}


def main() -> None:
    questions = load_jsonl(EVAL / "retrieval.jsonl")
    unanswerable = load_jsonl(EVAL / "unanswerable.jsonl")
    chunks = {c["id"]: c for c in load_jsonl(CHUNKS)}
    search, embedder = SearchClient(), Embedder()

    print(f"asking {len(questions)} + {len(unanswerable)} questions through search_rules ...")
    runs = {q["query_id"]: ask(search, embedder, q) for q in questions}
    un_runs = {q["query_id"]: ask(search, embedder, q) for q in unanswerable}

    ranked = score(questions, {k: v["ranked"] for k, v in runs.items()}, chunks)   # same metrics as RB-001
    delivered = delivered_metrics(questions, runs, chunks)
    top1_ans = [runs[q["query_id"]]["ranked"][0]["score"] for q in questions if runs[q["query_id"]]["ranked"]]
    top1_un = [un_runs[q["query_id"]]["ranked"][0]["score"] for q in unanswerable if un_runs[q["query_id"]]["ranked"]]

    targets = {"ranked recall@5 >= RB-001 (0.957)": ranked["recall@5"] >= RB001["recall@5"],
               "ranked superseded = 0": ranked["superseded_rate"] == 0,
               "delivered superseded = 0 (references obey the filter too)": delivered["superseded_rate"] == 0}
    out = {"run": f"retrieval-tool-{date.today().isoformat()}", "evaluation_id": "RB-003",
           "tool_version": TOOL_VERSION, "compared_with": "RB-001 production mode (hybrid + semantic, filtered)",
           "data": {"chunks.jsonl_sha256": sha(CHUNKS), "retrieval.jsonl_sha256": sha(EVAL / "retrieval.jsonl"),
                    "unanswerable.jsonl_sha256": sha(EVAL / "unanswerable.jsonl")},
           "ranked": {k: v for k, v in ranked.items()}, "delivered": delivered, "targets": targets,
           "unanswerable_top1": top1_stats(top1_un), "answerable_top1": top1_stats(top1_ans),
           "runs": runs, "unanswerable_runs": un_runs}
    RESULTS.mkdir(parents=True, exist_ok=True)
    stem = RESULTS / out["run"]
    stem.with_suffix(".json").write_text(json.dumps(out, indent=1) + "\n")

    lines = [f"# {out['run']} (RB-003, tool {TOOL_VERSION})", "", "Exercise content: fictional data.", "",
             "| | recall@5 | hit@5 | MRR | superseded | traps |", "|---|---|---|---|---|---|",
             f"| RB-001 production | 0.957 | 0.973 | 0.905 | 0.000 | 0.000 |",
             f"| Tool, ranked top 5 | {ranked['recall@5']:.3f} | {ranked['hit@5']:.3f} | {ranked['mrr']:.3f} | "
             f"{ranked['superseded_rate']:.3f} | {ranked['trap_rate']:.3f} |", "",
             f"Delivered (top 5 + references): recall {delivered['recall']:.3f}, hit {delivered['hit']:.3f}, "
             f"superseded {delivered['superseded_rate']:.3f}, average {delivered['avg_clauses_delivered']} clauses per answer.",
             "", "Found only through a reference: " + (", ".join(f"{g['query_id']} ({', '.join(g['added'])})"
                                                          for g in delivered["found_only_via_reference"]) or "none"),
             "", "## Targets", ""] + [f"- {'PASS' if ok else 'FAIL'}: {t}" for t, ok in targets.items()]
    lines += ["", "## Ranked misses", ""] + [f"- {m['query_id']}: missing {', '.join(m['missing'])}" for m in ranked["misses"]]
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[4:8]))
    print(lines[9]); print(lines[11])
    print("targets:", targets)


if __name__ == "__main__":
    main()
