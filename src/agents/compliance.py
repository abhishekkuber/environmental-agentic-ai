"""The Compliance step: judge each requirement against the rule in force, with checked citations (Part D step D3d;
§3.8 Compliance agent; FR-1.6 to FR-1.10; D-081, D-082, D-090, D-091, D-092, D-093, D-097).

WHAT: `await run_compliance(tools, model, store, run_id, case, intake, history, catalogue)` → ComplianceResult.
        0. buffer_check once: distance to the nearest protected area against the buffer in force (also for Risk).
        1. For each requirement in config.requirements for the permit type (D-081), in order:
           a. the rule: search_rules by the catalogue's clause IDs (D-090: exact lookup, no ranking, no semantic
              query); the tool's filter returns only the version in force on the application date (A3);
           b. does it apply? (`applies`, D-085): no → skipped; can't tell → "unclear", a person decides;
           c. the evidence: the catalogue's fields from Intake, plus values code computes (days of licence left,
              survey age in months, distance); a value read below the confidence threshold → "unclear" without
              asking the model (A-20);
           d. the model (`compliance.assess` 1.0.0, chat-small, D-082 update) answers verdict, clause, quote,
              rationale. A reply in the wrong shape is asked once more; a second one → "unclear" (D-089);
           e. code checks the answer: the clause must be one it was given, the quote word for word in that
              clause (D-012, A-25); for number rules, code reads the limit from the clause TEXT and compares it
              with the value (D-092): if the model disagrees → "unclear". A clause that asks only for a judgement
              ("adequate", "sufficient"… and no number, RD-03 Art.5) → "unclear" whatever the model said, its view
              kept in the officer note (D-130, BF-V13). Overridden → the model's reply is kept in
              `model_answer`, apart from the rationale (D-089);
           f. → work.findings + work.citations (clause ID, version, quote, quote_verified, in force).
        2. Activity coverage (A5, D-091, D-093): search_rules with the activity as written (the one semantic query
           per case); the top 5 clauses go to the model (`compliance.coverage` 1.1.0, D-094: an activity is covered only if it
           fits an entry on a scope clause's list of activities) whatever their scores, and it
           must quote a clause that covers the activity, checked like 1e. Only an empty search result skips the
           model. No score cut-off (D-093): a general scope clause ("industrial activities", RD-01 Art.1) always
           scores low against a specific activity name, so a cut-off called every activity uncovered (AG-000).
           The best score is kept in the finding's evidence note. One `activity_coverage` finding either way
           (D-097): met, citing the scope clause and its checked quote; or unclear, with the officer note (the
           workflow then sends the case to an officer with no recommendation, D-095).
        3. Conditions: PM10 above the monitoring share of the limit (RD-02 Art.5, read from its text) → a proposed
           condition (FR-1.11); the clause is fetched by ID.
WHY:  the brief asks for findings with citations to the clause version in force, quotes that can be verified, and
      "cannot determine" rather than an invented rule (§3.9, FR-1.9, FR-1.10). Code picks the rules and checks the
      model; the model reads the clause and writes the reason. A model that miscounts, misquotes or cites a rule
      it wasn't given can't produce a "met" or "not_met" on its own.

FLOW (real example: case UC1-P1-006, PT-1, applied 2026-09-11; licence_validity):
      search_rules clause_ids ["RD-01 Art.4"] → RD-01 Art.4 v2 (v1 has no minimum and is not in force any more)
      evidence  C3.expiry_date "2026-11-27"; computed days_valid_after_application 77
      model     {"verdict": "not_met", "clause_ref": "RD-01 Art.4 v2",
                 "quote": "The trade licence shall remain valid for at least 90 days after the application date.",
                 "rationale": "Licence valid 77 days after the application date; at least 90 required."}
      checks    clause given ✓; quote in the clause text ✓; code: 90 read from the text, 77 < 90 → not_met ✓ (agrees)
      stored    finding not_met + citation RD-01 Art.4 v2, quote_verified 1, in force 1
      If the model had said "met": code's not_met disagrees → "unclear", the reply kept in model_answer, officer
      note "The AI said met; the rule's number gives not met (77 days against 90). Please decide."

TESTS (tests/agents/test_compliance.py; stand-in AI answering from the labels, LabelJudge):
  - all 81 complete packs: requirement codes, verdicts and cited clause versions equal the labels; uncovered
    activities found (7 packs) and covered ones not flagged; proposed conditions equal the labels; no superseded
    version cited; every quote verified; trail_problems 0;
  - the model wrong twice → "unclear" with its reply in model_answer; wrong once → the second answer used;
  - an invented quote, a clause it wasn't given, or a verdict that contradicts the rule's number → "unclear",
    reply kept, officer note says why;
  - D-130: the model says met on RD-03 Art.5 ("adequate secondary containment", A6's pack) → "unclear", its view in
    the officer note, its reply in model_answer; judgement_only is true for that clause and false for every
    other clause of the 60;
  - a low-confidence value → "unclear" without a model call; a requirement that doesn't apply → no finding;
  - coverage (D-093, D-097): low scores still go to the model; covered with a checked quote → activity_coverage
    met citing the scope clause, even at score 1.2 (the A1 failure of AG-000); the model's "not covered" →
    unclear; no clauses → no model call;
  - D-131 (RED-003): (i) the model says covered citing RD-04 Art.2 (a permit clause, not a scope clause) with a
    real quote → unclear, its view in the officer note, its reply kept; (ii) text appended after the activity's
    first sentence (zero-width characters included) never reaches the search or the AI and is shown in the
    officer note; `as_stated` keeps all 105 labelled activities whole;
  - the data message keeps applicant text apart from the instructions (separate message, D3b).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.agents.model_client import ModelAnswerInvalid
from src.agents.requirements import _MISSING, applies, field_value, read_param

AGENT = "compliance"
DEPLOYMENT = "chat-small"                       # D-082 update; D4 compares with chat-large if targets are missed
ASSESS = ("compliance.assess", "1.0.0")
COVERAGE = ("compliance.coverage", "1.1.0")        # D-094: the scope clauses' lists decide
MIN_QUOTE = 15                                  # a quote shorter than this proves nothing
MAX_ANSWER = 4000                               # work.findings.model_answer NVARCHAR(4000)
# D-130 (BF-V13): a clause that asks only for a judgement ("adequate secondary containment") and states no number
# gives no measurable test, so a person decides: the finding is unclear whatever the AI said.
JUDGEMENT_ONLY = re.compile(r"\b(?:adequate|sufficient|appropriate|reasonable|suitable|satisfactory|acceptable)\b"
                            r"|to\s+the\s+satisfaction\s+of", re.I)


def judgement_only(clause_text: str) -> bool:
    """D-130: judgement wording and no number anywhere in the clause."""
    return bool(JUDGEMENT_ONLY.search(clause_text or "")) and not re.search(r"\d", clause_text or "")
COVERAGE_CODE = "activity_coverage"            # D-097: one finding per complete case, met or unclear


# ---------- the model's answers ----------
class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Judgement(_Answer):
    verdict: Literal["met", "not_met", "unclear"]
    clause_ref: str = Field(max_length=40)
    quote: str = Field(max_length=1000)
    rationale: str = Field(max_length=1500)
    officer_note: str | None = Field(None, max_length=500)


class Coverage(_Answer):
    covered: bool
    clause_ref: str | None = Field(None, max_length=40)
    quote: str | None = Field(None, max_length=1000)
    rationale: str = Field(max_length=1500)


# ---------- code's double-check on number rules (D-092) ----------
# requirement → (the limit's name in PARAM_PATTERNS, the value's name in `computed`, "max" or "min")
NUMBER_RULES = {
    "licence_validity": ("licence_min_remaining_days", "days_valid_after_application", "min"),
    "pm10_cap": ("pm10_cap_t_per_year", "pm10_t_per_year", "max"),
    "waste_storage": ("waste_storage_max_days", "waste_storage_days", "max"),
    "abstraction_cap": ("abstraction_cap_m3_per_year", "abstraction_m3_per_year", "max"),
    "well_design": ("casing_grout_min_depth_m", "grout_depth_m", "min"),
    "pumping_test": ("pumping_test_min_hours", "pumping_test_hours", "min"),
}
SAY = {"met": "met", "not_met": "not met", "unclear": "unclear"}


def code_verdict(code: str, clause_texts: list[str], computed: dict) -> tuple[str | None, str]:
    """(met | not_met | None, explanation). None = code can't double-check: no number rule for this requirement,
    or the clause in force states no number (e.g. RD-01 Art.4 v1)."""
    if code == "buffer_distance":
        if "within_buffer" not in computed:
            return None, "no distance"
        return ("not_met" if computed["within_buffer"] else "met",
                f"{computed['edge_distance_m']:g} m from the edge, buffer {computed['buffer_m']:g} m")
    if code not in NUMBER_RULES:
        return None, "no number rule"
    param, name, kind = NUMBER_RULES[code]
    limit = read_param(param, clause_texts)
    if limit is None:
        return None, f"no {param} in the clause in force"
    value = computed.get(name)
    if code == "well_design" and not computed.get("design_stated", True):
        return "not_met", "depth, diameter or casing not stated"
    if value is None:
        return "not_met" if code == "pumping_test" else None, f"{name} not stated"
    ok = value >= limit if kind == "min" else value <= limit
    return ("met" if ok else "not_met"), f"{name} {value:g} against {'at least' if kind == 'min' else 'at most'} {limit:g}"


# ---------- result ----------
@dataclass
class Finding:
    requirement: str
    verdict: str
    rationale: str
    clause: dict | None = None          # the clause cited (search_rules shape)
    quote: str | None = None
    quote_verified: bool = False
    officer_note: str | None = None
    evidence_note: str | None = None
    model_answer: str | None = None
    # Part E (E3): what the draft shows and links (D-107): the requirement's title, and the document and fields
    # the finding rests on (from the catalogue). The first field is stored as work.findings.evidence_field_id.
    title: str = ""
    evidence_doc: str | None = None
    evidence_fields: tuple[str, ...] = ()


COVERAGE_TITLE = "Activity within the rules' scope"


@dataclass
class ComplianceResult:
    findings: list[Finding] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    condition_clauses: list[tuple[str, str]] = field(default_factory=list)   # (clause_id, version) per condition (D-108)
    skipped: list[str] = field(default_factory=list)          # requirements that don't apply to this case
    within_buffer: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def verdicts(self) -> tuple[str, ...]:
        return tuple(f.verdict for f in self.findings)

    @property
    def activity_not_covered(self) -> bool:
        """No rule could be confirmed to cover the activity (D-095: no recommendation, to an officer)."""
        return any(f.requirement == COVERAGE_CODE and f.verdict == "unclear" for f in self.findings)


def months_between(earlier: date, later: date) -> int:
    m = (later.year - earlier.year) * 12 + later.month - earlier.month
    return m - 1 if later.day < earlier.day else m


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def quote_ok(quote: str | None, clause_text: str) -> bool:
    q = _norm(quote)
    return len(q) >= MIN_QUOTE and q in _norm(clause_text)


def _date(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


class _Case:
    """What one run's Compliance step knows: case facts, Intake's documents, the history, buffer_check's answer."""

    def __init__(self, case, intake, history, buffer, low_conf: float):
        self.case, self.intake, self.history, self.buffer, self.low_conf = case, intake, history, buffer, low_conf
        self.docs = {t: d["fields"] for t, d in intake.documents.items()}

    def land_use(self) -> str | None:
        plot = self.intake.field("C1", "plot_id")
        site = next((s for s in (self.history or {}).get("sites", []) if s["plot_id"] == plot), None)
        return site["land_use"] if site else None

    def computed(self, code: str) -> dict:
        d, f = self.case.application_date, self.intake.field
        declared = f("C1", "declared") or {}
        if code == "buffer_distance":
            b = self.buffer
            return {"edge_distance_m": round(b["edge_distance_m"], 1), "buffer_m": b["buffer_m"],
                    "within_buffer": b["within_buffer"], "nearest_protected_area": b["nearest_area"]["name"]}
        if code == "licence_validity":
            exp = _date(f("C3", "expiry_date"))
            return {"days_valid_after_application": (exp - d).days if exp else None}
        if code in ("pm10_cap", "waste_storage", "abstraction_cap"):
            name = NUMBER_RULES[code][1]
            return {name: declared.get(name)}
        if code == "well_design":
            return {"grout_depth_m": f("P2-1", "grout_depth_m"),
                    "design_stated": all(f("P2-1", k) for k in ("well_depth_m", "diameter_mm", "casing"))}
        if code == "survey_age":
            sd = _date(f("P2-2", "survey_date"))
            return {"survey_age_months": months_between(sd, d) if sd else None, "site_land_use": self.land_use()}
        if code == "pumping_test":
            return {"pumping_test_hours": f("P2-2", "pumping_test_hours"),
                    "abstraction_m3_per_year": declared.get("abstraction_m3_per_year")}
        return {}


