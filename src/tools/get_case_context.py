r"""Tool `get_case_context`: the trusted facts about a case (permit type, department, application date).

WHAT: returns the case record's key facts. It is the first and smallest tool, and it exists for two reasons:
      the agents need to know the permit type and date to plan their steps (which checklist, which rules),
      and it proves the whole tool path (contract → runner → Functions → OpenAPI) end to end in step A0.
WHY:  the agent reads these facts from the system, not from the pack, so it plans on what intake recorded
      (A-12, D-052). Read-only, no personal data beyond IDs (T7, T8).

FLOW (real example: case UC1-P1-012):

  1. HTTP in      POST /api/tools/get_case_context
                  {"call_context": {"case_id": "UC1-P1-012", "step_id": "intake.plan"}}
                      func-tools/function_app.py hands the raw body to the runner.
  2. Validate     runner.run_tool → GetCaseContextInput.model_validate_json
                      - case_id must match ^UC1-[A-Z0-9]{2,4}-\d{2,6}$;
                      - any other field (e.g. "application_date") → 400 invalid_input, details name the field.
  3. Look up      get_case_context() → deps.cases.get("UC1-P1-012")
                      which provider is set by CASE_CONTEXT_SOURCE (src/tools/case_context.py):
                      - labels (now): data/output/labels/P1-012.json → date, permit type, department;
                        applicant_id from the application form's fields; site_id via the form's plot_id
                        in data/output/registry/sites.csv;
                      - sql (after Part B): SELECT … FROM work.v_case_context WHERE case_id = ?
                      unknown case → ToolFailure not_found → 404; database down → 503, retryable.
  4. Output       GetCaseContextOutput: meta {tool, tool_version, retrieved_at} +
                  case {case_id, permit_type "PT-1", department "air_industrial",
                        application_date "2026-10-12", applicant_id "APP-0269", site_id "SITE-0154", language "en"}
  5. HTTP out     runner: 200 + JSON, and one log line {tool, case_id, step_id, outcome, duration}.

TESTS (tests/tools/test_contracts.py, offline; this tool also proves the shared plumbing):
  - valid case → 200 with the case facts and `meta` (tool, version, time);
  - extra field (e.g. the model sending its own application_date) → 400; malformed case IDs, including
    an injection attempt "UC1-P1-012' or 1=1 --" → 400; body not JSON → 400; unknown case → 404;
  - errors don't echo the input; a crash becomes a safe, retryable 503; one log line per call;
  - labels provider covers all 105 packs; SQL provider uses a parameter and trims CHAR columns; SQL down → 503;
  - retries: busy (429/503) then success; gives up after 3 tries; missing role (403) not retried;
  - OpenAPI file is current, lists every tool, and a changed contract needs a version bump.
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
