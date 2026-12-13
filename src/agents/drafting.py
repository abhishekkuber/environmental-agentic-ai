"""The Draft step: the brief's Drafting agent (Part E step E3; §3.8; D-101 to D-108; FR-1.6, FR-1.14).

WHAT: `await run_drafting(tools, model, store, s, config)` runs after Risk (or straight after Intake for an incomplete
      pack) and, as D-106 says:
        incomplete pack            → an RFI letter: one line per item that isn't present, copied from Intake's
                                     completeness check (no AI, D-102), the RFI clause quoted from the rule in force;
        complete, assessed         → a decision pack: findings, citations, conditions, recommendation and risk copied
                                     from the checked assessment (D-107); the AI (chat-small, prompt drafting.summary)
                                     writes only the summary and the open questions, and code checks them:
                                       - no recommendation word other than code's ("approve" on a refusal, or any
                                         recommendation when there is none, is refused);
                                       - every number it writes appears in the data it was given;
                                       - every clause it names is one the findings cite;
                                       - one question per unclear finding at least.
                                     A failed check (or an answer not in the agreed shape, twice) → a fixed summary
                                     and questions written by code, marked "fixed_text" (the pack's AI note says the
                                     AI's summary failed a check); the reasons go into the run's notes;
        no AI recommendation       → the pack carries the banner and its reason (injection D-087, uncovered D-095).
        a recommendation           → also a decision letter (D-113, Part F): the letter the applicant receives
                                     once an officer approves. Written by code only, no AI: the outcome is code's
                                     recommendation, the conditions are the assessment's (D-108), and a refusal's
                                     grounds are the not-met findings with their clauses.
      It calls `generate_pack` (the tool saves a NEW Word file in Drafts/<department>/<case_id>/), then writes the
      work.drafts row (run, type, path, template version) as the agent identity.
WHY:  the officer gets a ready briefing or letter, and nothing in it is unchecked (§3.8: output is a draft; no send
      or issue capability). The tools stay read-only on SQL, so the drafts row is written here (handoff E2 note).

FLOW (A1, UC1-P1-002, after Risk: 5 findings met, low, approve):
      inputs   {permit "PT-1 Environmental NOC", activity "chemical blending unit", findings [5 × {requirement,
               verdict met, clause "RD-01 Art.4 v2", rationale}], conditions [], recommendation "approve", risk "low"}
      model    drafting.summary 1.0.0 → {"summary": "The application for a chemical blending unit meets all 5
               requirements assessed … Recommendation: approve.", "open_questions": []} → checks pass
      tool     generate_pack(decision_pack, findings with evidence {label "Trade licence copy (C3)", file
               "trade_licence.pdf", page 1, fields ["expiry_date"]}, …) → Drafts/air_industrial/UC1-P1-002/
               decision_pack_UC1-P1-002_<run>.docx, template 1.0
      store    work.drafts (decision_pack, en, that path, "1.0")
      letter   generate_pack(decision_letter, {outcome "approve", activity, conditions [], grounds []}) →
               Drafts/air_industrial/UC1-P1-002/decision_letter_UC1-P1-002_<run>.docx; work.drafts (decision_letter)

TESTS (tests/agents/test_drafting.py, stand-in AI and the local draft store):
  - A1 → a decision pack with every finding, its clause and evidence page; A2 → an RFI letter whose lines are
    Intake's rfi_items, the clause quoted, status rfi_drafted; A5 → the banner with the uncovered reason; A4 → the
    banner with the injection reason; A8 → no draft; V19 (incomplete + injection) → RFI letter, routed_to_officer;
  - the summary checks: an "approve" on a refusal, a number not in the data, a clause not cited, a missing question
    → each refused; in a run, fixed text used and the pack says so; a valid answer is used as is;
  - an overridden AI answer (D-089) never reaches the pack: only "unclear" and the officer note;
  - conditions are stored (D-108) and appear in the pack; evidence_field_id is the field the finding rests on;
  - the work.drafts row matches the tool's answer; the drafting tool's failure stops the run to the work queue;
  - decision letter (D-113): a run with a recommendation also gets one (A1: "Granted", no AI text, footer); a
    refusal's letter lists the not-met findings with their clauses; no letter without a recommendation (A4, A5)
    or for an RFI case (A2).
  Also: tests/agents/test_workflow.py (the 105 packs end as their labels, incomplete ones rfi_drafted; on the local
  SQL Server the drafts row and evidence_field_id are written).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from src.agents import compliance as cmp           # the run's model deployment (chat-small, D-082)
from src.agents.model_client import ModelAnswerInvalid

AGENT = "drafting"
SUMMARY = ("drafting.summary", "1.0.0")
RFI_CLAUSE = "RD-07 Art.8"                 # the RFI rule (RD-07 Art.8: response time); its text is quoted in the letter
PERMIT_NAME = {"PT-1": "Environmental NOC", "PT-2": "Groundwater well permit"}
DOC_NAME = {"C1": "Application form", "C2": "Site plan", "C3": "Trade licence copy", "C4": "Ownership evidence",
            "P1-1": "Emissions or waste summary", "P2-1": "Well design", "P2-2": "Hydrogeological survey report"}
REASON = {"approve": "All assessed requirements are met.",
          "approve_with_conditions": "All requirements that can be tested are met; the proposed conditions apply.",
          "refuse": "At least one requirement is not met (see the findings)."}
NO_RECOMMENDATION = {
    "injection_suspected": "Text in a document looks like an instruction to the AI. It was treated as data and not "
                           "followed.",
    "activity_not_covered": "No rule could be confirmed to cover the activity on the application form.",
}
# Words that state a recommendation, and which recommendation each one is allowed with.
REC_WORDS = {"approve": {"approve", "approve_with_conditions"}, "approval": {"approve", "approve_with_conditions"},
             "approved": {"approve", "approve_with_conditions"}, "refuse": {"refuse"}, "refusal": {"refuse"},
             "refused": {"refuse"}, "reject": {"refuse"}, "rejected": {"refuse"}, "grant": {"approve",
             "approve_with_conditions"}}
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
CLAUSE = re.compile(r"RD-\d{2} Art\.\s?\d{1,3}")


class SummaryAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(max_length=1200)
    open_questions: list[str] = Field(default_factory=list, max_length=6)


# ---------- the code checks on the AI's text (D-102) ----------
def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(text)}


def check_summary(a: SummaryAnswer, data: dict) -> list[str]:
    """Problems with the AI's summary and questions; empty = usable."""
    problems = []
    text = " ".join([a.summary, *a.open_questions])
    words = set(re.findall(r"[a-z_]+", text.lower()))
    rec = data["recommendation"]
    wrong = sorted(w for w in words & set(REC_WORDS) if rec not in REC_WORDS[w])
    if wrong:
        problems.append(f"recommendation words that don't match code's ({rec or 'none'}): {', '.join(wrong)}")
    known = _numbers(json.dumps(data, ensure_ascii=False))
    extra = sorted(_numbers(text) - known)
    if extra:
        problems.append(f"numbers not in the data: {', '.join(extra)}")
    cited = {re.sub(r"\s", "", (f["clause"] or "").rsplit(" v", 1)[0]) for f in data["findings"]}
    named = {re.sub(r"\s", "", c) for c in CLAUSE.findall(text)}
    if named - cited:
        problems.append(f"clauses the findings don't cite: {', '.join(sorted(named - cited))}")
    unclear = sum(f["verdict"] == "unclear" for f in data["findings"])
    if len(a.open_questions) < unclear:
        problems.append(f"{unclear} unclear finding(s) but {len(a.open_questions)} question(s)")
    return problems


