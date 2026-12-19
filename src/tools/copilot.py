"""The officer copilot's three tools: case summary, finding evidence, submit review (Part G step G1; D-121 to D-125).

WHAT: three tools that Copilot Studio calls through the custom connector, signed in as the officer (D-122):
        get_case_summary(case_id)                     the case's latest run: outcome, risk and its factors, findings
                                                      (verdict, rationale, clauses), proposed conditions, missing
                                                      checklist items, draft links, and whether it is ready for review
        get_finding_evidence(case_id, requirement_code)  one finding in full: rationale, the field it rests on (document,
                                                      field, value, page, confidence) and each citation (clause,
                                                      version, quote, quote verified, in force on the application date)
        submit_review(case_id, run_id, outcome, reason, feedback)  checks the review and returns exactly what the flow
                                                      "Review and approval" needs (officer from the token, run ID in
                                                      capitals, feedback as the JSON its Parse JSON step reads)
      Every call: (1) the officer comes from the token (src/tools/officer.py); (2) the case's department must be one of
      theirs, otherwise the refusal is written to the ledger (`copilot.access_denied`) and the answer is 403
      `not_your_department`; (3) one ledger row per successful call (`copilot.case_viewed`, `copilot.evidence_viewed`,
      `copilot.review_submitted`) through audit.record_copilot_event (infra/sql/copilot.sql, D-124). The ledger row is
      written BEFORE anything is returned: if it can't be written, nothing is shown (503, retry), so no officer access
      goes unrecorded.
      The review state (not_submitted, submitted, returned, decided) comes from the ledger rows about the run (Part F's
      decision row, the copilot's submission row): the run's own status stays awaiting_review after a decision.
      submit_review refuses (409 `not_ready`) a run that isn't the case's latest, isn't waiting for review, is already
      decided, or has no
      letter to send (a run with no AI recommendation, as A5: the flow's letter step would fail); it refuses (400) an
      unknown or repeated finding code, an edit or reject without a reason, an RFI run with any outcome but
      request_information (its only letter is the RFI letter) or the reverse, and a missing reason on a high-risk case or
      when the officer's outcome differs from the agent's recommendation (§3.14). A differing outcome also returns a
      warning: the drafted letter states the agent's outcome, so the officer edits the Word letter before approval.
      submit_review does NOT start the approval: the copilot's agent flow does, with this tool's output (D-125). Whether
      the case is already under approval is known only in Dataverse, so the flow's guard `Case is ready` refuses a second
      submission while it is under approval (Part F, D-119); a "submitted" run is not refused here, so a submission whose
      approval never started (a failed flow run) can be sent again.
WHY:  FR-1.15 (summary, "why" questions, evidence drill-down, accept/edit/reject without leaving the copilot) and FR-1.16
      (edits and rejection reasons as structured feedback); A7 (refused and logged); §3.10 (the officer's identity reaches
      the tools). The copilot's model answers only from these results (D-127), so they carry the stored rationale and the
      quote exactly as checked by Compliance; nothing here is generated.
FLOW (example, A1 in G6, reviewer.air):
      get_case_summary("UC1-PT1-000013") → officer reviewer.air@…, departments {air_industrial} → v_copilot_case: latest
      run, air_industrial, awaiting_review, approve, low → department ok → findings and details read → ledger row
      copilot.case_viewed → summary with review_ready true and the pack and letter links.
      submit_review(case, run, "approve", "Standard conditions", [{waste_storage, reject, "bund drawing missing"}, …]) →
      checks pass → ledger copilot.review_submitted (reason hashed) → {officer, case_id, run_id "CEDE8B43-…", outcome,
      reason, feedback_json '[{"requirement":"waste_storage","action":"reject","reason":"bund drawing missing"}, …]'} →
      the agent flow passes these to "Review and approval".
TESTS (tests/tools/test_copilot.py, offline with a fake source; tests/tools/test_copilot_sql.py, local SQL Server):
      a summary for the officer's own department, with the work-queue message (BF-V30), findings, factors, conditions and links; another department →
      403 and an access_denied row, no case data returned; an unknown case → 404, no row; evidence for a finding with its
      citations, an unknown requirement → 404 naming the run's requirement codes; submit: the flow's exact fields
      (run ID in capitals, feedback JSON without empty reasons), every refusal listed above, the warning for a differing
      outcome; the feedback also as one JSON text (`feedback_text`, for the Copilot Studio topic: same result, same
      reason rules, bad JSON or both forms → 400); the ledger failing → 503 and nothing returned; against SQL: A1 summary, evidence and submit write their
      rows, A2 lists its missing items and accepts only request_information. Dashboard line (D-135): each accepted
      submission logs one `uc1.review_submitted` line with the override flag and counts, no name or reason; a refused
      submission logs none.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import logging
import os
from collections import defaultdict
from typing import Annotated, Literal, Protocol
from urllib.parse import quote
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from src.tools.contracts import CaseId, Department, PermitType, Strict, ToolFailure, ToolMeta
from src.tools.officer import Officer

READY = ("awaiting_review", "rfi_drafted", "routed_to_officer")
Outcome = Literal["approve", "approve_with_conditions", "refuse", "request_information"]
RequirementCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,59}$"),
                            Field(description="The requirement code of a finding, e.g. 'waste_storage'.")]
Reason = Annotated[str, StringConstraints(max_length=1000)]


# ---------- the data the tools read and the ledger they write ----------

class CopilotSource(Protocol):
    def case(self, case_id: str) -> dict | None: ...
    def findings(self, run_id: str) -> list[dict]: ...
    def details(self, run_id: str) -> list[dict]: ...
    def record(self, event: str, officer: str, case_id: str, run_id: str | None = None,
               reason: str | None = None, note: dict | None = None) -> int: ...


class SqlCopilotSource:
    """Azure SQL through the views and procedure in infra/sql/copilot.sql (role copilot_reader). Parameterised only."""

    def __init__(self, connect=None):
        if connect is None:
            from src.common.sql import connect
        self._connect = connect

    def _rows(self, sql: str, *args) -> list[dict]:
        import pyodbc
        try:
            cur = self._connect().cursor()
            cur.execute(sql, *args)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
        except pyodbc.Error:
            raise ToolFailure.unavailable("The case database didn't answer; try again shortly.") from None

    def case(self, case_id: str) -> dict | None:
        rows = self._rows("SELECT * FROM work.v_copilot_case WHERE case_id = ?", case_id)
        return rows[0] if rows else None

    def findings(self, run_id: str) -> list[dict]:
        return self._rows("SELECT * FROM work.v_copilot_findings WHERE run_id = ? ORDER BY requirement_code, clause_id",
                          run_id)

    def details(self, run_id: str) -> list[dict]:
        return self._rows("SELECT * FROM work.v_copilot_details WHERE run_id = ? ORDER BY kind, code", run_id)

    def record(self, event, officer, case_id, run_id=None, reason=None, note=None) -> int:
        import pyodbc
        try:
            con = self._connect()
            cur = con.cursor()
            seq = cur.execute("EXEC audit.record_copilot_event @event = ?, @officer = ?, @case_id = ?, @run_id = ?, "
                              "@reason = ?, @note = ?", event, officer, case_id, run_id, reason,
                              json.dumps(note, sort_keys=True) if note else None).fetchone()[0]
            con.commit()
            return int(seq)
        except pyodbc.Error:
            raise ToolFailure.unavailable("The audit record couldn't be written, so nothing is shown; try again shortly.") from None


# ---------- models ----------

class CaseSummaryInput(Strict):
    case_id: CaseId


class FindingBrief(Strict):
    requirement_code: str
    verdict: Literal["met", "not_met", "unclear"]
    rationale: str
    clauses: list[str] = Field(description="Cited clauses with version, e.g. 'RD-01 Art.6 v2'.")
    officer_note: str | None = Field(None, description="Why a person must look (verdict 'unclear').")


class RiskFactor(Strict):
    code: str
    description: str
    value: float
    weighted_score: float


class Condition(Strict):
    text: str
    clause: str | None = None


class ChecklistGap(Strict):
    item_code: str
    status: Literal["missing", "invalid"]
    reason: str | None = None


class DraftLink(Strict):
    kind: Literal["decision_pack", "rfi_letter", "decision_letter"]
    path: str = Field(description="Path in the SharePoint site, e.g. Drafts/air_industrial/<case>/<file>.docx.")
    url: str | None = Field(None, description="Link that opens the file, when the site address is configured.")


class CaseSummaryOutput(Strict):
    case_id: str
    permit_type: PermitType
    department: Department
    run_id: UUID
    run_status: str
    review_ready: bool = Field(description="True when this run is waiting for the officer's review (not yet decided).")
    review_state: Literal["not_submitted", "submitted", "returned", "decided"] = Field(
        description="From the audit record: not_submitted; submitted (an officer's review went to approval); returned "
                    "(the approver sent it back, it can be resubmitted); decided (approved, letter sent).")
    completeness: str | None
    recommendation: Outcome | None = Field(description="The agent's recommendation, for the officer to judge. "
                                                       "Empty when the agent made none (the case went to an officer).")
    risk_tier: str | None
    total_risk_score: float | None
    approver_role: str | None
    work_queue_reason: str | None
    work_queue_message: str | None = Field(description="Why the case went to a person, in plain words, as the agent "
                                                       "recorded it. Empty when it didn't. Give this with the reason code.")
    findings: list[FindingBrief]
    risk_factors: list[RiskFactor]
    proposed_conditions: list[Condition]
    checklist_gaps: list[ChecklistGap]
    drafts: list[DraftLink]
    meta: ToolMeta


class FindingEvidenceInput(Strict):
    case_id: CaseId
    requirement_code: RequirementCode


class EvidenceField(Strict):
    document_type: str | None
    field: str
    value: str | None
    page: int | None
    confidence: float | None
    low_confidence: bool


class Citation(Strict):
    rule_document: str
    clause: str
    version: str
    quote: str = Field(description="The rule's words, exactly as checked against the rule text.")
    quote_verified: bool
    in_force_on_application_date: bool


class FindingEvidenceOutput(Strict):
    case_id: str
    run_id: UUID
    requirement_code: str
    verdict: Literal["met", "not_met", "unclear"]
    rationale: str
    evidence_note: str | None
    officer_note: str | None
    evidence: EvidenceField | None
    citations: list[Citation]
    meta: ToolMeta


class FeedbackItem(Strict):
    requirement_code: RequirementCode
    action: Literal["accept", "edit", "reject"]
    reason: Reason | None = Field(None, description="Required for edit and reject.")


class SubmitReviewInput(Strict):
    case_id: CaseId
    run_id: UUID
    outcome: Outcome
    reason: Reason | None = Field(None, description="The officer's overall reason. Required for a high-risk case and "
                                                    "when the outcome differs from the agent's recommendation.")
    feedback: list[FeedbackItem] = Field(default_factory=list, max_length=20)
    feedback_text: str | None = Field(
        None, max_length=30000,
        description="The same per-finding feedback as one JSON text, for callers that can't send a list (the Copilot "
                    "Studio topic): '[{\"requirement_code\":\"waste_storage\",\"action\":\"reject\",\"reason\":"
                    "\"bund drawing missing\"}]'. Give feedback or feedback_text, not both.")

    @model_validator(mode="before")
    @classmethod
    def _feedback_from_text(cls, data):
        """feedback_text → feedback, checked by the same FeedbackItem rules (BF-G14)."""
        if not isinstance(data, dict) or not (data.get("feedback_text") or "").strip():
            return data
        if data.get("feedback"):
            raise ValueError("Give feedback or feedback_text, not both.")
        try:
            items = json.loads(data["feedback_text"])
        except json.JSONDecodeError as exc:
            raise ValueError(f"feedback_text is not valid JSON ({exc.msg}).") from None
        if not isinstance(items, list):
            raise ValueError("feedback_text must be a JSON list of findings.")
        return {**data, "feedback": items, "feedback_text": None}


class SubmitReviewOutput(Strict):
    officer: str = Field(description="The officer's sign-in name, from their token.")
    case_id: str
    run_id: str = Field(description="The run ID in capitals, as the case record stores it.")
    outcome: Outcome
    reason: str
    feedback_json: str = Field(description="The per-finding feedback as JSON for the approval flow.")
    warnings: list[str]
    meta: ToolMeta


# ---------- shared steps ----------

def _source(deps) -> CopilotSource:
    return deps.copilot


def _open_case(src: CopilotSource, officer: Officer, case_id: str) -> dict:
    """The case's latest run, after the department check. A refusal is written to the ledger first (A7)."""
    case = src.case(case_id)
    if case is None:
        raise ToolFailure.not_found(f"No case {case_id} has been assessed.")
    try:
        officer.require(case["department"])
    except ToolFailure:
        src.record("access_denied", officer.upn, case_id, note={
            "requested_department": case["department"], "officer_departments": sorted(officer.departments)})
        raise
    return case