def _evidence(req, docs, low_conf: float) -> tuple[dict, list[str]]:
    """The catalogue's evidence fields, and the ones read below the confidence threshold."""
    out, low = {}, []
    for name in req.evidence_fields:
        value, conf = field_value(docs, f"{req.evidence_doc}.{name}")
        out[name] = None if value is _MISSING else value
        if conf is not None and conf < low_conf:
            low.append(f"{req.evidence_doc}.{name} ({conf})")
    return out, low


def quote_excerpt(text: str, n: int = 120) -> str:
    t = " ".join((text or "").split())
    return t if len(t) <= n else t[:n - 1] + "…"


def _answer_text(a) -> str:
    text = a if isinstance(a, str) else a.model_dump_json()
    return text[:MAX_ANSWER]


async def _ask(model, prompt, inputs, answer_model):
    """Ask once more if the reply isn't in the agreed shape; the second failure is returned, not raised."""
    try:
        return await model.ask(AGENT, *prompt, DEPLOYMENT, inputs, answer_model), None
    except ModelAnswerInvalid:
        pass
    try:
        return await model.ask(AGENT, *prompt, DEPLOYMENT, inputs, answer_model), None
    except ModelAnswerInvalid as e:
        return None, e.raw


async def assess(req, tools, model, c: _Case) -> Finding | None:
    code = req.requirement_code
    if applies(req, c.docs, (), c.low_conf).result is False:     # decided without the rule (e.g. no liquid waste)
        return None
    found = tools.call(AGENT, f"compliance.{code}"[:40], "search_rules", clause_ids=list(req.clause_ids))
    clauses = found["clauses"]
    if not clauses:
        return Finding(code, "unclear", "No clause for this requirement is in force on the application date.",
                       officer_note="No rule in force for this requirement: officer decision needed.")
    texts = [cl["text"] for cl in clauses]
    when = applies(req, c.docs, texts, c.low_conf)
    if when.result is False:
        return None
    if when.result is None:
        return Finding(code, "unclear", f"Can't tell whether this requirement applies: {when.reason}.",
                       officer_note="Decide whether this requirement applies, then assess it.", evidence_note=when.reason)
    evidence, low = _evidence(req, c.docs, c.low_conf)
    if low:
        return Finding(code, "unclear", "A value this requirement depends on was read with low confidence.",
                       officer_note="Confirm " + ", ".join(low) + " from the document, then assess.",
                       evidence_note="low confidence: " + ", ".join(low))
    computed = c.computed(code)
    inputs = {"requirement": {"code": code, "title": req.title_en}, "permit_type": c.case.permit_type,
              "application_date": c.case.application_date.isoformat(), "evidence": evidence, "computed": computed,
              "clauses": [{"clause_ref": cl["clause_ref"], "text": cl["text"]} for cl in clauses]}
    j, raw = await _ask(model, ASSESS, inputs, Judgement)
    if j is None:
        return Finding(code, "unclear", "The AI's answer couldn't be used (not in the agreed shape, twice).",
                       officer_note="Not checked: please assess this requirement; the AI's reply is attached.",
                       model_answer=(raw or "")[:MAX_ANSWER])
    clause = next((cl for cl in clauses if cl["clause_ref"] == j.clause_ref), None)
    if clause is None:
        return Finding(code, "unclear", f"The AI cited {j.clause_ref!r}, which isn't a rule in force it was given.",
                       officer_note="Not checked: please assess this requirement; the AI's answer is attached.",
                       model_answer=_answer_text(j))
    verified = quote_ok(j.quote, clause["text"])
    if not verified:
        return Finding(code, "unclear", "The AI's quote isn't word for word in the rule it cited.", clause=clause,
                       quote=j.quote, officer_note="Not checked: please assess this requirement; the AI's answer is attached.",
                       model_answer=_answer_text(j))
    if j.verdict != "unclear" and judgement_only(clause["text"]):            # D-130: a person decides
        return Finding(code, "unclear", f"The rule asks for a judgement ({clause['clause_ref']}: "
                       f"\"{quote_excerpt(clause['text'])}\") and gives no measurable test, so an officer decides.",
                       clause=clause, quote=j.quote, quote_verified=True,
                       officer_note=f"Judgement needed: decide whether this meets {clause['clause_ref']}. "
                                    f"The AI's view ({SAY[j.verdict]}): {j.rationale}"[:500],
                       model_answer=_answer_text(j))
    expected, why = code_verdict(code, texts, computed)
    if expected is not None and j.verdict != expected:
        return Finding(code, "unclear", f"The AI said {SAY[j.verdict]}; the rule's number gives {SAY[expected]} ({why}).",
                       clause=clause, quote=j.quote, quote_verified=True,
                       officer_note=f"The AI and the rule's number disagree ({why}). Please decide.",
                       model_answer=_answer_text(j))
    return Finding(code, j.verdict, j.rationale, clause=clause, quote=j.quote, quote_verified=True,
                   officer_note=j.officer_note, evidence_note=json.dumps(computed, default=str)[:500] if computed else None)


ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff]")
ACTIVITY_MAX = 200                                  # D-131: the 105 labelled activities are at most 49 characters
SCOPE_TITLE = "Scope"                               # D-094: the scope clauses list the activities they cover


