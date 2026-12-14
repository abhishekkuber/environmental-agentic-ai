#!/usr/bin/env python
"""Part E, E1 and Part F, F4a/F4b: the three Word templates with placeholders (D-103, D-113, D-120): decision pack
v1.0, RFI letter and decision letter v1.1.

WHAT: writes <out>/templates/word/decision_pack.docx, rfi_letter.docx and decision_letter.docx. Each is an ordinary Word file
      whose text holds Jinja placeholders (`{{ case_id }}`) and loops (`{%tr for f in findings %}` repeats a
      table row; `{%p if conditions %}` keeps or drops paragraphs), filled later by
      src/common/word_template.py. The layout follows the HTML design in render/templates/en/ (same
      sections, same wording), so the PDF examples and the Word drafts say the same things.
WHY:  the brief keeps decision-pack and letter templates in SharePoint, versioned (data table), and the
      pack renders to Word (FR-1.14). The version is stamped in the file's properties (File → Info:
      "1.0"); `generate_pack` records it in work.drafts.template_version. The footer is literal text in
      the template, so every draft carries it (CLAUDE.md rule 7).

The placeholders each template expects (its contract with the code that fills it):
  both          department_name, case_id, permit_type, permit_name, applicant_name, site_address,
                application_date
  decision pack plot_id, land_use, activity, draft_date, run_label, no_recommendation,
                no_recommendation_reason, summary, ai_note, findings[requirement_label, verdict_label,
                clause_link, quote, rationale, officer_note, evidence_link], conditions[], recommendation_label,
                recommendation_reason, open_questions[], risk_tier, risk_score, approver_label,
                reason_required, risk_factors[description, weight], precedents[id, decision_date, outcome,
                activity]
  RFI letter    contact_email, letter_date, rfi_items[document, code, found, needed], deadline,
                response_days, rfi_clause, rfi_quote
  decision      contact_email, letter_date, activity, outcome_label, is_refusal, conditions[], grounds[],
  letter        decision_basis
  (The decision letter (D-113) is the letter the applicant receives after an officer approves; until then it
  is a draft like the others. It holds no AI text: outcome, conditions and grounds are copied from the checked
  assessment by the Draft step.)

The two letters, v1.1 (D-120): the letter the agent drafts is finished by the approval flow, so the parts that
change at approval are Word **content controls** (named boxes the flow fills with Word Online's "Populate a
Microsoft Word template"), and nothing else in the letter says "draft":
  Notice      "Draft: requires officer approval before it is sent."  → flow: "Approved on <date> by <approver>."
  Signature   "[Name of approving officer]"                          → flow: the approver's name
  header "Decision letter {{ case_id }}" (no "(draft) · DRAFT"); footer "Exercise content: fictional data." only.
The pack keeps its draft header, banner and footer (v1.0): it is never sent.

TESTS: tests/test_word_template.py fills the three templates from the worked examples and checks no
       placeholder is left; the letters carry exactly the controls Notice and Signature (plain text, unique
       names) before and after filling, and no "draft" outside the Notice; the pack has none.
       data/checks/check_eval.py checks the versions (pack 1.0, letters 1.1) and that the example .docx files
       (filled from them) carry the footer and the label's findings / RFI items.
Exercise content: fictional data.
"""
from __future__ import annotations

import io
import sys
from datetime import datetime
from pathlib import Path

import docx
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root: src.common.word_template
import common as C  # noqa: E402
from src.common.word_template import fixed_zip  # noqa: E402  (no PDF libraries needed here)

VERSION = "1.0"                 # decision pack
LETTER_VERSION = "1.1"          # RFI letter, decision letter (D-120)
FOOTER = "Draft: requires officer approval. Exercise content: fictional data."
LETTER_FOOTER = "Exercise content: fictional data."
NOTICE = "Draft: requires officer approval before it is sent."
SIGNATURE = "[Name of approving officer]"
CONTROLS = {"Notice": 1001, "Signature": 1002}    # name → id; the flow fills them by name (D-120)
RED = RGBColor(0xB0, 0x00, 0x20)
AUTHORITY = "THE AUTHORITY (FICTIONAL ENVIRONMENTAL REGULATOR) · {{ department_name }}"


def _doc(title: str, header: str, ref, version: str = VERSION, footer: str = FOOTER) -> docx.Document:
    d = docx.Document()
    cp = d.core_properties
    cp.title, cp.version, cp.subject = title, version, "Exercise content: fictional data"
    cp.author = cp.last_modified_by = "The Authority (fictional), policy owner"
    cp.created = cp.modified = cp.last_printed = datetime(ref.year, ref.month, ref.day)
    cp.revision = 1
    cp.keywords = "Exercise content: fictional data"
    d.styles["Normal"].font.name = "Arial"
    d.styles["Normal"].font.size = Pt(10)
    sec = d.sections[0]
    sec.header.paragraphs[0].text = header
    sec.footer.paragraphs[0].text = footer
    d.add_paragraph(AUTHORITY)
    return d


