"""The plain-code steps (D3c): Intake, Records, Risk, against the 105 labelled packs, offline.

TESTS: see the TESTS section of src/agents/intake.py, records.py, risk.py and src/tools/config_source.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import uuid
from functools import lru_cache
from pathlib import Path

import pytest

from src.agents import records, risk
from src.agents.fakes import DI_PACKS, FactsExtract
from src.agents.intake import run_intake
from src.agents.store import MemoryStore
from src.agents.tool_client import InProcess, ToolClient
from src.common.audit_trail import AuditTrail, MemorySink, trail_problems
from src.tools.case_context import LabelsProvider
from src.tools.config_source import SeedConfig, SqlConfig
from src.tools.document_source import LocalDocuments
from src.tools.fakes import FakeAnalyzer, FakePrecedents, FakeEmbedder, FakeSearch, FakeShield
from src.tools.registry import Deps
from src.tools.registry_source import CsvRegistry

LABELS = {(l := json.loads(p.read_text()))["case_id"]: l
          for p in sorted((Path(__file__).resolve().parents[2] / "data" / "output" / "labels").glob("*.json"))}
CONFIG = SeedConfig()


@lru_cache(maxsize=1)
def _deps():
    return Deps(cases=LabelsProvider(), config=CONFIG, registry=CsvRegistry(), documents=LocalDocuments(),
                analyzer=FakeAnalyzer(), shield=FakeShield(), search=FakeSearch(), embedder=FakeEmbedder(),
                precedents=FakePrecedents())


def _client(case_id, transport=None):
    sink = MemorySink()
    run_id = uuid.uuid4()
    trail = AuditTrail(sink, case_id, run_id)
    transport = transport or FactsExtract(InProcess(_deps()))
    return sink, ToolClient(transport, trail, case_id, run_id, sleep=lambda s: None), run_id


@lru_cache(maxsize=None)
def _intake(case_id):
    sink, tools, run_id = _client(case_id)
    store = MemoryStore()
    store.start_run(case_id, "test")
    return run_intake(tools, store, run_id), store, sink, tools


COMPLETE = sorted(c for c, l in LABELS.items() if l["expected_verdict"] == "complete")


# ---------- Intake ----------
def test_labels_cover_105_packs_81_complete():
    assert len(LABELS) == 105 and len(COMPLETE) == 81


@pytest.mark.parametrize("case_id", sorted(LABELS))
def test_intake_matches_the_labels(case_id):
    label = LABELS[case_id]
    res, store, sink, _ = _intake(case_id)
    assert res.verdict == label["expected_verdict"]
    assert {i["item_code"]: i["status"] for i in res.completeness["items"]} == label["completeness"]
    assert res.rfi_items == label["expected_rfi_items"]
    files_with_attack = {d["file"] for d in label["documents"] if d["true_type"] in label["injection_docs"]}
    assert set(res.injection_files) == files_with_attack
    assert len(store.tables["injection_events"]) == len(files_with_attack)
    assert len(store.tables["documents"]) == len(label["documents"])
    assert {r["item_code"] for r in store.tables["completeness_items"]} == set(label["completeness"])
    assert trail_problems(sink.rows) == []


def test_di_packs_take_the_real_extraction_path():
    analyzer = FakeAnalyzer()
    deps = Deps(cases=LabelsProvider(), config=CONFIG, registry=CsvRegistry(), documents=LocalDocuments(),
                analyzer=analyzer, shield=FakeShield())
    for pack in sorted(DI_PACKS):
        case = f"UC1-{pack}"
        facts = FactsExtract(InProcess(deps))
        _, tools, run_id = _client(case, facts)
        store = MemoryStore()
        res = run_intake(tools, store, run_id)
        assert facts.answered == 0
        assert res.verdict == LABELS[case]["expected_verdict"]
    assert analyzer.calls == 16                            # every DI-001 document read through the real code
    p1_027 = run_intake(*_client("UC1-P1-027", FactsExtract(InProcess(deps)))[1:2], MemoryStore(), uuid.uuid4())
    assert any(i["item_code"] == "C4" and i["status"] == "invalid" for i in p1_027.completeness["items"])


def test_low_confidence_fields_flagged_in_the_store():
    _, store, _, _ = _intake("UC1-P1-002")
    assert store.tables["extracted_fields"] and not any(f["low_confidence"] for f in store.tables["extracted_fields"])


class Relabel:
    """Wraps a transport and changes extract_document's answer for one file (unknown type, or a duplicate)."""

    def __init__(self, inner, file_name, doc_type):
        self.inner, self.file_name, self.doc_type = inner, file_name, doc_type

    def post(self, tool, body):
        status, text = self.inner.post(tool, body)
        if tool == "extract_document" and body["file_name"] == self.file_name:
            data = json.loads(text)
            data["doc_type"] = self.doc_type
            text = json.dumps(data)
        return status, text


