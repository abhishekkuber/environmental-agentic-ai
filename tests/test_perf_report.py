"""Tests for eval/perf_report.py (Phase 4 P8a). Offline: today's hosted A1 run (b43db858…, 2026-12-17) rebuilt
from its real ledger timestamps and latencies (abridged: model calls and tool calls kept, arguments dropped).
TESTS: see the TESTS section of eval/perf_report.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
from datetime import datetime

from eval import perf_report as pr

START = datetime(2026, 12, 17, 4, 55, 35, 853864)


def row(t, step, ms=None, dep=None, t_in=None, t_out=None):
    tool = step.split(".")[1] if step.endswith((".started", ".finished")) else None
    return {"step_name": step, "occurred_at": datetime.fromisoformat(f"2026-12-17T{t}"), "latency_ms": ms,
            "model_deployment": dep, "tokens_in": t_in, "tokens_out": t_out,
            "tool_calls": json.dumps({"name": tool}) if tool else None}


A1 = [row("04:55:36.381", "intake.list_case_documents.started"),
      row("04:55:43.369", "intake.list_case_documents.finished", 6958)]
for s, f, ms in (("04:55:43.378", "04:55:49.842", 6455), ("04:55:50.110", "04:55:54.897", 4779),
                 ("04:55:55.114", "04:55:59.777", 4655), ("04:55:59.990", "04:56:05.712", 5717),
                 ("04:56:05.912", "04:56:12.742", 6823)):
    A1 += [row(s, "intake.extract_document.started"), row(f, "intake.extract_document.finished", ms)]
A1 += [row("04:56:12.955", "intake.check_completeness.started"),
       row("04:56:14.037", "intake.check_completeness.finished", 1072),
       row("04:56:14.153", "records.get_applicant_history.started"),
       row("04:56:15.221", "records.get_applicant_history.finished", 1060),
       row("04:56:16.156", "compliance.search_rules.started"),
       row("04:56:16.538", "compliance.search_rules.finished", 375)]
for t, ms, ti, to in (("04:56:19.435", 2887, 743, 86), ("04:56:21.234", 1465, 716, 91), ("04:56:23.421", 1827, 710, 87),
                      ("04:56:25.305", 1471, 706, 78), ("04:56:27.708", 1625, 761, 112)):
    A1.append(row(t, "compliance.model_call", ms, "chat-small", ti, to))
A1 += [row("04:56:29.464", "records.find_precedents.started"),
       row("04:56:30.414", "records.find_precedents.finished", 940),
       row("04:56:31.901", "drafting.model_call", 1188, "chat-small", 911, 50),
       row("04:56:31.912", "drafting.generate_pack.started"),
       row("04:56:41.546", "drafting.generate_pack.finished", 4040),
       row("04:56:41.971", "workflow.run_ended"),
       row("05:19:10.261", "copilot.case_viewed")]          # a later officer view: not part of the run


def test_a1_timings_from_the_real_ledger():
    t = pr.run_timings(START, A1, pages=9)
    assert round(t["completeness_s"], 1) == 38.2 and round(t["total_s"], 1) == 66.1
    assert t["reader_calls"] == 5 and t["read_s"] == 28.429 and t["read_s_per_page"] == round(28.429 / 9, 3)
    assert len(t["models"]) == 6 and t["tokens_in"] == 4547 and t["tokens_out"] == 504
    assert max(t["steps_s"], key=t["steps_s"].get) == "intake"


def test_stats_nearest_rank():
    s = pr.stats([10, 20, 30, 40, 100])
    assert s == {"n": 5, "mean": 40.0, "p50": 30.0, "p95": 100.0, "max": 100.0}
    assert pr.stats([None]) == {"n": 0}


def test_no_completeness_check_gives_none():
    t = pr.run_timings(START, [r for r in A1 if "check_completeness" not in r["step_name"]], pages=9)
    assert t["completeness_s"] is None and t["total_s"] is not None


def _run(scenario, pages, completeness, status="awaiting_review"):
    t = pr.run_timings(START, A1, pages)
    t["completeness_s"] = completeness
    return {"scenario": scenario, "run_id": scenario, "status": status, "timings": t, "cost": None}


def test_aggregate_groups_targets_and_left_out():
    runs = [_run("V20", 30, 33.0), _run("PF-1", 30, 95.0), _run("A1", 9, 38.2),
            _run("A8", 9, 12.0), _run("A1x", 9, None, status="failed_to_queue")]
    a = pr.aggregate(runs)
    assert a["groups"]["30 pages"]["runs"] == 2 and a["groups"]["up to 15 pages"]["runs"] == 1
    assert a["targets"]["completeness_p95_s"] == 95.0 and a["targets"]["completeness_met"] is False
    assert a["targets"]["total_met"] is True
    assert {x["scenario"] for x in a["left_out"]} == {"A8", "A1x"}
