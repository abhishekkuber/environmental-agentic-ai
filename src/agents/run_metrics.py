"""The figures one run reports for the operations dashboard (D-135; brief §3.12 monitoring; BF-V33).

WHAT: `Tally` sits in the ToolClient and counts, while the run works, the facts the dashboard needs that only the tool
      answers hold: every attempt per tool, pages read, question searches (semantic queries), clause lookups and whether
      each returned every clause asked for, and the clauses the coverage question returned.
      At the end of the run `run_metrics(...)` adds what the run state holds (status, outcome, findings and their
      citations, tokens) and `emit(...)` writes it as ONE JSON log line on the logger `uc1.metrics`:
          {"event": "uc1.run_metrics", "v": 1, "case_id": "UC1-PT1-000013", "run_id": "…", "status": "awaiting_review",
           "work_queue_reason": null, "completeness": "complete", "recommendation": "approve", "risk_tier": "low",
           "steps": 5, "tokens_in": 4542, "tokens_out": 499, "pages": 9, "documents": 5, "reader_attempts": 5,
           "tool_attempts": 23, "tool_failures": 0, "semantic_queries": 1, "lookups": 12, "lookups_complete": 12,
           "coverage_searched": true, "coverage_hit": true, "findings": 6, "citations": 6, "quotes_verified": 6}
      Inside the hosted agent the Foundry host sends every log line at INFO and above to Application Insights
      (`traces`, role `uc1-agent`; checked 2026-12-18, D-135), where the workbook's tiles read it.
WHY:  D-135: the figures are reported where the work happens, so the dashboard never wakes the database (each wake-up
      costs at least 1,800 of the free 100,000 vCore-seconds a month, R-17). Definitions as MEAS-001:
        RFI rate              share of runs with status rfi_drafted
        retrieval hit rate    lookups_complete / lookups, and coverage_hit over runs with coverage_searched
                              (the coverage question returned the scope clause the run cited; None when the activity
                              was judged not covered, as it then cites no scope clause)
        groundedness (auto)   quotes_verified / citations (a quote is word for word in the cited clause, D-089;
                              the clause is in force by the search filter)
        cost facts            pages, tokens, semantic queries, reader attempts (priced outside the runtime, D-099)
      Codes, IDs and counts only: no applicant text, names, document content or quotes (§3.11; as the tools' log
      line, T15). Reporting must never change a run: any error inside `emit` is swallowed and logged as a warning.
TESTS (tests/agents/test_run_metrics.py, stand-ins as test_workflow): A1 reports awaiting_review with every lookup
      complete, a coverage hit and every quote verified, pages and one semantic query; A2 rfi_drafted with no
      assessment; A5 not covered (coverage_hit None); A8 failed_to_queue with 3 reader attempts and 3 failures; the line
      is valid JSON with no text field beyond codes; a broken log handler doesn't stop the run; the run's own result is
      the same with and without reporting.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import logging
from collections import Counter
from typing import Any

from src.agents.compliance import COVERAGE_CODE

EVENT = "uc1.run_metrics"
VERSION = 1
log = logging.getLogger("uc1.metrics")


def _base(ref: str) -> str:
    """'RD-01 Art.4 v2' → 'RD-01 Art.4' (a lookup asks for the clause; the answer names the version in force)."""
    head, _, tail = ref.rpartition(" v")
    return head if head and tail.isdigit() else ref


class Tally:
    def __init__(self) -> None:
        self.attempts: Counter[str] = Counter()
        self.failures: Counter[str] = Counter()
        self.pages = 0
        self.documents = 0
        self.semantic_queries = 0
        self.lookups = 0
        self.lookups_complete = 0
        self.coverage_returned: set[str] | None = None

    def attempt(self, tool: str, ok: bool) -> None:
        self.attempts[tool] += 1
        if not ok:
            self.failures[tool] += 1

    def answer(self, tool: str, step: str, args: dict, out: dict) -> None:
        """One successful tool answer."""
        if tool == "extract_document":
            self.documents += 1
            self.pages += int(out.get("pages") or 0)
        elif tool == "search_rules":
            refs = [c.get("clause_ref") for c in out.get("clauses", []) if c.get("clause_ref")]
            if args.get("query"):
                self.semantic_queries += 1
                if step == "compliance.coverage":
                    self.coverage_returned = set(refs)
            elif args.get("clause_ids"):
                self.lookups += 1
                self.lookups_complete += set(args["clause_ids"]) <= {_base(r) for r in refs}


def run_metrics(state, status: str, reason: str | None, outcome: dict | None, model, tally: Tally) -> dict[str, Any]:
    o = outcome or {}
    findings = list(state.compliance.findings) if state.compliance else []
    cited = [f for f in findings if f.clause]
    coverage = next((f for f in findings if f.requirement == COVERAGE_CODE), None)
    hit = None
    if tally.coverage_returned is not None and coverage is not None and coverage.verdict == "met" and coverage.clause:
        hit = coverage.clause.get("clause_ref") in tally.coverage_returned
    return {"event": EVENT, "v": VERSION, "case_id": state.case_id, "run_id": str(state.run_id), "status": status,
            "work_queue_reason": reason, "completeness": o.get("completeness_verdict"),
            "recommendation": o.get("recommendation"), "risk_tier": o.get("risk_tier"),
            "steps": len(state.steps), "tokens_in": model.tokens_in, "tokens_out": model.tokens_out,
            "pages": tally.pages, "documents": tally.documents,
            "reader_attempts": tally.attempts["extract_document"],
            "tool_attempts": sum(tally.attempts.values()), "tool_failures": sum(tally.failures.values()),
            "semantic_queries": tally.semantic_queries, "lookups": tally.lookups,
            "lookups_complete": tally.lookups_complete, "coverage_searched": tally.coverage_returned is not None,
            "coverage_hit": hit, "findings": len(findings), "citations": len(cited),
            "quotes_verified": sum(bool(f.quote_verified) for f in cited)}


def emit(metrics: dict) -> None:
    """One log line; never raises (a reporting fault must not change the run)."""
    try:
        log.info(json.dumps(metrics, sort_keys=True))
    except Exception as e:                                # noqa: BLE001
        try:
            log.warning("run metrics not reported: %s", type(e).__name__)
        except Exception:                                 # noqa: BLE001
            pass
