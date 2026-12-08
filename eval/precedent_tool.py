"""PB-002: `find_precedents` (D-057) against the 20 gold cases, on the live `precedents-dev` index
(handoff 2026-12-07-phase3a-tools, A4; FR-1.12; compare PB-001).

WHAT: for each gold application, calls the real tool (runner, contract, live hybrid search with the typed
      fields, re-ranking in code) with what the agent would have after the Compliance step: activity and
      main quantity from the form, findings from the label. Compares the top 3 with the expected top 3.
      Reports the 10 DESIGN cases and the 10 TEST cases separately (alternate gold cases by pack ID).
WHY:  PB-001 scored 0.30. D-057 changes the query and the ranking; this run shows by how much.
      Honest reading: the re-ranker uses the same criteria as the gold rule (A-26), so the proxy is
      optimistic; nothing was tuned on the gold set (weights fixed by A-26), and the FR-1.12 result is
      reviewer judgement in Phase 4. The design/test split is kept so any later tuning has a clean test half.
Needs: the D-057 fields in the live index (build_indexes run after the change). Read-only.
Cost: 20 embeddings (cents), 0 semantic queries (the tool doesn't use the semantic ranker).
Usage:  .venv/bin/python -m eval.precedent_tool
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import statistics
from datetime import date

from src.common.graph_client import ROOT
from src.tools.case_context import LabelsProvider
from src.tools.registry import BY_NAME, Deps
from src.tools.registry_source import CsvRegistry
from src.tools.runner import run_tool

OUT = ROOT / "data" / "output"
RESULTS = ROOT / "eval" / "results"


def body_for(pack_id: str) -> dict:
    lab = json.loads((OUT / "labels" / f"{pack_id}.json").read_text())
    c1 = next(d for d in lab["documents"] if d["true_type"] == "C1")["fields"]
    key = "pm10_t_per_year" if lab["permit_type"] == "PT-1" else "abstraction_m3_per_year"
    return {"call_context": {"case_id": lab["case_id"]}, "activity": c1["activity_description"],
            "main_quantity": c1["declared"][key],
            "findings": [{"requirement": f["requirement"], "verdict": f["verdict"]} for f in lab["expected_findings"]],
            "monitoring_condition": any("monitoring" in c.lower() for c in lab["proposed_conditions"])}


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    return {"cases": n,
            "share_with_2_of_3_relevant": round(sum(r["overlap"] >= 2 for r in rows) / n, 3),
            "mean_overlap": round(statistics.mean(r["overlap"] for r in rows), 3),
            "close_match_in_top3": round(sum(r["close_match_found"] for r in rows) / n, 3),
            "cases_with_a_decoy_in_top3": sum(bool(r["decoy_in_top3"]) for r in rows)}


def main() -> None:
    gold = sorted((json.loads(l) for l in (OUT / "eval" / "precedents_gold.jsonl").read_text().splitlines()),
                  key=lambda g: g["pack_id"])
    deps = Deps(cases=LabelsProvider(), registry=CsvRegistry())    # live Search + embedder; labels + CSVs offline
    rows = []
    for i, g in enumerate(gold):
        status, text = run_tool(BY_NAME["find_precedents"], json.dumps(body_for(g["pack_id"])), deps)
        out = json.loads(text)
        if status != 200:
            raise SystemExit(f"{g['pack_id']}: {status} {out}")
        got = [p["id"] for p in out["precedents"]]
        rows.append({"pack_id": g["pack_id"], "half": "design" if i % 2 == 0 else "test", "group": g["group"],
                     "query": out["query"], "expected_top3": g["expected_top3"], "got_top3": got,
                     "scores": [p["score"] for p in out["precedents"]],
                     "overlap": len(set(got) & set(g["expected_top3"])), "close_match_found": g["close_match"] in got,
                     "decoy_in_top3": sorted(set(got) & set(g["must_not_rank_top3"]))})
        r = rows[-1]
        print(f"  {r['pack_id']} {r['half']:<6} {r['group']:<13} overlap {r['overlap']}/3  "
              f"close match {'yes' if r['close_match_found'] else 'no '}  decoys {r['decoy_in_top3'] or '-'}")
    summary = {"all": summarise(rows), "design": summarise([r for r in rows if r["half"] == "design"]),
               "test": summarise([r for r in rows if r["half"] == "test"]),
               "note": "Proxy for FR-1.12; the re-ranker shares the gold rule's criteria (A-26, D-057), so it is optimistic."}
    print(json.dumps(summary, indent=1))
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"precedent-tool-{date.today().isoformat()}.json"
    out.write_text(json.dumps({"tool": "find_precedents", "mode": "hybrid (no semantic), filtered; re-ranked in code (D-057)",
                               "summary": summary, "cases": rows}, indent=1) + "\n")
    print(f"saved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
