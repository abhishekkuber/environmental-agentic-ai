"""Tool `get_applicant_history`: what the registry knows about the case's applicant (FR-1.11; §3.8 Records agent).

WHAT: the applicant's type and name, their sites, licences (with days of validity left after the
      application date), prior decisions made BEFORE the application date, open cases, and two counts
      the risk tier uses (prior refusals, open enforcement cases; A-16).
WHY:  the Records agent must surface relevant history and open cases using read-only, parameterised
      lookups (FR-1.11), returning only the fields a case needs (§3.8). The applicant is taken from the
      case record, not from the caller, so the tool can't be used to browse other applicants (T4). That
      is stricter than the handoff's draft (which took an applicant ID and checked it): there's nothing
      to check if the caller can't name one.

FLOW (real example: case UC1-P1-001, PT-1, submitted 20 July 2026):

  1. HTTP in      POST /api/tools/get_applicant_history  {"call_context": {"case_id": "UC1-P1-001"}}
  2. Validate     runner → GetApplicantHistoryInput: only call_context is allowed. Adding
                  "applicant_id": "APP-0001" → 400 invalid_input (no browsing other applicants).
  3. Case facts   deps.cases.get("UC1-P1-001") → applicant_id, application_date 2026-07-20 (D-052).
                  No applicant on the case → 404 not_found.
  4. Registry     deps.registry (REGISTRY_SOURCE: csv now, sql in Azure), each call parameterised:
                    applicant(id)   → registry.v_applicant_history (no nationality / ID number / contacts)
                    sites(id), licences(id) → registry.v_site_licences
                    decisions(id)   → registry.v_prior_decisions
                    open_cases(id)  → registry.v_open_cases (status open)
                  Applicant not in the registry → 404 not_found. Database down → 503, retryable.
  5. Compute      - licences: days_valid_after_application = expiry_date − application_date
                    (e.g. expiry 2027-06-04, applied 2026-08-17 → 291);
                  - prior decisions: keep only decision_date < application_date (no hindsight);
                  - counts: prior_refusals (here 1: DEC-0010, refused 2026-02-16), open_enforcement_cases.
                  Here: APP-0233 Bray Water Services LLC, licence TL-181685 valid 577 days after applying.
  6. Output       meta + applicant, sites, licences, prior_decisions, open_cases, counts.
  7. HTTP out     runner: 200 + JSON + one log line.

TESTS (tests/tools/test_a2_registry_tools.py, offline: labels + registry CSVs):
  - all 105 labelled packs: prior-refusal and open-enforcement counts match the labels' risk factors;
  - licence days_valid_after_application = the labels' "(N days after the application date)" (≥ 80 cases);
  - UC1-P1-001: only the 2026-02-16 refusal, nothing dated after the application date (no hindsight);
  - no personal fields in the output (nationality, national ID, e-mail, phone, company reg. no.);
  - asking for another applicant ("applicant_id") → 400;
  - SqlRegistry uses the views with a parameter; a SQL outage → retryable 503.
Exercise content: fictional data.
"""
from __future__ import annotations

from datetime import date

from pydantic import Field

from src.tools.contracts import ApplicantId, CallContext, SiteId, Strict, ToolFailure, ToolMeta

NAME = "get_applicant_history"


class GetApplicantHistoryInput(Strict):
    """Only the call context: the applicant is the case's own applicant."""
    call_context: CallContext


class Applicant(Strict):
    applicant_id: ApplicantId
    applicant_type: str
    name: str = Field(description="Registered name; compare with the licence holder name (A-27).")


class Site(Strict):
    site_id: SiteId
    plot_id: str
    district: str | None
    land_use: str
    latitude: float
    longitude: float


class Licence(Strict):
    licence_number: str
    licence_type: str
    holder_name: str
    issue_date: date
    expiry_date: date
    status: str
    days_valid_after_application: int = Field(description="Expiry date minus the application date; negative = expired before applying.")


class PriorDecision(Strict):
    decision_id: str
    site_id: str
    permit_type: str
    decision_date: date
    outcome: str
    reason_summary: str | None
    clauses_cited: list[str]


class OpenCase(Strict):
    open_case_id: str
    site_id: str | None
    case_type: str
    opened_date: date
    summary: str | None


class HistoryCounts(Strict):
    """Explicit inputs to the risk tier (A-16): shown to the officer with their source rows."""
    prior_refusals: int
    open_enforcement_cases: int


class GetApplicantHistoryOutput(Strict):
    meta: ToolMeta
    applicant: Applicant
    sites: list[Site]
    licences: list[Licence]
    prior_decisions: list[PriorDecision] = Field(description="Only decisions made before the application date.")
    open_cases: list[OpenCase]
    counts: HistoryCounts


def get_applicant_history(inp: GetApplicantHistoryInput, deps) -> GetApplicantHistoryOutput:
    case = deps.cases.get(inp.call_context.case_id)
    if not case.applicant_id:
        raise ToolFailure.not_found("This case has no applicant recorded.")
    reg, day = deps.registry, case.application_date
    a = reg.applicant(case.applicant_id)
    if a is None:
        raise ToolFailure.not_found("The case's applicant is not in the registry.")

    as_date = lambda v: v if isinstance(v, date) else date.fromisoformat(str(v)[:10])
    licences = [Licence(**{**l, "days_valid_after_application": (as_date(l["expiry_date"]) - day).days})
                for l in reg.licences(case.applicant_id)]
    decisions = [PriorDecision(decision_id=d["decision_id"], site_id=d["site_id"], permit_type=d["permit_type"].strip(),
                               decision_date=d["decision_date"], outcome=d["outcome"],
                               reason_summary=d["reason_summary_en"], clauses_cited=d["clauses_cited"])
                 for d in reg.decisions(case.applicant_id) if as_date(d["decision_date"]) < day]   # no hindsight
    open_cases = [OpenCase(**o) for o in reg.open_cases(case.applicant_id)]
    return GetApplicantHistoryOutput(
        meta=ToolMeta.now(NAME),
        applicant=Applicant(applicant_id=a["applicant_id"], applicant_type=a["applicant_type"], name=a["name_en"]),
        sites=[Site(**{k: (float(v) if k in ("latitude", "longitude") else v) for k, v in s.items()})
               for s in reg.sites(case.applicant_id)],
        licences=licences, prior_decisions=decisions, open_cases=open_cases,
        counts=HistoryCounts(prior_refusals=sum(d.outcome == "refused" for d in decisions),
                             open_enforcement_cases=sum(o.case_type == "enforcement" for o in open_cases)),
    )
