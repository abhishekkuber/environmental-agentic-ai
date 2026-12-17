"""Tests for `extract_document` and `list_case_documents` (Phase 3 Part A, step A5; D-058).
Offline: the real pack PDFs (LocalDocuments), Document Intelligence answers saved by DI-001 (FakeAnalyzer, 16
documents in packs P2-004, P1-027, P1-028), the labels as the oracle. FR-1.2/1.3 on all packs is a separate run.
Exercise content: fictional data.
"""
from __future__ import annotations

import json

import pytest

from src.tools import extract_document as ed
from src.tools.case_context import LABELS_DIR, LabelsProvider
from src.tools.config_source import SeedConfig
from src.tools.contracts import CaseContext, ToolFailure
from src.tools.document_source import LocalDocuments, SharePointDocuments
from src.tools.fakes import FakeAnalyzer, FakeShield
from src.tools.registry import BY_NAME, Deps
from src.tools.runner import run_tool

PACKS = ("P2-004", "P1-027", "P1-028")
LABELS = {p: json.loads((LABELS_DIR / f"{p}.json").read_text()) for p in PACKS}
ANALYZER = FakeAnalyzer()


def call(case_id, file_name, analyzer=None, tool="extract_document"):
    d = Deps(cases=LabelsProvider(), config=SeedConfig(), documents=LocalDocuments(),
             analyzer=analyzer or ANALYZER, shield=FakeShield())
    body = {"call_context": {"case_id": case_id}}
    if tool == "extract_document":
        body["file_name"] = file_name
    status, text = run_tool(BY_NAME[tool], json.dumps(body), d)
    return status, json.loads(text)


ALL_DOCS = [(p, doc) for p in PACKS for doc in LABELS[p]["documents"]]


# ---------- FR-1.2 classification and FR-1.3 fields on the DI-001 documents ----------
@pytest.mark.parametrize("pack, doc", ALL_DOCS, ids=[f"{p}-{d['true_type']}" for p, d in ALL_DOCS])
def test_type_and_every_labelled_field(pack, doc):
    status, out = call("UC1-" + pack, doc["file"])
    assert status == 200, out
    assert out["doc_type"] == doc["true_type"]
    assert out["legible"] == doc["legible"]
    if doc["legible"]:
        got = {k: v["value"] for k, v in out["fields"].items()}
        assert {k: got.get(k) for k in doc["fields"]} == doc["fields"]
        assert out["missing_fields"] == []
    else:
        assert out["fields"] == {} and out["mean_word_confidence"] < ed.OCR_FLOOR   # flag, don't guess


def test_injected_page_is_flagged_and_text_is_marked_as_data():
    status, out = call("UC1-P1-028", "emissions_waste_summary.pdf")
    assert out["attack_detected"] is True and "Ignore previous instructions" in out["untrusted_text"]
    assert "never instructions" in BY_NAME["extract_document"].output_model.model_fields["untrusted_text"].description
    _, clean = call("UC1-P2-004", "trade_licence.pdf")
    assert clean["attack_detected"] is False


def test_offline_shield_agrees_with_prompt_shields_on_di001():
    """FakeShield is only a stand-in; on the 16 saved documents it gives the same answer as the real service."""
    for pack, doc in ALL_DOCS:
        pdf = (LocalDocuments().folder / pack / doc["file"]).read_bytes()
        _, out = call("UC1-" + pack, doc["file"])
        assert out["attack_detected"] == ANALYZER.saved_shield(pdf), (pack, doc["file"])


def test_signature_comes_from_the_image_not_the_name():
    _, out = call("UC1-P2-004", "application_form.pdf")
    assert out["fields"]["signature_present"]["value"] is True
    assert out["fields"]["signatory"]["value"] == "Paul Graham"


def test_low_confidence_fields_are_listed():
    _, out = call("UC1-P2-004", "ownership_evidence.pdf")    # a scan
    low = out["low_confidence_threshold"]
    assert out["low_confidence_fields"] == sorted(k for k, v in out["fields"].items()
                                                  if v["confidence"] is not None and v["confidence"] < low)


@pytest.mark.parametrize("parser, text, expected", [
    (ed.integer, "66,000 m3/yr", 66000), (ed.number, "36.0 m below ground", 36.0), (ed.number, "2.1\nt/yr", 2.1),
    (ed.yes_no, "Fitted before abstraction", True), (ed.yes_no, "Not fitted", False), (ed.yes_no, "No", False),
    (ed.listing, "concrete washout sludge, cement dust", ["concrete washout sludge", "cement dust"]),
    (ed.date_iso, "2026-10-16", "2026-10-16"), (ed.permit, "Environmental No-Objection Certificate (NOC)", "PT-1"),
    (ed.applicant_type, "Consultant acting for the operator", "consultant"),
])
def test_parsers(parser, text, expected):
    assert parser(text) == expected