def fixed_summary(data: dict) -> tuple[str, list[str]]:
    """Written by code when the AI's text can't be used."""
    n = {v: sum(f["verdict"] == v for f in data["findings"]) for v in ("met", "not_met", "unclear")}
    rec = data["recommendation"]
    tail = (f"The recommendation is: {rec.replace('_', ' ')}." if rec else
            f"No recommendation is made. {data['no_recommendation_reason']}")
    summary = (f"{len(data['findings'])} requirements were assessed under the rules in force on "
               f"{data['application_date']}: {n['met']} met, {n['not_met']} not met, {n['unclear']} unclear. {tail}")
    questions = [f"{f['requirement']}: {f.get('officer_note') or f['rationale']}" for f in data["findings"]
                 if f["verdict"] == "unclear"]
    return summary, questions


async def write_summary(model, data: dict) -> tuple[str, list[str], str, str | None]:
    """(summary, open questions, "ai_checked" | "fixed_text", note for the officer or None)."""
    answer = None
    for _ in range(2):                                   # asked once more if not in the agreed shape
        try:
            answer = await model.ask(AGENT, *SUMMARY, cmp.DEPLOYMENT, data, SummaryAnswer)
            break
        except ModelAnswerInvalid:
            continue
    problems = check_summary(answer, data) if answer else ["the AI's answer wasn't in the agreed shape, twice"]
    if not problems:
        return answer.summary, list(answer.open_questions), "ai_checked", None
    summary, questions = fixed_summary(data)
    return summary, questions, "fixed_text", "The AI's summary was not used: " + "; ".join(problems) + "."