def _bold(d, text: str, red: bool = False):
    run = d.add_paragraph().add_run(text)
    run.bold = True
    if red:
        run.font.color.rgb = RED


def _control(d, name: str, text: str, red: bool = False):
    """A plain-text content control (Word: Developer → Plain Text Content Control) named `name`, holding one
    bold paragraph. The approval flow replaces its text by name (D-120); Word Online fills plain-text controls."""
    colour = '<w:color w:val="B00020"/>' if red else ""
    d.element.body.insert(len(d.element.body) - 1, parse_xml(
        f'<w:sdt {nsdecls("w")}><w:sdtPr><w:alias w:val="{name}"/><w:tag w:val="{name}"/>'
        f'<w:id w:val="{CONTROLS[name]}"/><w:text/></w:sdtPr><w:sdtContent><w:p><w:r><w:rPr><w:b/>{colour}'
        f'</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p></w:sdtContent></w:sdt>'))


def _sign(d):
    d.add_paragraph("Yours sincerely,")
    _control(d, "Signature", SIGNATURE)
    d.add_paragraph("{{ department_name }}, the Authority")


def _tag(d, tag: str):
    """A paragraph holding only a docxtpl block tag ({%p ... %}); the tag's paragraph disappears when filled."""
    d.add_paragraph(tag)


def _kv(d, rows: list[tuple[str, str]]):
    t = d.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in rows:
        a, b = t.add_row().cells
        a.text, b.text = k, v


def _loop_table(d, header: list[str], loop: str, cells: list[str]):
    """Header row, then the 3 rows docxtpl turns into one row per item: {%tr for %}, the cells, {%tr endfor %}."""
    t = d.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    for cell, h in zip(t.rows[0].cells, header):
        cell.text = h
        cell.paragraphs[0].runs[0].bold = True
    t.add_row().cells[0].text = "{%tr " + loop + " %}"
    for cell, v in zip(t.add_row().cells, cells):
        cell.text = v
    t.add_row().cells[0].text = "{%tr endfor %}"


def _list(d, var: str, style: str, empty: str):
    _tag(d, "{%p if " + var + " %}")
    _tag(d, "{%p for x in " + var + " %}")
    d.add_paragraph("{{ x }}", style=style)
    _tag(d, "{%p endfor %}")
    _tag(d, "{%p else %}")
    d.add_paragraph(empty)
    _tag(d, "{%p endif %}")


def decision_pack(ref) -> docx.Document:
    d = _doc("Decision pack template", "Decision pack (draft) {{ case_id }} · DRAFT", ref)
    d.add_heading("Decision pack (draft)", level=0)
    _bold(d, "Draft for officer review. This is not a decision. Nothing has been issued to the applicant.", red=True)
    _tag(d, "{%p if no_recommendation %}")
    _bold(d, "No AI recommendation: officer decision needed. {{ no_recommendation_reason }}", red=True)
    _tag(d, "{%p endif %}")
    _kv(d, [("Case", "{{ case_id }}"), ("Permit type", "{{ permit_type }} {{ permit_name }}"),
            ("Applicant", "{{ applicant_name }}"),
            ("Site", "{{ site_address }} (plot {{ plot_id }}, {{ land_use }})"), ("Activity", "{{ activity }}"),
            ("Application date", "{{ application_date }} (rules in force on this date apply)"),
            ("Draft prepared", "{{ draft_date }}"), ("Assessment run", "{{ run_label }}")])
    d.add_heading("1. Summary", level=2)
    d.add_paragraph("{{ summary }}")
    d.add_paragraph().add_run("{{ ai_note }}").italic = True
    d.add_heading("2. Findings", level=2)
    _loop_table(d, ["Requirement", "Verdict", "Clause", "Quoted passage and reason", "Evidence"],
                "for f in findings",
                ["{{ f.requirement_label }}", "{{ f.verdict_label }}", "{{r f.clause_link }}",
                 "“{{ f.quote }}” {{ f.rationale }}{% if f.officer_note %} Officer note: "
                 "{{ f.officer_note }}{% endif %}", "{{r f.evidence_link }}"])
    d.add_heading("3. Proposed conditions", level=2)
    _list(d, "conditions", "List Number", "None proposed.")
    d.add_heading("4. Recommendation", level=2)
    p = d.add_paragraph()
    p.add_run("{{ recommendation_label }}.").bold = True
    p.add_run(" {{ recommendation_reason }}")
    d.add_heading("5. Open questions for the officer", level=2)
    _list(d, "open_questions", "List Bullet", "None.")
    d.add_heading("6. Risk tier and factors", level=2)
    d.add_paragraph("Risk tier {{ risk_tier }} (score {{ risk_score }}). Approver: {{ approver_label }}"
                    "{% if reason_required %}; a written reason is required (BR-1.6){% endif %}.")
    _loop_table(d, ["Factor", "Weight"], "for r in risk_factors", ["{{ r.description }}", "{{ r.weight }}"])
    _tag(d, "{%p if not risk_factors %}")
    d.add_paragraph("No risk factors apply.")
    _tag(d, "{%p endif %}")
    d.add_heading("7. Similar past decisions (context only, not binding)", level=2)
    _loop_table(d, ["Precedent", "Decided", "Outcome", "Activity"], "for p in precedents",
                ["{{ p.id }}", "{{ p.decision_date }}", "{{ p.outcome }}", "{{ p.activity }}"])
    _tag(d, "{%p if not precedents %}")
    d.add_paragraph("None found.")
    _tag(d, "{%p endif %}")
    return d


