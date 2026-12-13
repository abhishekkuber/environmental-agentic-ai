"""Tests for the tool generate_pack and its store (src/tools/generate_pack.py, src/tools/draft_store.py; Part E E2).

Offline: templates from data/output/templates/word (make templates), drafts into a temporary folder, case facts
from the labels (UC1-P1-002 = A1's pack, air_industrial; UC1-P2-023 = A2's pack, groundwater), SharePoint faked.
Exercise content: fictional data.
"""
from __future__ import annotations

import io
import json
import uuid

import docx
import pytest

from src.tools.case_context import LabelsProvider
from src.tools.contracts import CaseContext, ToolFailure
from src.tools.draft_store import LOCAL_TEMPLATES, Links, LocalStore, SharePointStore
from src.tools.registry import BY_NAME, Deps
from src.tools.runner import run_tool

RUN = "1f0c1a2b-0000-4000-8000-000000000001"
SPEC = BY_NAME["generate_pack"]


def finding(label="Trade licence validity", verdict="met", clause="RD-01 Art.4 v2", **kw):
    f = dict(requirement_label=label, verdict=verdict, clause=clause, quote="The rule's sentence.",
             rationale="291 days left; at least 90 required.",
             evidence=dict(label="Trade licence copy (C3)", file="trade_licence.pdf", page=1, fields=["expiry_date"]))
    f.update(kw)
    return f


def pack(**over):
    p = dict(applicant_name="Santos Readymix L.L.C.", site_address="1 Test Road", plot_id="PLT-1", land_use="industrial",
             activity="chemical blending unit", draft_date="2026-08-19", summary="All four requirements are met.",
             summary_by="ai_checked", findings=[finding(), finding("Distance to protected area", clause="RD-01 Art.6 v2")],
             conditions=[], recommendation="approve", recommendation_reason="All assessed requirements are met.",
             open_questions=[], risk_tier="low", risk_score=0, approver="technical_reviewer", risk_factors=[],
             precedents=[dict(id="PREC-0001", decision_date="2026-01-27", outcome="approved",
                              activity="metal fabrication workshop")])
    p.update(over)
    return p


def rfi(**over):
    r = dict(applicant_name="A. Applicant", site_address="2 Test Road", contact_email="a@example.test",
             letter_date="2026-09-03", rfi_clause="RD-07 Art.6", rfi_quote="The rule.", response_days=30,
             items=[dict(document="Trade licence copy", code="C3", found="Expired on 2026-05-23.",
                         needed="Please submit a current trade licence."),
                    dict(document="Hydrogeological survey report", code="P2-2", found="Not submitted.",
                         needed="Please submit the hydrogeological survey report.")])
    r.update(over)
    return r


def letter(**over):
    x = dict(applicant_name="Santos Readymix L.L.C.", site_address="1 Test Road", contact_email="a@example.test",
             letter_date="2026-08-20", activity="chemical blending unit", outcome="approve", conditions=[], grounds=[])
    x.update(over)
    return x


@pytest.fixture
def store(tmp_path):
    if not (LOCAL_TEMPLATES / "decision_pack.docx").exists():
        pytest.skip("run `make templates` first")
    return LocalStore(drafts=tmp_path)


def call(store, body: dict, case_id="UC1-P1-002", run_id=RUN):
    ctx = {"case_id": case_id, "step_id": "drafting.pack"}
    if run_id:
        ctx["run_id"] = run_id
    status, text = run_tool(SPEC, json.dumps({"call_context": ctx, **body}), Deps(cases=LabelsProvider(), drafting=store))
    return status, json.loads(text)


def text_of(path) -> str:
    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]
    return "\n".join(parts + [d.sections[0].header.paragraphs[0].text])