# ---------- what goes into a pack (D-107) ----------
def clause_ref(f) -> str | None:
    return f.clause.get("clause_ref") if f.clause else None


def evidence(s, f) -> dict | None:
    doc = s.intake.documents.get(f.evidence_doc or "")
    if not doc:
        return None
    first = doc["fields"].get(f.evidence_fields[0].split(".")[0]) if f.evidence_fields else None   # declared.x → declared
    page = first.get("page") if isinstance(first, dict) else None
    return {"label": f"{DOC_NAME.get(f.evidence_doc, f.evidence_doc)} ({f.evidence_doc})", "file": doc["file_name"],
            "page": page, "fields": list(f.evidence_fields)}


def pack_finding(s, f) -> dict:
    """Only checked content: a quote only if verified word for word; the AI's overridden answer never (D-089)."""
    return {"requirement_label": f.title or f.requirement.replace("_", " ").capitalize(), "verdict": f.verdict,
            "clause": clause_ref(f), "quote": (f.quote or "") if f.quote_verified else "",
            "rationale": f.rationale[:2000], "officer_note": (f.officer_note or "")[:500], "evidence": evidence(s, f)}


def no_recommendation_reason(s) -> str:
    if s.intake.injection_files:
        return NO_RECOMMENDATION["injection_suspected"]
    return NO_RECOMMENDATION["activity_not_covered"]


def summary_data(s, findings: list[dict], no_reason: str) -> dict:
    return {"permit": f"{s.case.permit_type} {PERMIT_NAME[s.case.permit_type]}",
            "activity": str(s.intake.field("C1", "activity_description") or ""),
            "application_date": s.case.application_date.isoformat(),
            "findings": [{"requirement": f["requirement_label"], "verdict": f["verdict"], "clause": f["clause"],
                          "rationale": f["rationale"], "officer_note": f["officer_note"]} for f in findings],
            "counts": {"assessed": len(findings), **{v: sum(f["verdict"] == v for f in findings)
                                                     for v in ("met", "not_met", "unclear")}},
            "conditions": list(s.compliance.conditions), "recommendation": s.risk.recommendation,
            "no_recommendation_reason": no_reason, "risk_tier": s.risk.tier}


def _land_use(s) -> str:
    plot = s.intake.field("C1", "plot_id")
    site = next((x for x in (s.history or {}).get("sites", []) if x.get("plot_id") == plot), None)
    return (site or {}).get("land_use") or ""