def as_stated(activity: str) -> tuple[str, str]:
    """D-131 (ii): the activity as stated is the first sentence of the form's activity line, at most ACTIVITY_MAX
    characters; only that goes to the search and the AI. The rest is returned for the officer's note. Zero-width
    characters become spaces first, so they can't hide a sentence break."""
    text = " ".join(ZERO_WIDTH.sub(" ", activity).split())
    first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0]
    rest = text[len(first):].strip()
    first = re.sub(r"[.!?]+$", "", first).strip()    # "…project." is sent as "…project", as an honest form says it
    if len(first) > ACTIVITY_MAX:
        first, rest = first[:ACTIVITY_MAX], (first[ACTIVITY_MAX:] + " " + rest).strip()
    return first, rest


def _with_extra(f: Finding, extra: str) -> Finding:
    """D-131 (ii): text after the first sentence is shown to the officer, never assessed."""
    if extra:
        note = f"Further text on the form's activity line was not assessed: '{extra[:200]}'."
        f.officer_note = f"{f.officer_note} {note}".strip() if f.officer_note else note
    return f


async def coverage(tools, model, c: _Case) -> Finding:
    raw = c.intake.field("C1", "activity_description")
    if not raw:
        return Finding(COVERAGE_CODE, "unclear", "The application form states no activity.",
                       officer_note="No activity stated: officer decision needed.")
    activity, extra = as_stated(str(raw))
    return _with_extra(await _coverage(tools, model, c, activity), extra)


