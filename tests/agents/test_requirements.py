"""The requirement catalogue (D-081) and its conditions (D-085): src/agents/requirements.py, infra/sql/requirements.sql.

TESTS: the seed matches the 105 labels (codes, clauses, evidence documents); clauses exist and each named
parameter's pattern reads, from the clause text, the number the rule metadata holds; with the threshold read
from the in-force clause TEXT, each condition gives True exactly where the label has the finding; malformed
conditions are refused; missing, low-confidence or unreadable values give None; the SQL reader is
parameterised and builds the same objects.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.agents.requirements import (PARAM_PATTERNS, Condition, SeedCatalogue, SqlCatalogue, _MISSING, applies,
                                     field_value, read_param)

ROOT = Path(__file__).resolve().parents[2]
LABELS = sorted((ROOT / "data" / "output" / "labels").glob("*.json"))
CHUNKS = [json.loads(line) for line in (ROOT / "data" / "output" / "rules" / "chunks.jsonl").open()]
CAT = SeedCatalogue()


def _label(path):
    return json.loads(path.read_text())


def _facts(pack_id):
    return json.loads((ROOT / "data" / "output" / "packs" / pack_id / "facts.json").read_text())


def _docs(facts):
    return {d["code"]: d["fields"] for d in facts["documents"] if d["present"]}


def _in_force(clause_ids, day):
    """What search_rules returns: the clauses with effective_from <= day < effective_to (the in-force filter)."""
    return [c for c in CHUNKS if c["clause_id"] in clause_ids and c["effective_from"] <= day
            and (not c["effective_to"] or c["effective_to"] > day)]


def _texts(clause_ids, day):
    return [c["text"] for c in _in_force(clause_ids, day)]


def test_seed_covers_exactly_the_label_codes():
    want = defaultdict(set)
    for p in LABELS:
        lab = _label(p)
        for f in lab["expected_findings"]:
            if f["requirement"] != "activity_coverage":   # Compliance's one search per case (D-091, D-097)
                want[lab["permit_type"]].add(f["requirement"])
    for pt in ("PT-1", "PT-2"):
        assert {r.requirement_code for r in CAT.for_permit(pt)} == want[pt]


def test_clause_and_evidence_document_match_the_labels():
    by = {(r.permit_type, r.requirement_code): r for pt in ("PT-1", "PT-2") for r in CAT.for_permit(pt)}
    for p in LABELS:
        lab = _label(p)
        for f in lab["expected_findings"]:
            r = by.get((lab["permit_type"], f["requirement"]))
            if r is None:
                continue
            assert f["clause"].rsplit(" v", 1)[0] in r.clause_ids, (p.name, f["requirement"])
            assert f["evidence"]["doc"] == r.evidence_doc, (p.name, f["requirement"])


def test_every_clause_exists_and_each_pattern_reads_the_rule_number_from_its_text():
    ids = {c["clause_id"] for c in CHUNKS}
    for pt in ("PT-1", "PT-2"):
        for r in CAT.for_permit(pt):
            assert set(r.clause_ids) <= ids, r.requirement_code
    for name in PARAM_PATTERNS:
        holders = [c for c in CHUNKS if name in c["params"]]
        assert holders, name
        for c in holders:                                   # every version that has the number
            assert read_param(name, [c["text"]]) == c["params"][name], c["id"]


@pytest.mark.parametrize("code,doc_needed", [("secondary_containment", "P1-1"), ("pumping_test", "P2-2")])
def test_condition_true_exactly_where_the_label_has_the_finding(code, doc_needed):
    seen = {True: 0, False: 0}
    for p in LABELS:
        lab = _label(p)
        req = next((r for r in CAT.for_permit(lab["permit_type"]) if r.requirement_code == code), None)
        if req is None:
            continue
        facts = _facts(lab["pack_id"])
        docs = _docs(facts)
        res = applies(req, docs, _texts(req.clause_ids, lab["application_date"])).result
        has = any(f["requirement"] == code for f in lab["expected_findings"])
        assessable = doc_needed in docs and not any(          # missing or illegible: "not assessed", not a condition
            d["code"] == doc_needed and d["render"]["mode"] == "low_quality_scan" for d in facts["documents"])
        if assessable and res is not None:
            assert res == has, (lab["pack_id"], code, res, has)
            seen[res] += 1
    assert seen[True] > 0 and (code == "secondary_containment" or seen[False] > 0)   # both branches exercised


V1 = "Where the planned abstraction exceeds 20,000 m³ per year, the survey shall include a pumping test lasting at least 24 hours."


def test_pumping_test_follows_the_threshold_in_the_clause_text():
    req = next(r for r in CAT.for_permit("PT-2") if r.requirement_code == "pumping_test")
    docs = {"C1": {"declared": {"value": {"abstraction_m3_per_year": 18000}, "confidence": 0.97}}}
    assert applies(req, docs, [V1]).result is False
    stricter = V1.replace("20,000", "15,000")                       # a later version, no catalogue edit
    assert applies(req, docs, [stricter]).result is True


@pytest.mark.parametrize("texts", [[], ["The survey shall include a pumping test."],     # no number
                                   [V1, V1.replace("20,000", "30,000")]])              # two numbers
def test_unreadable_threshold_gives_none(texts):
    req = next(r for r in CAT.for_permit("PT-2") if r.requirement_code == "pumping_test")
    docs = {"C1": {"declared": {"value": {"abstraction_m3_per_year": 66000}, "confidence": 0.98}}}
    assert applies(req, docs, texts).result is None


def test_low_confidence_value_goes_to_a_person_not_skipped():
    sc = next(r for r in CAT.for_permit("PT-1") if r.requirement_code == "secondary_containment")
    low = {"P1-1": {"liquid_waste": {"value": False, "confidence": 0.45}}}
    res = applies(sc, low)
    assert res.result is None and "0.45" in res.reason
    assert applies(sc, {"P1-1": {"liquid_waste": {"value": False, "confidence": 0.93}}}).result is False
    pt = next(r for r in CAT.for_permit("PT-2") if r.requirement_code == "pumping_test")
    shaky = {"C1": {"declared": {"value": {"abstraction_m3_per_year": 66000}, "confidence": 0.6}}}
    assert applies(pt, shaky, [V1]).result is None                  # declared table's confidence carried down


@pytest.mark.parametrize("bad", [
    {"field": "C1.declared.x"},                                              # no operator
    {"field": "C1.x", "equals": True, "above_param": "p"},                  # two operators
    {"field": "C1.x", "equals": True, "or": "y"},                           # unknown key
    {"field": "abstraction", "above_param": "p"},                           # not <doc>.<field>
    {"field": "C1.x", "above_param": "DROP TABLE"},                         # parameter name shape
    {"field": "C1.x", "above_param": "noise_limit_db"},                     # no reading pattern for it
])
def test_malformed_conditions_are_refused(bad):
    with pytest.raises(ValidationError):
        Condition.model_validate(bad)


def test_missing_values_give_none_not_a_guess():
    req = next(r for r in CAT.for_permit("PT-2") if r.requirement_code == "pumping_test")
    assert applies(req, {}, [V1]).result is None                                                   # C1 missing
    assert applies(req, {"C1": {"declared": {"value": {"abstraction_m3_per_year": "n/a"}}}}, [V1]).result is None
    sc = next(r for r in CAT.for_permit("PT-1") if r.requirement_code == "secondary_containment")
    assert applies(sc, {"P1-1": {"liquid_waste": {"value": None, "confidence": 0.9}}}).result is None


def test_requirements_without_a_condition_always_apply():
    r = next(r for r in CAT.for_permit("PT-1") if r.requirement_code == "buffer_distance")
    assert r.applies_when is None and applies(r, {}).result is True


def test_field_value_unwraps_extracted_fields():
    docs = {"P1-1": {"liquid_waste": {"value": True, "confidence": 0.99}},
            "C1": {"declared": {"value": {"pm10": 3}, "confidence": 0.91}}}
    assert field_value(docs, "P1-1.liquid_waste") == (True, 0.99)
    assert field_value(docs, "C1.declared.pm10") == (3, 0.91)
    assert field_value(docs, "C1.declared.nothing") == (_MISSING, None)
    assert field_value({"P1-1": {"liquid_waste": True}}, "P1-1.liquid_waste") == (True, None)   # plain facts


class _Cursor:
    def __init__(self, rows, cols):
        self.rows, self.description, self.calls = rows, [(c,) for c in cols], []

    def execute(self, sql, *params):
        self.calls.append((sql, params))
        return self

    def fetchall(self):
        return self.rows


def test_sql_reader_is_parameterised_and_builds_the_same_objects():
    seed = CAT.for_permit("PT-2")
    cols = ["permit_type", "requirement_code", "title_en", "search_query", "clause_ids", "evidence_doc",
            "evidence_fields", "applies_when", "active", "sort_order"]
    rows = [("PT-2", r.requirement_code, r.title_en, r.search_query, json.dumps(list(r.clause_ids)), r.evidence_doc,
             json.dumps(list(r.evidence_fields)),
             r.applies_when.model_dump_json(exclude_unset=True) if r.applies_when else None, True, r.sort_order)
            for r in seed]
    cur = _Cursor(rows, cols)
    got = SqlCatalogue(lambda: type("C", (), {"cursor": lambda self: cur})()).for_permit("PT-2")
    assert got == seed
    sql, params = cur.calls[0]
    assert params == ("PT-2",) and "?" in sql and "PT-2" not in sql
