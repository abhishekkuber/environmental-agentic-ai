"""Tests for eval/prices.py and eval/cost_model.py (Phase 4 C1, C2). Offline: the committed price book and a run
built from A1's real ledger rows (DR-005, run 92569c01…: 6 model calls, 5 documents, 9 pages).
TESTS: see the TESTS sections of eval/prices.py and eval/cost_model.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json

import pytest

from eval import cost_model as cm
from eval import prices

BOOK = prices.load()


def tool(step, name, args):
    return {"step_name": step, "actor_type": "tool", "tool_calls": json.dumps({"name": name, "args": args})}


def model(prompt, version, t_in, t_out, dep="chat-small"):
    return {"step_name": "compliance.model_call", "actor_type": "agent", "model_deployment": dep,
            "prompt_id": prompt, "prompt_version": version, "tokens_in": t_in, "tokens_out": t_out}


A1_ROWS = ([tool("intake.extract_document.started", "extract_document", {"file_name": f"f{i}.pdf"}) for i in range(5)]
           + [tool("compliance.search_rules.started", "search_rules", {"clause_ids": ["RD-01 Art.6"]})] * 5
           + [tool("compliance.search_rules.started", "search_rules", {"query": {"sha256": "x"}}),
              tool("records.find_precedents.started", "find_precedents", {"activity": {"sha256": "y"}}),
              model("compliance.assess", "1.0.0", 743, 87), model("compliance.assess", "1.0.0", 716, 91),
              model("compliance.assess", "1.0.0", 710, 87), model("compliance.assess", "1.0.0", 706, 78),
              model("compliance.coverage", "1.1.0", 761, 106), model("drafting.summary", "1.0.0", 906, 50),
              {"step_name": "copilot.case_viewed", "actor_type": "human"}])
A1_PAGES = [2, 2, 1, 2, 2]


def test_price_units_are_normalised():
    assert prices.normalise("1K", 10.0) == 0.01 and prices.normalise("1M", 2.0) == 2e-6
    assert prices.normalise("1/Day", 0.1666) == 0.1666


def test_price_book_has_every_meter_the_model_needs():
    for key in prices.METERS:
        assert BOOK["meters"][key]["per_unit"] > 0, key
    assert BOOK["meters"]["search.semantic_query"]["free_per_month"] == 1000


def test_a1_real_run_costs_what_the_ledger_says():
    f = cm.facts_from_rows(A1_ROWS, A1_PAGES)
    assert (f["pages"], f["documents"], f["retried_reader_calls"]) == (9, 5, 0)
    assert (f["semantic_queries"], f["embedding_calls"]) == (1, 2)          # ID lookups don't use the ranker
    c = cm.run_cost(f, BOOK)
    assert c["components"]["model"]["tokens_in"] == 4542 and c["components"]["model"]["tokens_out"] == 499
    assert round(c["components"]["model"]["usd"], 4) == 0.0026
    assert c["components"]["document_reading"]["usd"] == 0.09 and c["components"]["kv_addon"]["usd"] == 0.054
    assert c["list_price_usd"] == pytest.approx(0.1495, abs=0.0002)      # 0.0026 + 0.09 + 0.054 + 5 records + 1 query
    assert c["billed_now_usd"] < c["list_price_usd"]                       # free tiers drop Shields and the ranker
    assert c["share"]["document_reading"] + c["share"]["kv_addon"] > 0.9


def test_a_retried_reader_call_is_an_upper_bound():
    rows = A1_ROWS + [tool("intake.extract_document.started", "extract_document", {"file_name": "f0.pdf"})]
    c = cm.run_cost(cm.facts_from_rows(rows, A1_PAGES), BOOK)
    r = c["components"]["reader_retries"]
    assert r["calls"] == 1 and r["upper_bound"] and r["usd"] == pytest.approx(9 / 5 * 0.016)


def test_chat_large_has_its_own_price_and_unknown_models_are_refused():
    big = cm.run_cost(cm.facts_from_rows([model("compliance.assess", "1.0.0", 1000, 100, "chat-large")], []), BOOK)
    assert big["components"]["model"]["usd"] == pytest.approx(1000 * 0.25e-6 + 100 * 2e-6)
    with pytest.raises(ValueError):
        cm.run_cost(cm.facts_from_rows([model("x", "1", 10, 10, "gpt-x")], []), BOOK)


def test_summarise_a_batch():
    a1 = cm.run_cost(cm.facts_from_rows(A1_ROWS, A1_PAGES), BOOK)
    big = cm.run_cost(cm.facts_from_rows(A1_ROWS, [6] * 5), BOOK)
    s = cm.summarise([a1] * 19 + [big])
    assert s["runs"] == 20 and s["max_usd"] == big["list_price_usd"] and s["p95_usd"] == a1["list_price_usd"]
    assert s["p50_usd"] == a1["list_price_usd"] and s["price_version"] == BOOK["fetched"]


def test_runner_prices_a_laptop_run_from_its_in_memory_rows():
    """eval/agent_runs.run_cost on an ai-check run: only that run's rows, no documents read, flagged."""
    from types import SimpleNamespace
    from uuid import uuid4

    from eval import agent_runs
    run, other = uuid4(), uuid4()
    row = lambda rid, t_in: SimpleNamespace(run_id=rid, step_name="compliance.model_call", actor_type="agent",
                                            model_deployment="chat-small", prompt_id="compliance.assess",
                                            prompt_version="1.0.0", tokens_in=t_in, tokens_out=100, tool_calls=None)
    rt = SimpleNamespace(sink=SimpleNamespace(rows=[row(run, 1000), row(other, 99999)]))
    c = agent_runs.run_cost(rt, run, "ai-check")
    assert c["documents_not_read"] and c["components"]["model"]["tokens_in"] == 1000
    assert c["components"]["document_reading"]["usd"] == 0