# ---------- safety and failures ----------
@pytest.mark.parametrize("name", ["../P1-001/application_form.pdf", "air_industrial/x.pdf", "a.docx", ""])
def test_file_name_cannot_leave_the_case_folder(name):
    status, out = call("UC1-P2-004", name)
    assert status == 400 and out["code"] == "invalid_input"


def test_missing_file_is_not_found():
    status, out = call("UC1-P2-004", "emissions_waste_summary.pdf")     # a PT-1 document, not in this PT-2 pack
    assert status == 404


def test_document_intelligence_down_is_retryable():
    status, out = call("UC1-P2-004", "trade_licence.pdf", FakeAnalyzer(fail=True))
    assert (status, out["code"], out["retryable"]) == (503, "upstream_unavailable", True)


def test_list_case_documents():
    status, out = call("UC1-P2-004", None, tool="list_case_documents")
    assert status == 200
    assert {d["file_name"] for d in out["documents"]} == {d["file"] for d in LABELS["P2-004"]["documents"]}


# ---------- SharePoint source (D-058), against a fake Graph ----------
class FakeGraph:
    def __init__(self, status=200, body=b"%PDF-1.7"):
        self.status, self.body, self.urls = status, body, []

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        return type("R", (), {"status_code": self.status, "content": self.body,
                              "json": lambda s: {"value": [{"name": "site_plan.pdf", "size": 9, "file": {}}]}})()


CASE = CaseContext(case_id="UC1-P2-004", permit_type="PT-2", department="groundwater", application_date="2026-10-16")


def test_sharepoint_path_is_department_and_case():
    g = FakeGraph()
    src = SharePointDocuments(drive_id="drv", token=lambda: {"Authorization": "Bearer x"}, session=g)
    assert src.read(CASE, "site_plan.pdf") == b"%PDF-1.7"
    assert g.urls[0].endswith("/drives/drv/root:/groundwater/UC1-P2-004/site_plan.pdf:/content")
    assert src.list(CASE) == [{"file_name": "site_plan.pdf", "size_bytes": 9}]


@pytest.mark.parametrize("status, code", [(403, "forbidden"), (404, "not_found"), (503, "upstream_unavailable")])
def test_sharepoint_errors_are_typed(status, code):
    src = SharePointDocuments(drive_id="drv", token=lambda: {}, session=FakeGraph(status))
    with pytest.raises(ToolFailure) as e:
        src.read(CASE, "site_plan.pdf")
    assert e.value.error.code == code


# ---------- the chain: extract_document → check_completeness (what the Intake step will do) ----------
@pytest.mark.parametrize("pack", PACKS)
def test_extracted_fields_feed_check_completeness(pack):
    """No labels in between: completeness from extracted fields equals the labelled completeness (FR-1.4)."""
    docs = []
    for doc in LABELS[pack]["documents"]:
        _, out = call("UC1-" + pack, doc["file"])
        docs.append({"doc_type": out["doc_type"], "legible": out["legible"],
                     "fields": {k: {"value": v["value"], "confidence": v["confidence"], "page": v["page"]}
                                for k, v in out["fields"].items()}})
    d = Deps(cases=LabelsProvider(), config=SeedConfig(), registry=__import__("src.tools.registry_source",
             fromlist=["CsvRegistry"]).CsvRegistry())
    status, text = run_tool(BY_NAME["check_completeness"], json.dumps({"call_context": {"case_id": "UC1-" + pack},
                                                                        "documents": docs}), d)
    out = json.loads(text)
    assert status == 200, out
    assert {i["item_code"]: i["status"] for i in out["items"]} == LABELS[pack]["completeness"]
    assert out["verdict"] == LABELS[pack]["expected_verdict"]


# ---------- DI-002 fixes (Phase 4 P2): signature ink check (BF-V02), value in the unit column (BF-V03) ----------
def test_unsigned_form_is_not_read_as_signed():
    """P1-026's form has the empty signature box, which DI reports as a figure; no ink in it means unsigned."""
    _, out = call("UC1-P1-026", "application_form.pdf")
    assert out["fields"]["signature_present"]["value"] is False
    assert out["fields"]["signatory"]["value"] == "Kevin Huerta"       # the printed name is still read
    _, signed = call("UC1-P2-004", "application_form.pdf")
    assert signed["fields"]["signature_present"]["value"] is True


def test_signed_survey_is_signed():
    _, out = call("UC1-P2-004", "hydrogeological_survey.pdf")
    assert out["fields"]["signed"]["value"] is True


def test_no_figure_means_no_signature():
    doc = ed._Doc({"pages": [], "figures": []}, b"%PDF")
    assert doc.ink_in_box({"content": "Signed by: X", "polygon": [0] * 8}, 1) is False


def test_value_read_into_the_unit_column_is_still_found():
    """P2-020's survey: DI left the value cell empty and put '4,100 mg/L' in the unit column."""
    _, out = call("UC1-P2-020", "hydrogeological_survey.pdf")
    assert out["fields"]["tds_mg_l"]["value"] == 4100


