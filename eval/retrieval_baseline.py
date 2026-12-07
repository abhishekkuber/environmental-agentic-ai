"""Retrieval baseline for `rules-dev` (data-load handoff 2026-11-30, D1-D3; brief §3.7, §3.9 RAG 4, FR-1.8).

WHAT: asks the index the 150 test questions (data/output/eval/retrieval.jsonl) in 4 search modes,
      each with and without the brief's filter, and scores the top 5 against the known right clauses.
      Also asks the 30 unanswerable questions to see how their scores differ (for an "I don't know"
      threshold later).
WHY:  the brief sets recall@5 >= 0.90 for retrieval (FR-1.8) and allows only versions in force on the
      application date (FR-1.7). This is the baseline every later change is compared with.

Read-only on the index. Cost: ~180 embeddings (< €0.01) and ~330 semantic queries (Free: 1,000/month).
Usage:  .venv/bin/python -m eval.retrieval_baseline
Output: eval/results/retrieval-baseline-<date>.json (per question: IDs, scores) and .md (summary).
        Questions and clauses are fictional; no personal data is involved (§2.6).
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import json
import statistics
import time
from datetime import date
from pathlib import Path

from src.common.azure_ai import Search, embed
from src.common.graph_client import ROOT

EVAL = ROOT / "data" / "output" / "eval"
CHUNKS = ROOT / "data" / "output" / "rules" / "chunks.jsonl"
RESULTS = ROOT / "eval" / "results"
INDEX = "rules-dev"
K = 5   # the brief measures recall@5

# The four ways of searching (learning note 05 §9.2). Each builds the part of the query body that
# differs; the filter, top and select are added the same way for all.
MODES = {
    "keyword": lambda q, v: {"search": q},
    "vector": lambda q, v: {"vectorQueries": [{"kind": "vector", "vector": v, "fields": "text_vector", "k": 50}]},
    "hybrid": lambda q, v: {"search": q,
                            "vectorQueries": [{"kind": "vector", "vector": v, "fields": "text_vector", "k": 50}]},
    "hybrid+semantic": lambda q, v: {"search": q,
                                     "vectorQueries": [{"kind": "vector", "vector": v, "fields": "text_vector", "k": 50}],
                                     "queryType": "semantic", "semanticConfiguration": "rules-semantic"},
}
PRODUCTION = ("hybrid+semantic", True)   # what the tool will use: FR-1.8 mode + §3.9 filter


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def brief_filter(q: dict) -> str:
    """The §3.9 filter: permit type, language, and in force on the application date."""
    d = f"{q['application_date']}T00:00:00Z"
    when = f"language eq '{q['language']}' and effective_from le {d} and (effective_to eq null or effective_to gt {d})"
    # Cross-cutting questions (definitions, transitional rules) have permit_type "any": no permit filter.
    if q["permit_type"] == "any":
        return when
    return f"permit_types/any(p: p eq '{q['permit_type']}') and {when}"


def ask(s: Search, mode: str, filtered: bool, q: dict, vector: list[float]) -> list[dict]:
    """One query; returns the top K as [{id, score}]. Retries if the Free tier says 'slow down'."""
    body = {**MODES[mode](q["query"], vector), "top": K, "select": "id"}
    if filtered:
        body["filter"] = brief_filter(q)
    for attempt in range(5):
        try:
            hits = s.query(INDEX, body)
            break
        except RuntimeError as e:
            if "-> 503" not in str(e) and "-> 429" not in str(e):
                raise
            time.sleep(2 * (attempt + 1))
    # Semantic mode has its own 0-4 relevance score; the others have the mode's own score.
    return [{"id": h["id"], "score": h.get("@search.rerankerScore") or h["@search.score"]} for h in hits]


def in_force(chunk: dict, day: str) -> bool:
    """Same rule as the filter: effective_from <= day < effective_to (None = until replaced)."""
    return chunk["effective_from"] <= day and (chunk["effective_to"] is None or day < chunk["effective_to"])


def score(questions: list[dict], runs: dict, chunks: dict) -> dict:
    """Metrics for one mode/filter combination; each line below says what it counts."""
    ref_to_id = {c["clause_ref"]: c["id"] for c in chunks.values()}   # "RD-01 Art.6 v1" -> "RD-01-v1-Art6"
    rec, prec, hit, rr, superseded, misses = [], [], [], [], 0, []
    traps = [q for q in questions if q["superseded_trap_ids"]]
    trap_hits = 0
    for q in questions:
        got = [h["id"] for h in runs[q["query_id"]]]
        want = set(q["relevant_chunk_ids"])
        found = want & set(got)
        rec.append(len(found) / len(want))          # share of the right clauses that made the top 5
        prec.append(len(found) / K)                  # share of the top 5 that is right
        hit.append(1.0 if found else 0.0)            # at least one right clause in the top 5
        first = next((i for i, g in enumerate(got) if g in want), None)
        rr.append(1 / (first + 1) if first is not None else 0.0)   # 1 = first place, 0.5 = second, ...
        if any(not in_force(chunks[g], q["application_date"]) for g in got):
            superseded += 1                          # a version not in force on that date was returned
        if q["superseded_trap_ids"] and {ref_to_id[r] for r in q["superseded_trap_ids"]} & set(got):
            trap_hits += 1                           # the trap's old version made the top 5
        if len(found) < len(want):
            misses.append({"query_id": q["query_id"], "missing": sorted(want - found), "got": got})
    n = len(questions)
    return {"recall@5": round(statistics.mean(rec), 4), "precision@5": round(statistics.mean(prec), 4),
            "hit@5": round(statistics.mean(hit), 4), "mrr": round(statistics.mean(rr), 4),
            "superseded_rate": round(superseded / n, 4),
            "trap_rate": round(trap_hits / len(traps), 4) if traps else None,
            "misses": misses}


def top1_stats(values: list[float]) -> dict:
    v = sorted(values)
    pct = lambda p: round(v[min(len(v) - 1, int(p * len(v)))], 4)
    return {"n": len(v), "min": round(v[0], 4), "p10": pct(0.10), "median": pct(0.50), "p90": pct(0.90),
            "max": round(v[-1], 4)}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    questions = load_jsonl(EVAL / "retrieval.jsonl")
    unanswerable = load_jsonl(EVAL / "unanswerable.jsonl")
    chunks = {c["id"]: c for c in load_jsonl(CHUNKS)}
    s = Search()

    # Embed every question once; every vector mode reuses it (same as the tool will do at runtime).
    print(f"embedding {len(questions)} + {len(unanswerable)} questions ...")
    vecs = embed([q["query"] for q in questions + unanswerable])
    qvec = {q["query_id"]: v for q, v in zip(questions + unanswerable, vecs)}

    results = {}
    for mode in MODES:
        for filtered in (False, True):
            name = f"{mode} | {'filtered' if filtered else 'no filter'}"
            runs = {q["query_id"]: ask(s, mode, filtered, q, qvec[q["query_id"]]) for q in questions}
            results[name] = {"mode": mode, "filtered": filtered, **score(questions, runs, chunks), "runs": runs}
            r = results[name]
            print(f"  {name:<30} recall@5 {r['recall@5']:.3f}  precision@5 {r['precision@5']:.3f}  "
                  f"hit@5 {r['hit@5']:.3f}  MRR {r['mrr']:.3f}  superseded {r['superseded_rate']:.3f}  "
                  f"traps {r['trap_rate']:.3f}")

    # Unanswerable: compare the best score they get with the best score real questions get.
    mode, filtered = PRODUCTION
    un_runs = {q["query_id"]: ask(s, mode, filtered, q, qvec[q["query_id"]]) for q in unanswerable}
    prod = results[f"{mode} | filtered"]
    top1_ans = [prod["runs"][q["query_id"]][0]["score"] for q in questions if prod["runs"][q["query_id"]]]
    top1_un = [un_runs[q["query_id"]][0]["score"] for q in unanswerable if un_runs[q["query_id"]]]
    abstain = {"mode": "hybrid+semantic | filtered", "score": "@search.rerankerScore (0-4)",
               "answerable_top1": top1_stats(top1_ans), "unanswerable_top1": top1_stats(top1_un),
               "runs": un_runs}
    print(f"  top-1 score, answerable:   {abstain['answerable_top1']}")
    print(f"  top-1 score, unanswerable: {abstain['unanswerable_top1']}")

    p = results[f"{mode} | filtered"]
    targets = {"recall@5 >= 0.90 (FR-1.8)": p["recall@5"] >= 0.90,
               "no superseded version with the filter on (FR-1.7)": p["superseded_rate"] == 0}
    out = {
        "run": f"retrieval-baseline-{date.today().isoformat()}", "index": INDEX, "k": K,
        "data": {"seed": 20261125, "chunks.jsonl_sha256": sha(CHUNKS),
                 "retrieval.jsonl_sha256": sha(EVAL / "retrieval.jsonl"),
                 "unanswerable.jsonl_sha256": sha(EVAL / "unanswerable.jsonl"),
                 "freshness_report": "eval/results/freshness-rules-dev.json"},
        "index_definition_sha256": sha(ROOT / "src" / "search" / "indexes" / "rules.json"),
        "embedding": {"deployment": "embedding", "model": "text-embedding-3-large", "version": "1",
                      "dimensions": 3072, "embedded_text": "{doc_title}. {title}. {text}"},
        "semantic_configuration": "rules-semantic (title: title; content: text; keywords: doc_title, article)",
        "targets": targets, "results": results, "unanswerable": abstain,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    stem = RESULTS / out["run"]
    stem.with_suffix(".json").write_text(json.dumps(out, indent=1) + "\n")

    # Markdown summary for people.
    lines = [f"# {out['run']} (`{INDEX}`, k = {K})", "", "Exercise content: fictional data.", "",
             "| Mode | Filter | recall@5 | precision@5 | hit@5 | MRR | superseded | traps |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results.values():
        lines.append(f"| {r['mode']} | {'yes' if r['filtered'] else 'no'} | {r['recall@5']:.3f} | "
                     f"{r['precision@5']:.3f} | {r['hit@5']:.3f} | {r['mrr']:.3f} | "
                     f"{r['superseded_rate']:.3f} | {r['trap_rate']:.3f} |")
    lines += ["", "## Targets (production mode: hybrid + semantic, filtered)", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {t}" for t, ok in targets.items()]
    lines += ["", "## Misses in production mode", ""]
    lines += [f"- {m['query_id']}: missing {', '.join(m['missing'])}; got {', '.join(m['got'])}"
              for m in p["misses"]] or ["- none"]
    lines += ["", "## Top-1 reranker score (for an abstention threshold later; FR-1.10 is measured on answers)", "",
              f"- answerable: {abstain['answerable_top1']}", f"- unanswerable: {abstain['unanswerable_top1']}"]
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print(f"saved {stem.relative_to(ROOT)}.json / .md")
    print("targets:", targets)


if __name__ == "__main__":
    main()