def _clause(row: dict) -> str:
    return f"{row['clause_id']} v{row['clause_version']}"


def _num(v) -> float | None:
    return None if v is None else float(v)


def _url(path: str) -> str | None:
    """A link that opens the draft. The site address is SHAREPOINT_SITE_URL if set, otherwise derived from
    APPLICATIONS_WEB_URL (already on func-tools: <site>/Applications), so no new setting is needed."""
    site = os.environ.get("SHAREPOINT_SITE_URL") or os.environ.get("APPLICATIONS_WEB_URL", "").rstrip("/").rpartition("/")[0]
    return f"{site.rstrip('/')}/{quote(path)}" if site else None


def _drafts(case: dict) -> list[DraftLink]:
    out = []
    if case.get("pack_path"):
        out.append(DraftLink(kind="decision_pack", path=case["pack_path"], url=_url(case["pack_path"])))
    if case.get("letter_path"):
        out.append(DraftLink(kind=case["letter_type"], path=case["letter_path"], url=_url(case["letter_path"])))
    return out


# ---------- the tools ----------

def get_case_summary(inp: CaseSummaryInput, deps, officer: Officer) -> CaseSummaryOutput:
    src = _source(deps)
    case = _open_case(src, officer, inp.case_id)
    run = str(case["run_id"])
    by_finding: dict[str, dict] = {}
    clauses: dict[str, list[str]] = defaultdict(list)
    for r in src.findings(run):
        by_finding.setdefault(r["requirement_code"], r)
        if r.get("clause_id") and _clause(r) not in clauses[r["requirement_code"]]:
            clauses[r["requirement_code"]].append(_clause(r))
    details = src.details(run)
    src.record("case_viewed", officer.upn, inp.case_id, run)
    return CaseSummaryOutput(
        case_id=inp.case_id, permit_type=case["permit_type"], department=case["department"], run_id=run,
        run_status=case["run_status"], review_state=case.get("review_state") or "not_submitted",
        review_ready=case["run_status"] in READY and case.get("review_state") != "decided",
        completeness=case.get("completeness_verdict"), recommendation=case.get("recommendation"),
        risk_tier=case.get("risk_tier"), total_risk_score=_num(case.get("total_risk_score")),
        approver_role=case.get("route_to_role"), work_queue_reason=case.get("work_queue_reason"),
        work_queue_message=case.get("work_queue_message"),
        findings=[FindingBrief(requirement_code=code, verdict=f["verdict"], rationale=f["rationale"],
                               clauses=clauses[code], officer_note=f.get("officer_note"))
                  for code, f in by_finding.items()],
        risk_factors=[RiskFactor(code=d["code"], description=d["text"], value=float(d["value"]),
                                 weighted_score=float(d["weighted"])) for d in details if d["kind"] == "risk_factor"],
        proposed_conditions=[Condition(text=d["text"], clause=f"{d['clause_id']} v{d['clause_version']}"
                                       if d.get("clause_id") else None)
                             for d in details if d["kind"] == "condition"],
        checklist_gaps=[ChecklistGap(item_code=d["code"], status=d["kind"].removeprefix("checklist_"), reason=d["text"])
                        for d in details if d["kind"].startswith("checklist_")],
        drafts=_drafts(case), meta=ToolMeta.now("get_case_summary"))


