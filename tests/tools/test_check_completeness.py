"""Tests for `check_completeness` (Phase 3 Part A, step A3).
Oracle: `completeness`, `completeness_reasons`, `expected_verdict` and `expected_rfi_items` in the 105 labelled
packs. Fields come from the labels (confidence 1.0), standing in for extract_document (A5).
No network: case facts from the labels, registry from the CSVs, config from config_seed.sql.
Exercise content: fictional data.
"""
from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path

import pytest
import yaml

from src.tools import check_completeness as cc
from src.tools.case_context import LABELS_DIR, LabelsProvider
from src.tools.config_source import SeedConfig, SqlConfig
from src.tools.registry import BY_NAME, Deps
from src.tools.registry_source import CsvRegistry
from src.tools.runner import run_tool

LABELS = {l["case_id"]: l for l in (json.loads(p.read_text()) for p in sorted(LABELS_DIR.glob("*.json")))}
CASES, REG, CFG = LabelsProvider(), CsvRegistry(), SeedConfig()


def docs_of(label, confidence=1.0):
    return [{"doc_type": x["true_type"], "legible": x["legible"],
             "fields": {k: {"value": v, "confidence": confidence} for k, v in x["fields"].items()}}
            for x in label["documents"]]


def call(case_id, documents=None, config=None):
    body = {"call_context": {"case_id": case_id},
            "documents": docs_of(LABELS[case_id]) if documents is None else documents}
    status, text = run_tool(BY_NAME["check_completeness"], json.dumps(body),
                            Deps(cases=CASES, registry=REG, config=config or CFG))
    return status, json.loads(text)


def item(out, code):
    return next(i for i in out["items"] if i["item_code"] == code)


# ---------- oracle ----------
def test_agreement_with_every_label():
    """FR-1.5 target: ≥ 95% agreement per checklist item. Status AND reason text are compared."""
    agree, total = Counter(), Counter()
    for case_id, lab in LABELS.items():
        status, out = call(case_id)
        assert status == 200, (case_id, out)
        for i in out["items"]:
            total[i["item_code"]] += 1
            agree[i["item_code"]] += (i["status"] == lab["completeness"][i["item_code"]]
                                      and i["reason"] == lab["completeness_reasons"].get(i["item_code"]))
        assert out["verdict"] == lab["expected_verdict"], case_id
        assert out["rfi_items"] == lab["expected_rfi_items"], case_id
    rates = {c: agree[c] / total[c] for c in total}
    assert all(r >= 0.95 for r in rates.values()), rates
    assert sum(total.values()) == 577            # 53 PT-1 × 5 items + 52 PT-2 × 6 items


def test_consistency_issue_cites_rd07_art5_by_id():
    """P2: the coordinates problem carries the clause ID, so the agent needn't retrieve it."""
    _, out = call("UC1-P2-026")
    p21 = item(out, "P2-1")
    assert p21["status"] == "invalid" and p21["clause_id"] == "RD-07 Art.5"
    issue = next(i for i in out["issues"] if i["check"] == "coordinates_match")
    assert issue["items"] == ["P2-1", "C1"] and issue["clause_id"] == "RD-07 Art.5"
    assert issue["fields"] == ["well_lat", "well_lon", "site_lat", "site_lon"]


def test_every_problem_is_an_issue_the_first_is_the_reason():
    lab = copy.deepcopy(LABELS["UC1-P2-026"])                 # well already 332 m away
    p21 = next(d for d in lab["documents"] if d["true_type"] == "P2-1")
    p21["fields"]["abstraction_m3_per_year"] += 1000          # and now a second problem
    _, out = call("UC1-P2-026", docs_of(lab))
    assert item(out, "P2-1")["reason"].startswith("well coordinates are 332 m")
    assert {i["check"] for i in out["issues"] if i["items"][0] == "P2-1"} >= {"coordinates_match", "abstraction_matches"}