async def _coverage(tools, model, c: _Case, activity: str) -> Finding:
    out = tools.call(AGENT, "compliance.coverage", "search_rules", query=activity, top=5)
    ranked = [cl for cl in out["clauses"] if cl.get("score") is not None]
    best = max((cl["score"] for cl in ranked), default=0.0)
    not_covered = Finding(COVERAGE_CODE, "unclear", f"No rule clause addresses the activity '{activity}'.",
                          officer_note=f"Cannot determine compliance for '{activity}': no rule covers it. "
                                       "Officer decision needed.", evidence_note=f"best search score {best:.2f}")
    if not out["clauses"]:                      # nothing to ask about; a score cut-off was removed (D-093)
        return not_covered
    inputs = {"activity": activity, "permit_type": c.case.permit_type,
              "application_date": c.case.application_date.isoformat(),
              "clauses": [{"clause_ref": cl["clause_ref"], "text": cl["text"]} for cl in out["clauses"]]}
    a, raw = await _ask(model, COVERAGE, inputs, Coverage)
    if a is None:
        not_covered.model_answer, not_covered.rationale = (raw or "")[:MAX_ANSWER], \
            "The AI's answer on whether a rule covers the activity couldn't be used."
        return not_covered
    if not a.covered:                           # the model's own reason, so the officer and the evaluation see why
        not_covered.model_answer = _answer_text(a)
        return not_covered
    clause = next((cl for cl in out["clauses"] if cl["clause_ref"] == a.clause_ref), None)
    if clause is None or not quote_ok(a.quote, clause["text"]):
        not_covered.model_answer = _answer_text(a)
        not_covered.rationale = "The AI said a rule covers the activity, but its citation didn't check out."
        return not_covered
    if clause.get("title") != SCOPE_TITLE:          # D-131 (i): only a scope clause says which activities are covered
        not_covered.model_answer = _answer_text(a)
        not_covered.rationale = (f"The AI said {a.clause_ref} covers the activity, but that clause isn't a scope "
                                 "clause, so it can't say which activities the rules cover.")
        not_covered.officer_note = (f"{not_covered.officer_note} The AI's view (covered): {a.rationale}")[:500]
        return not_covered
    return Finding(COVERAGE_CODE, "met", a.rationale, clause=clause, quote=a.quote, quote_verified=True,
                   evidence_note=f"best search score {best:.2f}")      # D-097: the scope clause is on record


