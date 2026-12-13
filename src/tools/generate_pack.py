r"""Tool `generate_pack`: fill the Word template and save the draft to SharePoint `Drafts` (Part E; D-101 to D-107).

WHAT: takes the content of one draft (a decision pack, an RFI letter or a decision letter) for the case in `call_context`, fills the
      versioned Word template (src/common/word_template.py), saves it to Drafts/<department>/<case_id>/ and returns
      where it went and which template version made it. The Draft step (the brief's Drafting agent) calls it
      once per run and records the result in work.drafts (the tools stay SQL read-only).
WHY:  §3.10: generate_pack is a Function that writes a draft file; §3.8: the Drafting agent's output is a draft,
      with no send or issue capability. This tool can only write a new file into the case's own `Drafts`
      folder: it can't overwrite, send, mail or issue anything.
      The tool enforces the drafting rules itself, in code (T5), so a wrong call is refused, not rendered:
        - D-106: a decision pack either has a recommendation or carries the "No AI recommendation" banner with a
          reason, never both, never neither; "request_information" belongs in an RFI letter, not a pack;
        - FR-1.9 / D-107: a met or not-met finding must cite a clause with its version; only "unclear" may have none;
        - T4: case ID, permit type, department and application date come from the case record (D-052), not
          from the caller; links are built by the tool from the case folder and the clause, never taken as URLs;
        - D-113 (Part F): a decision letter states an outcome the pack recommended (approve, approve with
          conditions, refuse), never "request information" (that is the RFI letter); "approve with conditions"
          lists its conditions; a refusal lists its grounds, each citing a clause.

FLOW (A1, case UC1-PT1-000013, after Risk):
  1. HTTP in     POST /api/tools/generate_pack {"call_context": {"case_id": "UC1-PT1-000013", "run_id": "1f0c…",
                 "step_id": "drafting.pack"}, "draft_type": "decision_pack", "decision_pack": {summary, findings
                 [5 × {requirement_label "Trade licence validity", verdict "met", clause "RD-01 Art.4 v2", quote,
                 rationale, evidence {label "Trade licence copy (C3)", file "trade_licence.pdf", page 1,
                 fields ["expiry_date"]}}], recommendation "approve", risk_tier "low", …}}
  2. Validate    the strict models below; then the rules above (no_recommendation false and recommendation set: ok).
  3. Case        deps.cases.get → permit PT-1, department air_industrial, application date 2026-08-17.
  4. Template    deps.drafting.template("decision_pack") → bytes; template_version → "1.0".
  5. Fill        context = trusted case facts + the content; clause link → <Rules>/RD-01_v2.pdf,
                 evidence link → <Applications>/air_industrial/UC1-PT1-000013/trade_licence.pdf; fill() refuses
                 a missing placeholder value or a leftover tag.
  6. Save        Drafts/air_industrial/UC1-PT1-000013/decision_pack_UC1-PT1-000013_1f0c1a2b.docx (new file only).
  7. PDF copy    (D-104) SharePoint asked to convert the saved file; if allowed, the PDF is saved next to it;
                 if refused, Word only. Never fails the tool: the Word file is the draft.
  8. Output      {meta, draft_type, file_name, path "Drafts/air_industrial/…", web_url, template_version "1.0",
                 size_bytes, pdf_path (or null), pdf_note}.

TESTS (tests/tools/test_generate_pack.py, offline with the local store and a fake Graph):
  - A1-shaped pack: written under air_industrial/<case>/, header and case facts from the case record, the
    template version returned, every finding's clause in the document, links when the store has addresses;
  - A5-shaped pack (D-106): banner with the reason; recommendation and banner together → 400; neither → 400;
  - a met finding without a clause → 400; "request_information" in a pack → 400; no run ID → 400;
  - A2-shaped RFI letter: items in order, deadline = letter date + response days;
  - decision letter (D-113): an approval names the permit and its conditions; a refusal lists its grounds;
    "request_information", conditions missing for "approve_with_conditions", or a refusal without grounds → 400;
  - wrong content for the draft type, an unknown field, a file name with a folder → 400;
  - the same run twice → refused (never overwritten); SharePoint errors mapped (403/404/409/429/503);
  - the PDF copy (D-104): conversion refused → Word only with a note; allowed → saved next to the Word file
    (never overwritten); a conversion error → Word only; the laptop store makes none;
  - the tool list and OpenAPI include generate_pack (tests/tools/test_contracts.py).
Exercise content: fictional data.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from src.tools.contracts import CallContext, CaseContext, Strict, ToolFailure, ToolMeta

NAME = "generate_pack"
DEPARTMENT = {"air_industrial": "Air and Industrial Department", "groundwater": "Groundwater Department"}
PERMIT_NAME = {"PT-1": "Environmental NOC", "PT-2": "Groundwater well permit"}
VERDICT = {"met": "Met", "not_met": "Not met", "unclear": "Unclear"}
RECOMMENDATION = {"approve": "Approve", "approve_with_conditions": "Approve with conditions", "refuse": "Refuse"}
APPROVER = {"technical_reviewer": "Technical reviewer", "section_head": "Section head"}
AI_NOTE = {
    "ai_checked": ("The summary and the open questions were written by an AI model and checked by code; everything "
                   "else is copied from the recorded assessment."),
    "fixed_text": ("The AI's summary failed a check, so a fixed summary is shown; everything else is copied from the "
                   "recorded assessment."),
}

ClauseRef = Annotated[str, StringConstraints(pattern=r"^RD-\d{2} Art\.\d{1,3} v\d{1,2}$"),
                      Field(description="Clause with the version in force, e.g. 'RD-01 Art.4 v2'.")]
FileName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_\-. ]{0,79}\.pdf$"),
                     Field(description="A file name from list_case_documents (no folders).")]
Text = lambda n: Annotated[str, StringConstraints(max_length=n)]  # noqa: E731


class Evidence(Strict):
    label: Text(120) = Field(description="The document, e.g. 'Trade licence copy (C3)'.")
    file: FileName
    page: int | None = Field(None, ge=1, le=500)
    fields: list[Annotated[str, StringConstraints(pattern=r"^[a-z0-9_.]{1,60}$")]] = Field(default_factory=list,
                                                                                         max_length=10)


class PackFinding(Strict):
    requirement_label: Text(120)
    verdict: Literal["met", "not_met", "unclear"]
    clause: ClauseRef | None = None
    quote: Text(1500) = ""
    rationale: Text(2000)
    officer_note: Text(500) = ""
    evidence: Evidence | None = None


class RiskFactor(Strict):
    description: Text(200)
    weight: float


class Precedent(Strict):
    id: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,4}-\d{3,6}$")]
    decision_date: date
    outcome: Text(60)
    activity: Text(200)


class DecisionPackContent(Strict):
    applicant_name: Text(200)
    site_address: Text(300)
    plot_id: Text(40) = ""
    land_use: Text(40) = ""
    activity: Text(300)
    draft_date: date
    summary: Text(1500)
    summary_by: Literal["ai_checked", "fixed_text"]
    findings: list[PackFinding] = Field(min_length=1, max_length=20)
    conditions: list[Text(500)] = Field(default_factory=list, max_length=10)
    recommendation: Literal["approve", "approve_with_conditions", "refuse", "request_information"] | None
    recommendation_reason: Text(500)
    no_recommendation: bool = False
    no_recommendation_reason: Text(500) = ""
    open_questions: list[Text(500)] = Field(default_factory=list, max_length=10)
    risk_tier: Literal["low", "medium", "high"]
    risk_score: float
    approver: Literal["technical_reviewer", "section_head"]
    risk_factors: list[RiskFactor] = Field(default_factory=list, max_length=20)
    precedents: list[Precedent] = Field(default_factory=list, max_length=3)


class RfiItem(Strict):
    document: Text(120)
    code: Annotated[str, StringConstraints(pattern=r"^(C[1-4]|P[12]-[12])$")]
    found: Text(500)
    needed: Text(500)


class RfiLetterContent(Strict):
    applicant_name: Text(200)
    site_address: Text(300)
    contact_email: Text(200) = ""
    letter_date: date
    items: list[RfiItem] = Field(min_length=1, max_length=12)
    rfi_clause: Annotated[str, StringConstraints(pattern=r"^RD-\d{2} Art\.\d{1,3}$")]
    rfi_quote: Text(1500)
    response_days: int = Field(ge=1, le=90)


class LetterGround(Strict):
    requirement_label: Text(120)
    reason: Text(500)
    clause: ClauseRef


class DecisionLetterContent(Strict):
    applicant_name: Text(200)
    site_address: Text(300)
    contact_email: Text(200) = ""
    letter_date: date
    activity: Text(300)
    outcome: Literal["approve", "approve_with_conditions", "refuse"]
    conditions: list[Text(500)] = Field(default_factory=list, max_length=10)
    grounds: list[LetterGround] = Field(default_factory=list, max_length=20)


DraftType = Literal["decision_pack", "rfi_letter", "decision_letter"]


class GeneratePackInput(Strict):
    call_context: CallContext
    draft_type: DraftType
    decision_pack: DecisionPackContent | None = None
    rfi_letter: RfiLetterContent | None = None
    decision_letter: DecisionLetterContent | None = None


class GeneratePackOutput(Strict):
    meta: ToolMeta
    draft_type: DraftType
    file_name: str
    path: str = Field(description="Where the draft is, e.g. 'Drafts/air_industrial/UC1-PT1-000013/…docx'.")
    web_url: str | None = Field(None, description="The draft's SharePoint address (none on the laptop).")
    template_version: str
    size_bytes: int
    pdf_path: str | None = Field(None, description="The PDF copy, if SharePoint converted the draft (D-104).")
    pdf_note: str | None = Field(None, description="Why there is or isn't a PDF copy.")


def _bad(message: str) -> ToolFailure:
    return ToolFailure("invalid_input", message)


def check_rules(inp: GeneratePackInput) -> None:
    """The drafting rules, in code (T5). Raises invalid_input with a plain reason."""
    if inp.call_context.run_id is None:
        raise _bad("A draft belongs to an agent run: call_context.run_id is required.")
    given = {k for k in ("decision_pack", "rfi_letter", "decision_letter") if getattr(inp, k) is not None}
    if given != {inp.draft_type}:
        raise _bad(f"Give exactly the '{inp.draft_type}' content for draft_type '{inp.draft_type}'.")
    if inp.draft_type == "rfi_letter":
        return
    if inp.draft_type == "decision_letter":
        letter = inp.decision_letter
        if letter.outcome == "approve_with_conditions" and not letter.conditions:
            raise _bad("A letter granting with conditions must list the conditions (D-113).")
        if letter.outcome == "refuse" and not letter.grounds:
            raise _bad("A refusal letter must give its grounds, each citing a clause (D-113).")
        if letter.outcome != "refuse" and letter.grounds:
            raise _bad("Grounds belong only in a refusal letter (D-113).")
        return
    p = inp.decision_pack
    if p.recommendation == "request_information":
        raise _bad("An incomplete application gets an RFI letter, not a decision pack (D-106).")
    if p.no_recommendation != (p.recommendation is None):
        raise _bad("A decision pack has either a recommendation or the 'No AI recommendation' banner (D-106).")
    if p.no_recommendation and not p.no_recommendation_reason:
        raise _bad("The 'No AI recommendation' banner needs its reason (D-106).")
    for f in p.findings:
        if f.verdict != "unclear" and not f.clause:
            raise _bad(f"'{f.requirement_label}' is {f.verdict} but cites no clause: every finding cites the clause "
                       "in force (FR-1.9, D-107).")
    if p.recommendation == "approve_with_conditions" and not p.conditions:
        raise _bad("'Approve with conditions' needs the proposed conditions (D-108).")


def _base(case: CaseContext, content) -> dict:
    return dict(case_id=case.case_id, permit_type=case.permit_type, permit_name=PERMIT_NAME[case.permit_type],
                department_name=DEPARTMENT[case.department], application_date=case.application_date.isoformat(),
                applicant_name=content.applicant_name, site_address=content.site_address)


def _evidence_text(e: Evidence | None) -> str:
    if e is None:
        return "None"
    page = f", page {e.page}" if e.page else ""
    fields = f": {', '.join(e.fields)}" if e.fields else ""
    return f"{e.label} ({e.file}){page}{fields}"


def pack_context(case: CaseContext, run_id: str, p: DecisionPackContent, links) -> dict:
    findings = []
    for f in p.findings:
        findings.append(dict(
            requirement_label=f.requirement_label, verdict_label=VERDICT[f.verdict], clause=f.clause or "None",
            clause_url=links.clause(f.clause) if links and f.clause else None,
            quote=f.quote or "No clause in force covers this.", rationale=f.rationale, officer_note=f.officer_note,
            evidence=_evidence_text(f.evidence),
            evidence_url=links.evidence(case, f.evidence.file) if links and f.evidence else None))
    return {**_base(case, p),
            "plot_id": p.plot_id, "land_use": p.land_use, "activity": p.activity, "draft_date": p.draft_date.isoformat(),
            "run_label": run_id, "summary": p.summary, "ai_note": AI_NOTE[p.summary_by], "findings": findings,
            "conditions": list(p.conditions),
            "recommendation_label": RECOMMENDATION.get(p.recommendation, "No recommendation"),
            "recommendation_reason": p.recommendation_reason, "no_recommendation": p.no_recommendation,
            "no_recommendation_reason": p.no_recommendation_reason, "open_questions": list(p.open_questions),
            "risk_tier": p.risk_tier, "risk_score": p.risk_score, "approver_label": APPROVER[p.approver],
            "reason_required": p.approver == "section_head",
            "risk_factors": [r.model_dump() for r in p.risk_factors],
            "precedents": [dict(id=x.id, decision_date=x.decision_date.isoformat(), outcome=x.outcome,
                                activity=x.activity) for x in p.precedents]}


def rfi_context(case: CaseContext, r: RfiLetterContent) -> dict:
    return {**_base(case, r), "contact_email": r.contact_email, "letter_date": r.letter_date.isoformat(),
            "rfi_items": [i.model_dump() for i in r.items], "response_days": r.response_days,
            "deadline": (r.letter_date + timedelta(days=r.response_days)).isoformat(),
            "rfi_clause": r.rfi_clause, "rfi_quote": r.rfi_quote}


OUTCOME = {"approve": "Granted", "approve_with_conditions": "Granted with conditions", "refuse": "Refused"}


def letter_context(case: CaseContext, x: DecisionLetterContent) -> dict:
    grounds = [f"{g.requirement_label}: {g.reason} ({g.clause})" for g in x.grounds]
    return {**_base(case, x), "contact_email": x.contact_email, "letter_date": x.letter_date.isoformat(),
            "activity": x.activity, "outcome_label": OUTCOME[x.outcome], "is_refusal": x.outcome == "refuse",
            "conditions": list(x.conditions), "grounds": grounds,
            "decision_basis": ("This decision was made by an authorised officer of the Authority after reviewing the "
                               "assessment of your application.")}


def generate_pack(inp: GeneratePackInput, deps) -> GeneratePackOutput:
    from src.common.word_template import TemplateError, fill, template_version  # docxtpl only where drafting runs

    check_rules(inp)
    case = deps.cases.get(inp.call_context.case_id)
    run_id = str(inp.call_context.run_id)
    store = deps.drafting
    template = store.template(inp.draft_type)
    version = template_version(template)
    if inp.draft_type == "decision_pack":
        ctx, when = pack_context(case, run_id, inp.decision_pack, store.links), inp.decision_pack.draft_date
        title = f"Decision pack (draft) {case.case_id}"
    elif inp.draft_type == "rfi_letter":
        ctx, when = rfi_context(case, inp.rfi_letter), inp.rfi_letter.letter_date
        title = f"Request for information (draft) {case.case_id}"
    else:
        ctx, when = letter_context(case, inp.decision_letter), inp.decision_letter.letter_date
        title = f"Decision letter (draft) {case.case_id}"
    try:
        data = fill(template, ctx, title=title, when=when)
    except TemplateError:
        # The template in SharePoint no longer fits the content (e.g. a placeholder renamed by an editor):
        # a person must fix the template, so the case goes to the work queue rather than being retried.
        raise ToolFailure("rule_unreadable", "The Word template doesn't match the draft's content; "
                                             "the template needs checking.") from None
    file_name = f"{inp.draft_type}_{case.case_id}_{run_id[:8]}.docx"
    rel, web_url = store.save(case, file_name, data)
    pdf_rel, pdf_note = store.pdf(rel)                   # D-104: best effort; the Word file is the draft
    return GeneratePackOutput(meta=ToolMeta.now(NAME), draft_type=inp.draft_type, file_name=file_name,
                              path=f"Drafts/{rel}", web_url=web_url, template_version=version, size_bytes=len(data),
                              pdf_path=pdf_rel and f"Drafts/{pdf_rel}", pdf_note=pdf_note)