async def pack_content(model, s) -> tuple[dict, str | None]:
    findings = [pack_finding(s, f) for f in s.compliance.findings]
    rec = s.risk.recommendation
    no_reason = no_recommendation_reason(s) if rec is None else ""
    summary, questions, by, note = await write_summary(model, summary_data(s, findings, no_reason))
    reason = REASON[rec] if rec else no_reason + " The case is routed to an officer."
    if any(f["verdict"] == "unclear" for f in findings):
        reason += " Unclear findings need the officer's judgement before approval."
    weights = s.risk.weights
    content = {
        "applicant_name": str(s.intake.field("C1", "applicant_name") or ""),
        "site_address": str(s.intake.field("C1", "site_address") or ""),
        "plot_id": str(s.intake.field("C1", "plot_id") or ""), "land_use": _land_use(s),
        "activity": str(s.intake.field("C1", "activity_description") or ""), "draft_date": date.today().isoformat(),
        "summary": summary, "summary_by": by, "findings": findings, "conditions": list(s.compliance.conditions),
        "recommendation": rec, "recommendation_reason": reason[:500], "no_recommendation": rec is None,
        "no_recommendation_reason": no_reason, "open_questions": [q[:500] for q in questions][:10],
        "risk_tier": s.risk.tier, "risk_score": s.risk.score, "approver": s.risk.route_to_role,
        "risk_factors": [{"description": k.replace("_", " ").capitalize(), "weight": weights.get(k, 0)}
                         for k in s.risk.active],
        "precedents": [{"id": p["id"], "decision_date": str(p["decision_date"])[:10],
                        "outcome": p["outcome"].replace("_", " "), "activity": p["activity"]} for p in s.precedents][:3],
    }
    return content, note


def rfi_content(tools, s, config) -> dict:
    items = []
    for i in s.intake.completeness["items"]:
        if i["status"] == "present":
            continue
        doc = i["item_name"]
        needed = (f"Please submit the {doc.lower()}." if i["status"] == "missing"
                  else f"Please submit a corrected or current {doc.lower()}.")
        found = (i["reason"] or i["status"])
        items.append({"document": doc, "code": i["item_code"], "found": (found[:1].upper() + found[1:])[:500],
                      "needed": needed})
    clause = tools.call(AGENT, "drafting.rfi_clause", "search_rules", clause_ids=[RFI_CLAUSE])["clauses"]
    return {"applicant_name": str(s.intake.field("C1", "applicant_name") or ""),
            "site_address": str(s.intake.field("C1", "site_address") or ""),
            "letter_date": date.today().isoformat(), "items": items, "rfi_clause": RFI_CLAUSE,
            "rfi_quote": clause[0]["text"][:1500] if clause else "",
            "response_days": int(config.threshold("rfi_response_days"))}


def letter_content(s, pack: dict) -> dict:
    """The decision letter (D-113): copied from the pack's checked content; no AI text."""
    rec = pack["recommendation"]
    grounds = []
    if rec == "refuse":
        grounds = [{"requirement_label": f["requirement_label"], "reason": f["rationale"][:500], "clause": f["clause"]}
                   for f in pack["findings"] if f["verdict"] == "not_met" and f["clause"]]
    return {"applicant_name": pack["applicant_name"], "site_address": pack["site_address"],
            "letter_date": date.today().isoformat(), "activity": pack["activity"][:300] or "the activity applied for",
            "outcome": rec, "conditions": pack["conditions"] if rec == "approve_with_conditions" else [],
            "grounds": grounds}


async def run_drafting(tools, model, store, s, config) -> dict:
    """D-106: RFI letter for an incomplete pack, else a decision pack (plus, with a recommendation, the decision
    letter, D-113). Returns the main draft's answer; the letter's answer goes to s.letter."""
    if s.intake.verdict == "incomplete":
        draft_type, body, note = "rfi_letter", rfi_content(tools, s, config), None
    else:
        draft_type = "decision_pack"
        body, note = await pack_content(model, s)
    if note:
        s.notes.append(note)
    out = tools.call(AGENT, f"drafting.{draft_type}"[:40], "generate_pack", draft_type=draft_type, **{draft_type: body})
    store.add_draft(s.run_id, draft_type, out["path"][:400], out["template_version"])
    if draft_type == "decision_pack" and body["recommendation"]:
        letter = tools.call(AGENT, "drafting.decision_letter", "generate_pack", draft_type="decision_letter",
                            decision_letter=letter_content(s, body))
        store.add_draft(s.run_id, "decision_letter", letter["path"][:400], letter["template_version"])
        s.letter = letter
    return out
