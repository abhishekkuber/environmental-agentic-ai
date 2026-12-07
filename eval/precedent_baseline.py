"""Precedent baseline for `precedents-dev` (data-load handoff 2026-11-30, D4; brief §3.9, FR-1.12).

WHAT: for the 20 applications in data/output/eval/precedents_gold.jsonl, describes the case from its
      facts, searches past decisions (hybrid + semantic; same permit type; decided before the
      application), and compares the top 3 with the expected top 3.
WHY:  officers and the agent look up similar past decisions for context (FR-1.12). The brief's
      acceptance is "judged relevant by reviewers in 80% of cases"; our expected top 3 come from a
      written scoring rule instead (A-26), so this is a PROXY. Reviewer judgement comes later (UAT).

The query uses only what is known before deciding: activity, main declared quantity, land use,
district, and the distance to the nearest protected area. Never the expected outcome (that would
leak the answer). Read-only. Cost: 20 embeddings, 20 semantic queries.
Usage:  .venv/bin/python -m eval.precedent_baseline
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import statistics
from datetime import date

from src.common.azure_ai import Search, embed
from src.common.graph_client import ROOT

OUT = ROOT / "data" / "output"
RESULTS = ROOT / "eval" / "results"
INDEX = "precedents-dev"
PERMIT_NAME = {"PT-1": "Environmental NOC", "PT-2": "groundwater well permit"}


def case_text(pack_id: str) -> str:
    """A short description of the application, in the words the precedent summaries use."""
    facts = json.loads((OUT / "packs" / pack_id / "facts.json").read_text())
    label = json.loads((OUT / "labels" / f"{pack_id}.json").read_text())
    form = next(d["fields"] for d in facts["documents"] if d["code"] == "C1")
    if facts["permit_type"] == "PT-1":
        qty = f"PM10 {form['declared']['pm10_t_per_year']} t/yr"
    else:
        well = next(d["fields"] for d in facts["documents"] if d["code"] == "P2-1")
        qty = f"abstraction {well['abstraction_m3_per_year']} m3/yr"
    # Distance to the nearest protected area: a fact the site check measures (not a verdict).
    dist = next((f["evidence"]["edge_distance_m"] for f in label["expected_findings"]
                 if f.get("evidence") and "edge_distance_m" in f["evidence"]), None)
    where = f"about {round(dist):,} m from the nearest protected area" if dist is not None else ""
    return (f"{PERMIT_NAME[facts['permit_type']]} application for a {form['activity_description']} in "
            f"{facts['site']['district']}, land use {facts['site']['land_use']}, {qty}, {where}").rstrip(", ")


def main() -> None:
    gold = [json.loads(l) for l in (OUT / "eval" / "precedents_gold.jsonl").read_text().splitlines()]
    texts = {g["pack_id"]: case_text(g["pack_id"]) for g in gold}
    vecs = dict(zip(texts, embed(list(texts.values()))))
    s = Search()
    rows = []
    for g in gold:
        # Only precedents of the same permit type, decided before this application (as the gold rule).
        flt = f"permit_type eq '{g['permit_type']}' and decision_date lt {g['application_date']}T00:00:00Z"
        hits = s.query(INDEX, {"search": texts[g["pack_id"]], "filter": flt, "top": 3, "select": "id",
                               "vectorQueries": [{"kind": "vector", "vector": vecs[g["pack_id"]],
                                                  "fields": "summary_vector", "k": 50}],
                               "queryType": "semantic", "semanticConfiguration": "precedents-semantic"})
        got = [h["id"] for h in hits]
        overlap = len(set(got) & set(g["expected_top3"]))
        rows.append({"pack_id": g["pack_id"], "group": g["group"], "query": texts[g["pack_id"]],
                     "expected_top3": g["expected_top3"], "got_top3": got, "overlap": overlap,
                     "close_match_found": g["close_match"] in got,
                     "decoy_in_top3": sorted(set(got) & set(g["must_not_rank_top3"]))})
        print(f"  {g['pack_id']} {g['group']:<13} overlap {overlap}/3  close match {'yes' if g['close_match'] in got else 'no '}"
              f"  decoys {rows[-1]['decoy_in_top3'] or '-'}")
    summary = {
        "cases": len(rows),
        "share_with_2_of_3_relevant": round(sum(r["overlap"] >= 2 for r in rows) / len(rows), 3),
        "mean_overlap": round(statistics.mean(r["overlap"] for r in rows), 3),
        "close_match_in_top3": round(sum(r["close_match_found"] for r in rows) / len(rows), 3),
        "cases_with_a_decoy_in_top3": sum(bool(r["decoy_in_top3"]) for r in rows),
        "note": "Proxy for FR-1.12 (reviewer judgement, 80%): gold from a written scoring rule (A-26).",
    }
    print(summary)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"precedent-baseline-{date.today().isoformat()}.json"
    out.write_text(json.dumps({"index": INDEX, "mode": "hybrid+semantic, filtered (permit type, decided before)",
                               "summary": summary, "cases": rows}, indent=1) + "\n")
    print(f"saved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