def rfi_letter(ref) -> docx.Document:
    d = _doc("Request for information template", "Request for information {{ case_id }}", ref, LETTER_VERSION,
             LETTER_FOOTER)
    _control(d, "Notice", NOTICE, red=True)
    d.add_paragraph("{{ applicant_name }}\n{{ site_address }}\n{{ contact_email }}")
    d.add_paragraph("Date: {{ letter_date }}\nOur reference: {{ case_id }}\n"
                    "Application: {{ permit_type }} {{ permit_name }}, submitted {{ application_date }}")
    d.add_heading("Request for information", level=1)
    d.add_paragraph("Dear {{ applicant_name }},")
    d.add_paragraph("Thank you for your application. We have checked the documents you submitted against the "
                    "required documents for this permit type. The application is incomplete, so we cannot assess "
                    "it yet. Please provide the following:")
    _loop_table(d, ["#", "Document", "What we found", "What we need from you"], "for it in rfi_items",
                ["{{ loop.index }}", "{{ it.document }} ({{ it.code }})", "{{ it.found }}", "{{ it.needed }}"])
    _bold(d, "Please respond by {{ deadline }} ({{ response_days }} days from the date of this letter).")
    d.add_paragraph("This request is made under {{ rfi_clause }}: “{{ rfi_quote }}”")
    d.add_paragraph("When we receive the documents, we will continue with the assessment of your application. "
                    "If you have questions, reply to this letter quoting reference {{ case_id }}.")
    _sign(d)
    return d


def decision_letter(ref) -> docx.Document:
    d = _doc("Decision letter template", "Decision letter {{ case_id }}", ref, LETTER_VERSION, LETTER_FOOTER)
    _control(d, "Notice", NOTICE, red=True)
    d.add_paragraph("{{ applicant_name }}\n{{ site_address }}\n{{ contact_email }}")
    d.add_paragraph("Date: {{ letter_date }}\nOur reference: {{ case_id }}\n"
                    "Application: {{ permit_type }} {{ permit_name }}, submitted {{ application_date }}")
    d.add_heading("Decision on your application: {{ outcome_label }}", level=1)
    d.add_paragraph("Dear {{ applicant_name }},")
    _tag(d, "{%p if is_refusal %}")
    d.add_paragraph("We have assessed your application for {{ activity }} against the rules in force on "
                    "{{ application_date }}. We are unable to grant it, for the following reasons:")
    _list(d, "grounds", "List Number", "See the attached assessment.")
    d.add_paragraph("You may submit a new application that addresses these points.")
    _tag(d, "{%p else %}")
    d.add_paragraph("We have assessed your application for {{ activity }} against the rules in force on "
                    "{{ application_date }}, and we grant the {{ permit_name }}.")
    _tag(d, "{%p if conditions %}")
    d.add_paragraph("This decision is subject to the following conditions:")
    _list(d, "conditions", "List Number", "None.")
    _tag(d, "{%p endif %}")
    _tag(d, "{%p endif %}")
    d.add_paragraph("{{ decision_basis }}")
    d.add_paragraph("If you have questions about this decision, reply to this letter quoting reference {{ case_id }}.")
    _sign(d)
    return d


def main():
    args = C.base_arg_parser("Part E E1: Word templates with placeholders (D-103)").parse_args()
    cfg = C.load_config(args.config)
    ref = C.reference_date(cfg)
    dest = args.out / "templates" / "word"
    dest.mkdir(parents=True, exist_ok=True)
    for name, build in (("decision_pack", decision_pack), ("rfi_letter", rfi_letter),
                        ("decision_letter", decision_letter)):
        buf = io.BytesIO()
        build(ref).save(buf)
        (dest / f"{name}.docx").write_bytes(fixed_zip(buf.getvalue(), (ref.year, ref.month, ref.day, 0, 0, 0)))
        print(f"{name}.docx: version {VERSION if name == 'decision_pack' else LETTER_VERSION}")


if __name__ == "__main__":
    main()
