"""Grant a managed identity access to ONE SharePoint library (Part B, B3c; Part E, E4; D-064, D-058, D-105).

WHAT: looks up the Permits site and the named library, lists the apps already granted on it, adds each
      requested grant that is missing, then lists again as evidence. Grants made so far:
        Applications: id-func-intake-dev → write   (intake stores the packs, D-064)          [default, 2026-12-09]
                      id-func-tools-dev  → read    (extract_document reads them, D-058)        [default, 2026-12-09]
        Drafts:       id-func-tools-dev  → write   (generate_pack saves drafts, D-105)         [Part E, E4]
        Templates:    id-func-tools-dev  → read    (generate_pack reads the Word templates, E0) [Part E, E4]
WHY:  Lists.SelectedOperations.Selected (B3b) opens nothing until a list is named; naming `Applications` keeps both
      identities out of Rules, Templates, Drafts and Archive (§2.4 principle 3; BR-1.7 rules only for the policy owner).
      Granting on a list "breaks inheritance": the library keeps its own copy of permissions from then on (B0).
      Microsoft allows this call only with Sites.ReadWrite.All or higher, so run it inside the temporary window:
        infra/entra/app-ingest.sh fullcontrol-on  ->  this script  ->  infra/entra/app-ingest.sh fullcontrol-off
Safe to re-run: it adds nothing that already exists.

FLOW: GET /sites/{Permits}/lists?$filter=displayName eq 'Applications'   → list ID
      GET  …/lists/{id}/permissions                                       → before (client IDs decoded from the permission IDs)
      POST …/lists/{id}/permissions {"roles":["write"],"grantedToV2":{"application":{"id":"<MI client ID>",
                                     "displayName":"id-func-intake-dev"}}}  → 201
      GET  …/lists/{id}/permissions                                       → after

TESTS: tests/test_sharepoint_admin.py checks the argument parsing (defaults, refused roles and identities). The
       grant itself is a one-off admin step. Its evidence is the before/after listing (recorded in 07); the decoder was
       checked offline on the real intake permission ID (→ dc76bcd2-…, 2026-12-09),
       and the live checks in B5 (intake can write) and A6 (tools can read).
Exercise content: fictional data.

Usage: .venv/bin/python -m src.sharepoint.grant_list            (Applications defaults; opens your browser, D-050)
       .venv/bin/python -m src.sharepoint.grant_list Drafts id-func-tools-dev:write
       .venv/bin/python -m src.sharepoint.grant_list Templates id-func-tools-dev:read
"""
from __future__ import annotations

import base64
import re
import subprocess
import sys

from src.common.graph_client import Graph, config

RG = "rg-permits-dev"
LIBRARY = "Applications"
GRANTS = [("id-func-intake-dev", "write"), ("id-func-tools-dev", "read")]


def client_id(identity: str) -> str:
    """A managed identity's client (application) ID: the ID SharePoint grants are made to."""
    return subprocess.run(["az", "identity", "show", "-g", RG, "-n", identity, "--query", "clientId", "-o", "tsv"],
                          check=True, capture_output=True, text=True).stdout.strip()


def list_grants(g: Graph, site: str, lst: str) -> list[dict]:
    """App grants on the list. Found on 2026-12-09: the list answer doesn't carry `grantedToIdentitiesV2` for app
    grants (Learn's example does); the app's client ID is inside the permission ID, a base64 SharePoint claim
    "i:0i.t|ms.sp.ext|<client ID>@<tenant>". Group and user entries (copied when inheritance broke) are skipped."""
    out = []
    for p in g.request("GET", f"/sites/{site}/lists/{lst}/permissions").get("value", []):
        try:
            claim = base64.b64decode(p["id"] + "=" * (-len(p["id"]) % 4)).decode("utf-8", "replace")
        except (ValueError, KeyError):
            continue
        m = re.search(r"ms\.sp\.ext\|([0-9a-f-]{36})@", claim)
        if m:
            out.append({"clientId": m.group(1), "roles": p.get("roles")})
    return out


def parse(argv: list[str]) -> tuple[str, list[tuple[str, str]]]:
    """[library [identity:role ...]] → (library, grants). Only read or write, only our managed identities."""
    if not argv:
        return LIBRARY, GRANTS
    grants = []
    for a in argv[1:]:
        ident, _, role = a.partition(":")
        if role not in ("read", "write") or not re.fullmatch(r"id-func-[a-z]+-dev", ident):
            raise SystemExit(f"STOP: grant must be id-func-<app>-dev:read|write, got {a!r}")
        grants.append((ident, role))
    if not grants:
        raise SystemExit("STOP: name at least one grant, e.g. id-func-tools-dev:write")
    return argv[0], grants


def main() -> None:
    library, grants = parse(sys.argv[1:])
    cfg = config()
    g = Graph(["Sites.FullControl.All"])      # works only inside the fullcontrol-on window
    site = g.site_id()
    lists = g.request("GET", f"/sites/{site}/lists", params={"$filter": f"displayName eq '{library}'"})["value"]
    if len(lists) != 1:
        raise SystemExit(f"STOP: expected one list named {library}, found {len(lists)}")
    lst = lists[0]["id"]
    print(f"site {cfg['siteHost']}{cfg['sitePath']}  list {library} id={lst}")
    before = list_grants(g, site, lst)
    print("apps granted before:", before or "none")
    for identity, role in grants:
        cid = client_id(identity)
        if any(a["clientId"] == cid and role in (a["roles"] or []) for a in before):
            print(f"{identity}: {role} already granted")
            continue
        body = {"roles": [role], "grantedToV2": {"application": {"id": cid, "displayName": identity}}}
        g.request("POST", f"/sites/{site}/lists/{lst}/permissions", json=body)
        print(f"granted: {identity} -> {role} on {library}")
    print("apps granted after:", list_grants(g, site, lst))


if __name__ == "__main__":
    main()
