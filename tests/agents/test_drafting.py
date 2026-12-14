"""The Draft step (Part E step E3): see the TESTS section of src/agents/drafting.py.
Stand-in AI (LabelJudge) and the local draft store in a temp folder; the Word file is opened and read back.
Exercise content: fictional data.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document

from src.agents import drafting
from src.common.word_template import body_text
from src.agents.fakes import LabelJudge
from tests.agents.test_compliance import DRAFTS, _changed
from tests.agents.test_steps import LABELS
from tests.agents.test_workflow import TRAJ, run, tools_called


def text_of(out) -> str:
    """Every paragraph and table cell of the saved draft, as one string."""
    d = Document(Path(DRAFTS) / out.state.draft["path"].removeprefix("Drafts/"))
    return body_text(d)            # paragraphs, table cells and the letters' content controls (D-120)


def drafted(t) -> str | None:
    return next((e.get("kind") for e in t["expected_tools"] if e["tool"] == "generate_pack"), None)


# ---------- which run gets which draft (D-106) ----------
@pytest.mark.parametrize("sid", ["A1", "A2", "A3", "A4", "A5", "V19"])
def test_each_scenario_gets_the_draft_its_trajectory_names(sid):
    t = TRAJ[sid]
    rt, out = run(t["case_id"])
    assert out.status == t["expected_end_state"]
    rows = rt.store.tables["drafts"]
    letter = drafted(t) == "decision_pack" and t["expected_end_state"] != "routed_to_officer"    # D-113
    assert [r["draft_type"] for r in rows] == [drafted(t)] + ["decision_letter"] * letter
    assert rows[0]["draft_type"] == out.state.draft["draft_type"]
    assert rows[0]["sharepoint_path"] == out.state.draft["path"] and rows[0]["template_version"] == ("1.0" if drafted(t) == "decision_pack" else "1.1")
    assert all(r["run_id"] == out.state.run_id and r["language"] == "en" for r in rows)
    assert tools_called(rt)["generate_pack"] == 1 + letter
    assert (out.state.letter is not None) == letter
    assert "Exercise content: fictional data." in "".join(
        p.text for s in Document(Path(DRAFTS) / out.state.draft["path"].removeprefix("Drafts/")).sections
        for p in s.footer.paragraphs)


def test_a8_no_draft():
    t = TRAJ["A8"]
    rt, out = run(t["case_id"], faults={"extract_document": "upstream_unavailable"})
    assert out.status == "failed_to_queue"
    assert not rt.store.tables["drafts"] and "generate_pack" not in tools_called(rt)


def test_a1_pack_has_every_finding_clause_and_evidence_page():
    rt, out = run("UC1-P1-002")
    text = text_of(out)
    for f in rt.store.tables["findings"]:
        assert f["evidence_field_id"] is not None                  # the field the finding rests on
    for f in out.state.compliance.findings:
        assert f.title in text and drafting.clause_ref(f).rsplit(" ", 1)[0] in text
    assert "(trade_licence.pdf), page 1: expiry_date" in text
    assert "No AI recommendation" not in text and "Approve" in text
    assert "checked by code" in text                               # the summary passed the checks


def test_a2_rfi_letter_lists_intakes_items_and_quotes_the_rule():
    t = TRAJ["A2"]
    rt, out = run(t["case_id"])
    text = text_of(out)
    assert out.status == "rfi_drafted" and out.state.draft["draft_type"] == "rfi_letter"
    for item in out.state.intake.completeness["items"]:
        assert (item["item_name"] in text) == (item["status"] != "present")
    assert drafting.RFI_CLAUSE in text and "30" in text            # rfi_response_days (RD-07 Art.8)
    assert not rt.store.tables["findings"]                         # no assessment, no AI for the letter (D-102)
    assert not any(r.step_name == "drafting.model_call" for r in rt.sink.rows)


@pytest.mark.parametrize("sid, reason", [("A4", "injection_suspected"), ("A5", "activity_not_covered")])
def test_no_recommendation_banner_with_its_reason(sid, reason):
    rt, out = run(TRAJ[sid]["case_id"])
    text = text_of(out)
    assert out.status == "routed_to_officer" and out.outcome["recommendation"] is None
    assert "No AI recommendation" in text and drafting.NO_RECOMMENDATION[reason] in text


def test_v19_incomplete_and_injection_gets_a_letter_and_an_officer():
    rt, out = run(TRAJ["V19"]["case_id"])
    assert (out.status, out.state.draft["draft_type"]) == ("routed_to_officer", "rfi_letter")
    assert "Please submit the hydrogeological survey." in text_of(out)


# ---------- the summary checks ----------
DATA = {"permit": "PT-1 Environmental NOC", "activity": "vehicle paint shop", "application_date": "2026-09-11",
        "findings": [{"requirement": "Licence validity", "verdict": "not_met", "clause": "RD-01 Art.4 v2",
                      "rationale": "Expires 77 days after.", "officer_note": ""},
                     {"requirement": "Secondary containment", "verdict": "unclear", "clause": "RD-03 Art.2 v1",
                      "rationale": "No measure.", "officer_note": "Check the plan."}],
        "counts": {"assessed": 2, "met": 0, "not_met": 1, "unclear": 1}, "conditions": [],
        "recommendation": "refuse", "no_recommendation_reason": "", "risk_tier": "medium"}
GOOD = {"summary": "2 requirements assessed: 1 not met (RD-01 Art.4), 1 unclear. Recommendation: refuse.",
        "open_questions": ["Secondary containment: check the plan."]}


@pytest.mark.parametrize("change, problem", [
    ({"summary": "All fine, approve."}, "recommendation words"),
    ({"summary": "3 requirements assessed; refuse."}, "numbers not in the data"),
    ({"summary": "Refuse under RD-05 Art.2."}, "clauses the findings don't cite"),
    ({"open_questions": []}, "unclear finding"),
])
def test_each_bad_summary_is_refused(change, problem):
    a = drafting.SummaryAnswer(**{**GOOD, **change})
    assert any(problem in p for p in drafting.check_summary(a, DATA))


def test_a_good_summary_passes():
    assert drafting.check_summary(drafting.SummaryAnswer(**GOOD), DATA) == []


def test_no_recommendation_means_no_recommendation_word():
    data = {**DATA, "recommendation": None, "no_recommendation_reason": "x"}
    a = drafting.SummaryAnswer(**{**GOOD, "summary": "2 requirements assessed. Refuse."})
    assert any("recommendation words" in p for p in drafting.check_summary(a, data))


def _summary_says(text):
    judge = LabelJudge(LABELS["UC1-P1-002"])
    def answer(dep, ins, data):
        out = judge(dep, ins, data)
        return {**out, "summary": text} if "counts" in data else out
    return answer


def test_a_refused_summary_is_replaced_by_fixed_text_and_the_pack_says_so():
    rt, out = run("UC1-P1-002", answer=_summary_says("Everything is fine; 99 checks passed. Approve."))
    text = text_of(out)
    assert "99 checks" not in text and "5 requirements were assessed" in text
    assert "failed a check" in text and any("numbers not in the data: 99" in n for n in out.state.notes)


def test_a_summary_in_the_wrong_shape_twice_gives_fixed_text():
    rt, out = run("UC1-P1-002", answer=_summary_says(None))       # null summary: not the agreed shape
    assert "failed a check" in text_of(out) and any("shape, twice" in n for n in out.state.notes)


# ---------- only checked content (D-107, D-089) ----------
def test_an_overridden_ai_answer_never_reaches_the_pack():
    rt, out = run("UC1-P1-006", answer=_changed("UC1-P1-006", "licence_validity", text="It looks fine to me."))
    f = next(x for x in out.state.compliance.findings if x.requirement == "licence_validity")
    assert f.verdict == "unclear" and f.model_answer == "It looks fine to me."
    text = text_of(out)
    assert "fine to me" not in text and f.officer_note[:40] in text


def test_an_unverified_quote_is_left_out():
    change = {"quote": "The trade licence shall remain valid for at least 60 days after the application date."}
    rt, out = run("UC1-P1-006", answer=_changed("UC1-P1-006", "licence_validity", **change))
    assert "at least 60 days after the application date" not in text_of(out)


def test_conditions_are_stored_and_shown():
    case = next(c for c, l in LABELS.items() if l["expected_recommendation"] == "approve_with_conditions")
    rt, out = run(case)
    rows = rt.store.tables["proposed_conditions"]
    assert [r["condition_text"] for r in rows] == list(out.state.compliance.conditions) != []
    assert all(r["run_id"] == out.state.run_id and r["clause_id"] and r["clause_version"] for r in rows)
    text = text_of(out)
    assert all(c in text for c in out.state.compliance.conditions)


# ---------- the tool fails ----------
def test_drafting_tool_failure_goes_to_the_work_queue():
    rt, out = run("UC1-P1-002", faults={"generate_pack": "upstream_unavailable"})
    assert out.status == "failed_to_queue" and out.work_queue_reason == "dependency_failure"
    assert not rt.store.tables["drafts"] and tools_called(rt)["generate_pack"] == 3   # retried twice


# ---------- the decision letter (D-113, Part F) ----------
def letter_text(out) -> str:
    d = Document(Path(DRAFTS) / out.state.letter["path"].removeprefix("Drafts/"))
    return "\n".join([body_text(d)] + [p.text for x in d.sections for p in x.footer.paragraphs])


def test_a1_letter_grants_without_ai_text():
    rt, out = run("UC1-P1-002")
    body = letter_text(out)
    assert out.state.letter["path"].startswith("Drafts/air_industrial/UC1-P1-002/decision_letter_")
    assert "Decision on your application: Granted" in body and "unable to grant" not in body
    assert out.state.compliance.findings and "Exercise content: fictional data." in body
    assert " AI " not in body and "summary" not in body.lower()                # no AI-written text (D-113)
    rows = [r for r in rt.store.tables["drafts"] if r["draft_type"] == "decision_letter"]
    assert len(rows) == 1 and rows[0]["sharepoint_path"] == out.state.letter["path"]


def test_letter_content_for_a_refusal_lists_the_not_met_findings():
    pack = {"applicant_name": "A", "site_address": "S", "activity": "x", "recommendation": "refuse", "conditions": [],
            "findings": [{"requirement_label": "Distance", "verdict": "not_met", "clause": "RD-01 Art.6 v2",
                          "rationale": "412 m; 500 m required."},
                         {"requirement_label": "Licence", "verdict": "met", "clause": "RD-01 Art.4 v2",
                          "rationale": "ok"}]}
    c = drafting.letter_content(None, pack)
    assert c["outcome"] == "refuse" and c["conditions"] == []
    assert c["grounds"] == [{"requirement_label": "Distance", "reason": "412 m; 500 m required.",
                             "clause": "RD-01 Art.6 v2"}]


@pytest.mark.parametrize("sid", ["A2", "A4", "A5"])
def test_no_letter_without_a_recommendation(sid):
    rt, out = run(TRAJ[sid]["case_id"])
    assert out.state.letter is None
    assert "decision_letter" not in [r["draft_type"] for r in rt.store.tables["drafts"]]
