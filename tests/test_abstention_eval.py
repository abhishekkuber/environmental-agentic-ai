"""Tests for eval/abstention_eval.py (AB-001, FR-1.10; Phase 4 P3). Offline: FakeSearch over the real clauses and
scripted model answers. TESTS: see the TESTS section of eval/abstention_eval.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import asyncio
from collections import Counter

from eval import abstention_eval as ab
from src.agents.model_client import FakeBackend
from src.tools.fakes import FakeSearch, corpus


class Embed:
    def embed(self, text):
        return [0.0] * 8


def _clauses(ids):
    q = {"query": "x", "application_date": "2026-08-01", "permit_type": "PT-1"}
    return ab.retrieve(FakeSearch(ranked_ids=ids), Embed(), q)


def _ask(answer, ids):
    return asyncio.run(ab.ask_one({"query": "q", "permit_type": "PT-1", "application_date": "2026-08-01"},
                                  _clauses(ids), FakeBackend(lambda *_: answer)))


PM10 = "RD-02-v1-Art3"


def test_sample_mix_and_no_traps():
    s = ab.answerable_sample()
    assert len(s) == 30 and Counter(q["scope"] for q in s) == Counter(ab.MIX)
    assert not any(q["is_trap"] or q["pending_secondary_language"] for q in s)
    assert len({q["source_template"] for q in s}) == 30
    assert len(ab.unanswerable()) == 30 and ab.plan()["semantic_queries"] == 60


def test_abstaining_is_correct_on_an_unanswerable_question():
    r = _ask({"answerable": False, "clause_ref": None, "quote": None, "answer": "Cannot determine."}, [PM10])
    assert r["answered"] is False and ab.judge({}, r, "unanswerable")["correct"] is True


def test_code_turns_an_unchecked_answer_into_cannot_determine():
    text = next(r["text"] for r in corpus() if r["id"] == PM10)
    ref = _clauses([PM10])[0].clause_ref
    not_returned = _ask({"answerable": True, "clause_ref": "RD-09 Art.1 v1", "quote": text, "answer": "x"}, [PM10])
    bad_quote = _ask({"answerable": True, "clause_ref": ref, "quote": "a sentence the clause never says at all",
                      "answer": "x"}, [PM10])
    for r, why in ((not_returned, "clause not returned"), (bad_quote, "quote not word for word")):
        assert r["model_answered"] and not r["answered"] and r["guard"] == why
        j = ab.judge({}, r, "unanswerable")
        assert j["correct"] and not j["correct_model_only"]


def test_a_relevant_checked_answer_is_right_on_an_answerable_question():
    c = _clauses([PM10])[0]
    r = _ask({"answerable": True, "clause_ref": c.clause_ref, "quote": c.text.split(". ")[0], "answer": "x"}, [PM10])
    assert r["answered"] and r["guard"] is None
    assert ab.judge({"relevant_clause_ids": [c.clause_ref]}, r, "answerable") == {
        "correct": True, "correct_model_only": True, "retrieved_relevant": True}
    assert ab.judge({"relevant_clause_ids": ["RD-01 Art.6 v2"]}, r, "answerable")["correct"] is False


def test_summary_rates():
    rows = [{"kind": "unanswerable", "topic": "noise", "correct": c, "correct_model_only": c, "guard": None}
            for c in (True, True, True, False)]
    rows += [{"kind": "answerable", "correct": True, "correct_model_only": True, "retrieved_relevant": True,
              "guard": "quote not word for word"}]
    s = ab.summarise(rows)
    assert s["abstention_correct"] == 0.75 and s["answerable_answered_right"] == 1.0
    assert s["code_guard_changed"] == 1 and s["by_topic_unanswerable"] == {"noise": "3/4"}
