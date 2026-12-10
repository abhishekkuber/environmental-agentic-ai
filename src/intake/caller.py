"""Who is calling, and may they submit? The intake API's role check behind the platform's sign-in (Part B, B4; D-062).

WHAT: `check(headers)` returns None if the caller's token carries `Submission.Submit`, the app role defined on
      the intake API's app registration (`app-permits-intake-api-dev`, its guest list), otherwise 403 `forbidden`
      in the intake error shape. The header reading is shared with the tools API: src/common/caller.py.
WHY:  defence in depth behind "assignment required" (§2.4 principle 3, §3.11); see src/common/caller.py.
      On the laptop INTAKE_REQUIRE_ROLE=false turns the check off; in Azure the setting is absent, so it's on.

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
      (laptop) a request without a header goes through. That a Tools.Invoke token doesn't open intake is in
      tests/tools/test_caller.py.
Exercise content: fictional data.
"""
from __future__ import annotations

from collections.abc import Mapping

from src.common.caller import allowed, roles  # noqa: F401  (roles re-exported for older callers)
from src.intake.contracts import IntakeError

REQUIRED_ROLE = "Submission.Submit"
FLAG = "INTAKE_REQUIRE_ROLE"


def check(headers: Mapping[str, str], enforce: bool | None = None) -> tuple[int, str] | None:
    """None if the caller may submit; otherwise (403, error JSON)."""
    if allowed(headers, REQUIRED_ROLE, FLAG, enforce):
        return None
    err = IntakeError(code="forbidden", retryable=False,
                      message=f"Your sign-in doesn't carry the {REQUIRED_ROLE} role. Ask the platform team.")
    return 403, err.model_dump_json()
