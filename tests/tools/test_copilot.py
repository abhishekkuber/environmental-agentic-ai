"""The officer copilot's tools and officer check, offline (Part G step G1; D-121 to D-125). See src/tools/copilot.py,
src/tools/officer.py. A fake source stands in for the SQL views and the ledger procedure; tests/tools/test_copilot_sql.py
runs the same tools against the local SQL Server.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json
import uuid

import pytest

from src.tools.contracts import ToolError, ToolFailure
from src.tools.officer import officer
from src.tools.registry import COPILOT_BY_NAME, COPILOT_TOOLS, TOOLS, Deps
from src.tools.runner import run_tool

RUN = str(uuid.UUID("cede8b43-0000-4000-8000-000000000001"))
LONG_ROLE = "http://schemas.microsoft.com/ws/2008/06/identity/claims/role"


def header(upn="reviewer.air@example.test", roles=("Review.Act", "Dept.AirIndustrial"), name_claim="preferred_username",
           role_claim="roles"):
    claims = [{"typ": role_claim, "val": r} for r in roles]
    if upn:
        claims.append({"typ": name_claim, "val": upn})
    raw = json.dumps({"auth_typ": "aad", "claims": claims, "name_typ": name_claim, "role_typ": role_claim})
    return {"X-MS-CLIENT-PRINCIPAL": base64.b64encode(raw.encode()).decode()}


def case_row(**kw):
    row = {"case_id": "UC1-PT1-000013", "permit_type": "PT-1", "department": "air_industrial", "run_id": RUN,
           "run_status": "awaiting_review", "completeness_verdict": "complete", "recommendation": "approve",
           "risk_tier": "low", "total_risk_score": 1.0, "route_to_role": "technical_reviewer", "work_queue_reason": None,
           "pack_path": "Drafts/air_industrial/UC1-PT1-000013/decision_pack.docx",
           "letter_path": "Drafts/air_industrial/UC1-PT1-000013/decision_letter.docx", "letter_type": "decision_letter"}
    row.update(kw)
    return row


def finding(code, verdict="met", clause="RD-01 Art.6", version="2", **kw):
    row = {"run_id": RUN, "finding_id": str(uuid.uuid4()), "requirement_code": code, "verdict": verdict,
           "rationale": f"{code} rationale", "evidence_note": None, "officer_note": None,
           "evidence_document_type": "C1", "evidence_field": "site_latitude", "evidence_value": "24.1", "evidence_page": 1,
           "evidence_confidence": 0.98, "evidence_low_confidence": False, "doc_id": "RD-01", "clause_id": clause,
           "clause_version": version, "quote": "exact words", "quote_verified": True, "in_force_on_app_date": True}
    row.update(kw)
    return row


class FakeSource:
    def __init__(self, case=None, findings=None, details=None, ledger_down=False):
        self._case = case_row() if case is None else case
        self._findings = findings if findings is not None else [
            finding("buffer_distance"), finding("waste_storage", clause="RD-03 Art.4", version="1")]
        self._details = details if details is not None else [
            {"kind": "risk_factor", "code": "prior_refusal", "text": "Refused before", "value": 0, "weighted": 0,
             "clause_id": None, "clause_version": None},
            {"kind": "condition", "code": "1", "text": "Keep bunds", "value": None, "weighted": None,
             "clause_id": "RD-03 Art.4", "clause_version": "1"}]
        self.rows: list[tuple] = []
        self.ledger_down = ledger_down

    def case(self, case_id):
        return self._case if self._case and self._case["case_id"] == case_id else None

    def findings(self, run_id):
        return self._findings

    def details(self, run_id):
        return self._details

    def record(self, event, officer, case_id, run_id=None, reason=None, note=None):
        if self.ledger_down:
            raise ToolFailure.unavailable("ledger down")
        self.rows.append((event, officer, case_id, run_id, reason, note))
        return len(self.rows)


def call(name, body, src, hdr=None):
    status, text = run_tool(COPILOT_BY_NAME[name], json.dumps(body), Deps(copilot=src), header() if hdr is None else hdr)
    return status, json.loads(text)


def submit_body(**kw):
    body = {"case_id": "UC1-PT1-000013", "run_id": RUN, "outcome": "approve", "reason": "Standard conditions",
            "feedback": [{"requirement_code": "buffer_distance", "action": "accept"},
                         {"requirement_code": "waste_storage", "action": "reject", "reason": "bund drawing missing"}]}
    body.update(kw)
    return body


# ---------- the officer check ----------

def test_officer_from_a_reviewer_token():
    o = officer(header(upn="Reviewer.Air@Example.test"), enforce=True)
    assert (o.upn, o.departments, o.review) == ("reviewer.air@example.test", frozenset({"air_industrial"}), True)


def test_officer_reads_the_long_claim_names():
    o = officer(header(name_claim="upn", role_claim=LONG_ROLE, roles=("Review.Act", "Dept.Groundwater")), enforce=True)
    assert o.departments == {"groundwater"}


@pytest.mark.parametrize("hdr", [{}, {"X-MS-CLIENT-PRINCIPAL": "not base64 json"}, header(upn=None),
                                 header(upn="an-app-id-without-at")])
def test_no_signed_in_person_is_forbidden(hdr):
    with pytest.raises(ToolFailure) as e:
        officer(hdr, enforce=True)
    assert e.value.error.code == "forbidden"


def test_review_role_required_in_azure_but_not_on_the_laptop():
    hdr = header(roles=("Dept.AirIndustrial",))
    with pytest.raises(ToolFailure):
        officer(hdr, enforce=True)
    assert officer(hdr, enforce=False).departments == {"air_industrial"}


def test_require_department():
    o = officer(header(roles=("Review.Act", "Dept.Groundwater")), enforce=True)
    o.require("groundwater")
    with pytest.raises(ToolFailure) as e:
        o.require("air_industrial")
    assert e.value.error.code == "not_your_department"


# ---------- the lists ----------

def test_copilot_tools_are_separate_from_the_agents_tools():
    assert not {t.name for t in TOOLS} & {t.name for t in COPILOT_TOOLS}
    assert all(t.audience == "officer" for t in COPILOT_TOOLS) and all(t.audience == "agent" for t in TOOLS)
    from src.agents.tool_client import InProcess
    assert not set(InProcess(Deps()).specs) & set(COPILOT_BY_NAME)


def test_runner_refuses_a_copilot_call_without_an_officer():
    status, body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, FakeSource(), hdr={})
    assert status == 403 and ToolError.model_validate(body).code == "forbidden"


# ---------- get_case_summary ----------

def test_summary_for_own_department():
    src = FakeSource()
    status, body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, src)
    assert status == 200
    assert body["review_ready"] is True and body["recommendation"] == "approve" and body["risk_tier"] == "low"
    assert [f["requirement_code"] for f in body["findings"]] == ["buffer_distance", "waste_storage"]
    assert body["findings"][1]["clauses"] == ["RD-03 Art.4 v1"]
    assert body["risk_factors"][0]["code"] == "prior_refusal"
    assert body["proposed_conditions"] == [{"text": "Keep bunds", "clause": "RD-03 Art.4 v1"}]
    assert [d["kind"] for d in body["drafts"]] == ["decision_pack", "decision_letter"]
    assert src.rows == [("case_viewed", "reviewer.air@example.test", "UC1-PT1-000013", RUN, None, None)]


def test_draft_links_use_the_site_address_when_set(monkeypatch):
    monkeypatch.setenv("SHAREPOINT_SITE_URL", "https://contoso.example/sites/Permits/")
    body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, FakeSource())[1]
    assert body["drafts"][0]["url"] == "https://contoso.example/sites/Permits/Drafts/air_industrial/UC1-PT1-000013/decision_pack.docx"


def test_site_address_derived_from_the_applications_link(monkeypatch):
    monkeypatch.delenv("SHAREPOINT_SITE_URL", raising=False)
    monkeypatch.setenv("APPLICATIONS_WEB_URL", "https://contoso.example/sites/Permits/Applications")
    body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, FakeSource())[1]
    assert body["drafts"][1]["url"] == ("https://contoso.example/sites/Permits/Drafts/air_industrial/UC1-PT1-000013/"
                                        "decision_letter.docx")


def test_another_department_is_refused_and_logged_without_case_data():
    src = FakeSource()
    status, body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, src,
                        header(upn="reviewer.gw@example.test", roles=("Review.Act", "Dept.Groundwater")))
    assert status == 403 and body["code"] == "not_your_department"
    assert "UC1-PT1-000013" not in json.dumps(body) and "approve" not in json.dumps(body)
    assert src.rows == [("access_denied", "reviewer.gw@example.test", "UC1-PT1-000013", None, None,
                         {"requested_department": "air_industrial", "officer_departments": ["groundwater"]})]


def test_unknown_case_is_404_and_not_logged():
    src = FakeSource()
    status, body = call("get_case_summary", {"case_id": "UC1-PT1-000999"}, src)
    assert status == 404 and src.rows == []


def test_ledger_down_shows_nothing():
    status, body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, FakeSource(ledger_down=True))
    assert status == 503 and body["retryable"] is True and "findings" not in body


def test_rfi_case_lists_its_gaps_and_no_recommendation():
    src = FakeSource(case=case_row(run_status="rfi_drafted", recommendation=None, risk_tier=None, total_risk_score=None,
                                   pack_path=None, letter_type="rfi_letter",
                                   letter_path="Drafts/air_industrial/UC1-PT1-000013/rfi_letter.docx"),
                     findings=[], details=[{"kind": "checklist_missing", "code": "C2", "text": "Site plan missing",
                                            "value": None, "weighted": None, "clause_id": None, "clause_version": None}])
    body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, src)[1]
    assert body["recommendation"] is None and body["checklist_gaps"] == [
        {"item_code": "C2", "status": "missing", "reason": "Site plan missing"}]


# ---------- get_finding_evidence ----------

def test_evidence_with_citation_and_field():
    src = FakeSource()
    status, body = call("get_finding_evidence", {"case_id": "UC1-PT1-000013", "requirement_code": "waste_storage"}, src)
    assert status == 200
    assert body["citations"] == [{"rule_document": "RD-01", "clause": "RD-03 Art.4", "version": "1", "quote": "exact words",
                                  "quote_verified": True, "in_force_on_application_date": True}]
    assert body["evidence"]["field"] == "site_latitude" and body["evidence"]["page"] == 1
    assert src.rows[0][0] == "evidence_viewed" and src.rows[0][5] == {"requirement_code": "waste_storage"}


def test_unknown_requirement_names_the_runs_codes():
    src = FakeSource()
    status, body = call("get_finding_evidence", {"case_id": "UC1-PT1-000013", "requirement_code": "noise"}, src)
    assert status == 404 and "buffer_distance, waste_storage" in body["message"] and src.rows == []


def test_evidence_for_another_department_is_refused():
    src = FakeSource()
    status, _ = call("get_finding_evidence", {"case_id": "UC1-PT1-000013", "requirement_code": "waste_storage"}, src,
                     header(roles=("Review.Act", "Dept.Groundwater")))
    assert status == 403 and src.rows[0][0] == "access_denied"


# ---------- submit_review ----------

def test_submit_returns_what_the_flow_needs():
    src = FakeSource()
    status, body = call("submit_review", submit_body(), src)
    assert status == 200
    assert (body["officer"], body["case_id"], body["run_id"], body["outcome"], body["reason"]) == (
        "reviewer.air@example.test", "UC1-PT1-000013", RUN.upper(), "approve", "Standard conditions")
    assert json.loads(body["feedback_json"]) == [{"requirement": "buffer_distance", "action": "accept"},
                                                 {"requirement": "waste_storage", "action": "reject",
                                                  "reason": "bund drawing missing"}]
    assert body["warnings"] == []
    event, who, case, run, reason, note = src.rows[0]
    assert (event, reason, note["rejected"], note["differs_from_recommendation"]) == (
        "review_submitted", "Standard conditions", 1, False)


@pytest.mark.parametrize("change, code, words", [
    ({"run_id": str(uuid.uuid4())}, "not_ready", "latest run"),
    ({"feedback": [{"requirement_code": "noise", "action": "accept"}]}, "invalid_input", "not a finding"),
    ({"feedback": [{"requirement_code": "waste_storage", "action": "accept"},
                   {"requirement_code": "waste_storage", "action": "accept"}]}, "invalid_input", "twice"),
    ({"feedback": [{"requirement_code": "waste_storage", "action": "edit", "reason": "  "}]}, "invalid_input",
     "reason is required"),
    ({"outcome": "request_information"}, "invalid_input", "RFI letter"),
    ({"outcome": "refuse", "reason": None}, "invalid_input", "differs"),
])
def test_submit_refusals(change, code, words):
    src = FakeSource()
    status, body = call("submit_review", submit_body(**change), src)
    assert body["code"] == code and words in body["message"] and src.rows == []


def test_submit_refuses_a_run_not_waiting_for_review():
    status, body = call("submit_review", submit_body(), FakeSource(case=case_row(run_status="completed")))
    assert status == 409 and "not waiting" in body["message"]


def test_decided_run_is_not_ready_and_cant_be_submitted():
    src = FakeSource(case=case_row(review_state="decided"))
    body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, src)[1]
    assert (body["review_state"], body["review_ready"]) == ("decided", False)
    status, err = call("submit_review", submit_body(), FakeSource(case=case_row(review_state="decided")))
    assert status == 409 and "already been decided" in err["message"]


def test_submitted_or_returned_run_can_be_sent_again():
    for state in ("submitted", "returned"):
        assert call("submit_review", submit_body(), FakeSource(case=case_row(review_state=state)))[0] == 200


def test_submit_refuses_a_run_without_a_letter():
    """A5: no recommendation, no decision letter; the flow's letter step would fail."""
    src = FakeSource(case=case_row(run_status="routed_to_officer", recommendation=None, letter_path=None, letter_type=None))
    status, body = call("submit_review", submit_body(), src)
    assert status == 409 and "no letter" in body["message"]


