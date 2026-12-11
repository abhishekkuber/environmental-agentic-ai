"""Offline tests for eval/scope_check.py (D-094 step 7): scoring only, no network. Exercise content: fictional data."""
from eval import scope_check as sc


def _run(*ids):
    return {"ranked": [{"id": i, "score": 2.0 - n / 10} for n, i in enumerate(ids)], "added": []}


def test_hit_only_when_expected_clause_in_top5():
    qs = [{"query_id": "a", "relevant_chunk_ids": ["RD-01-v2-Art1"]},
          {"query_id": "b", "relevant_chunk_ids": ["RD-04-v1-Art1"]}]
    runs = {"a": _run("RD-02-v1-Art1", "RD-01-v2-Art1"), "b": _run("RD-01-v2-Art1", "RD-02-v1-Art1")}
    s = sc.summarise(qs, runs)
    assert s["hit@5"] == 1 and [m["query_id"] for m in s["misses"]] == ["b"]


def test_unanswerable_view_lists_questions_that_now_rank_a_list_clause():
    qs = [{"query_id": "UQ-025"}, {"query_id": "UQ-001"}]
    v = sc.unanswerable_view(qs, {"UQ-025": _run("RD-01-v2-Art1"), "UQ-001": _run("RD-02-v1-Art6")})
    assert v["list_clause_in_top5"] == ["UQ-025"] and v["top1_max"] == 2.0


def test_activities_are_the_18_on_the_forms_4_of_them_uncovered():
    acts = sc.activities()
    assert len(acts) == 18 and sum(not a["covered"] for a in acts) == 4
    assert {a["relevant_chunk_ids"][0] for a in acts} == {"RD-01-v2-Art1", "RD-04-v1-Art1"}
    assert len(sc.scope_questions()) == 14
