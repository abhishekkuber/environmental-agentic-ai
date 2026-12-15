"""Tests for powerplatform/solution.py (Part F step F6): placeholders in the exported solution.

Offline. Fake values stand in for the tenant's; the last test scans the committed powerplatform/PermitsUC1/.
Exercise content: fictional data.
"""
from pathlib import Path

import pytest

from powerplatform.solution import DEST, KEYS, leftovers, restore, sanitize, text_files

FAKE = {"TENANT_NAME": "ContosoTest9", "ADMIN_USER": "Admin.Person", "SQL_SERVER": "sql-permits-dev-abc123xyz.database.windows.net",
        "GROUP_DEPT_AIR": "11111111-2222-3333-4444-555555555555", "SITE_IDS": "aaaaaaaa-0000-0000-0000-000000000001,"
        "bbbbbbbb-0000-0000-0000-000000000002", "DRIVE_DRAFTS": "b!AbCdEfGhIjKlMnOpQrStUvWxYz012345"}
SAMPLE = ('{"to": "applicant.inbox@ContosoTest9.onmicrosoft.com", "recipient": "Admin.Person@contosotest9.onmicrosoft.com",'
          ' "dataset": "https://contosotest9.sharepoint.com/sites/Permits", "server": "sql-permits-dev-abc123xyz.database.windows.net",'
          ' "id": "11111111-2222-3333-4444-555555555555", "source": "sites/contosotest9.sharepoint.com,aaaaaaaa-0000-0000-0000-000000000001,'
          'bbbbbbbb-0000-0000-0000-000000000002", "drive": "b!AbCdEfGhIjKlMnOpQrStUvWxYz012345"}')


def test_sanitize_replaces_every_value_in_any_case():
    clean = sanitize(SAMPLE, FAKE)
    assert "contosotest9" not in clean.lower() and "Admin.Person" not in clean and "b!" not in clean
    assert "applicant.inbox@{{TENANT_NAME}}.onmicrosoft.com" in clean
    assert "{{ADMIN_USER}}@{{TENANT_NAME}}.onmicrosoft.com" in clean
    assert "https://{{TENANT_NAME}}.sharepoint.com/sites/Permits" in clean
    assert leftovers(clean, FAKE) == []


def test_restore_gives_a_working_file_back():
    back = restore(sanitize(SAMPLE, FAKE), FAKE)
    assert back.lower() == SAMPLE.lower()          # host names and sign-in names don't depend on letter case


def test_leftovers_reports_known_values_and_shapes():
    assert "GROUP_DEPT_AIR" in leftovers('{"id": "11111111-2222-3333-4444-555555555555"}', FAKE)
    found = leftovers('"x@other.onmicrosoft.com" "b!ZZZZZZZZZZZZZZZZZZZZZZZZ" '
                      '"https://other.sharepoint.com" "sql-permits-dev-zzzzzzzz.database.windows.net"', {})
    assert set(found) == {"sign-in domain", "Graph drive ID", "SharePoint host", "Azure SQL server"}


def test_placeholder_keys_are_the_documented_ones():
    assert KEYS[:3] == ["TENANT_NAME", "ADMIN_USER", "SQL_SERVER"] and len(KEYS) == 15
    assert KEYS[-4:] == ["TENANT_ID", "CONNECTOR_APP_ID", "TOOLS_API_APP_ID", "TOOLS_FUNCTION_APP"]


def test_connector_values_are_replaced():
    vals = {"TENANT_ID": "99999999-8888-7777-6666-555555555555", "CONNECTOR_APP_ID": "12345678-aaaa-bbbb-cccc-1234567890ab",
            "TOOLS_API_APP_ID": "87654321-dddd-eeee-ffff-ba0987654321", "TOOLS_FUNCTION_APP": "func-tools-permits-dev-xyz123"}
    text = ('{"TenantId": "99999999-8888-7777-6666-555555555555", "clientId": "12345678-aaaa-bbbb-cccc-1234567890ab",'
            ' "scopes": ["api://87654321-dddd-eeee-ffff-ba0987654321/user_impersonation"],'
            ' "host": "func-tools-permits-dev-xyz123.azurewebsites.net"}')
    clean = sanitize(text, vals)
    assert "api://{{TOOLS_API_APP_ID}}/user_impersonation" in clean and "{{TOOLS_FUNCTION_APP}}.azurewebsites.net" in clean
    assert "{{TENANT_ID}}" in clean and "{{CONNECTOR_APP_ID}}" in clean
    assert leftovers(clean, vals) == [] and restore(clean, vals) == text


def test_committed_export_has_no_tenant_values():
    if not DEST.exists():
        pytest.skip("powerplatform/PermitsUC1/ not exported yet")
    env = {}
    p = Path(__file__).resolve().parents[1] / ".env"
    if p.exists():
        from dotenv import dotenv_values
        env = {k[3:]: v for k, v in dotenv_values(p).items() if k.startswith("PP_") and v}
    bad = [f"{f.relative_to(DEST)}: {x}" for f, text in text_files(DEST) for x in leftovers(text, env)]
    assert bad == []
    flows = list((DEST / "Workflows").glob("*.json"))
    assert len(flows) == 3 and all("{{" in f.read_text() for f in flows if "Sendtoapproval" not in f.name)
    assert (DEST / "bots").exists() and list((DEST / "Connectors").glob("*_connectionparameters.json"))
