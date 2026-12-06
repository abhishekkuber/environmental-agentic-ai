"""The rule parser must reproduce the answer key (handoff 2026-11-30, C0; FR-1.7).

The generator wrote data/output/rules/chunks.jsonl when it made the documents: that's the truth.
The parser reads only the documents. If they disagree, the parser is wrong: fix the parser,
never the expected data. Exercise content: fictional data.
"""
import json

import pytest

from src.ingest.rules_ingest import LOCAL, load

# FR-1.7's fields, plus what the index and citations need (D-044).
FIELDS = ["id", "doc_id", "doc_title", "article", "clause_id", "clause_ref", "title", "version", "status",
          "effective_from", "effective_to", "language", "permit_types", "text", "page", "source_path"]


@pytest.fixture(scope="module")
def parsed():
    return {r["id"]: r for r in load("local")}


@pytest.fixture(scope="module")
def expected():
    return {r["id"]: r for r in map(json.loads, (LOCAL / "chunks.jsonl").read_text().splitlines())}


def test_same_clauses(parsed, expected):
    assert sorted(parsed) == sorted(expected)
    assert len(parsed) == 60


@pytest.mark.parametrize("field", FIELDS)
def test_field_matches_answer_key(parsed, expected, field):
    wrong = {k: (parsed[k][field], expected[k][field]) for k in expected if parsed[k][field] != expected[k][field]}
    assert not wrong, f"{len(wrong)} clause(s) differ on {field}: {dict(list(wrong.items())[:3])}"


def test_freshness_fields(parsed):
    r = next(iter(parsed.values()))
    assert r["source_file"].startswith("Rules/") and r["source_file"].endswith(".docx")
    assert len(r["source_hash"]) == 64 and r["source_item_id"] and r["source_modified"]
