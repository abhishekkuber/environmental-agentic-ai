"""Tests for eval/acceptance.py (Phase 4 P10, offline). Exercise content: fictional data."""
import json
from pathlib import Path

import pytest

from eval import acceptance

ROOT = Path(__file__).resolve().parents[1]
needs_data = pytest.mark.skipif(not (ROOT / "data/output/eval/trajectories.yaml").exists(),
                                reason="synthetic data not built (data/output is git-ignored)")


@needs_data
def test_seven_submissions_one_per_scenario_with_its_own_pack():
    items = acceptance.submissions(1)
    assert [i["scenario"] for i in items] == ["A1", "A2", "A3", "A4", "A5", "A6", "A8"]
    assert {i["scenario"]: i["pack"] for i in items} == {"A1": "P1-002", "A2": "P2-023", "A3": "P1-003",
                                                        "A4": "P1-028", "A5": "P1-010", "A6": "P1-001", "A8": "P2-005"}
    ids = [i["submission_id"] for i in items + acceptance.submissions(2)]
    assert len(set(ids)) == 14 and all(acceptance.SUBMISSION_ID.match(s) for s in ids)


@needs_data
def test_scenarios_subset_keeps_only_the_named_ones_and_refuses_unknown():
    items = acceptance.submissions(3, ("A1", "A2", "A6"))
    assert [i["scenario"] for i in items] == ["A1", "A2", "A6"]
    assert [i["submission_id"] for i in acceptance.submissions(4, ("A1",))] == ["SUB-ACC4-A1"]
    with pytest.raises(ValueError):
        acceptance.submissions(3, ("A9",))


@needs_data
def test_request_keeps_the_pack_and_changes_only_the_submission_id():
    from src.intake.send_packs import request_for
    item = acceptance.submissions(1)[0]
    body, own = acceptance.request(item), request_for(item["pack"])
    assert body["submission_id"] == "SUB-ACC1-A1" != own["submission_id"]
    assert {k: v for k, v in body.items() if k != "submission_id"} == {k: v for k, v in own.items() if k != "submission_id"}


def test_a1_target_time_needs_both_times_within_the_limits():
    assert acceptance.within_target({"completeness_s": 40.0, "total_s": 75.0})["met"]
    assert not acceptance.within_target({"completeness_s": 91.0, "total_s": 75.0})["met"]
    assert not acceptance.within_target({"completeness_s": 40.0, "total_s": 301.0})["met"]
    assert not acceptance.within_target({"completeness_s": None, "total_s": 75.0})["met"]
    assert not acceptance.within_target(None)["met"]


def test_human_steps_keep_people_rows_and_cut_sign_in_names():
    rows = [{"step_seq": 1, "step_name": "intake.received", "actor_id": "func-intake", "occurred_at": "t1"},
            {"step_seq": 2, "step_name": "compliance.search_rules.finished", "actor_id": "agent", "occurred_at": "t2"},
            {"step_seq": 3, "step_name": "copilot.review_submitted", "actor_id": "reviewer.air@example.test",
             "human_action": "approve", "human_reason": "All met", "occurred_at": "t3"},
            {"step_seq": 4, "step_name": "workflow.decision_recorded", "actor_id": "head.air@example.test",
             "human_action": "approve", "human_reason": None, "occurred_at": "t4"},
            {"step_seq": 5, "step_name": "workflow.run_ended", "actor_id": "agent", "occurred_at": "t5"}]
    out = acceptance.human_steps(rows)
    assert [h["seq"] for h in out] == [3, 4]
    assert [h["who"] for h in out] == ["reviewer.air", "head.air"]
    assert "example.test" not in json.dumps(out)
