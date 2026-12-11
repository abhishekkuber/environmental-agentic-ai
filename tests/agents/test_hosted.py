"""The hosted agent's request handling (D5): see the TESTS section of src/agents/hosted.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import asyncio

import pytest

from src.agents.hosted import BadRequest, handle_body, parse
from tests.agents.test_workflow import _rt


@pytest.mark.parametrize("body", [None, [], "UC1-PT1-000013", {}, {"case_id": 13}, {"case_id": "DROP TABLE x"},
                                  {"case_id": "UC1-PT1-13"}, {"case_id": "UC1-PT1-000013", "run_as": "admin"},
                                  {"case_id": "UC1-PT1-000013", "faults": {"search_rules": "upstream_unavailable"}},
                                  {"case_id": "UC1-PT1-000013", "faults": {"extract_document": "permanent"}}])
def test_bad_bodies_are_refused(body):
    with pytest.raises(BadRequest):
        parse(body)


def test_good_bodies():
    assert parse({"case_id": "UC1-PT1-000013"}) == ("UC1-PT1-000013", {})
    assert parse({"case_id": "UC1-PT2-000015", "faults": {"extract_document": "upstream_unavailable"}})[1] == \
        {"extract_document": "upstream_unavailable"}


def test_a_bad_body_starts_no_run():
    made = []
    status, payload = asyncio.run(handle_body({"case_id": "nope"}, lambda f: made.append(f)))
    assert status == 400 and payload["error"] == "bad_request" and made == []


def test_a1_runs_end_to_end_and_returns_codes_only():
    rt = _rt("UC1-P1-002")
    status, payload = asyncio.run(handle_body({"case_id": "UC1-P1-002"}, lambda faults: rt))
    assert status == 200 and payload["status"] == "awaiting_review" and payload["work_queue_reason"] is None
    assert payload["outcome"]["recommendation"] == "approve"
    assert set(payload) == {"case_id", "run_id", "status", "steps_used", "work_queue_reason", "outcome"}
    assert rt.sink.rows[-1].step_name == "workflow.run_ended"


def test_a8_fault_switch_is_passed_through():
    seen = {}
    def make(faults):
        seen.update(faults)
        return _rt("UC1-P2-005", faults=faults)
    status, payload = asyncio.run(handle_body({"case_id": "UC1-P2-005",
                                               "faults": {"extract_document": "upstream_unavailable"}}, make))
    assert seen == {"extract_document": "upstream_unavailable"}
    assert payload["status"] == "failed_to_queue" and payload["work_queue_reason"] == "dependency_failure"
