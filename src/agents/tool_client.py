"""How every agent step calls a tool: one client, two modes, retries, and the audit log (Part D step D3b; D-083).

WHAT: `ToolClient.call(agent, step, tool, **args)` → the tool's answer as a dict, or raises `ToolCallFailed`.
        - fills in the call context (case ID, run ID, step) itself, so a step can't call a tool for another case;
        - every attempt is one audited call: a "started" row before, a "finished" row after (AuditTrail.tool_call);
        - a temporary failure (upstream_unavailable, rate_limited, a network error) is retried up to 2 times with a
          short wait; anything else (bad input, not found, forbidden, unreadable rule) fails at once;
        - after the last attempt it raises ToolCallFailed(code, attempts), which the workflow turns into a work-queue
          item (A8: "two retries, then the human work queue").
      Two transports, same answers (D-083):
        - InProcess: imports the tool and runs it through src.tools.runner.run_tool (tests, quick laptop runs);
        - Http: POST to the deployed func-tools with a token for the tools API (D4 recorded runs, D5).
      `faults={"extract_document": "upstream_unavailable"}` makes a tool fail on purpose, for A8 only: the
      failure is simulated in this client, nothing in Azure is changed.
WHY:  the brief's agents call tools with least privilege and every step on record (§2.4 principles 3 and 5,
      FR-1.19); failures go to a person after bounded retries, never to a partial decision (§3.8, A8). One client
      means the audit rows and the retry rule are the same in tests, on the laptop and in Azure.
      Http mode: the token is for the tools' APP REGISTRATION (app-permits-tools-api-dev) and must carry
      Tools.Invoke. On the laptop that's the builder's sign-in; in Azure (D5) the hosted agent's own identity.

FLOW (A8, pack P2-005, document service down):
      call("intake", "intake", "extract_document", file_name="application_form.pdf")
      → attempt 1: started row, Document Intelligence times out → finished row
          {"error": "upstream_unavailable", "message": "Document Intelligence didn't answer in time; try again shortly."}
      → wait, attempt 2: same → wait, attempt 3: same
      → ToolCallFailed("upstream_unavailable", attempts=3) → the workflow writes work.work_queue (dependency_failure)

TESTS (tests/agents/test_plumbing.py): the call context is filled in; 1 + 2 retries on a temporary error, each
      attempt a started/finished pair with its own call ID (trail_problems = 0); no retry on a permanent error;
      success after one retry; the fault switch; retrieved IDs recorded for search_rules and find_precedents;
      Http mode sends the token and maps a network error to a retry and 401/403 to no retry.
      The optional `tally` (D-135) is tested in tests/agents/test_run_metrics.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from src.tools.contracts import RETRYABLE
from src.tools.registry import TOOLS, Deps
from src.tools.runner import run_tool

MAX_RETRIES = 2                       # brief §3.8 / A8: two retries, then a person
WAITS = (1.0, 3.0)                    # seconds before retry 1 and retry 2


class ToolCallFailed(Exception):
    """`file_name`: the document the call was about, if any (for the work-queue message, D3e)."""

    def __init__(self, tool: str, code: str, message: str, attempts: int, file_name: str | None = None):
        super().__init__(f"{tool}: {code} after {attempts} attempt(s): {message}")
        self.tool, self.code, self.message, self.attempts, self.file_name = tool, code, message, attempts, file_name
        self.retryable = code in RETRYABLE


class _AttemptFailed(Exception):
    """Inside one attempt: carries the error code so the audit's finished row records it."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.error = type("E", (), {"code": code, "message": message})()     # read by the audit's finished row
        self.code, self.message = code, message


class Transport(Protocol):
    def post(self, tool: str, body: dict) -> tuple[int, str]: ...


class InProcess:
    """The tool's own code, in this process: exactly what func-tools runs, without HTTP."""

    def __init__(self, deps: Deps | None = None):
        self.deps = deps or Deps()
        self.specs = {s.name: s for s in TOOLS}

    def post(self, tool: str, body: dict) -> tuple[int, str]:
        return run_tool(self.specs[tool], json.dumps(body), self.deps)