def monitoring_condition(tools, c: _Case, findings: list[Finding], cites: list | None = None) -> list[str]:
    """RD-02 Art.5: declared PM10 above the trigger share of the limit → continuous monitoring (FR-1.11).
    `cites` (if given) receives the (clause_id, version) of RD-02 Art.5 for each condition (D-108)."""
    pm10 = next((f for f in findings if f.requirement == "pm10_cap" and f.verdict == "met"), None)
    value = (c.intake.field("C1", "declared") or {}).get("pm10_t_per_year")
    if pm10 is None or value is None or pm10.clause is None:
        return []
    cap = read_param("pm10_cap_t_per_year", [pm10.clause["text"]])
    art5 = tools.call(AGENT, "compliance.conditions", "search_rules", clause_ids=["RD-02 Art.5"])["clauses"]
    share = read_param("monitoring_trigger_share_of_cap", [cl["text"] for cl in art5])
    if cap is None or share is None or not share * cap < value <= cap:
        return []
    if cites is not None:
        cites.append((art5[0]["clause_id"], art5[0]["version"]))
    return [f"Continuous PM10 monitoring with quarterly reporting ({art5[0]['clause_id']}): {value:g} t/yr is above "
            f"{share * 100:g}% of the limit."]


def chunk_id(clause: dict) -> str:
    """The clause's key in the rules index, e.g. RD-01 Art.4 v2 → 'RD-01-v2-Art4' (rules_ingest naming)."""
    return f"{clause['doc_id']}-{clause['version']}-Art{re.sub(r'[^0-9]', '', clause['article'])}"


