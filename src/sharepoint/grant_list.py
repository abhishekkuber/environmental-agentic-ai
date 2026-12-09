"""Grant a managed identity access to ONE SharePoint library: the `Applications` list (Part B, B3c; D-064, D-058).

WHAT: looks up the Permits site and its `Applications` library, lists the apps already granted on it, adds each
      requested grant that is missing, then lists again as evidence. Default grants:
        id-func-intake-dev → write   (intake stores the packs, D-064)
        id-func-tools-dev  → read    (extract_document reads them, D-058; done now to need one escalation, D-059 update)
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

TESTS: no unit test; a one-off admin step. Its evidence is the before/after listing (recorded in 07); the decoder was
       checked offline on the real intake permission ID (→ dc76bcd2-…, 2026-12-09),
       and the live checks in B5 (intake can write) and A6 (tools can read).
Exercise content: fictional data.

Usage: .venv/bin/python -m src.sharepoint.grant_list            (opens your browser to sign in, D-050)
"""
from __future__ import annotations

import base64
import re
import subprocess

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


def main() -> None:
    cfg = config()
    g = Graph(["Sites.FullControl.All"])      # works only inside the fullcontrol-on window
    site = g.site_id()
    lists = g.request("GET", f"/sites/{site}/lists", params={"$filter": f"displayName eq '{LIBRARY}'"})["value"]
    if len(lists) != 1:
        raise SystemExit(f"STOP: expected one list named {LIBRARY}, found {len(lists)}")
    lst = lists[0]["id"]
    print(f"site {cfg['siteHost']}{cfg['sitePath']}  list {LIBRARY} id={lst}")
    before = list_grants(g, site, lst)
    print("apps granted before:", before or "none")
    for identity, role in GRANTS:
        cid = client_id(identity)
        if any(a["clientId"] == cid and role in (a["roles"] or []) for a in before):
            print(f"{identity}: {role} already granted")
            continue
        body = {"roles": [role], "grantedToV2": {"application": {"id": cid, "displayName": identity}}}
        g.request("POST", f"/sites/{site}/lists/{lst}/permissions", json=body)
        print(f"granted: {identity} -> {role} on {LIBRARY}")
    print("apps granted after:", list_grants(g, site, lst))


if __name__ == "__main__":
    main()