def _finished(version):
    tc = {"name": "extract_document", "result_hash": "x", **({"tool_version": version} if version else {})}
    return {"step_name": "intake.extract_document.finished", "actor_type": "tool", "tool_calls": json.dumps(tc)}


def test_a_failed_reading_does_not_turn_the_addon_on():
    """BF-V24: P8b's PF-001 run, one reading by 0.13.1, then the same document failed 3 times (no version recorded)."""
    failed = {"step_name": "intake.extract_document.finished", "actor_type": "tool",
              "tool_calls": json.dumps({"name": "extract_document"}),
              "output_ref": json.dumps({"error": "upstream_unavailable", "message": "Content Safety returned an error (400)."})}
    assert cm.facts_from_rows([_finished("0.13.1")] + [failed] * 3, [2, 24])["kv_addon"] is False
    assert cm.facts_from_rows([failed] * 3, [24])["kv_addon"] is True          # nothing to go by: as before D-132


def test_key_value_addon_follows_the_reader_tool_version():
    """D-132: readings by extract_document 0.13.0 price no key-value add-on; 0.12.0 or no version still do."""
    new = cm.run_cost(cm.facts_from_rows(A1_ROWS + [_finished("0.13.0")] * 5, A1_PAGES), BOOK)
    old = cm.run_cost(cm.facts_from_rows(A1_ROWS + [_finished("0.12.0")] * 5, A1_PAGES), BOOK)
    unknown = cm.run_cost(cm.facts_from_rows(A1_ROWS + [_finished(None)] * 5, A1_PAGES), BOOK)
    assert new["components"]["kv_addon"]["usd"] == 0 and new["components"]["kv_addon"]["pages"] == 0
    assert old["components"]["kv_addon"]["usd"] > 0 and unknown["list_price_usd"] == old["list_price_usd"]
    assert old["list_price_usd"] == 0.1495 and round(old["list_price_usd"] - new["list_price_usd"], 4) == 0.054
