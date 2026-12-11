"""The agent runtime as a Foundry hosted agent (Part D step D5; D-078 (a), D-079, D-086).

WHAT: a small web server inside the container that Foundry runs. Foundry sends it `POST /invocations` (the
      Invocations protocol, port 8088, Microsoft's `azure-ai-agentserver-invocations` host) with a JSON body:
          {"case_id": "UC1-PT1-000013"}                                    one run of one case
          {"case_id": "UC1-PT2-000015", "faults": {"extract_document": "upstream_unavailable"}}
                                                                           A8 only: the fault switch (D4b)
      It checks the body, then calls the same `start_run` as the tests and the laptop runs, with the
      `recorded_runtime()` set-up (func-tools over HTTPS, Foundry chat-small, Azure SQL store, ledger, prompt
      register, catalogue, config). It answers with the run's ID, status, work-queue reason and outcome: codes
      only, no applicant text (the findings stay in work.*, the steps in the ledger).
      Identity: inside the container, DefaultAzureCredential gets tokens from Foundry's token service for the
      AGENT IDENTITY (its own Entra service principal, created at deploy). That identity, not the builder, signs
      in to SQL (database user with agent_writer), to the tools API (app role Tools.Invoke on
      app-permits-tools-api-dev) and to Foundry's models. Nothing here holds a secret (D-037).
WHY:  the brief's agent runtime is Foundry Agent Service (§2.5, R1, §3.8, §5.1 item 2). A run starts on request
      (D-079): today a script calls it (`eval/agent_runs.py hosted`); in Part F the Power Automate flow does.
      The workflow is unchanged: what was tested is what runs (D-083).

FLOW (A1 hosted): Foundry → POST /invocations {"case_id": "UC1-PT1-000013"} → checks pass → start_run → status
      awaiting_review → {"run_id": "…", "status": "awaiting_review", "work_queue_reason": null,
      "outcome": {"completeness_verdict": "complete", "risk_tier": "low", "recommendation": "approve", …}}
      A bad body (no case_id, wrong pattern, unknown fault) → 400 with the reason; no run is started.

TESTS (tests/agents/test_hosted.py, offline): the body checks (pattern, unknown keys, fault whitelist); the
      handler runs a case end to end with the stand-in runtime and returns codes only; a bad body starts no run.
      Live: AG-002 (hosted runs of the scenario packs, D5).
Exercise content: fictional data.
"""
from __future__ import annotations

import re
from typing import Any, Callable

CASE_ID = re.compile(r"^UC1-PT[12]-\d{6}$|^UC1-(P[12]|FV|RS|RT|PF)-\d{2,3}$")
FAULTS = {"extract_document": {"upstream_unavailable"}}        # A8 only (scenario fault switch, D4b)


class BadRequest(ValueError):
    pass


def parse(body: Any) -> tuple[str, dict]:
    """The request body → (case_id, faults). Anything unexpected is refused before any work."""
    if not isinstance(body, dict):
        raise BadRequest("The body must be a JSON object.")
    extra = set(body) - {"case_id", "faults"}
    if extra:
        raise BadRequest(f"Unknown field(s): {', '.join(sorted(extra))}.")
    case_id = body.get("case_id")
    if not isinstance(case_id, str) or not CASE_ID.match(case_id):
        raise BadRequest("case_id must look like UC1-PT1-000013.")
    faults = body.get("faults") or {}
    if not isinstance(faults, dict) or any(k not in FAULTS or v not in FAULTS[k] for k, v in faults.items()):
        raise BadRequest("faults may only be {\"extract_document\": \"upstream_unavailable\"} (A8).")
    return case_id, dict(faults)


def summary(out) -> dict:
    """What the caller gets back: codes and counts, no applicant text."""
    return {"case_id": out.case_id, "run_id": str(out.run_id), "status": out.status, "steps_used": out.steps_used,
            "work_queue_reason": out.work_queue_reason, "outcome": out.outcome}


async def handle_body(body: Any, make_runtime: Callable[[dict], Any]) -> tuple[int, dict]:
    from src.agents.workflow import start_run
    try:
        case_id, faults = parse(body)
    except BadRequest as e:
        return 400, {"error": "bad_request", "message": str(e)}
    out = await start_run(case_id, make_runtime(faults))
    return 200, summary(out)


def _recorded(faults: dict):
    from src.agents.azure import recorded_runtime
    return recorded_runtime(faults=faults)


def build_app(make_runtime: Callable[[dict], Any] = _recorded):
    from azure.ai.agentserver.invocations import InvocationAgentServerHost
    from starlette.responses import JSONResponse

    app = InvocationAgentServerHost()

    @app.invoke_handler
    async def handle(request):
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "bad_request", "message": "The body must be JSON."}, status_code=400)
        status, payload = await handle_body(body, make_runtime)
        return JSONResponse(payload, status_code=status)

    return app


if __name__ == "__main__":
    build_app().run()