def test_submit_takes_feedback_as_text():
    """The Copilot Studio topic sends the feedback as one JSON text (BF-G14); same result as the list."""
    text = json.dumps(submit_body()["feedback"])
    status, body = call("submit_review", submit_body(feedback=[], feedback_text=text), FakeSource())
    assert status == 200
    assert json.loads(body["feedback_json"])[1] == {"requirement": "waste_storage", "action": "reject",
                                                    "reason": "bund drawing missing"}


def test_submit_feedback_text_empty_reason_on_accept_is_fine_and_rules_still_apply():
    ok = '[{"requirement_code":"buffer_distance","action":"accept","reason":""}]'
    assert call("submit_review", submit_body(feedback=[], feedback_text=ok), FakeSource())[0] == 200
    bad = '[{"requirement_code":"waste_storage","action":"reject","reason":""}]'
    status, body = call("submit_review", submit_body(feedback=[], feedback_text=bad), FakeSource())
    assert status == 400 and "reason is required" in body["message"]


def test_submit_feedback_text_refusals():
    for text, words in [("not json", "not valid JSON"), ('{"a": 1}', "JSON list")]:
        status, body = call("submit_review", submit_body(feedback=[], feedback_text=text), FakeSource())
        assert status == 400 and words in " ".join(body["details"]), (text, body)
    status, body = call("submit_review", submit_body(feedback_text="[]"), FakeSource())
    assert status == 400 and "not both" in " ".join(body["details"])


