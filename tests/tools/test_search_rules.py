"""Tests for `search_rules` (Phase 3 Part A, step A1). No network: a fake index answers from the real
parsed rule corpus, applying the same in-force rule the real filter expresses, so the tests check what
the tool sends AND what comes back. Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from datetime import date

import pytest

from src.ingest.rules_ingest import local_files, parse
from src.tools.contracts import CaseContext, ToolFailure
from src.tools.registry import BY_NAME, Deps
from src.tools.runner import run_tool
from src.tools.search_rules import follow_references, in_force_filter, lookup_ids

SPEC = BY_NAME["search_rules"]
CORPUS = [r for f in local_files() for r in parse(f)]          # the 60 clauses, as the index holds them


def _as_hit(r: dict) -> dict:
    """A parsed clause as AI Search returns it: dates as timestamps."""
    ts = lambda d: f"{d}T00:00:00Z" if d else None
    return {**r, "effective_from": ts(r["effective_from"]), "effective_to": ts(r["effective_to"])}


class FakeSearch:
    """Understands the two filters the tool builds: the in-force rule and search.in(clause_id, ...).
    Records every request body. Text queries return a fixed list of IDs (ranking isn't what's tested)."""

    def __init__(self, ranked_ids=()):
        self.bodies, self.ranked_ids = [], list(ranked_ids)

    def query(self, body):
        self.bodies.append(body)
        f = body["filter"]
        day = re.search(r"effective_from le (\d{4}-\d{2}-\d{2})", f).group(1)
        permit = re.search(r"p eq '(PT-\d)'", f)
        ok = lambda r: (r["effective_from"] <= day and (r["effective_to"] is None or day < r["effective_to"])
                        and (permit is None or permit.group(1) in r["permit_types"]))
        if "search.in(clause_id" in f:
            ids = re.search(r"search\.in\(clause_id, '([^']*)'", f).group(1).split("|")
            return [_as_hit(r) for r in CORPUS if r["clause_id"] in ids and ok(r)]
        by_id = {r["id"]: r for r in CORPUS}
        return [{**_as_hit(by_id[i]), "@search.rerankerScore": 2.5} for i in self.ranked_ids if ok(by_id[i])]


class FakeEmbedder:
    def embed(self, text):
        return [0.0] * 3072


class Cases:
    """Two real cases from the labels (D-056): same distance, either side of the 1 July 2026 switch."""
    CASES = {
        "UC1-P1-009": CaseContext(case_id="UC1-P1-009", permit_type="PT-1", department="air_industrial",
                                  application_date=date(2026, 6, 25)),
        "UC1-P1-012": CaseContext(case_id="UC1-P1-012", permit_type="PT-1", department="air_industrial",
                                  application_date=date(2026, 10, 12)),
    }

    def get(self, case_id):
        if case_id not in self.CASES:
            raise ToolFailure.not_found("No case.")
        return self.CASES[case_id]


def run(body, search=None):
    search = search or FakeSearch()
    status, text = run_tool(SPEC, json.dumps(body), Deps(cases=Cases(), search=search, embedder=FakeEmbedder()))
    return status, json.loads(text), search


# ---------- the filter is built in code (D-012, T5, T6) ----------
def test_filter_both_sides_of_the_switch():
    before = in_force_filter(date(2026, 6, 30), "PT-1")
    after = in_force_filter(date(2026, 7, 1), "PT-1")
    assert "effective_from le 2026-06-30T00:00:00Z" in before and "effective_to gt 2026-06-30T00:00:00Z" in before
    assert "effective_from le 2026-07-01T00:00:00Z" in after
    assert "permit_types/any(p: p eq 'PT-1')" in after and "language eq 'en'" in after


def test_filter_without_permit_type_for_cross_cutting_questions():
    assert "permit_types" not in in_force_filter(date(2026, 8, 1), None)


def test_quotes_in_ids_are_escaped():
    """Pattern checks stop this at the door (T1); the filter builder still doubles quotes (second lock, T6)."""
    class Recorder:
        bodies = []
        def query(self, body):
            self.bodies.append(body)
            return []
    s = Recorder()
    lookup_ids(s, clause_ids=["RD-01 Art.6' or 1 eq 1"], day=date(2026, 8, 1), permit_type="PT-1")
    assert "'RD-01 Art.6'' or 1 eq 1'" in s.bodies[0]["filter"]


def test_the_caller_cannot_pass_a_date_or_filter():
    for extra in ({"application_date": "2026-06-30"}, {"filter": "effective_from le 2020-01-01T00:00:00Z"}):
        status, out, _ = run({"call_context": {"case_id": "UC1-P1-012"}, "query": "buffer distance", **extra})
        assert status == 400 and out["code"] == "invalid_input"


# ---------- input rules (T1) ----------
@pytest.mark.parametrize("body", [
    {},                                                                         # neither
    {"query": "buffer distance", "clause_ids": ["RD-01 Art.6"]},                # both
    {"clause_ids": ["RD-01 Art. 6"]},                                           # wrong ID format
    {"query": "buffer distance", "top": 50},                                    # top out of range
])
def test_bad_requests(body):
    status, out, _ = run({"call_context": {"case_id": "UC1-P1-012"}, **body})
    assert status == 400 and out["code"] == "invalid_input"


# ---------- lookup by ID gives the version in force (P1, FR-1.7) ----------
@pytest.mark.parametrize("case_id, version, metres", [("UC1-P1-009", "v1", "300 m"), ("UC1-P1-012", "v2", "500 m")])
def test_buffer_clause_by_id_picks_the_version_by_case_date(case_id, version, metres):
    status, out, search = run({"call_context": {"case_id": case_id}, "clause_ids": ["RD-01 Art.6"]})
    assert status == 200 and out["mode"] == "id_lookup"
    assert [c["clause_ref"] for c in out["clauses"]] == [f"RD-01 Art.6 {version}"]
    assert metres in out["clauses"][0]["text"] and out["clauses"][0]["page"] >= 1
    assert out["filter_applied"] in search.bodies[0]["filter"]               # what was used is what's reported


def test_unknown_clause_is_reported_not_invented():
    status, out, _ = run({"call_context": {"case_id": "UC1-P1-012"}, "clause_ids": ["RD-01 Art.6", "RD-09 Art.1"]})
    assert status == 200 and out["not_found_ids"] == ["RD-09 Art.1"]


def test_clause_for_another_permit_type_is_not_returned():
    """RD-04 (abstraction) applies to PT-2 only; a PT-1 case doesn't get it."""
    pt2_only = next(r for r in CORPUS if r["permit_types"] == ["PT-2"])
    _, out, _ = run({"call_context": {"case_id": "UC1-P1-012"}, "clause_ids": [pt2_only["clause_id"]]})
    assert out["clauses"] == [] and out["not_found_ids"] == [pt2_only["clause_id"]]


