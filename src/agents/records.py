"""The Records step: the applicant's history, and similar past decisions as context (Part D step D3c; §3.8 Records
agent; FR-1.12; A-16).

WHAT: two calls, at two moments of the run:
        history(tools)                         get_applicant_history → refusals, open enforcement cases, licences.
                                               Runs right after Intake, on complete packs only (A-34).
        precedents(tools, intake, findings)    find_precedents → up to 3 past decisions, ranked by similarity.
                                               Runs once Compliance has its findings, because the ranking uses
                                               them ("same outcome reason +3"; the tool says "call AFTER the
                                               compliance findings are known"). Still the Records agent's call.
      Plain code, no model. Nothing is written to work.*: the history feeds Risk, the precedents feed Drafting
      (Part E); the audit ledger names the precedent IDs returned.
WHY:  risk needs explicit, explainable inputs (FR-1.13: prior refusals and open enforcement are two of the seven
      weighted factors). Precedents are context for the officer, never a rule (FR-1.12): the tool marks each one
      "context_only_not_a_rule", and Compliance never sees them.

FLOW (real example: case UC1-P2-004, a process water well, 66,000 m3/yr):
      history     → applicant APP-0202 (company), prior_refusals 0, open_enforcement_cases 0
      (Compliance) → abstraction_cap not_met, survey_age not_met, the other 4 met
      precedents  → activity "industrial process water well", main quantity 66000, those 6 findings
                  → DEC-0056 score 12 (same activity, same reason "cap", same band, 62,000 within 25%, same land
                    use), then DEC-0042 and DEC-0045 at 7 (same reason, band, quantity).

TESTS (tests/agents/test_steps.py): on all 81 complete packs the history's counts give the labels' prior_refusal and
      open_enforcement factors; precedents pass the activity, the main quantity (PM10 for PT-1, abstraction for PT-2)
      and the findings, and return at most 3, each marked context only.
Exercise content: fictional data.
"""
from __future__ import annotations

AGENT = "records"
MAIN_QUANTITY = {"PT-1": "pm10_t_per_year", "PT-2": "abstraction_m3_per_year"}


def history(tools) -> dict:
    return tools.call(AGENT, "records.history", "get_applicant_history")


def precedents(tools, intake, permit_type: str, findings: list[dict], monitoring_condition: bool = False) -> list[dict]:
    declared = intake.field("C1", "declared") or {}
    q = declared.get(MAIN_QUANTITY[permit_type])
    out = tools.call(AGENT, "records.precedents", "find_precedents",
                     activity=intake.field("C1", "activity_description") or "unknown activity",
                     main_quantity=q, monitoring_condition=monitoring_condition,
                     findings=[{"requirement": f["requirement"], "verdict": f["verdict"]} for f in findings])
    return out["precedents"]
