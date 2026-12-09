"""The tools as HTTP endpoints on the `func-tools` Function App (Phase 3 Part A; T13, D-054).

WHAT: for every tool in src/tools/registry.py, one route `POST /api/tools/<name>`, plus
      `GET /api/openapi.json` so agents and connectors can read the contract.
      Each route only: reads the body → src.tools.runner.run_tool → returns its status and JSON.
      All logic, validation and error handling live in src/tools/ (tested with pytest, no Functions needed).
WHY:  the brief's tools are Azure Functions with OpenAPI (§2.3, §3.10). Keeping this layer thin means the
      code in Azure is exactly the code the tests ran.
Auth: http_auth_level=ANONYMOUS means "no function keys" (keys are shared secrets, D-037). It is NOT open:
      before deployment (step A6) the platform's built-in Entra authentication is switched on (D-054),
      so a request without a valid token is refused before it reaches this code. Locally (`func start`)
      there is no sign-in: it only listens on this machine.
TESTS: no automated test of this thin layer (all logic is in src/tools/).
  Checked by hand with `func start` (A0, 2026-12-07): a valid call 200; an extra field 400; an unknown case 404;
  openapi.json 200; one log line per call. Checked again in Azure at A6 (start of Part D).
Exercise content: fictional data.
"""
from __future__ import annotations

import sys
from pathlib import Path

import azure.functions as func

# Locally, src/ lives one folder up (the repo root). In the deployment package (A6) src/ is copied in
# next to this file, so the import works without this line there.
_here = Path(__file__).resolve().parent
if not (_here / "src").exists():
    sys.path.insert(0, str(_here.parent))

from src.tools.registry import TOOLS, Deps  # noqa: E402  (import after the path fix above)
from src.tools.runner import run_tool       # noqa: E402

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
deps = Deps()   # one set of clients per process, reused across calls (created on first use)
JSON = "application/json"


def _register(spec) -> None:
    """Make one HTTP function for one tool. A helper function (not a bare loop body) so each route
    keeps its own `spec`: Python closures capture variables, not values."""

    @app.function_name(name=spec.name)
    @app.route(route=f"tools/{spec.name}", methods=["POST"])
    def handler(req: func.HttpRequest) -> func.HttpResponse:
        status, body = run_tool(spec, req.get_body(), deps)
        return func.HttpResponse(body, status_code=status, mimetype=JSON)


for _spec in TOOLS:
    _register(_spec)


@app.function_name(name="openapi")
@app.route(route="openapi.json", methods=["GET"])
def openapi(req: func.HttpRequest) -> func.HttpResponse:
    """The generated contract (src/tools/openapi.py), served as checked in."""
    return func.HttpResponse((_here / "openapi.json").read_text(), mimetype=JSON)
