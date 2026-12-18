"""The operations workbook (infra/monitoring/uc1-workbook.json; Phase 4 P9, D-135): it parses, fits Bicep's
loadTextContent limit, and its case-figure tiles read the events and fields the code actually logs, so a renamed
field can't leave a tile silently empty.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.agents import run_metrics
from src.tools import copilot

WB = Path(__file__).resolve().parents[1] / "infra/monitoring/uc1-workbook.json"
RUN_FIELDS = {"event", "v", "case_id", "run_id", "status", "work_queue_reason", "completeness", "recommendation",
              "risk_tier", "steps", "tokens_in", "tokens_out", "pages", "documents", "reader_attempts", "tool_attempts",
              "tool_failures", "semantic_queries", "lookups", "lookups_complete", "coverage_searched", "coverage_hit",
              "findings", "citations", "quotes_verified"}
REVIEW_FIELDS = {"event", "v", "case_id", "run_id", "recommendation", "outcome", "findings", "edited", "rejected",
                 "differs_from_recommendation"}


def queries():
    return [i["content"]["query"] for i in json.loads(WB.read_text())["items"] if i["type"] == 3]


def test_workbook_parses_and_fits_bicep():
    assert len(WB.read_text()) < 131072                 # loadTextContent's limit


def test_case_tiles_read_fields_the_code_logs():
    run_q = [q for q in queries() if run_metrics.EVENT in q]
    rev_q = [q for q in queries() if copilot.REVIEW_EVENT in q]
    assert len(run_q) == 4 and len(rev_q) == 1
    for qs, fields in ((run_q, RUN_FIELDS), (rev_q, REVIEW_FIELDS)):
        used = {f for q in qs for f in re.findall(r"\bj\.(\w+)", q)}
        assert used and used <= fields, used - fields
