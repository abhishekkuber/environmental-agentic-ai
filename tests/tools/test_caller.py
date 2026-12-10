"""The tools API's role check (D1b, src/tools/caller.py and src/common/caller.py).

TESTS: a Tools.Invoke token passes; intake's role, no header and a garbled header are refused with 403 and a
valid, non-retryable ToolError; on by default, off only with TOOLS_REQUIRE_ROLE=false; a Tools.Invoke token
doesn't open intake either (each API's role opens only that API).
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json

import pytest

from src.intake import caller as intake_caller
from src.tools import caller
from src.tools.contracts import ToolError


def _principal(claims, role_typ="roles"):
    raw = json.dumps({"auth_typ": "aad", "name_typ": "name", "role_typ": role_typ, "claims": claims})
    return base64.b64encode(raw.encode()).decode().rstrip("=")


AGENT = [{"typ": "aud", "val": "api://tools-test"}, {"typ": "roles", "val": "Tools.Invoke"}]


def test_tools_role_passes():
    assert caller.check({"X-MS-CLIENT-PRINCIPAL": _principal(AGENT)}, enforce=True) is None


@pytest.mark.parametrize("headers", [
    {"X-MS-CLIENT-PRINCIPAL": _principal([{"typ": "roles", "val": "Submission.Submit"}])},  # intake's role
    {},                                                                                      # no header
    {"X-MS-CLIENT-PRINCIPAL": "%%%"},                                                       # garbled
])
def test_without_the_role_is_refused(headers):
    status, body = caller.check(headers, enforce=True)
    assert status == 403
    err = ToolError.model_validate_json(body)
    assert err.code == "forbidden" and err.retryable is False


def test_on_by_default_off_only_when_switched_off(monkeypatch):
    monkeypatch.delenv("TOOLS_REQUIRE_ROLE", raising=False)
    assert caller.check({}) is not None
    monkeypatch.setenv("TOOLS_REQUIRE_ROLE", "false")
    assert caller.check({}) is None
    monkeypatch.setenv("INTAKE_REQUIRE_ROLE", "false")      # intake's switch doesn't turn the tools' check off
    monkeypatch.setenv("TOOLS_REQUIRE_ROLE", "true")
    assert caller.check({}) is not None


def test_tools_role_does_not_open_intake():
    assert intake_caller.check({"X-MS-CLIENT-PRINCIPAL": _principal(AGENT)}, enforce=True)[0] == 403