def get_finding_evidence(inp: FindingEvidenceInput, deps, officer: Officer) -> FindingEvidenceOutput:
    src = _source(deps)
    case = _open_case(src, officer, inp.case_id)
    run = str(case["run_id"])
    rows = src.findings(run)
    mine = [r for r in rows if r["requirement_code"] == inp.requirement_code]
    if not mine:
        codes = ", ".join(sorted({r["requirement_code"] for r in rows})) or "none"
        raise ToolFailure.not_found(f"No finding '{inp.requirement_code}' in this case's latest run. Its findings: {codes}.")
    f = mine[0]
    src.record("evidence_viewed", officer.upn, inp.case_id, run, note={"requirement_code": inp.requirement_code})
    evidence = None
    if f.get("evidence_field"):
        evidence = EvidenceField(document_type=f.get("evidence_document_type"), field=f["evidence_field"],
                                 value=f.get("evidence_value"), page=f.get("evidence_page"),
                                 confidence=_num(f.get("evidence_confidence")),
                                 low_confidence=bool(f.get("evidence_low_confidence")))
    return FindingEvidenceOutput(
        case_id=inp.case_id, run_id=run, requirement_code=inp.requirement_code, verdict=f["verdict"],
        rationale=f["rationale"], evidence_note=f.get("evidence_note"), officer_note=f.get("officer_note"),
        evidence=evidence,
        citations=[Citation(rule_document=r["doc_id"], clause=r["clause_id"], version=r["clause_version"],
                            quote=r["quote"], quote_verified=bool(r["quote_verified"]),
                            in_force_on_application_date=bool(r["in_force_on_app_date"]))
                   for r in mine if r.get("clause_id")],
        meta=ToolMeta.now("get_finding_evidence"))