@pytest.mark.parametrize("doc_type, note", [("unknown", "type not recognised"), ("C1", "a second C1")])
def test_unknown_or_duplicate_type_left_out_and_named(doc_type, note):
    _, tools, run_id = _client("UC1-P1-002", Relabel(FactsExtract(InProcess(_deps())), "site_plan.pdf", doc_type))
    res = run_intake(tools, MemoryStore(), run_id)
    assert any(note in n and "site_plan.pdf" in n for n in res.notes)
    assert {i["item_code"]: i["status"] for i in res.completeness["items"]}["C2"] == "missing"


# ---------- Records ----------
@pytest.mark.parametrize("case_id", COMPLETE)
def test_history_gives_the_labels_registry_factors(case_id):
    _, _, _, tools = _intake(case_id)
    c = records.history(tools)["counts"]
    expected = set(LABELS[case_id]["expected_risk_factors"])
    assert (c["prior_refusals"] > 0) == ("prior_refusal" in expected)
    assert (c["open_enforcement_cases"] > 0) == ("open_enforcement" in expected)


def test_precedents_get_the_findings_and_are_context_only():
    case = "UC1-P2-004"
    res, _, sink, tools = _intake(case)
    findings = [{"requirement": f["requirement"], "verdict": f["verdict"]} for f in LABELS[case]["expected_findings"]]
    out = records.precedents(tools, res, "PT-2", findings)
    assert 1 <= len(out) <= 3 and all(p["usage"] == "context_only_not_a_rule" for p in out)
    assert trail_problems(sink.rows) == []
    assert res.field("C1", "declared")["abstraction_m3_per_year"] == 66000


# ---------- Risk ----------
def _inputs(case_id):
    label = LABELS[case_id]
    res, _, _, tools = _intake(case_id)
    hist = records.history(tools)["counts"]
    form = res.documents["C1"]["fields"]
    buf = tools.call("compliance", "compliance.buffer", "buffer_check",
                     latitude=form["site_lat"]["value"], longitude=form["site_lon"]["value"])
    return risk.RiskInputs(
        permit_type=label["permit_type"], prior_refusals=hist["prior_refusals"],
        open_enforcement_cases=hist["open_enforcement_cases"], within_buffer=buf["within_buffer"],
        verdicts=tuple(f["verdict"] for f in label["expected_findings"]),          # Compliance comes in D3d
        declared_abstraction=(res.field("C1", "declared") or {}).get("abstraction_m3_per_year"),
        low_confidence=res.low_confidence, conditions=tuple(label["proposed_conditions"]),
        injection_suspected=bool(res.injection_files),
        activity_not_covered=any(f["requirement"] == "activity_coverage" and f["verdict"] == "unclear"
                                 for f in label["expected_findings"]))


@pytest.mark.parametrize("case_id", COMPLETE)
def test_risk_matches_the_labels(case_id):
    label = LABELS[case_id]
    r = risk.assess(_inputs(case_id), CONFIG)
    assert r.active == label["expected_risk_factors"]
    assert r.score == label["expected_risk_score"]
    assert (r.tier, r.route_to_role) == (label["expected_risk_tier"], label["expected_route_to_role"])
    assert r.recommendation == label["expected_recommendation"]


def test_injection_keeps_tier_but_no_recommendation():
    r = risk.assess(_inputs("UC1-P1-028"), CONFIG)
    assert r.recommendation is None and r.tier == LABELS["UC1-P1-028"]["expected_risk_tier"]


def test_activity_not_covered_keeps_tier_but_no_recommendation():
    r = risk.assess(_inputs("UC1-P1-010"), CONFIG)                 # A5 (D-095)
    assert r.recommendation is None and r.tier == LABELS["UC1-P1-010"]["expected_risk_tier"]


def test_every_factor_written_and_outcome_recorded():
    store = MemoryStore()
    run = store.start_run("UC1-P1-006", "test")
    r = risk.assess(_inputs("UC1-P1-006"), CONFIG)
    risk.record(store, run, r)
    rows = {x["factor_code"]: x for x in store.tables["risk_scores"]}
    assert len(rows) == 7 and rows["finding_not_met"]["weighted_score"] == 2.0 and rows["in_buffer"]["factor_value"] == 0
    assert store.tables["case_outcomes"][0]["recommendation"] == "refuse"