# ---------- question search + cross-references (P1, P3) ----------
def test_question_search_body_is_the_production_mode():
    search = FakeSearch(ranked_ids=["RD-06-v1-Art2"])
    status, out, _ = run({"call_context": {"case_id": "UC1-P1-012"}, "query": "how far from a wetland?"}, search)
    body = search.bodies[0]
    assert status == 200 and out["mode"] == "hybrid+semantic"
    assert body["queryType"] == "semantic" and body["vectorQueries"][0]["fields"] == "text_vector"
    assert "effective_from le 2026-10-12" in body["filter"]


def test_reference_from_rd06_brings_in_the_buffer_clause():
    """RD-06 Art. 2 says the buffer 'is the one set in RD-01 Art. 6': the tool adds that clause, in force."""
    search = FakeSearch(ranked_ids=["RD-06-v1-Art2"])
    _, out, _ = run({"call_context": {"case_id": "UC1-P1-012"}, "query": "how far from a wetland?"}, search)
    refs = [c for c in out["clauses"] if c["via_reference"]]
    assert [(c["clause_ref"], c["via_reference"]) for c in refs] == [("RD-01 Art.6 v2", "RD-06 Art.2 v1")]


def test_references_are_followed_one_level_and_not_duplicated():
    by_id = {r["id"]: r for r in CORPUS}
    from src.tools.search_rules import _clause
    start = [_clause(_as_hit(by_id["RD-06-v1-Art2"])), _clause(_as_hit(by_id["RD-01-v2-Art6"]))]
    added = follow_references(FakeSearch(), start, day=date(2026, 10, 12), permit_type="PT-1")
    assert added == []                     # RD-01 Art.6 is already there: nothing added twice


def test_unknown_case():
    status, out, _ = run({"call_context": {"case_id": "UC1-P1-999"}, "query": "buffer distance"})
    assert status == 404