def _bad(message: str) -> ToolFailure:
    return ToolFailure("invalid_input", message)


REVIEW_EVENT = "uc1.review_submitted"
metrics_log = logging.getLogger("uc1.metrics")


def report_review(case_id: str, run_id: str, recommendation: str | None, note: dict) -> None:
    """The officer-override figure for the dashboard (D-135): one JSON log line per submission, sent to Application
    Insights by the Functions host (category Function.submit_review.User). The same note as the ledger row, plus the
    agent's recommendation: codes and counts only, never the officer's name or reason (§3.11). Never raises: the
    submission is already on record in the ledger."""
    try:
        metrics_log.info(json.dumps({"event": REVIEW_EVENT, "v": 1, "case_id": case_id, "run_id": str(run_id),
                                     "recommendation": recommendation, **note}, sort_keys=True))
    except Exception:                                   # noqa: BLE001
        pass


def submit_review(inp: SubmitReviewInput, deps, officer: Officer) -> SubmitReviewOutput:
    src = _source(deps)
    case = _open_case(src, officer, inp.case_id)
    run = str(case["run_id"])
    if run.lower() != str(inp.run_id).lower():
        raise ToolFailure("not_ready", "This is not the case's latest run; ask for the case summary again and review "
                                       "the latest run.")
    if case["run_status"] not in READY:
        raise ToolFailure("not_ready", f"This run is not waiting for review (status {case['run_status']}).")
    if case.get("review_state") == "decided":
        raise ToolFailure("not_ready", "This run has already been decided and its letter sent. A new assessment is "
                                       "needed for a new decision.")
    if not case.get("letter_path"):
        raise ToolFailure("not_ready", "This run has no letter to send (the agent made no recommendation), so it can't "
                                       "go to approval from the copilot. Handle the case outside the copilot or ask for "
                                       "a new assessment.")
    reason = (inp.reason or "").strip()
    rfi = case["run_status"] == "rfi_drafted"
    if rfi != (inp.outcome == "request_information"):
        raise _bad("An incomplete application's only letter is the request for information: use request_information."
                   if rfi else "request_information needs an RFI letter, which this run doesn't have; choose another "
                               "outcome or ask for a new assessment.")
    codes = {r["requirement_code"] for r in src.findings(run)}
    seen: set[str] = set()
    for item in inp.feedback:
        if item.requirement_code not in codes:
            raise _bad(f"'{item.requirement_code}' is not a finding of this run. Its findings: {', '.join(sorted(codes))}.")
        if item.requirement_code in seen:
            raise _bad(f"'{item.requirement_code}' appears twice in the feedback.")
        seen.add(item.requirement_code)
        if item.action != "accept" and not (item.reason or "").strip():
            raise _bad(f"A reason is required to {item.action} '{item.requirement_code}'.")
    warnings = []
    differs = case.get("recommendation") is not None and inp.outcome != case["recommendation"]
    if case.get("risk_tier") == "high" and not reason:
        raise _bad("A high-risk case needs a reason for the outcome.")
    if differs:
        if not reason:
            raise _bad(f"Your outcome differs from the agent's recommendation ({case['recommendation']}): give a reason.")
        warnings.append(f"The drafted letter states the agent's outcome ({case['recommendation']}). Edit the Word letter "
                        "to match your outcome before the approver approves.")
    feedback = [{"requirement": i.requirement_code, "action": i.action,
                 **({"reason": i.reason.strip()} if (i.reason or "").strip() else {})} for i in inp.feedback]
    note = {"outcome": inp.outcome, "findings": len(feedback), "edited": sum(i.action == "edit" for i in inp.feedback),
            "rejected": sum(i.action == "reject" for i in inp.feedback), "differs_from_recommendation": differs}
    src.record("review_submitted", officer.upn, inp.case_id, run, reason=reason, note=note)
    report_review(inp.case_id, run, case.get("recommendation"), note)
    return SubmitReviewOutput(officer=officer.upn, case_id=inp.case_id, run_id=run.upper(), outcome=inp.outcome,
                              reason=reason, feedback_json=json.dumps(feedback, ensure_ascii=False),
                              warnings=warnings, meta=ToolMeta.now("submit_review"))
