"""May this caller use the tools? The tools API's role check behind the platform's sign-in (Part D, D1b; D-054).

WHAT: `check(headers)` returns None if the caller's token carries `Tools.Invoke`, the app role defined on the
      tools API's app registration (`app-permits-tools-api-dev`, created by infra/entra/app-tools-api.sh),
      otherwise 403 `forbidden` in the tools' error shape (ToolError). func-tools/function_app.py runs it before
      every tool route.
WHY:  the app registration is the tools' guest list: only the agents' identities (D5) and the builder (smoke
      tests) are assigned Tools.Invoke, because the tools read case data, registry records and documents
      (§2.6 Identity, §3.10, §3.11). Easy Auth (switched on in D1c) checks the token is valid and names this API;
      this check adds "and carries the role", in case "assignment required" is ever switched off
      (defence in depth, §2.4 principle 3). Shared header reading: src/common/caller.py.
      On the laptop TOOLS_REQUIRE_ROLE=false turns the check off (no Easy Auth there); in Azure the setting is
      absent, so it's on.
      Inbound only: who the tools are when THEY call SQL, Search, SharePoint, Document Intelligence and Foundry
      is the managed identity id-func-tools-dev, which this file never sees.

FLOW (example, a hosted agent calling get_case_context in D5):
      the agent's own Entra agent identity asks Entra for a token for api://<tools clientId>
      → Entra issues it, with roles ["Tools.Invoke"], because the identity is assigned that role
      → Easy Auth on func-tools checks the token, adds X-MS-CLIENT-PRINCIPAL
      → check() finds Tools.Invoke → None → src/tools/runner.run_tool runs the tool
      a Submission.Submit-only token (intake's role) → 403 forbidden, the tool never runs

TESTS (tests/tools/test_caller.py): a Tools.Invoke token passes; intake's role, no header and a garbled header
      get 403 `forbidden` as a valid ToolError (not retryable); the check is on when TOOLS_REQUIRE_ROLE is
      absent and off only when it is "false".
Exercise content: fictional data.
"""
from __future__ import annotations

from collections.abc import Mapping

from src.common.caller import allowed
from src.tools.contracts import ToolError

REQUIRED_ROLE = "Tools.Invoke"
FLAG = "TOOLS_REQUIRE_ROLE"


def check(headers: Mapping[str, str], enforce: bool | None = None) -> tuple[int, str] | None:
    """None if the caller may use the tools; otherwise (403, ToolError JSON)."""
    if allowed(headers, REQUIRED_ROLE, FLAG, enforce):
        return None
    err = ToolError(code="forbidden", retryable=False,
                    message=f"Your sign-in doesn't carry the {REQUIRED_ROLE} role. Ask the platform team.")
    return 403, err.model_dump_json()