def test_submit_high_risk_needs_a_reason():
    status, body = call("submit_review", submit_body(reason=""), FakeSource(case=case_row(risk_tier="high")))
    assert status == 400 and "high-risk" in body["message"]


def test_submit_rfi_run_accepts_only_request_information():
    rfi = case_row(run_status="rfi_drafted", recommendation="request_information", letter_type="rfi_letter")
    assert call("submit_review", submit_body(), FakeSource(case=rfi))[1]["code"] == "invalid_input"
    status, body = call("submit_review", submit_body(outcome="request_information", feedback=[]), FakeSource(case=rfi))
    assert status == 200 and body["outcome"] == "request_information" and body["feedback_json"] == "[]"


def test_submit_differing_outcome_warns_about_the_letter():
    src = FakeSource()
    status, body = call("submit_review", submit_body(outcome="approve_with_conditions"), src)
    assert status == 200 and "Edit the Word letter" in body["warnings"][0]
    assert src.rows[0][5]["differs_from_recommendation"] is True


def test_submit_by_another_department_is_refused_and_logged():
    src = FakeSource()
    status, body = call("submit_review", submit_body(), src, header(roles=("Review.Act", "Dept.Groundwater")))
    assert status == 403 and [r[0] for r in src.rows] == ["access_denied"]