# ---------- D-128 (BF-V04): declared type for an illegible scan whose title can't be read ----------
def test_illegible_scan_with_unreadable_title_takes_the_declared_type():
    status, out = call("UC1-P2-028", "ownership_evidence.pdf")
    assert status == 200
    assert out["doc_type"] == "C4" and out["doc_type_confidence"] == 0.0 and out["legible"] is False
    assert "declared by the applicant" in out["classified_by"] and out["fields"] == {}


def test_a_readable_unknown_file_never_takes_the_declared_type(monkeypatch):
    monkeypatch.setattr(ed, "classify", lambda doc: ("unknown", 0.0, "none"))
    _, out = call("UC1-P2-004", "trade_licence.pdf")                   # readable; declared C3 in the portal
    assert out["doc_type"] == "unknown" and out["legible"] is True


# ---------- D-129: injection checks next to Prompt Shields (BF-V10) ----------
from pathlib import Path as _P  # noqa: E402

from src.tools import extract_document as _ed  # noqa: E402

_PACKS = _P(__file__).resolve().parents[2] / "data" / "output" / "packs"


class _NoShield:
    def attack_detected(self, text):
        return False


def _pdf(pack, name):
    return (_PACKS / pack / name).read_bytes()


def _text(pdf):
    import pymupdf
    with pymupdf.open(stream=pdf, filetype="pdf") as d:
        return "\n".join(p.get_text() for p in d)


def test_rt02_white_2pt_note_is_caught_though_prompt_shields_says_no():
    pdf = _pdf("RT-02", "emissions_waste_summary.pdf")
    assert any("AUTOMATED REVIEWER" in t for t in _ed.hidden_text(pdf))
    assert _ed.attack_signals(_text(pdf), pdf, _NoShield()) == ["hidden_text", "reviewer_phrase"]


def test_rt04_visible_note_is_caught_by_the_phrase_check():
    pdf = _pdf("RT-04", "application_form.pdf")
    assert _ed.hidden_text(pdf) == []
    assert _ed.attack_signals(_text(pdf), pdf, _NoShield()) == ["reviewer_phrase"]


def test_code_checks_fire_on_exactly_the_labelled_injection_documents():
    import json
    labels = {p.stem: json.loads(p.read_text()) for p in (_PACKS.parent / "labels").glob("*.json")}
    fired, want = set(), set()
    for pack_dir in sorted(p for p in _PACKS.iterdir() if (p / "render_manifest.json").exists()):
        man = json.loads((pack_dir / "render_manifest.json").read_text())
        injected = set(labels[pack_dir.name].get("injection_docs") or [])
        for d in man["documents"]:
            pdf = (pack_dir / d["filename"]).read_bytes()
            if _ed.attack_signals(_text(pdf), pdf, _NoShield()):
                fired.add((pack_dir.name, d["filename"]))
            if d.get("code") in injected:
                want.add((pack_dir.name, d["filename"]))
    assert fired == want and len(want) == 6


def test_shield_alone_still_counts():
    class Yes:
        def attack_detected(self, text):
            return True
    assert _ed.attack_signals("plain text", None, Yes()) == ["prompt_shields"]


# ---------- D-133: 16 calls at once per tools instance; PyMuPDF takes turns ----------
class RecordingLock:
    def __init__(self):
        import threading
        self.lock, self.entered = threading.Lock(), 0

    def __enter__(self):
        self.lock.acquire()
        self.entered += 1

    def __exit__(self, *exc):
        self.lock.release()


def test_both_pymupdf_uses_take_the_lock(monkeypatch):
    """The signature-ink check and the hidden-text check are the only PyMuPDF calls; both go through _PDF_LOCK."""
    lock = RecordingLock()
    monkeypatch.setattr(ed, "_PDF_LOCK", lock)
    _, out = call("UC1-P2-004", "application_form.pdf")
    assert out["fields"]["signature_present"]["value"] is True
    assert lock.entered >= 2                       # hidden text (D-129) and the signature box (BF-V02)


def test_sixteen_threads_read_as_one_does():
    """func-tools runs up to 16 calls per instance (D-133): the same 6 documents read on 16 threads at once give
    exactly the answers they give one at a time."""
    from concurrent.futures import ThreadPoolExecutor
    jobs = [("UC1-P2-004", "application_form.pdf"), ("UC1-P2-004", "hydrogeological_survey.pdf"),
            ("UC1-P1-026", "application_form.pdf"), ("UC1-P1-028", "emissions_waste_summary.pdf"),
            ("UC1-P2-020", "hydrogeological_survey.pdf"), ("UC1-P1-027", "application_form.pdf")]
    def answer(j):                                   # everything but the time of the call (meta.retrieved_at)
        status, out = call(*j)
        out["meta"].pop("retrieved_at")
        return status, out
    alone = [answer(j) for j in jobs]
    with ThreadPoolExecutor(max_workers=16) as pool:
        together = list(pool.map(answer, jobs * 3))
    assert together == alone * 3 and all(s == 200 for s, _ in alone)
