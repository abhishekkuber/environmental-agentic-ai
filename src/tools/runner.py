"""Run one tool call from raw JSON to raw JSON: validate, call, log, map errors (T1, T11, T15).

WHAT: `run_tool(spec, body, deps, headers)` is everything that happens between "an HTTP request arrived" and
      "send this response", without any HTTP library in it:
        0. for a copilot tool (audience "officer"), read the signed-in officer from the headers
           (src/tools/officer.py; no officer or no Review.Act → 403 forbidden) and pass it to the tool;
        1. parse and validate the body against the tool's input model (bad input → 400 invalid_input);
        2. call the tool's core function;
        3. turn a ToolFailure into a ToolError with the right HTTP status, and any unexpected crash
           into a generic 503 (the details go to the log, never to the caller);
        4. write one structured log line (tool, case, run, step, duration, outcome).
WHY:  keeping this out of the Functions file means it's tested with plain pytest (T13), and every tool
      gets the same validation, error shape and logging for free.
TESTS (tests/tools/test_contracts.py):
  - a valid call returns the case and its provenance (tool name, version, time);
  - unknown field → 400; a body that isn't JSON → 400; unknown case → 404;
  - an unexpected crash → a safe, retryable 503 with no internal details;
  - exactly one log line per call;
  - copilot tools get the officer from the headers; no officer → 403 (tests/tools/test_copilot.py).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import logging
import time

from pydantic import ValidationError

from src.tools.contracts import HTTP_STATUS, ToolError, ToolFailure
from src.tools.officer import officer as signed_in_officer
from src.tools.registry import Deps, ToolSpec

log = logging.getLogger("tools")


def run_tool(spec: ToolSpec, body: bytes | str, deps: Deps, headers=None) -> tuple[int, str]:
    """Returns (HTTP status, JSON text)."""
    started = time.perf_counter()
    ctx: dict = {}
    try:
        who = signed_in_officer(headers or {}) if spec.audience == "officer" else None
        try:
            inp = spec.input_model.model_validate_json(body)
        except ValidationError as e:
            raise ToolFailure("invalid_input", "The arguments don't match the tool's contract.",
                              details=_safe_details(e)) from None
        ctx = (inp.call_context.model_dump(mode="json") if hasattr(inp, "call_context")
               else {"case_id": getattr(inp, "case_id", None)})
        out = spec.handler(inp, deps, who) if who is not None else spec.handler(inp, deps)
        status, text, outcome, code = 200, out.model_dump_json(), "ok", None
    except ToolFailure as f:
        status, text, outcome, code = HTTP_STATUS[f.error.code], f.error.model_dump_json(), "error", f.error.code
    except Exception:
        # A bug or an unexpected library error. The caller gets a safe, retryable message; the full
        # traceback goes to the log (Application Insights in Azure) for us to fix.
        log.exception("tool %s crashed", spec.name)
        err = ToolError(code="upstream_unavailable", message="The tool failed unexpectedly; try again shortly.",
                        retryable=True)
        status, text, outcome, code = 503, err.model_dump_json(), "error", "upstream_unavailable"
    # One line per call, as JSON so Log Analytics can query it. No document text, no personal data (T15).
    log.info(json.dumps({"tool": spec.name, "case_id": ctx.get("case_id"), "run_id": ctx.get("run_id"),
                         "step_id": ctx.get("step_id"), "outcome": outcome, "error_code": code,
                         "status": status, "duration_ms": round((time.perf_counter() - started) * 1000)}))
    return status, text


def _safe_details(e: ValidationError) -> list[str]:
    """'call_context.case_id: String should match pattern ...' for each problem.
    Only field locations and Pydantic's message are returned, never the input value itself, so a
    malicious or personal value isn't echoed back to the model or written to logs."""
    out = []
    for err in e.errors(include_url=False, include_input=False)[:20]:
        where = ".".join(str(p) for p in err["loc"]) or "(body)"
        out.append(f"{where}: {err['msg']}")
    return out