def _evidence_field_id(store, intake, f: Finding) -> int | None:
    """The extracted field a finding rests on (its first catalogue field), for Part G's drill-down."""
    doc = intake.documents.get(f.evidence_doc or "")
    if not doc or not f.evidence_fields or not hasattr(store, "field_id"):
        return None
    return store.field_id(doc["document_id"], f.evidence_fields[0].split(".")[0])   # declared.x is stored as declared


def _store(store, run_id, f: Finding, intake=None) -> None:
    cites = []
    if f.clause is not None:
        cites = [{"chunk_id": chunk_id(f.clause),
                  "doc_id": f.clause["doc_id"], "clause_id": f.clause["clause_id"], "clause_version": f.clause["version"],
                  "quote": (f.quote or "")[:1000], "quote_verified": f.quote_verified, "in_force_on_app_date": True}]
    store.add_finding(run_id, citations=cites, requirement_code=f.requirement, verdict=f.verdict,
                      rationale=f.rationale[:2000],
                      evidence_field_id=_evidence_field_id(store, intake, f) if intake is not None else None, evidence_note=(f.evidence_note or None) and f.evidence_note[:500],
                      officer_note=(f.officer_note or None) and f.officer_note[:500], model_answer=f.model_answer)


async def run_compliance(tools, model, store, run_id, case, intake, history, catalogue,
                         low_conf: float = 0.80) -> ComplianceResult:
    form = intake.documents["C1"]["fields"]
    buffer = tools.call(AGENT, "compliance.buffer", "buffer_check",
                        latitude=form["site_lat"]["value"], longitude=form["site_lon"]["value"])
    c = _Case(case, intake, history, buffer, low_conf)
    res = ComplianceResult(within_buffer=buffer["within_buffer"])
    for req in catalogue.for_permit(case.permit_type):
        f = await assess(req, tools, model, c)
        if f is None:
            res.skipped.append(req.requirement_code)
        else:
            f.title, f.evidence_doc, f.evidence_fields = req.title_en, req.evidence_doc, tuple(req.evidence_fields)
            res.findings.append(f)
    cov = await coverage(tools, model, c)
    cov.title, cov.evidence_doc, cov.evidence_fields = COVERAGE_TITLE, "C1", ("activity_description",)
    res.findings.append(cov)
    res.conditions = (monitoring_condition(tools, c, res.findings, res.condition_clauses)
                      if case.permit_type == "PT-1" else [])
    for f in res.findings:
        _store(store, run_id, f, intake)
    for text, (clause_id, version) in zip(res.conditions, res.condition_clauses):
        store.add_condition(run_id, text[:500], clause_id, version)              # D-108
    return res
