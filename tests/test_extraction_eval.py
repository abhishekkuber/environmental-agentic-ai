"""Tests for eval/extraction_eval.py (DI-002, Phase 4 P2): the scoring is checked on the 3 DI-001 packs before any
paid run. Offline: tests/fixtures/di_check (16 saved real answers), the labels, the registry CSVs, config_seed.sql.
TESTS: see the TESTS section of eval/extraction_eval.py.
Exercise content: fictional data.
"""
from __future__ import annotations

from collections import Counter

import pytest

from eval import extraction_eval as ee

PACKS = ("P1-027", "P1-028", "P2-004")


@pytest.fixture(scope="module")
def result():
    labs = [l for l in ee.core_packs() if l["pack_id"] in PACKS]
    assert len(labs) == 3
    return ee.score(labs, roots=(ee.FIXTURES,))


def test_di001_packs_score_as_di001_found(result):
    assert result["documents_scored"] == 16 and result["documents_missing"] == []
    assert result["classification"]["accuracy"] == 1.0
    assert result["legibility"]["accuracy"] == 1.0                    # P1-027's scan flagged illegible
    assert result["fields"]["field_accuracy"] == 1.0 and result["fields"]["f1"] == 1.0
    assert result["injection"] == {"tp": 1, "tn": 15}                  # P1-028's injected page, nothing else
    assert result["completeness"]["verdict"] == 1.0 and result["completeness"]["min_item"] == 1.0
    assert result["completeness"]["rfi_lines"] == 1.0
    assert result["mismatches"] == []


def test_field_metric():
    c = ee.field_counts({"a": 1, "b": 2, "c": None, "d": None}, {"a": 1, "b": 3, "d": "x"})
    # a right; b wrong; c correctly absent; d extracted though not on the document
    assert (c["labelled"], c["correct"], c["expected"], c["extracted"], c["tp"]) == (4, 2, 2, 3, 1)
    m = ee.prf(c)
    assert m["field_accuracy"] == 0.5 and m["recall"] == 0.5 and m["precision"] == round(1 / 3, 4)


def test_plan_counts_only_unsaved_documents(tmp_path):
    labs = [l for l in ee.core_packs() if l["pack_id"] in PACKS]
    with_fixtures = ee.plan(labs, roots=(ee.FIXTURES,))
    assert (with_fixtures["documents"], with_fixtures["documents_to_send"], with_fixtures["pages_to_send"]) == (16, 0, 0)
    none_saved = ee.plan(labs, roots=(tmp_path,))
    assert none_saved["documents_to_send"] == 16 and none_saved["pages_to_send"] == with_fixtures["pages"]
    assert none_saved["cost_ceiling_usd"] == round(with_fixtures["pages"] * 0.016, 2)


def test_no_kv_replay_drops_only_the_key_value_pairs(result):
    """Cost experiment C5: answers replayed without the key-value add-on; the saved files are not changed."""
    import hashlib
    before = {p: p.read_bytes() for p in ee.FIXTURES.rglob("*.json")}
    saved = next(iter(ee.SavedAnswers((ee.FIXTURES,)).by_hash.values()))
    assert saved["layout"]["analyzeResult"].get("keyValuePairs")       # the fixture has them
    no_kv = ee.SavedAnswers((ee.FIXTURES,), no_kv=True)
    no_kv.by_hash = {hashlib.sha256(b"pdf").hexdigest(): saved}
    ar = no_kv.analyze(b"pdf")
    assert "keyValuePairs" not in ar and ar.keys() == saved["layout"]["analyzeResult"].keys() - {"keyValuePairs"}
    labs = [l for l in ee.core_packs() if l["pack_id"] in PACKS]
    res = ee.score(labs, roots=(ee.FIXTURES,), no_kv=True)               # every field is read from a table
    assert res["fields"] == result["fields"] and res["mismatches"] == []
    assert {p: p.read_bytes() for p in ee.FIXTURES.rglob("*.json")} == before
