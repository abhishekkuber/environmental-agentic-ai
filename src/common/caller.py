"""Does the caller hold the API's app role? The shared role check behind the platform's sign-in (D-062, D-054).

WHAT: reads the header the Function App's built-in authentication ("Easy Auth") adds to every request it lets
      through, `X-MS-CLIENT-PRINCIPAL`: base64 JSON with the caller's token claims. `allowed(headers, role, flag)`
      says whether one of the `roles` claims is the role this API's app registration defines
      (`Submission.Submit` for intake, `Tools.Invoke` for the tools).
      Each API wraps it in its own `caller.check`, which answers 403 `forbidden` in its own error shape
      (src/intake/caller.py, src/tools/caller.py).
WHY:  the app registration is each API's guest list: Entra issues a token for the API only to accounts and
      identities assigned its role ("assignment required"). Easy Auth then checks the token is valid and names
      this API, but not which role it carries. This check keeps the API closed if "assignment required" is ever
      switched off by mistake (defence in depth; §2.4 principle 3, §3.11). The platform removes any
      `X-MS-CLIENT-PRINCIPAL` a caller sends itself, so the header can't be forged.
      On the laptop (`func start`) there is no Easy Auth and no header, so a per-API setting set to "false"
      (INTAKE_REQUIRE_ROLE, TOOLS_REQUIRE_ROLE) turns the check off there. In Azure the setting is absent, so the
      check is on: secure by default.
      This is about INBOUND calls only (who may call our API). Who our code is when it calls other services is
      its managed identity, which this file never sees.

TESTS (tests/intake/test_intake.py "caller" tests, tests/tools/test_caller.py): a token with the role passes;
      a token with another role, a missing header and a garbled header are refused; the role is found under
      either claim name Entra uses ("roles" or the long schemas.microsoft.com URI); the check is on when the
      setting is absent and off only when it is "false"; one API's role doesn't open the other API.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json
import os
from collections.abc import Mapping

HEADER = "x-ms-client-principal"
ROLE_CLAIMS = {"roles", "http://schemas.microsoft.com/ws/2008/06/identity/claims/role"}


def roles(principal_b64: str | None) -> set[str]:
    """The role claims in Easy Auth's header; empty if there's no header or it can't be read."""
    if not principal_b64:
        return set()
    try:
        data = json.loads(base64.b64decode(principal_b64 + "=" * (-len(principal_b64) % 4)))
        types = ROLE_CLAIMS | {data.get("role_typ") or "roles"}
        return {c["val"] for c in data.get("claims", []) if c.get("typ") in types and isinstance(c.get("val"), str)}
    except (ValueError, TypeError, AttributeError, KeyError):
        return set()


def enforced(flag: str) -> bool:
    """On unless the environment setting `flag` is "false" (laptop only)."""
    return os.environ.get(flag, "true").lower() != "false"


def allowed(headers: Mapping[str, str], role: str, flag: str, enforce: bool | None = None) -> bool:
    """True if the check is off, or the caller's token carries `role`. Header names are case-insensitive."""
    if not (enforced(flag) if enforce is None else enforce):
        return True
    value = next((v for k, v in headers.items() if k.lower() == HEADER), None)
    return role in roles(value)