# ---------- the dashboard line (D-135) ----------

def _review_lines(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == "uc1.metrics"]


def test_submit_logs_the_override_figure_without_names(caplog):
    with caplog.at_level("INFO", logger="uc1.metrics"):
        assert call("submit_review", submit_body(outcome="refuse", reason="Bund too small"), FakeSource())[0] == 200
    (line,) = _review_lines(caplog)
    assert line == {"event": "uc1.review_submitted", "v": 1, "case_id": "UC1-PT1-000013", "run_id": RUN,
                    "recommendation": "approve", "outcome": "refuse", "differs_from_recommendation": True,
                    "findings": 2, "edited": 0, "rejected": 1}
    assert "reviewer.air" not in caplog.text and "Bund too small" not in caplog.text


def test_refused_submission_logs_no_figure(caplog):
    with caplog.at_level("INFO", logger="uc1.metrics"):
        assert call("submit_review", submit_body(run_id=str(uuid.uuid4())), FakeSource())[0] != 200
    assert _review_lines(caplog) == []


def test_summary_gives_the_reason_in_words_not_only_the_code():
    """BF-V30 (D-139): the officer reads why the case came to them, as the agent recorded it."""
    why = "Text in emissions_waste_summary.pdf looks like an instruction to the AI. It was treated as data."
    src = FakeSource(case=case_row(run_status="routed_to_officer", recommendation=None,
                                   work_queue_reason="injection_suspected", work_queue_message=why))
    status, body = call("get_case_summary", {"case_id": "UC1-PT1-000013"}, src)
    assert status == 200 and (body["work_queue_reason"], body["work_queue_message"]) == ("injection_suspected", why)
    assert call("get_case_summary", {"case_id": "UC1-PT1-000013"}, FakeSource())[1]["work_queue_message"] is None