def test_incomplete_requests_information_without_a_tier():
    out = risk.incomplete_outcome(CONFIG)
    assert out["recommendation"] == "request_information" and out["risk_tier"] is None
    assert out["route_to_role"] == "technical_reviewer"


class EditedConfig:
    def __init__(self, factors):
        self.factors = factors

    def risk_factors(self):
        return self.factors

    def risk_tiers(self):
        return CONFIG.risk_tiers()

    def threshold(self, code):
        return CONFIG.threshold(code)


def test_unknown_factor_fails_closed_and_inactive_is_not_counted():
    base = _inputs("UC1-P1-006")
    with pytest.raises(risk.RiskConfigUnreadable, match="night_work"):
        risk.assess(base, EditedConfig(CONFIG.risk_factors() + [{"factor_code": "night_work", "weight": 1.0, "active": True}]))
    off = [dict(f, active=f["factor_code"] != "finding_not_met") for f in CONFIG.risk_factors()]
    r = risk.assess(base, EditedConfig(off))
    assert "finding_not_met" not in r.factors and r.score == 0 and r.tier == "low"


# ---------- config ----------
def test_risk_config_from_the_seed_and_sql_without_values():
    assert len(CONFIG.risk_factors()) == 7 and [t["tier"] for t in CONFIG.risk_tiers()] == ["low", "medium", "high"]

    class Cur:
        description = [("tier",), ("min_score",), ("approver_role",)]

        def execute(self, sql, *params):
            self.sql, self.params = sql, params
            return self

        def fetchall(self):
            return [("low ", 0, "technical_reviewer")]

    cur = Cur()
    tiers = SqlConfig(lambda: type("C", (), {"cursor": lambda self: cur})()).risk_tiers()
    assert tiers == [{"tier": "low", "min_score": 0.0, "approver_role": "technical_reviewer"}] and cur.params == ()


class LowConfidence(Relabel):
    """Lowers one field's confidence in extract_document's answer (as a blurred value would)."""

    def __init__(self, inner, file_name, field, confidence):
        self.inner, self.file_name, self.field, self.confidence = inner, file_name, field, confidence

    def post(self, tool, body):
        status, text = self.inner.post(tool, body)
        if tool == "extract_document" and body["file_name"] == self.file_name:
            data = json.loads(text)
            data["fields"][self.field]["confidence"] = self.confidence
            text = json.dumps(data)
        return status, text


def test_low_confidence_field_flagged_not_failed():
    _, tools, run_id = _client("UC1-P1-002", LowConfidence(FactsExtract(InProcess(_deps())), "trade_licence.pdf",
                                                           "expiry_date", 0.55))
    store = MemoryStore()
    res = run_intake(tools, store, run_id)
    assert res.verdict == "complete" and res.low_confidence                       # flagged for a person (A-20)
    assert [f["field_name"] for f in store.tables["extracted_fields"] if f["low_confidence"]] == ["expiry_date"]


class EmptyFolder:
    def __init__(self, inner):
        self.inner = inner

    def post(self, tool, body):
        if tool == "list_case_documents":
            return 200, json.dumps({"meta": {"tool": tool, "tool_version": "0.6.0", "retrieved_at": "2026-12-10T00:00:00Z"},
                                    "documents": []})
        return self.inner.post(tool, body)


def test_empty_folder_every_item_missing():
    _, tools, run_id = _client("UC1-P1-002", EmptyFolder(FactsExtract(InProcess(_deps()))))
    res = run_intake(tools, MemoryStore(), run_id)
    assert res.verdict == "incomplete" and len(res.rfi_items) == 5
    assert all(i["status"] == "missing" for i in res.completeness["items"])


def test_injection_detector_names_the_check_that_fired():
    """D-129: work.injection_events.detector says which check fired; an older tool (no attack_signals) = Shields."""
    from src.agents.intake import detector_of
    assert detector_of({"attack_detected": True}) == "prompt_shields"
    assert detector_of({"attack_signals": ["prompt_shields", "reviewer_phrase"]}) == "prompt_shields"
    assert detector_of({"attack_signals": ["hidden_text", "reviewer_phrase"]}) == "heuristic:hidden+phrase"
    assert len(detector_of({"attack_signals": ["hidden_text", "reviewer_phrase"]})) <= 30
