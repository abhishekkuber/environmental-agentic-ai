"""Tests for eval/load_test.py (P8c). Offline: no request is sent.
TESTS: see the TESTS section of eval/load_test.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from collections import Counter

from eval import load_test as lt
from eval.agent_runs import PERF_PACKS

SUBMISSION_ID = re.compile(r"^SUB-[A-Z0-9-]{3,30}$")     # src/intake/contracts.py SubmissionId


def test_twenty_unique_submissions_four_per_pack_matching_the_contract():
    items = lt.submissions()
    ids = [i["submission_id"] for i in items]
    assert len(items) == 20 and len(set(ids)) == 20
    assert all(SUBMISSION_ID.match(s) for s in ids)
    assert Counter(i["pack"] for i in items) == {p: 4 for p in PERF_PACKS}
    assert ids[0] == "SUB-LT1-PF-001-01" and lt.submissions(round_=2)[0]["submission_id"] == "SUB-LT2-PF-001-01"


def test_request_changes_only_the_submission_id():
    item = lt.submissions()[6]                          # PF-002, copy 2
    facts = json.loads((lt.ROOT / "data/output/packs/PF-002/facts.json").read_text())["portal_payload"]
    body = lt.request(item)
    assert body["submission_id"] == "SUB-LT1-PF-002-02" != facts["submission_id"]
    assert {k: body[k] for k in ("permit_type", "applicant_id", "site_id", "application_date")} == \
           {k: facts[k] for k in ("permit_type", "applicant_id", "site_id", "application_date")}
    assert [d["file_name"] for d in body["documents"]] == [d["filename"] for d in facts["documents"]]


def test_max_overlap_counts_runs_in_flight_together():
    assert lt.max_overlap([(0, 10), (1, 5), (2, 3)]) == 3
    assert lt.max_overlap([(0, 1), (1, 2), (2, 3)]) == 1        # an end and a start at the same moment
    assert lt.max_overlap([(0, 60)] * 20) == 20
    assert lt.max_overlap([]) == 0


def test_summarise_counts_errors_and_times():
    def item(n, passed, t_done, failed=()):
        return {"submission_id": f"SUB-LT1-X-{n}", "passed": passed, "failed_checks": list(failed), "run_id": f"r{n}",
                "t_submit": 0.0, "t_intake_done": 2.0,
                "t_agent_start": 2.0, "t_agent_done": t_done, "session": f"s{n}", "status": "awaiting_review",
                "timings": {"completeness_s": 30.0, "total_s": t_done - 3}, "cost": {"list_price_usd": 0.31,
                "components": {"reader_retries": {"calls": 0}}}, "tool_errors": []}
    s = lt.summarise([item(1, True, 62.0), item(2, False, 70.0, ["tools"]), item(3, False, 92.0, ["findings", "tools"])])
    assert (s["applications"], s["outcome_correct"], s["passed_every_check"], s["only_tool_route_differs"]) == (3, 2, 1, 1)
    assert (len(s["errors"]), s["in_flight_max"], s["distinct_sessions"]) == (1, 3, 3)
    assert s["submit_to_pack_s"]["max"] == 92.0 and s["wall_clock_s"] == 92.0 and s["cost_total_usd"] == 0.93
