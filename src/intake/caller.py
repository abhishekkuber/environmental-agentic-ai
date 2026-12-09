"""Who is calling, and may they submit? The role check behind the platform's sign-in (Part B, B4; D-062).

WHAT: reads the header the platform's built-in authentication ("Easy Auth") adds to every request it lets
      through, `X-MS-CLIENT-PRINCIPAL`: base64 JSON with the caller's token claims. Returns 403 `forbidden`
      unless one of the `roles` claims is `Submission.Submit`.
WHY:  Easy Auth checks that the token is valid and is for this API, but not which role it carries. Entra
      already issues tokens only to assigned callers ("assignment required", B3). This check keeps the API
      closed if that switch is ever turned off by mistake (defence in depth; §2.4 principle 3, §3.11).
      The platform removes any `X-MS-CLIENT-PRINCIPAL` a caller sends itself, so the header can't be forged.
      On the laptop (`func start`) there is no Easy Auth and no header: INTAKE_REQUIRE_ROLE=false turns the
      check off there. In Azure the setting is absent, so the check is on: secure by default.

FLOW (real example, the admin's token from B3a):
      header X-MS-CLIENT-PRINCIPAL = base64 of
        {"auth_typ":"aad","name_typ":"…/name","role_typ":"roles",
         "claims":[{"typ":"aud","val":"2b2b24ec-…"},{"typ":"roles","val":"Submission.Submit"}, …]}
      → roles {"Submission.Submit"} → allowed (None)
      no header (Easy Auth off)           → 403 forbidden
      token without the role              → 403 forbidden

TESTS (tests/intake/test_intake.py, "caller" tests): the admin's claims pass; a token without the role,
      a missing header and a garbled header are refused with 403 `forbidden`; the role is found under
      either claim name Entra uses ("roles" or the long schemas.microsoft.com URI); with the check switched off
      (laptop) a request without a header goes through.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json
import os
from collections.abc import Mapping

from src.intake.contracts import IntakeError

REQUIRED_ROLE = "Submission.Submit"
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


def check(headers: Mapping[str, str], enforce: bool | None = None) -> tuple[int, str] | None:
    """None if the caller may submit; otherwise (403, error JSON). Header names are case-insensitive."""
    if enforce is None:
        enforce = os.environ.get("INTAKE_REQUIRE_ROLE", "true").lower() != "false"
    if not enforce:
        return None
    value = next((v for k, v in headers.items() if k.lower() == HEADER), None)
    if REQUIRED_ROLE in roles(value):
        return None
    err = IntakeError(code="forbidden", retryable=False,
                      message=f"Your sign-in doesn't carry the {REQUIRED_ROLE} role. Ask the platform team.")
    return 403, err.model_dump_json()
