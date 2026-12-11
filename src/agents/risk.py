"""The Risk step: add up the weights of the risk factors that are true, pick the tier, the reviewer and the
recommendation (Part D step D3c; §3.8 Risk agent; FR-1.13; A-16; D-087, D-095).

WHAT: `assess(inputs, config)` → RiskResult, then `record(store, run_id, ...)` writes it.
        1. each ACTIVE factor in config.risk_factors is true or false, from facts gathered earlier in the run:
             prior_refusal          applicant history: prior refusals > 0              (Records)
             open_enforcement       applicant history: open enforcement cases > 0      (Records)
             in_buffer              buffer_check said within_buffer                    (Compliance)
             finding_not_met        any finding not_met                                (Compliance)
             multiple_unclear       two or more findings unclear                       (Compliance)
             high_abstraction       PT-2 and declared abstraction > config threshold   (Intake: the form)
             low_confidence_fields  any field below the confidence threshold           (Intake)
           A factor code the code doesn't know → RiskConfigUnreadable: a person must look (fail closed, like the
           completeness rules); it is never skipped.
        2. score = sum of the weights of the true factors; tier = the highest tier whose min_score ≤ score;
           route_to_role = that tier's approver_role (config.risk_tiers).
        3. recommendation: any not_met → refuse; proposed conditions → approve_with_conditions; else approve.
           Suspected injection → no recommendation, the officer decides from the findings (D-087). No rule
           covers the activity → no recommendation either: the rules can't support one (D-095).
        Incomplete pack: no score and no tier (no assessment, A-34); recommendation request_information; routed to
        the lowest tier's approver (`incomplete_outcome`).
      Every factor is written to work.risk_scores (value 1 or 0, weighted score), so the officer sees what was
      checked as well as what counted; the total, tier, recommendation and route go to work.case_outcomes.
WHY:  the brief asks for an explainable tier from explicit weights (FR-1.13), not a model's impression. The weights
      and tiers live in config, owned by the policy owner (§3.10), so changing one needs no release.

FLOW (real example: case UC1-P1-006, PT-1, complete):
      facts      prior refusals 0, open enforcement 0 (Records); within_buffer false (buffer_check); findings:
                 licence_validity not_met, 3 met (Compliance); no low-confidence field; PT-1, so no abstraction factor
      factors    finding_not_met 1 × 2.0 = 2.0; the other six 0
      tier       2.0 ≥ medium's 1.0, < high's 3.0 → medium → technical_reviewer
      recommend  a not_met finding → refuse (the PM10 monitoring condition proposed doesn't change that)
      written    7 rows in work.risk_scores (finding_not_met 1 → 2.0, six at 0); case_outcomes medium, 2.0, refuse
      An incomplete pack (A2, UC1-P2-023) never gets here: request_information, no tier, technical_reviewer.

TESTS (tests/agents/test_steps.py):
  - all 81 complete packs, history from the registry and the buffer from buffer_check, findings and conditions
    from the labels (Compliance is D3d): factors, score, tier, route and recommendation equal the labels;
  - an injection case keeps its tier and route but gets no recommendation; so does a case whose activity no
    rule covers (A5, D-095);
  - incomplete: request_information, no tier; an unknown factor code in config → RiskConfigUnreadable;
  - an inactive factor is not counted; every factor written to risk_scores with value 0 or 1.
Exercise content: fictional data.
"""
from __future__ import annotations

from dataclasses import dataclass, field


class RiskConfigUnreadable(Exception):
    """config.risk_factors names a factor this code can't compute: a person must check the case."""


@dataclass(frozen=True)
class RiskInputs:
    permit_type: str
    prior_refusals: int
    open_enforcement_cases: int
    within_buffer: bool
    verdicts: tuple[str, ...]               # one per finding: met | not_met | unclear
    declared_abstraction: float | None      # m3/yr from the application form (PT-2)
    low_confidence: bool
    conditions: tuple[str, ...] = ()
    injection_suspected: bool = False
    activity_not_covered: bool = False      # no rule covers the activity (Compliance, D-095)


@dataclass(frozen=True)
class RiskResult:
    factors: dict[str, bool]
    weights: dict[str, float]
    score: float
    tier: str
    route_to_role: str
    recommendation: str | None
    active: list[str] = field(default_factory=list)


def _facts(i: RiskInputs, high_abstraction: float) -> dict[str, bool]:
    return {
        "prior_refusal": i.prior_refusals > 0,
        "open_enforcement": i.open_enforcement_cases > 0,
        "in_buffer": i.within_buffer,
        "finding_not_met": "not_met" in i.verdicts,
        "multiple_unclear": i.verdicts.count("unclear") >= 2,
        "high_abstraction": i.permit_type == "PT-2" and (i.declared_abstraction or 0) > high_abstraction,
        "low_confidence_fields": i.low_confidence,
    }


def recommendation(verdicts, conditions, injection_suspected: bool, activity_not_covered: bool = False) -> str | None:
    rec = "refuse" if "not_met" in verdicts else "approve_with_conditions" if conditions else "approve"
    return None if injection_suspected or activity_not_covered else rec


def assess(i: RiskInputs, config) -> RiskResult:
    facts = _facts(i, config.threshold("high_abstraction_risk_m3_per_year"))
    factors = [f for f in config.risk_factors() if f["active"]]
    unknown = sorted(f["factor_code"] for f in factors if f["factor_code"] not in facts)
    if unknown:
        raise RiskConfigUnreadable(f"Risk factor(s) {', '.join(unknown)} can't be computed; a person must set the tier.")
    weights = {f["factor_code"]: f["weight"] for f in factors}
    used = {c: facts[c] for c in weights}
    score = sum(w for c, w in weights.items() if used[c])
    tiers = sorted(config.risk_tiers(), key=lambda t: t["min_score"])
    tier = [t for t in tiers if score >= t["min_score"]][-1]
    return RiskResult(factors=used, weights=weights, score=score, tier=tier["tier"], route_to_role=tier["approver_role"],
                      recommendation=recommendation(i.verdicts, i.conditions, i.injection_suspected,
                                                     i.activity_not_covered),
                      active=sorted(c for c, v in used.items() if v))


def incomplete_outcome(config) -> dict:
    """No assessment on an incomplete pack (A-34): the RFI goes to the lowest tier's approver."""
    first = min(config.risk_tiers(), key=lambda t: t["min_score"])
    return {"completeness_verdict": "incomplete", "risk_tier": None, "total_risk_score": None,
            "recommendation": "request_information", "route_to_role": first["approver_role"]}


def record(store, run_id, r: RiskResult) -> None:
    store.add_risk(run_id, [{"factor_code": c, "factor_value": 1 if v else 0, "weighted_score": r.weights[c] if v else 0}
                            for c, v in r.factors.items()])
    store.add_outcome(run_id, completeness_verdict="complete", risk_tier=r.tier, total_risk_score=r.score,
                      recommendation=r.recommendation, route_to_role=r.route_to_role)
