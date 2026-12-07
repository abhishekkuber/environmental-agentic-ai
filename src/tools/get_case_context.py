"""Tool `get_case_context`: the trusted facts about a case (permit type, department, application date).

WHAT: returns the case record's key facts. It is the first and smallest tool, and it exists for two reasons:
      the agents need to know the permit type and date to plan their steps (which checklist, which rules),
      and it proves the whole tool path (contract → runner → Functions → OpenAPI) end to end in step A0.
WHY:  the agent reads these facts from the system, not from the pack, so it plans on what intake recorded
      (A-12, D-052). Read-only, no personal data beyond IDs (T7, T8).
Exercise content: fictional data.
"""
from __future__ import annotations

from src.tools.contracts import CallContext, CaseContext, Strict, ToolMeta

NAME = "get_case_context"


class GetCaseContextInput(Strict):
    """Input: only the call context. The case ID inside it is the one thing the tool takes from the caller."""
    call_context: CallContext


class GetCaseContextOutput(Strict):
    """Output: the case facts plus provenance."""
    meta: ToolMeta
    case: CaseContext


def get_case_context(inp: GetCaseContextInput, deps) -> GetCaseContextOutput:
    """Look the case up through whichever provider is configured (labels now, SQL after Part B)."""
    case = deps.cases.get(inp.call_context.case_id)   # raises ToolFailure not_found for an unknown case
    return GetCaseContextOutput(meta=ToolMeta.now(NAME), case=case)
