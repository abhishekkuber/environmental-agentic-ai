"""Fill a Word template (decision pack, RFI letter) with a case's content (Part E; D-103, D-107).

WHAT: `fill(template_bytes, context)` returns a finished .docx. The template is a normal Word file with
      placeholders written in Jinja (`{{ case_id }}`, a row loop `{%tr for f in findings %}`), filled by
      the `docxtpl` library. Each finding's clause and evidence become clickable links when the context
      gives a URL for them. `template_version()` reads the version the template's author stamped on it.
WHY:  the brief keeps the templates in SharePoint, versioned (data table), and the pack must render to
      Word and link every finding to its evidence (FR-1.14). With placeholders in a Word file, the policy
      owner can change the wording in Word without a code change; code only supplies the content.
      One function, used by two callers: the data generator's worked examples (render_templates.py) and,
      in Azure, the `generate_pack` tool. So the examples prove the same filling code the tool runs.

Safety: an undefined placeholder is an error (a typo in a template can't silently print nothing), the
content is escaped (an applicant's text can't inject Word markup), and a finished document that still
contains "{{" or "{%" is refused.

TESTS (tests/test_word_template.py):
  - both generated templates fill from the worked-example contexts; no placeholder is left;
  - a finding with clause_url / evidence_url gets two hyperlinks in the document; without URLs, plain text;
  - a missing context key raises (StrictUndefined); text with "<" or "&" comes out as typed;
  - the version stamped by make_word_templates.py is read back ("1.0");
  - the same template and context give byte-identical output (fixed zip timestamps);
  - body_text() includes text inside content controls; controls() names the letters' Notice and Signature.

FLOW (A1's decision pack, finding "Trade licence validity"):
  context["findings"][1] = {"clause": "RD-01 Art.4 v2", "clause_url": "https://…/Rules/RD-01_v2.pdf",
                            "evidence": "Trade licence copy (C3, trade_licence.pdf), page 1", "evidence_url": …}
  → links(): adds clause_link / evidence_link (RichText with a hyperlink each)
  → docxtpl renders the row loop: one table row per finding, the two link cells clickable
  → leftover check: no "{{" in the text → bytes returned, with fixed timestamps when `when` is given.
Exercise content: fictional data.
"""
from __future__ import annotations

import io
import zipfile
from datetime import date, datetime

import docx
from docxtpl import DocxTemplate, RichText
from jinja2 import Environment, StrictUndefined

LINK_FIELDS = ("clause", "evidence")      # each finding: <name> (text) and optional <name>_url
LINK_COLOUR = "0563C1"                    # Word's own hyperlink blue


class TemplateError(ValueError):
    """The template and the content don't fit together (missing placeholder value, leftover tag)."""


def body_text(doc) -> str:
    """Every paragraph of the document body as text, in order, including table cells and content controls
    (python-docx's `doc.paragraphs` skips paragraphs inside a content control, D-120)."""
    from docx.oxml.ns import qn
    return "\n".join("".join(t.text or "" for t in p.iter(qn("w:t"))) for p in doc.element.body.iter(qn("w:p")))


def controls(doc) -> dict[str, str]:
    """Content controls in the body: name (alias) → text. The letters have Notice and Signature (D-120)."""
    from docx.oxml.ns import qn
    out = {}
    for sdt in doc.element.body.iter(qn("w:sdt")):
        alias = sdt.find(f"{qn('w:sdtPr')}/{qn('w:alias')}")
        out[alias.get(qn("w:val")) if alias is not None else ""] = "".join(t.text or "" for t in sdt.iter(qn("w:t")))
    return out


def template_version(template: bytes) -> str:
    """The version the template's author stamped in File → Info → Properties ("1.0")."""
    v = docx.Document(io.BytesIO(template)).core_properties.version
    if not v:
        raise TemplateError("template has no version property")
    return v


def _link(tpl: DocxTemplate, text: str, url: str | None) -> RichText:
    rt = RichText()
    if url:
        rt.add(text, url_id=tpl.build_url_id(url), color=LINK_COLOUR, underline=True)
    else:
        rt.add(text)
    return rt


def links(tpl: DocxTemplate, context: dict) -> dict:
    """A copy of the context where each finding also has clause_link and evidence_link."""
    out = dict(context)
    out["findings"] = [
        {**f, **{f"{k}_link": _link(tpl, f.get(k) or "None", f.get(f"{k}_url")) for k in LINK_FIELDS}}
        for f in context.get("findings", [])
    ]
    return out


def fixed_zip(data: bytes, when: tuple) -> bytes:
    """Rewrite the .docx (a zip) with fixed entry timestamps, so the same input gives the same bytes."""
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            zi = zipfile.ZipInfo(info.filename, date_time=when)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o600 << 16
            dst.writestr(zi, src.read(info.filename))
    return buf.getvalue()


def _text(d: docx.Document) -> str:
    parts = [body_text(d)]            # body, tables and content controls
    for s in d.sections:
        parts += [p.text for p in s.header.paragraphs] + [p.text for p in s.footer.paragraphs]
    return "\n".join(parts)


def fill(template: bytes, context: dict, title: str | None = None, when: date | None = None) -> bytes:
    """The filled document. `title` goes into the file's properties; `when` fixes its dates and zip times."""
    tpl = DocxTemplate(io.BytesIO(template))
    env = Environment(undefined=StrictUndefined, autoescape=True)
    try:
        tpl.render(links(tpl, context), jinja_env=env)
    except Exception as e:  # jinja's UndefinedError, a broken tag: one clear error type for callers
        raise TemplateError(f"template could not be filled: {e}") from e
    cp = tpl.docx.core_properties
    if title:
        cp.title = title
    if when:
        cp.created = cp.modified = cp.last_printed = datetime(when.year, when.month, when.day)
    buf = io.BytesIO()
    tpl.save(buf)                      # docxtpl writes the filled headers and footers only when saving
    data = buf.getvalue()
    left = [t for t in ("{{", "{%", "}}", "%}") if t in _text(docx.Document(io.BytesIO(data)))]
    if left:                           # checked on the saved file: what the officer would open
        raise TemplateError(f"placeholders left in the document: {left}")
    return fixed_zip(data, (when.year, when.month, when.day, 0, 0, 0)) if when else data
