r"""Tool `find_precedents`: up to 3 past decisions most like this case, as context for the officer, never
as rules (FR-1.12; §3.8 Records/Drafting; D-044; D-057; P5).

WHAT: searches past decisions of the same permit type made BEFORE the application date for the activity
      plus the issue the rule check found; then re-orders the candidates in code on the officer's
      similarity criteria (A-26) and returns the top 3 with the reasons each one is similar.
WHY:  PB-001 showed a facts-only search matches the district and the wording, not what makes a decision
      comparable: P2-004 (66,000 m3/yr, over the limit) got three approvals from its own district.
      D-057: (a) query with what is known after the rule check, no district; (b) compare typed facts in
      code, which search can't ("62,000 is within 25% of 66,000"). Ties go to the SAME OUTCOME REASON:
      an officer drafting a refusal needs refusals for that reason. Every result says
      usage = "context_only_not_a_rule" (T10): a precedent may explain, never decide.
      Search here is hybrid (keyword + vector) WITHOUT the semantic ranker: its order is replaced by the
      code's anyway, so it would only spend the Free tier's semantic quota.

FLOW (real example: case UC1-P2-004, PT-2, submitted 16 October 2026):

  1. HTTP in      POST /api/tools/find_precedents
                  {"call_context": {"case_id": "UC1-P2-004"}, "activity": "industrial process water well",
                   "main_quantity": 66000,
                   "findings": [{"requirement": "abstraction_cap", "verdict": "not_met"},
                                {"requirement": "survey_age", "verdict": "not_met"}, ...]}
                  (activity and quantity from the application form; findings from the Compliance step)
  2. Validate     activity 1–200 chars; requirement like "abstraction_cap"; verdict met | not_met | unclear.
  3. Case facts   deps.cases.get(...) → PT-2, 2026-10-16, site SITE-…  (D-052)
                  deps.registry: the case's site → land use "coastal", lat/lon; protected areas →
                  nearest edge 16,447 m → band "far" (same function as buffer_check).
  4. Reasons      findings → drivers ["cap", "survey update"] (src/common/precedent_facts.py).
  5. Search       precedents-dev, filter permit_type eq 'PT-2' and decision_date lt 2026-10-16 (no hindsight),
                  query "industrial process water well; quantity above the limit, refused; hydrogeological
                  survey out of date", keyword + vector, up to 50 candidates. Search down → 503, retryable.
  6. Score        per candidate: same activity +4, same reason +3, same band +2, quantity within 25% +2,
                  same land use +1 (A-26). PREC-0056 (process water well, 62,000, cap, far, coastal) → 12.
  7. Order        score, then same reason first (D-057 tie-break), then search order. Four candidates tie
                  at 7: PREC-0042 and 0045 (refused, cap) go before PREC-0053 and 0079 (approved).
  8. Output       3 precedents: id, decision date, outcome, summary, facts, score, why_similar
                  ["same outcome reason: cap", "quantity 62,000 m3/yr within 25% of 66,000", ...],
                  cites_superseded flag; plus the case facts used and the scoring rule.
  9. HTTP out     runner: 200 + JSON + one log line.

TESTS (tests/tools/test_find_precedents.py, offline: labels + registry CSVs + FakePrecedents over the 60 records):
  - P2-004: PREC-0056 first; the tie at 7 goes to the refused "cap" decisions (0042, 0045), not the approvals;
  - nothing decided on or after the application date, nothing of the other permit type, ever;
  - the search request: filter has the date and permit type, query has the issue words and no district,
    no semantic ranker;
  - findings → reasons: not_met → its driver; only unclear → monitoring; nothing open → all met;
  - every result carries usage context_only_not_a_rule and why_similar; superseded citations flagged;
  - bad input → 400 (unknown verdict, extra field, empty activity); search down → 503;
  - all 20 gold cases run (overlap reported, not asserted: the proxy shares the criteria, D-057).
Exercise content: fictional data.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field

from src.common.precedent_facts import DRIVER_WORDS, UNIT, distance_band, drivers_from_findings
from src.tools.buffer_check import nearest_area
from src.tools.contracts import CallContext, Strict, ToolFailure, ToolMeta

NAME = "find_precedents"
# Candidates handed to the code's re-ranking. 50 (not 20): the hybrid merge (RRF) favours documents found by
# BOTH keyword and vector search, so a decision that is #1 on keywords but outside the vector top k can fall
# just below a short cut (P1-011, design half: PREC-0100 was 21st of 20). A permit type has ~30 earlier
# decisions, so 50 lets the code see all of them; ranking is the code's job, search only gathers (PB-002).
CANDIDATES = 50
# A-26: the officer's similarity criteria, as points. Fixed by the assumption, not tuned to the gold set.
WEIGHTS = {"activity": 4, "reason": 3, "band": 2, "quantity": 2, "land_use": 1}
QUANTITY_TOLERANCE = 0.25
SELECT = ("id,decision_id,decision_date,outcome,activity,summary,usage,cites_superseded,clauses_cited,"
          "main_quantity,main_quantity_unit,edge_distance_m,distance_band,land_use,outcome_driver,permit_type")


class Finding(Strict):
    requirement: str = Field(pattern=r"^[a-z0-9_]{3,40}(:[a-z0-9_]{3,40})?$", description="e.g. 'abstraction_cap', 'buffer_distance'.")
    verdict: Literal["met", "not_met", "unclear"]


class FindPrecedentsInput(Strict):
    call_context: CallContext
    activity: str = Field(min_length=1, max_length=200, description="The activity as on the application form.")
    main_quantity: float | None = Field(None, ge=0, description="PT-1: PM10 t/yr; PT-2: abstraction m3/yr (from the form).")
    findings: list[Finding] = Field(default_factory=list, max_length=30,
                                    description="The Compliance step's findings; they decide the outcome reason searched for.")
    monitoring_condition: bool = Field(False, description="True if a monitoring condition is proposed.")
    top: int = Field(3, ge=1, le=5)


class PrecedentFacts(Strict):
    main_quantity: float | None
    unit: str | None
    edge_distance_m: float | None
    distance_band: str | None
    land_use: str | None
    outcome_reason: str | None


class Precedent(Strict):
    id: str
    decision_id: str
    decision_date: date
    outcome: str
    activity: str
    summary: str = Field(description="Past decision, written for officers. Context only: never cite it as a rule.")
    facts: PrecedentFacts
    score: float
    why_similar: list[str]
    cites_superseded: bool = Field(description="True = it relied on a rule version that is no longer in force.")
    clauses_cited: list[str]
    usage: Literal["context_only_not_a_rule"] = "context_only_not_a_rule"


class CaseFacts(Strict):
    """What the case was compared on: shown so an officer can see why these precedents came back."""
    activity: str
    main_quantity: float | None
    unit: str
    distance_band: str | None
    edge_distance_m: float | None
    land_use: str | None
    outcome_reasons: list[str]
    decided_before: date


class FindPrecedentsOutput(Strict):
    meta: ToolMeta
    case_facts: CaseFacts
    query: str
    candidates_considered: int
    precedents: list[Precedent]
    scoring: str = ("same activity +4, same outcome reason +3, same distance band +2, main quantity within 25% +2, "
                    "same land use +1 (A-26); ties: same outcome reason first (D-057)")
    usage: Literal["context_only_not_a_rule"] = "context_only_not_a_rule"


def _norm(text: str | None) -> str:
    return " ".join((text or "").lower().split())


def precedent_filter(permit_type: str, day: date) -> str:
    # Both values come from the case record and match fixed patterns (T6): PT-n and an ISO date.
    return f"permit_type eq '{permit_type}' and decision_date lt {day.isoformat()}T00:00:00Z"


def score(c: dict, facts: CaseFacts) -> tuple[float, bool, list[str]]:
    """Points, whether the outcome reason matches, and the reasons in words."""
    why, pts = [], 0.0
    if _norm(c.get("activity")) == _norm(facts.activity):
        pts += WEIGHTS["activity"]; why.append(f"same activity: {c['activity']}")
    same_reason = c.get("outcome_driver") in facts.outcome_reasons
    if same_reason:
        pts += WEIGHTS["reason"]; why.append(f"same outcome reason: {c['outcome_driver']}")
    if facts.distance_band and c.get("distance_band") == facts.distance_band:
        pts += WEIGHTS["band"]; why.append(f"same distance band: {facts.distance_band}")
    q, mine = c.get("main_quantity"), facts.main_quantity
    if q is not None and mine and abs(float(q) - mine) <= QUANTITY_TOLERANCE * mine:
        pts += WEIGHTS["quantity"]
        why.append(f"quantity {float(q):,.6g} {facts.unit} within 25% of {mine:,.6g}")
    if facts.land_use and c.get("land_use") == facts.land_use:
        pts += WEIGHTS["land_use"]; why.append(f"same land use: {facts.land_use}")
    return pts, same_reason, why


def _case_facts(inp: FindPrecedentsInput, case, deps) -> CaseFacts:
    site = None
    if case.applicant_id and case.site_id:
        site = next((s for s in deps.registry.sites(case.applicant_id) if s["site_id"] == case.site_id), None)
    edge = None
    if site:
        areas = deps.registry.protected_areas()
        if areas:
            edge = round(nearest_area(areas, float(site["latitude"]), float(site["longitude"]))[1], 1)
    return CaseFacts(
        activity=inp.activity, main_quantity=inp.main_quantity, unit=UNIT[case.permit_type],
        distance_band=distance_band(edge), edge_distance_m=edge, land_use=site["land_use"] if site else None,
        outcome_reasons=drivers_from_findings([(f.requirement, f.verdict) for f in inp.findings], inp.monitoring_condition),
        decided_before=case.application_date)


def find_precedents(inp: FindPrecedentsInput, deps) -> FindPrecedentsOutput:
    case = deps.cases.get(inp.call_context.case_id)
    facts = _case_facts(inp, case, deps)
    query = "; ".join([inp.activity] + [DRIVER_WORDS[d] for d in facts.outcome_reasons])   # no district (D-057 a)
    body = {"search": query,
            "vectorQueries": [{"kind": "vector", "vector": deps.embedder.embed(query), "fields": "summary_vector",
                               "k": CANDIDATES}],
            "filter": precedent_filter(case.permit_type, case.application_date),
            "top": CANDIDATES, "select": SELECT}
    hits = deps.precedents.query(body)
    day = case.application_date.isoformat()
    # Second lock (T5): even if the index returned something it shouldn't, it doesn't leave the tool.
    hits = [h for h in hits if h.get("permit_type") == case.permit_type and str(h["decision_date"])[:10] < day]
    if not hits:
        raise ToolFailure.not_found("No earlier decisions of this permit type were found.")

    ranked = []
    for rank, h in enumerate(hits):
        pts, same_reason, why = score(h, facts)
        ranked.append((-pts, not same_reason, rank, h, pts, why))   # D-057: score, then same reason, then search order
    ranked.sort(key=lambda r: r[:3])
    out = []
    for *_, h, pts, why in ranked[: inp.top]:
        if h.get("cites_superseded"):
            why = why + ["note: it relied on a rule version no longer in force; check the current one"]
        out.append(Precedent(
            id=h["id"], decision_id=h["decision_id"], decision_date=str(h["decision_date"])[:10], outcome=h["outcome"],
            activity=h["activity"], summary=h["summary"], score=pts, why_similar=why,
            cites_superseded=bool(h.get("cites_superseded")), clauses_cited=h.get("clauses_cited") or [],
            facts=PrecedentFacts(main_quantity=h.get("main_quantity"), unit=h.get("main_quantity_unit"),
                                 edge_distance_m=h.get("edge_distance_m"), distance_band=h.get("distance_band"),
                                 land_use=h.get("land_use"), outcome_reason=h.get("outcome_driver"))))
    return FindPrecedentsOutput(meta=ToolMeta.now(NAME), case_facts=facts, query=query,
                                candidates_considered=len(hits), precedents=out)
