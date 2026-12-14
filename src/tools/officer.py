"""Who is the officer calling the copilot tools, and which departments are theirs? (Part G step G1; D-122, D-123)

WHAT: `officer(headers)` reads the header the Function App's built-in authentication ("Easy Auth") adds to every
      request it lets through, `X-MS-CLIENT-PRINCIPAL` (base64 JSON with the caller's token claims), and returns an
      `Officer`: sign-in name, departments, and whether the token carries the app role `Review.Act`. It raises a
      ToolFailure `forbidden` (403) when there is no signed-in person, no sign-in name, or (in Azure) no `Review.Act`.
      `Officer.require(department)` raises `not_your_department` (403) unless the case's department is one of theirs.
      Departments come from two more app roles on the tools API's app registration (`app-permits-tools-api-dev`):
      `Dept.AirIndustrial` → air_industrial, `Dept.Groundwater` → groundwater (D-123 update), assigned to the groups
      grp-dept-air and grp-dept-groundwater, so a joiner or leaver changes only in Entra.
WHY:  the copilot's connector signs in AS THE OFFICER (D-122), so the token that reaches func-tools is theirs. The tools
      then refuse a case from another department (A7, §3.11 department-based access) and name the officer in the
      ledger. `Review.Act` is a separate role from the agents' `Tools.Invoke`, and can be held by users only: an agent
      can't submit a review and an officer can't call the agents' tools (least privilege, §2.4 principle 3).
      Role names, not group IDs: the token's `groups` claim carries object IDs, which would have to be configured on
      the Function App; role names need no configuration.
      On the laptop (no Easy Auth) TOOLS_REQUIRE_ROLE=false skips the `Review.Act` check only; the department check
      always runs, so a call with no officer in the header is refused there too.
FLOW (example, A7 in G6): reviewer.gw signs in to the copilot's connection → Entra issues a token for the tools API with
      roles ["Review.Act", "Dept.Groundwater"] (from the groups) → Easy Auth checks it and adds the header →
      officer() → Officer(upn reviewer.gw@…, departments {groundwater}, review=True) → the tool looks up UC1-PT1-000013:
      department air_industrial → require() raises not_your_department → the tool logs access_denied and answers 403.
TESTS (tests/tools/test_copilot.py "officer" tests): a reviewer token gives the sign-in name and department; both claim
      spellings Entra uses (short and long URI) are read; no header, a garbled header, or no sign-in name → forbidden;
      no Review.Act → forbidden in Azure mode and allowed on the laptop; an app token with Review.Act but no sign-in
      name → forbidden; require() refuses another department and accepts one's own.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass

from src.common.caller import HEADER, ROLE_CLAIMS, enforced
from src.tools.contracts import ToolFailure

REVIEW_ROLE = "Review.Act"
FLAG = "TOOLS_REQUIRE_ROLE"
DEPARTMENT_ROLES = {"Dept.AirIndustrial": "air_industrial", "Dept.Groundwater": "groundwater"}
# Sign-in name claims, in order of preference: v2 tokens carry preferred_username, v1 tokens upn.
NAME_CLAIMS = ("preferred_username", "upn", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/upn")


@dataclass(frozen=True)
class Officer:
    upn: str
    departments: frozenset[str]
    review: bool                      # holds Review.Act

    def require(self, department: str) -> None:
        if department not in self.departments:
            raise ToolFailure("not_your_department",
                              "This case belongs to another department, so you can't open it. The attempt has been recorded.")


def _claims(headers: Mapping[str, str]) -> list[dict] | None:
    value = next((v for k, v in headers.items() if k.lower() == HEADER), None)
    if not value:
        return None
    try:
        data = json.loads(base64.b64decode(value + "=" * (-len(value) % 4)))
        claims = data.get("claims", [])
        return [c for c in claims if isinstance(c, dict)] if isinstance(claims, list) else None
    except (ValueError, TypeError, AttributeError):
        return None


def officer(headers: Mapping[str, str], enforce: bool | None = None) -> Officer:
    """The signed-in officer, or ToolFailure forbidden."""
    claims = _claims(headers)
    if claims is None:
        raise ToolFailure.forbidden("Sign in as an officer to use the copilot tools.")
    roles = {c.get("val") for c in claims if c.get("typ") in ROLE_CLAIMS}
    upn = next((c.get("val") for name in NAME_CLAIMS for c in claims if c.get("typ") == name and c.get("val")), None)
    if not upn or "@" not in str(upn):
        raise ToolFailure.forbidden("The copilot tools need a signed-in person, not an application.")
    review = REVIEW_ROLE in roles
    if not review and (enforced(FLAG) if enforce is None else enforce):
        raise ToolFailure.forbidden(f"Your sign-in doesn't carry the {REVIEW_ROLE} role. Ask the platform team.")
    return Officer(upn=str(upn).lower(), review=review,
                   departments=frozenset(d for r, d in DEPARTMENT_ROLES.items() if r in roles))
