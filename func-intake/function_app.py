"""The intake API as HTTP endpoints on the `func-intake` Function App (Phase 3 Part B; FR-1.1).

WHAT: `POST /api/submissions` (the portal's way in) and `GET /api/openapi.json` (the contract).
      Each route only reads the body → src.intake.submit.run_intake → returns its status and JSON.
      `drop_folder_tick`: a timer every 10 minutes → src.intake.drop.run_once (the drop folder, D-063, D-067),
      which calls the same submit(). Nothing ready → no SQL call, so the database can stay paused (D-031).
WHY:  all logic lives in src/intake/ and is tested with pytest; the code in Azure is the code the tests ran.
Auth: http_auth_level=ANONYMOUS means "no function keys" (shared secrets, D-037). It is NOT open. Two checks:
      1. the platform's built-in Entra authentication (Easy Auth, Bicep in B4; D-062) refuses a request without a
         valid token for this API with 401, before this code runs (both paths, openapi.json included);
      2. src/intake/caller.py then refuses with 403 a token without the Submission.Submit role.
      Locally (`func start`) there's no Easy Auth: INTAKE_REQUIRE_ROLE=false, and only this machine can call it.
TESTS: no automated test of this thin layer (all logic is in src/intake/ and tested there, the role check too).
  Checked by hand with `func start` (2026-12-09): openapi.json 200; a pack 201; the same pack 200 duplicate;
  "../x.pdf" 400; one log line per call. Checked again in Azure at B5.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import azure.functions as func

# Locally, src/ is one folder up (the repo root). In the deployment package src/ is copied in next to this file.
_here = Path(__file__).resolve().parent
if not (_here / "src").exists():
    sys.path.insert(0, str(_here.parent))

from src.intake import caller  # noqa: E402
from src.intake.submit import IntakeDeps, run_intake  # noqa: E402

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
deps = IntakeDeps()   # one set of clients per process, created on first use
JSON = "application/json"
log = logging.getLogger("intake")


@app.function_name(name="submit_application")
@app.route(route="submissions", methods=["POST"])
def submit_application(req: func.HttpRequest) -> func.HttpResponse:
    refused = caller.check(req.headers)      # 403 unless the token carries Submission.Submit (B4)
    if refused:
        log.info(json.dumps({"api": "intake", "channel": "portal_api", "status": 403, "error_code": "forbidden"}))
        return func.HttpResponse(refused[1], status_code=403, mimetype=JSON)
    status, body = run_intake(req.get_body(), "portal_api", deps)
    return func.HttpResponse(body, status_code=status, mimetype=JSON)


@app.function_name(name="openapi")
@app.route(route="openapi.json", methods=["GET"])
def openapi(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse((_here / "openapi.json").read_text(), mimetype=JSON)


@app.function_name(name="drop_folder_tick")
@app.timer_trigger(schedule="0 */10 * * * *", arg_name="timer", run_on_startup=False, use_monitor=False)
def drop_folder_tick(timer: func.TimerRequest) -> None:
    import os

    from src.intake.drop import DropGraph, run_once
    run_once(DropGraph(os.environ.get("APPLICATIONS_DRIVE_ID", "")), deps)