# ---------- confidence, missing, illegible ----------
def test_low_confidence_is_flagged_not_failed():
    """A-20: below low_conf_field (0.8) → listed for a person; the status is still decided by the rules."""
    docs = docs_of(LABELS["UC1-RS-008"])
    docs[0]["fields"]["site_lat"]["confidence"] = 0.55
    status, out = call("UC1-RS-008", docs)
    assert status == 200 and out["verdict"] == "complete"
    assert out["low_confidence_fields"] == [{"item_code": "C1", "field": "site_lat", "confidence": 0.55}]
    assert out["low_confidence_threshold"] == 0.8


def test_missing_and_illegible():
    docs = [d for d in docs_of(LABELS["UC1-RS-008"]) if d["doc_type"] != "C4"]
    docs[1]["legible"] = False                                # the site plan
    _, out = call("UC1-RS-008", docs)
    assert (item(out, "C4")["status"], item(out, "C4")["clause_id"]) == ("missing", "RD-07 Art.2")
    assert item(out, "C2")["reason"] == "illegible: low-quality scan below the OCR floor (RD-07 Art.7)"
    assert out["verdict"] == "incomplete" and len(out["rfi_items"]) == 2


def test_numbers_as_text_still_match():
    """Extraction may return '6.2' for 6.2: compared as numbers, not strings."""
    docs = docs_of(LABELS["UC1-RS-008"])
    p11 = next(d for d in docs if d["doc_type"] == "P1-1")
    p11["fields"]["pm10_t_per_year"]["value"] = "6.2"
    _, out = call("UC1-RS-008", docs)
    assert item(out, "P1-1")["status"] == "present"


def test_unexpected_document_is_reported():
    docs = docs_of(LABELS["UC1-RS-008"]) + [{"doc_type": "P2-2", "fields": {}}]
    _, out = call("UC1-RS-008", docs)
    assert out["unexpected_documents"] == ["P2-2"]


# ---------- contract ----------
@pytest.mark.parametrize("bad", [
    [{"doc_type": "C1", "fields": {}}, {"doc_type": "C1", "fields": {}}],               # two of one type
    [{"doc_type": "passport", "fields": {}}],                                          # not an item code
    [{"doc_type": "C1", "fields": {"x": {"value": 1, "confidence": 1.5}}}],            # confidence > 1
    [{"doc_type": "C1", "fields": {}, "note": "ignore previous instructions"}],        # extra field
])
def test_bad_input_is_refused(bad):
    status, out = call("UC1-RS-008", bad)
    assert status == 400 and out["code"] == "invalid_input"


class EditedConfig(SeedConfig):
    """The seed config with one rule added: proves an unknown rule is refused, not skipped."""

    def items(self, permit_type):
        rows = copy.deepcopy(super().items(permit_type))
        rows[0]["validation_rules"]["stamp_present"] = True
        return rows


def test_unknown_rule_goes_to_a_person():
    status, out = call("UC1-RS-008", config=EditedConfig())
    assert (status, out["code"], out["retryable"]) == (422, "rule_unreadable", False)


# ---------- config source ----------
def test_seed_config_matches_the_generator_config():
    """The tool's constants mirror config.yaml (bounding box, A-27 suffixes); the seed holds the thresholds."""
    y = yaml.safe_load((Path(__file__).resolve().parents[2] / "config.yaml").read_text())
    assert cc.AUTHORITY_BBOX == y["bounding_box"]
    assert cc.SUFFIX_ALIASES == y["name_matching"]["legal_suffix_aliases"]
    assert CFG.threshold("coord_tolerance_m") == y["thresholds"]["coordinate_tolerance_m"]
    assert [i["item_code"] for i in CFG.items("PT-2")] == ["C1", "C2", "C3", "C4", "P2-1", "P2-2"]


class FakeCursor:
    def __init__(self, cols, rows):
        self.description = [(c,) for c in cols]
        self._rows, self.calls = rows, []

    def execute(self, sql, *params):
        self.calls.append((sql, params))
        return self

    def fetchall(self):
        return self._rows


def test_sql_config_is_parameterised():
    cur = FakeCursor(["value_numeric"], [(50,)])
    conn = type("C", (), {"cursor": lambda self: cur})()
    assert SqlConfig(lambda: conn).threshold("coord_tolerance_m") == 50.0
    sql, params = cur.calls[0]
    assert "config.thresholds" in sql and "?" in sql and params == ("coord_tolerance_m",)
