"""Grant the build-script app `write` on the Permits site only (D-048; handoff 2026-12-03, step G3).

WHAT: looks up the Permits site, lists the apps already granted on it, adds
      `app-permits-ingest-dev` with role `write` if missing, then lists again as evidence.
WHY:  delegated Sites.Selected reaches no site until a site is granted to the app. Naming one site
      keeps the app to Permits only (least privilege, brief §2.4 principle 3; §3.10).
      Microsoft allows this call only with Sites.FullControl.All, made by a SharePoint
      Administrator (or higher) who is a member of the site (Learn, "Create permission"). So run:
        infra/entra/app-ingest.sh fullcontrol-on   ->  this script  ->  infra/entra/app-ingest.sh fullcontrol-off
Safe to re-run: it adds nothing if the grant exists. Exercise content: fictional data.

Usage: .venv/bin/python -m src.sharepoint.grant_site   (opens your browser to sign in, D-050)
"""
from __future__ import annotations

from src.common.graph_client import Graph, config


def app_grants(g: Graph, site: str) -> list[dict]:
    """Apps granted on the site: name, client ID, roles."""
    out = []
    for p in g.request("GET", f"/sites/{site}/permissions").get("value", []):
        perm = g.request("GET", f"/sites/{site}/permissions/{p['id']}")  # roles are only on the item
        for ident in perm.get("grantedToIdentitiesV2") or perm.get("grantedToIdentities") or []:
            app = ident.get("application") or {}
            out.append({"app": app.get("displayName"), "clientId": app.get("id"), "roles": perm.get("roles")})
    return out


def main() -> None:
    cfg = config()
    g = Graph(["Sites.FullControl.All"])
    site = g.site_id()
    print(f"site {cfg['siteHost']}{cfg['sitePath']}  id={site.split(',')[1]}")

    before = app_grants(g, site)
    print("apps granted before:", before or "none")
    if any(a["clientId"] == cfg["clientId"] and "write" in (a["roles"] or []) for a in before):
        print("grant already exists; nothing to do")
    else:
        body = {"roles": ["write"],
                "grantedToIdentities": [{"application": {"id": cfg["clientId"], "displayName": cfg["appName"]}}]}
        g.request("POST", f"/sites/{site}/permissions", json=body)
        print(f"granted: {cfg['appName']} -> write on {cfg['sitePath']}")

    print("apps granted after:", app_grants(g, site))


if __name__ == "__main__":
    main()