def test_a1_pack_written_to_case_folder(store, tmp_path):
    status, out = call(store, {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 200, out
    assert out["path"] == "Drafts/air_industrial/UC1-P1-002/decision_pack_UC1-P1-002_1f0c1a2b.docx"
    assert out["template_version"] == "1.0" and out["web_url"] is None
    body = text_of(tmp_path / "air_industrial" / "UC1-P1-002" / out["file_name"])
    for s in ("UC1-P1-002", "Environmental NOC", "Air and Industrial Department", "RD-01 Art.4 v2", "RD-01 Art.6 v2",
              "trade_licence.pdf), page 1: expiry_date", "Approve.", "PREC-0001", RUN, "checked by code"):
        assert s in body, s
    assert "No AI recommendation" not in body


def test_case_facts_come_from_the_record_not_the_caller(store):
    """The pack's application date and department are the case record's (T4); the caller can't send its own."""
    status, out = call(store, {"draft_type": "decision_pack", "decision_pack": pack(), "application_date": "2020-01-01"})
    assert status == 400


def test_a5_pack_has_the_banner(store, tmp_path):
    p = pack(recommendation=None, no_recommendation=True,
             no_recommendation_reason="No rule could be confirmed to cover the activity on the application form.",
             recommendation_reason="The case is routed to an officer.",
             findings=[finding(), finding("Activity within the rules' scope", verdict="unclear", clause=None,
                                          officer_note="Officer decision needed.")])
    status, out = call(store, {"draft_type": "decision_pack", "decision_pack": p})
    assert status == 200, out
    body = text_of(tmp_path / "air_industrial" / "UC1-P1-002" / out["file_name"])
    assert "No AI recommendation: officer decision needed. No rule could be confirmed" in body
    assert "No recommendation." in body and "Officer note: Officer decision needed." in body


@pytest.mark.parametrize("over, why", [
    (dict(no_recommendation=True, no_recommendation_reason="x"), "banner and recommendation together"),
    (dict(recommendation=None), "neither banner nor recommendation"),
    (dict(recommendation=None, no_recommendation=True), "banner without reason"),
    (dict(recommendation="request_information"), "RFI case as a pack"),
    (dict(findings=[finding(clause=None)]), "met finding without a clause"),
    (dict(recommendation="approve_with_conditions"), "conditions missing"),
    (dict(findings=[]), "no findings"),
    (dict(findings=[finding(clause="RD-01 Art.4")]), "clause without version"),
    (dict(findings=[finding(evidence=dict(label="x", file="../other/x.pdf"))]), "file name with a folder"),
    (dict(send_to="applicant@example.test"), "unknown field"),
])
def test_rules_refused(store, over, why):
    status, out = call(store, {"draft_type": "decision_pack", "decision_pack": pack(**over)})
    assert status == 400 and out["code"] == "invalid_input", why


def test_wrong_content_and_missing_run(store):
    assert call(store, {"draft_type": "rfi_letter", "decision_pack": pack()})[0] == 400
    assert call(store, {"draft_type": "decision_pack", "decision_pack": pack(), "rfi_letter": rfi()})[0] == 400
    assert call(store, {"draft_type": "decision_pack", "decision_pack": pack()}, run_id=None)[0] == 400


def test_a2_rfi_letter(store, tmp_path):
    status, out = call(store, {"draft_type": "rfi_letter", "rfi_letter": rfi()}, case_id="UC1-P2-023")
    assert status == 200, out
    assert out["path"].startswith("Drafts/groundwater/UC1-P2-023/rfi_letter_")
    body = text_of(tmp_path / "groundwater" / "UC1-P2-023" / out["file_name"])
    assert body.index("(C3)") < body.index("(P2-2)")
    assert "2026-10-03" in body and "Groundwater well permit" in body and "RD-07 Art.6" in body


def test_decision_letter_grant_with_conditions(store, tmp_path):
    x = letter(outcome="approve_with_conditions", conditions=["Monitor PM10 monthly and report quarterly."])
    status, out = call(store, {"draft_type": "decision_letter", "decision_letter": x})
    assert status == 200, out
    assert out["path"] == "Drafts/air_industrial/UC1-P1-002/decision_letter_UC1-P1-002_1f0c1a2b.docx"
    body = text_of(tmp_path / "air_industrial" / "UC1-P1-002" / out["file_name"])
    for t in ("Decision on your application: Granted with conditions", "we grant the Environmental NOC",
              "Monitor PM10 monthly", "chemical blending unit", "Draft: requires officer approval before it is sent"):
        assert t in body, t
    assert "unable to grant" not in body


def test_decision_letter_refusal_lists_grounds(store, tmp_path):
    x = letter(outcome="refuse", grounds=[dict(requirement_label="Distance to protected area",
                                                reason="Site is 412 m from the edge; at least 500 m required.",
                                                clause="RD-01 Art.6 v2")])
    status, out = call(store, {"draft_type": "decision_letter", "decision_letter": x})
    assert status == 200, out
    body = text_of(tmp_path / "air_industrial" / "UC1-P1-002" / out["file_name"])
    assert "Decision on your application: Refused" in body and "unable to grant" in body
    assert "Distance to protected area: Site is 412 m from the edge; at least 500 m required. (RD-01 Art.6 v2)" in body
    assert "we grant" not in body


@pytest.mark.parametrize("over, why", [
    (dict(outcome="request_information"), "an RFI is not a decision letter"),
    (dict(outcome="approve_with_conditions"), "conditions missing"),
    (dict(outcome="refuse"), "refusal without grounds"),
    (dict(grounds=[dict(requirement_label="x", reason="y", clause="RD-01 Art.6 v2")]), "grounds on a grant"),
    (dict(outcome="refuse", grounds=[dict(requirement_label="x", reason="y", clause="RD-01 Art.6")]),
     "ground without clause version"),
    (dict(send_to="applicant@example.test"), "unknown field"),
])
def test_decision_letter_rules_refused(store, over, why):
    status, out = call(store, {"draft_type": "decision_letter", "decision_letter": letter(**over)})
    assert status == 400 and out["code"] == "invalid_input", why


def test_decision_letter_needs_its_own_content(store):
    assert call(store, {"draft_type": "decision_letter", "decision_pack": pack()})[0] == 400
    assert call(store, {"draft_type": "decision_letter", "decision_letter": letter(), "decision_pack": pack()})[0] == 400


def test_never_overwritten(store):
    assert call(store, {"draft_type": "decision_pack", "decision_pack": pack()})[0] == 200
    status, out = call(store, {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 400 and "never overwritten" in out["message"]


def test_links_point_to_rules_and_case_folder():
    links = Links("https://example.test/sites/Permits/Rules", "https://example.test/sites/Permits/Applications")
    case = CaseContext(case_id="UC1-PT1-000013", permit_type="PT-1", department="air_industrial",
                       application_date="2026-08-17")
    assert links.clause("RD-01 Art.4 v2") == "https://example.test/sites/Permits/Rules/RD-01_v2.pdf"
    assert links.evidence(case, "trade_licence.pdf") == \
        "https://example.test/sites/Permits/Applications/air_industrial/UC1-PT1-000013/trade_licence.pdf"


class FakeResponse:
    def __init__(self, status, content=b"", body=None):
        self.status_code, self.content, self._body = status, content, body or {}

    def json(self):
        return self._body


class FakeGraph:
    def __init__(self, template: bytes, put_status=201, pdf_status=403):
        self.template, self.put_status, self.pdf_status, self.calls = template, put_status, pdf_status, []

    def request(self, method, url, headers=None, timeout=None, data=None, params=None):
        self.calls.append((method, url) if not params else (method, url, params))
        if method == "GET" and params == {"format": "pdf"}:
            return FakeResponse(self.pdf_status, b"%PDF-1.7 fake" if self.pdf_status == 200 else b"")
        if method == "GET":
            return FakeResponse(200, self.template)
        return FakeResponse(self.put_status, body={"webUrl": "https://example.test/Drafts/x.docx"})


def sp_store(graph):
    return SharePointStore(templates_drive="tpl", drafts_drive="drf", token=lambda: {"Authorization": "Bearer t"},
                           session=graph, links=Links("https://example.test/Rules", "https://example.test/Applications"))


def test_sharepoint_addresses_and_links(store):
    g = FakeGraph((LOCAL_TEMPLATES / "decision_pack.docx").read_bytes())
    status, out = call(sp_store(g), {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 200, out
    (m1, u1), (m2, u2), _pdf_try = g.calls
    assert (m1, u1) == ("GET", "https://graph.microsoft.com/v1.0/drives/tpl/root:/decision_pack.docx:/content")
    assert m2 == "PUT" and u2.startswith("https://graph.microsoft.com/v1.0/drives/drf/root:/air_industrial/UC1-P1-002/")
    assert u2.endswith(":/content?@microsoft.graph.conflictBehavior=fail")
    assert out["web_url"] == "https://example.test/Drafts/x.docx"


def test_sharepoint_links_in_document(tmp_path):
    if not (LOCAL_TEMPLATES / "decision_pack.docx").exists():
        pytest.skip("run `make templates` first")
    saved = {}

    class Capture(SharePointStore):
        def save(self, case, file_name, data):
            saved["data"] = data
            return f"x/{file_name}", None

    g = FakeGraph((LOCAL_TEMPLATES / "decision_pack.docx").read_bytes())
    s = Capture(templates_drive="tpl", drafts_drive="drf", token=lambda: {}, session=g,
                links=Links("https://example.test/Rules", "https://example.test/Applications"))
    assert call(s, {"draft_type": "decision_pack", "decision_pack": pack()})[0] == 200
    rels = docx.Document(io.BytesIO(saved["data"])).part.rels.values()
    urls = {r.target_ref for r in rels if r.reltype.endswith("/hyperlink")}
    assert "https://example.test/Rules/RD-01_v2.pdf" in urls
    assert "https://example.test/Applications/air_industrial/UC1-P1-002/trade_licence.pdf" in urls


@pytest.mark.parametrize("status, code", [(403, "forbidden"), (404, "not_found"), (409, "invalid_input"),
                                          (429, "rate_limited"), (503, "upstream_unavailable")])
def test_sharepoint_errors(store, status, code):
    g = FakeGraph((LOCAL_TEMPLATES / "decision_pack.docx").read_bytes(), put_status=status)
    _, out = call(sp_store(g), {"draft_type": "decision_pack", "decision_pack": pack()})
    assert out["code"] == code


def test_template_that_no_longer_fits_goes_to_a_person(store, tmp_path):
    """A template edited so a placeholder has no value → rule_unreadable (a person fixes the template), not a retry."""
    d = docx.Document(str(LOCAL_TEMPLATES / "decision_pack.docx"))
    d.add_paragraph("{{ placeholder_nobody_fills }}")
    broken = tmp_path / "tpl"
    broken.mkdir()
    d.save(str(broken / "decision_pack.docx"))
    status, out = call(LocalStore(templates=broken, drafts=tmp_path / "d"),
                       {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 422 and out["code"] == "rule_unreadable"


def test_no_send_capability():
    """The tool list has no tool that sends, mails or issues (§3.8)."""
    words = ("send", "mail", "issue", "notify")
    assert not [t.name for t in BY_NAME.values() if any(w in t.name for w in words)]


# ---------- the PDF copy (D-104): best effort, never fails the tool ----------
def test_pdf_refused_keeps_word_only(store):
    g = FakeGraph((LOCAL_TEMPLATES / "decision_pack.docx").read_bytes(), pdf_status=403)
    status, out = call(sp_store(g), {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 200 and out["pdf_path"] is None and "may not convert" in out["pdf_note"]
    assert [c[0] for c in g.calls] == ["GET", "PUT", "GET"]                     # no PDF upload


def test_pdf_allowed_saved_next_to_the_word_file(store):
    g = FakeGraph((LOCAL_TEMPLATES / "decision_pack.docx").read_bytes(), pdf_status=200)
    status, out = call(sp_store(g), {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 200 and out["pdf_path"] == out["path"].removesuffix(".docx") + ".pdf"
    _, _, conv, (m, u) = g.calls
    assert conv[2] == {"format": "pdf"} and m == "PUT" and ".pdf:/content?@microsoft.graph.conflictBehavior=fail" in u


def test_pdf_conversion_error_keeps_word_only(store):
    g = FakeGraph((LOCAL_TEMPLATES / "decision_pack.docx").read_bytes(), pdf_status=406)
    status, out = call(sp_store(g), {"draft_type": "decision_pack", "decision_pack": pack()})
    assert status == 200 and out["pdf_path"] is None and "406" in out["pdf_note"]


def test_laptop_store_makes_no_pdf(store):
    status, out = call(store, {"draft_type": "rfi_letter", "rfi_letter": rfi()})
    assert status == 200 and out["pdf_path"] is None and "laptop" in out["pdf_note"]