class Http:
    """The deployed func-tools. `token()` returns a bearer token for the tools API (api://<client ID>)."""

    def __init__(self, base_url: str, token: Callable[[], str], session=None, timeout: float = 180):
        import requests
        self.base, self.token, self.timeout = base_url.rstrip("/"), token, timeout
        self.session = session or requests.Session()

    def post(self, tool: str, body: dict) -> tuple[int, str]:
        import requests
        try:
            r = self.session.post(f"{self.base}/tools/{tool}", json=body, timeout=self.timeout,
                                  headers={"Authorization": f"Bearer {self.token()}"})
        except requests.RequestException:
            return 503, json.dumps({"code": "upstream_unavailable", "message": "The tools API didn't answer.",
                                    "retryable": True})
        if r.status_code in (401, 403):        # Easy Auth (401) or the role check (403): not retryable
            return r.status_code, json.dumps({"code": "forbidden", "retryable": False,
                                              "message": "The tools API refused this sign-in."})
        return r.status_code, r.text


def http_from_outputs(credential=None) -> Http:
    """Http transport for the deployed tools, from infra/ outputs (IDs only) and the signed-in identity."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    app = json.loads((root / "infra" / "entra" / "outputs-tools-api.json").read_text())
    out = json.loads((root / "infra" / "outputs-dev.json").read_text())
    if credential is None:
        from azure.identity import DefaultAzureCredential
        credential = DefaultAzureCredential()
    scope = f"{app['identifierUri']}/.default"
    return Http(f"https://{out['toolsFunctionApp']['value']}.azurewebsites.net/api",
                lambda: credential.get_token(scope).token)


def retrieved_ids(tool: str, out: Mapping[str, Any]) -> list[str] | None:
    """What the tool handed back that the audit should name: clause and precedent IDs (never their text)."""
    if tool == "search_rules":
        return [c.get("clause_ref") for c in out.get("clauses", [])]
    if tool == "find_precedents":
        return [p.get("decision_id") for p in out.get("precedents", [])]
    if tool == "buffer_check" and out.get("clause"):
        return [out["clause"].get("clause_ref")]
    return None


class ToolClient:
    def __init__(self, transport: Transport, trail, case_id: str, run_id, *, faults: Mapping[str, str] | None = None,
                 sleep: Callable[[float], None] = time.sleep, tally=None):
        self.transport, self.trail, self.case_id, self.run_id = transport, trail, case_id, run_id
        self.tally = tally                    # src.agents.run_metrics.Tally: the run's dashboard figures (D-135)
        self.faults, self.sleep = dict(faults or {}), sleep
        self.attempts = 0                     # every attempt counts toward the step budget's bookkeeping

    def call(self, agent: str, step: str, tool: str, **args) -> dict:
        body = {"call_context": {"case_id": self.case_id, "run_id": str(self.run_id), "step_id": step}, **args}
        last: _AttemptFailed | None = None
        for attempt in range(1 + MAX_RETRIES):
            if attempt:
                self.sleep(WAITS[attempt - 1])
            self.attempts += 1
            try:
                with self.trail.tool_call(agent, tool, body) as call:
                    out = self._once(tool, body)
                    call.done(out, retrieved=retrieved_ids(tool, out))
                self._count(tool, step, args, out)
                return out
            except _AttemptFailed as e:
                last = e
                self._count(tool, step, args, None)
                if e.code not in RETRYABLE:
                    break
        raise ToolCallFailed(tool, last.code, last.message, attempts=attempt + 1, file_name=args.get("file_name"))

    def _count(self, tool: str, step: str, args: dict, out: dict | None) -> None:
        """Counting for the dashboard (D-135) must never change a call's result."""
        if self.tally is None:
            return
        try:
            self.tally.attempt(tool, out is not None)
            if out is not None:
                self.tally.answer(tool, step, args, out)
        except Exception:                     # noqa: BLE001
            pass

    def _once(self, tool: str, body: dict) -> dict:
        if tool in self.faults:
            raise _AttemptFailed(self.faults[tool], "Simulated failure (fault switch, A8).")
        status, text = self.transport.post(tool, body)
        try:
            data = json.loads(text)
        except ValueError:
            raise _AttemptFailed("upstream_unavailable", "The tool's answer wasn't JSON.") from None
        if status != 200:
            raise _AttemptFailed(data.get("code") or "upstream_unavailable", data.get("message") or f"HTTP {status}")
        return data
