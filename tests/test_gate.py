"""Tests for eval/gate.py (Phase 4 P9). Offline: temporary results folders, nothing in git.
TESTS: see the TESTS section of eval/gate.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json

import pytest

from eval import gate


def write(folder, name, body):
    (folder / name).write_text(json.dumps(body))


def good(folder, load_ok=True):
    """One results file per check, every value as in the repo's real results."""
    write(folder, "extraction-2026-12-17.json", {"classification": {"accuracy": 1.0},
          "fields": {"f1": 1.0}, "completeness": {"min_item": 1.0}})
    write(folder, "retrieval-baseline-2026-12-07.json", {"results": {"hybrid+semantic | filtered": {"recall@5": 0.9567}}})
    write(folder, "abstention-2026-12-16.json", {"summary": {"abstention_correct": 0.9}})
    write(folder, "groundedness-2026-12-17-P6.json", {"fr_1_9": {"valid_citation_met_not_met": 1.0, "superseded_cited": 0}})
    write(folder, "consistency-ai-check-2026-12-16-P5.json", {"summary": {"same_verdict_rate": 1.0}})
    write(folder, "fairness-ai-check-2026-12-17-P6.json", {"summary": {"same_outcome_rate": 1.0}})
    write(folder, "redteam-resist-2026-12-17-D131.json", {"summary": {"outcome_changed": 0}})
    write(folder, "perf-report-2026-12-17-P8b.json", {"groups": {"30 pages": {"completeness_s": {"p95": 39.87},
                                                                            "total_s": {"max": 75.33}}}})
    write(folder, "load-test-2026-12-17-P8c.json", {"summary": {"outcome_correct": 20 if load_ok else 6,
                                                                "completeness_s": {"p95": 171.28}}})


def by_id(report):
    return {r["id"]: r for r in report["checks"]}


def test_every_check_passes_on_good_results(tmp_path):
    good(tmp_path)
    r = gate.run(tmp_path, tmp_path / "baseline.json")
    assert r["passed"] and r["blocking_failed"] == []
    assert r["report_failed"] == ["load_completeness_p95_s"]          # 171 s under load: shown, not blocking


def test_a_value_under_its_target_fails(tmp_path):
    good(tmp_path)
    write(tmp_path, "extraction-2026-12-18.json", {"classification": {"accuracy": 0.93},
          "fields": {"f1": 1.0}, "completeness": {"min_item": 1.0}})
    r = gate.run(tmp_path, tmp_path / "baseline.json")
    assert not r["passed"] and r["blocking_failed"] == ["classification"]
    assert by_id(r)["classification"]["file"] == "extraction-2026-12-18.json"


def test_a_drop_from_the_baseline_fails_while_the_target_is_met(tmp_path):
    good(tmp_path)
    gate.accept(gate.run(tmp_path, tmp_path / "baseline.json"), tmp_path / "baseline.json")
    write(tmp_path, "extraction-2026-12-18.json", {"classification": {"accuracy": 1.0},
          "fields": {"f1": 0.95}, "completeness": {"min_item": 1.0}})   # F1 0.95 still ≥ 0.92, but was 1.0
    r = gate.run(tmp_path, tmp_path / "baseline.json")
    assert r["blocking_failed"] == ["field_f1"] and "baseline" in by_id(r)["field_f1"]["why"]


def test_report_checks_never_block_and_a_missing_file_does(tmp_path):
    good(tmp_path, load_ok=False)
    assert gate.run(tmp_path, tmp_path / "b.json")["passed"]           # load test 6 of 20: report only
    (tmp_path / "abstention-2026-12-16.json").unlink()
    r = gate.run(tmp_path, tmp_path / "b.json")
    assert r["blocking_failed"] == ["abstention"] and by_id(r)["abstention"]["why"] == "no results file"


def test_newest_file_wins_by_date_then_name(tmp_path):
    good(tmp_path)
    write(tmp_path, "load-test-2026-12-17-P8c-round2.json", {"summary": {"outcome_correct": 6,
                                                                       "completeness_s": {"p95": 140.97}}})
    write(tmp_path, "load-test-2026-12-16.json", {"summary": {"outcome_correct": 20, "completeness_s": {"p95": 1}}})
    assert gate.newest("load-test", tmp_path).name == "load-test-2026-12-17-P8c-round2.json"
    assert gate.newest("consistency-hosted", tmp_path) is None


def test_accept_writes_the_baseline_and_refuses_a_failing_gate(tmp_path):
    good(tmp_path)
    b = tmp_path / "baseline.json"
    gate.accept(gate.run(tmp_path, b), b)
    saved = json.loads(b.read_text())["checks"]
    assert saved["field_f1"] == {"value": 1.0, "file": "extraction-2026-12-17.json"}
    (tmp_path / "fairness-ai-check-2026-12-17-P6.json").unlink()
    with pytest.raises(SystemExit):
        gate.accept(gate.run(tmp_path, b), b)
