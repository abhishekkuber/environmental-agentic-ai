"""Precedent documents for the `precedents-{env}` index (handoff 2026-11-30, C2; brief §3.9, FR-1.12).

WHAT: maps each generated past-decision summary (data/output/precedents/precedents.jsonl) to an index
      document: filterable facts (permit type, outcome, district, date) plus the summary as text.
WHY:  officers and the agent look up similar past decisions for context. Precedents are not rules:
      every one carries usage = "context_only_not_a_rule", and search_rules never queries this index.
      They aren't SharePoint documents; the brief stores them in AI Search (§3.9).
Vectors are added by build_indexes.py. Exercise content: fictional data.
"""
from __future__ import annotations

import json

from src.common.graph_client import ROOT

SOURCE = ROOT / "data" / "output" / "precedents" / "precedents.jsonl"


def documents() -> list[dict]:
    """One index document per precedent, with only the fields precedents.json defines."""
    out = []
    for line in SOURCE.read_text().splitlines():
        p = json.loads(line)
        out.append({
            "id": p["id"], "decision_id": p["decision_id"],
            "permit_type": p["permit_type"], "outcome": p["outcome"], "activity": p["activity"],
            "decision_date": p["decision_date"] + "T00:00:00Z",   # Search dates need a time and zone
            "language": p["language"], "usage": p["usage"], "cites_superseded": p["cites_superseded"],
            "district": p["site_characteristics"]["district"],    # nested in the source: lifted to filter on
            "clauses_cited": p["clauses_cited"], "key_factors": p["key_factors"],
            "summary": p["summary"],   # the text searched and embedded
        })
    return out
