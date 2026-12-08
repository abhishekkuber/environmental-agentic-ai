"""Precedent documents for the `precedents-{env}` index (handoff 2026-11-30, C2; brief §3.9, FR-1.12).

WHAT: maps each generated past-decision summary (data/output/precedents/precedents.jsonl) to an index
      document: filterable facts (permit type, outcome, district, date) plus the summary as text, and
      (D-057) the typed facts `find_precedents` compares on: main quantity, distance to the protected-area
      edge and its band, land use, outcome reason. These were only words in the summary before, which
      search can match but not compare ("62,000 is within 25% of 66,000").
WHY:  officers and the agent look up similar past decisions for context. Precedents are not rules:
      every one carries usage = "context_only_not_a_rule", and search_rules never queries this index.
      They aren't SharePoint documents; the brief stores them in AI Search (§3.9).
Vectors are added by build_indexes.py. Exercise content: fictional data.
"""
from __future__ import annotations

import json

from src.common.graph_client import ROOT
from src.common.precedent_facts import MAIN_QUANTITY, UNIT, distance_band, driver_from_key_factors

SOURCE = ROOT / "data" / "output" / "precedents" / "precedents.jsonl"


def documents() -> list[dict]:
    """One index document per precedent, with only the fields precedents.json defines."""
    out = []
    for line in SOURCE.read_text().splitlines():
        p = json.loads(line)
        site = p["site_characteristics"]
        out.append({
            "id": p["id"], "decision_id": p["decision_id"],
            "permit_type": p["permit_type"], "outcome": p["outcome"], "activity": p["activity"],
            "decision_date": p["decision_date"] + "T00:00:00Z",   # Search dates need a time and zone
            "language": p["language"], "usage": p["usage"], "cites_superseded": p["cites_superseded"],
            "district": p["site_characteristics"]["district"],    # nested in the source: lifted to filter on
            "clauses_cited": p["clauses_cited"], "key_factors": p["key_factors"],
            "summary": p["summary"],   # the text searched and embedded
            # D-057: typed facts for the re-ranking in code (same definitions as the tool's side).
            "main_quantity": float(p["quantities"][MAIN_QUANTITY[p["permit_type"]]]),
            "main_quantity_unit": UNIT[p["permit_type"]],
            "edge_distance_m": round(float(site["edge_distance_m"]), 1),
            "distance_band": distance_band(float(site["edge_distance_m"])),
            "land_use": site["land_use"],
            "outcome_driver": driver_from_key_factors(p["key_factors"]),
        })
    return out
