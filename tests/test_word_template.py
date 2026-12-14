"""Tests for src/common/word_template.py and the Word templates of make_word_templates.py (Part E E1, D-103).

Builds the three templates into a temporary folder, then fills them with small hand-made contexts shaped like
A1's decision pack, A5's pack with no AI recommendation (D-106), A2's RFI letter and the decision letter (D-113).
Exercise content: fictional data.
"""
import io
import subprocess
import sys
from datetime import date
from pathlib import Path

import docx
import pytest

from src.common.word_template import TemplateError, body_text, controls, fill, template_version

ROOT = Path(__file__).resolve().parents[1]
FOOTER = "Draft: requires officer approval. Exercise content: fictional data."
LETTER_FOOTER = "Exercise content: fictional data."
VERSIONS = {"decision_pack": "1.0", "rfi_letter": "1.1", "decision_letter": "1.1"}


@pytest.fixture(scope="module")
def templates(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    r = subprocess.run([sys.executable, str(ROOT / "data/generators/make_word_templates.py"), "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    return {n: (out / "templates" / "word" / f"{n}.docx").read_bytes() for n in ("decision_pack", "rfi_letter", "decision_letter")}


def finding(req, verdict, clause, **kw):
    return dict(requirement_label=req, verdict_label=verdict, clause=clause, quote="The rule's sentence.",
                rationale="Why.", officer_note="", evidence="Application form (C1, application_form.pdf), page 1", **kw)


def pack(**over):
    c = dict(department_name="Air and Industrial Department", case_id="UC1-PT1-000013", permit_type="PT-1",
             permit_name="Environmental NOC", applicant_name="Santos Readymix L.L.C.", site_address="1 Test Road",
             plot_id="PLT-1", land_use="industrial", activity="chemical blending unit", application_date="2026-08-17",
             draft_date="2026-08-19", run_label="run 1234", no_recommendation=False, no_recommendation_reason="",
             summary="All four requirements are met.", ai_note="Written by the AI, checked by code.",
             findings=[finding("Trade licence validity", "Met", "RD-01 Art.4 v2",
                               clause_url="https://example.test/Rules/RD-01_v2.pdf",
                               evidence_url="https://example.test/Applications/trade_licence.pdf")],
             conditions=[], recommendation_label="Approve", recommendation_reason="All requirements are met.",
             open_questions=[], risk_tier="low", risk_score=0, approver_label="Technical reviewer",
             reason_required=False, risk_factors=[], precedents=[])
    c.update(over)
    return c


def text(data: bytes) -> str:
    d = docx.Document(io.BytesIO(data))
    s = d.sections[0]
    return "\n".join([body_text(d), s.header.paragraphs[0].text, s.footer.paragraphs[0].text])


def test_templates_carry_version_and_footer(templates):
    for n, t in templates.items():
        assert template_version(t) == VERSIONS[n]
        want = FOOTER if n == "decision_pack" else LETTER_FOOTER
        assert docx.Document(io.BytesIO(t)).sections[0].footer.paragraphs[0].text == want


def test_decision_pack_fills_with_links(templates):
    out = fill(templates["decision_pack"], pack(), title="Decision pack (draft) UC1-PT1-000013")
    body = text(out)
    assert "{{" not in body and "{%" not in body
    assert "RD-01 Art.4 v2" in body and "page 1" in body and "Decision pack (draft) UC1-PT1-000013 · DRAFT" in body
    assert "No AI recommendation" not in body and "None proposed." in body and "None found." in body
    rels = docx.Document(io.BytesIO(out)).part.rels.values()
    urls = {r.target_ref for r in rels if r.reltype.endswith("/hyperlink")}
    assert urls == {"https://example.test/Rules/RD-01_v2.pdf", "https://example.test/Applications/trade_licence.pdf"}


def test_no_urls_means_plain_text(templates):
    f = finding("Distance to protected area", "Met", "RD-01 Art.6 v2")
    out = fill(templates["decision_pack"], pack(findings=[f]))
    rels = docx.Document(io.BytesIO(out)).part.rels.values()
    assert not [r for r in rels if r.reltype.endswith("/hyperlink")]
    assert "RD-01 Art.6 v2" in text(out)


def test_no_recommendation_banner_and_lists(templates):
    """A5 (D-106): the banner with the reason; conditions, open questions, factors and precedents filled."""
    c = pack(no_recommendation=True, recommendation_label="No recommendation",
             no_recommendation_reason="No rule could be confirmed to cover the activity on the application form.",
             conditions=["Monitor PM10 quarterly."], open_questions=["Do the rules apply to a temporary plant?"],
             risk_factors=[dict(description="Previous refusal", weight=2)],
             precedents=[dict(id="PR-001", decision_date="2025-01-01", outcome="approved", activity="x")])
    body = text(fill(templates["decision_pack"], c))
    assert "No AI recommendation: officer decision needed. No rule could be confirmed" in body
    for s in ("Monitor PM10 quarterly.", "temporary plant?", "Previous refusal", "PR-001"):
        assert s in body
    assert "None proposed." not in body and "No risk factors apply." not in body and "None found." not in body


def test_rfi_letter(templates):
    c = dict(department_name="Groundwater Department", case_id="UC1-PT2-000033", permit_type="PT-2",
             permit_name="Groundwater well permit", applicant_name="A. Applicant", site_address="2 Test Road",
             application_date="2026-09-01", contact_email="a@example.test", letter_date="2026-09-03",
             rfi_items=[dict(document="Trade licence copy", code="C3", found="Expired.", needed="A valid licence."),
                        dict(document="Hydrogeological survey report", code="P2-2", found="Not submitted.",
                             needed="Please submit it.")],
             deadline="2026-10-03", response_days=30, rfi_clause="RD-07 Art.6", rfi_quote="The rule.")
    body = text(fill(templates["rfi_letter"], c))
    assert "(C3)" in body and "(P2-2)" in body and "2026-10-03" in body and "{{" not in body


def test_missing_value_and_escaping(templates):
    c = pack()
    del c["summary"]
    with pytest.raises(TemplateError):
        fill(templates["decision_pack"], c)
    body = text(fill(templates["decision_pack"], pack(activity="tanks < 5 m³ & pumps")))
    assert "tanks < 5 m³ & pumps" in body


def test_deterministic(templates):
    a = fill(templates["decision_pack"], pack(), when=date(2026, 8, 19))
    b = fill(templates["decision_pack"], pack(), when=date(2026, 8, 19))
    assert a == b


def letter_ctx(**over):
    c = dict(department_name="Air and Industrial Department", case_id="UC1-PT1-000013", permit_type="PT-1",
             permit_name="Environmental NOC", applicant_name="Santos Readymix L.L.C.", site_address="1 Test Road",
             application_date="2026-08-17", contact_email="a@example.test", letter_date="2026-08-20",
             activity="chemical blending unit", outcome_label="Granted", is_refusal=False, conditions=[], grounds=[],
             decision_basis="Made by an authorised officer.")
    c.update(over)
    return c


def test_decision_letter_grant_and_refusal(templates):
    grant = text(fill(templates["decision_letter"], letter_ctx(), title="Decision letter (draft) UC1-PT1-000013"))
    assert "{{" not in grant and "{%" not in grant
    assert "we grant the Environmental NOC" in grant and "unable to grant" not in grant
    assert "subject to the following conditions" not in grant and LETTER_FOOTER in grant
    cond = text(fill(templates["decision_letter"], letter_ctx(conditions=["Monitor PM10 monthly."])))
    assert "subject to the following conditions" in cond and "Monitor PM10 monthly." in cond
    refused = text(fill(templates["decision_letter"], letter_ctx(outcome_label="Refused", is_refusal=True,
                                                                  grounds=["Distance: too close (RD-01 Art.6 v2)"])))
    assert "unable to grant" in refused and "Distance: too close (RD-01 Art.6 v2)" in refused
    assert "we grant" not in refused


# ---------- D-120: the letters' content controls, filled by the approval flow ----------
def test_letters_carry_notice_and_signature_controls_and_the_pack_none(templates):
    for n in ("rfi_letter", "decision_letter"):
        d = docx.Document(io.BytesIO(templates[n]))
        assert controls(d) == {"Notice": "Draft: requires officer approval before it is sent.",
                               "Signature": "[Name of approving officer]"}, n
        ids = [e.get(docx.oxml.ns.qn("w:val")) for e in d.element.body.iter(docx.oxml.ns.qn("w:id"))]
        assert len(ids) == len(set(ids)) == 2      # unique (Word Online requires unique control names)
        plain = d.element.body.findall(".//" + docx.oxml.ns.qn("w:text"))
        assert len(plain) == 2                      # both plain text: the kind Word Online fills
    assert controls(docx.Document(io.BytesIO(templates["decision_pack"]))) == {}


def test_filled_letter_keeps_the_controls_and_says_draft_only_there(templates):
    d = docx.Document(io.BytesIO(fill(templates["decision_letter"], letter_ctx())))
    assert set(controls(d)) == {"Notice", "Signature"}
    s = d.sections[0]
    outside = body_text(d).replace(controls(d)["Notice"], "") + s.header.paragraphs[0].text + s.footer.paragraphs[0].text
    assert "draft" not in outside.lower()          # once the flow replaces the Notice, nothing says "draft"
    assert s.header.paragraphs[0].text == "Decision letter UC1-PT1-000013"
    rfi = docx.Document(io.BytesIO(fill(templates["rfi_letter"], dict(
        department_name="Groundwater Department", case_id="UC1-PT2-000033", permit_type="PT-2",
        permit_name="Groundwater well permit", applicant_name="A. Applicant", site_address="2 Test Road",
        application_date="2026-09-01", contact_email="a@example.test", letter_date="2026-09-03", rfi_items=[],
        deadline="2026-10-03", response_days=30, rfi_clause="RD-07 Art.6", rfi_quote="The rule."))))
    assert set(controls(rfi)) == {"Notice", "Signature"}
