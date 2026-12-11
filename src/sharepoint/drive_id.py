"""Print the Graph drive ID of a library on the Permits site, for app settings (Part B, B4).

WHAT: looks up a library (default `Applications`) by name and prints `export APPLICATIONS_DRIVE_ID=<id>` and
      `export APPLICATIONS_WEB_URL=<the library's web address>` (Part E E5: generate_pack builds the links to a
      rule PDF in `Rules` and an evidence file in `Applications` from these, and saves to `Drafts`, reads `Templates`).
      `infra/env.sh` runs it, so `main.bicepparam` can pass the ID to `func-intake` as an app setting.
WHY:  the intake API writes files to `/drives/<id>/root:/<department>/<case ID>/<file>` and `extract_document`
      reads the same path (D-058, D-064). The ID is fixed for the library's life, but it's tenant-specific, so
      it's looked up live instead of written into the repo (§5.2 rebuildable elsewhere). An ID, not a secret.
      Read-only: uses the build app's cached sign-in (`Sites.Selected`, write on Permits; D-048, D-050).

FLOW: GET /sites/{Permits}/drives?$select=id,name,webUrl → the one named "Applications"
      → export APPLICATIONS_DRIVE_ID=b!FO5Fq7_V…Np7-     (real value, 2026-12-09)
        export APPLICATIONS_WEB_URL=https://<tenant>.sharepoint.com/sites/Permits/<library path>

TESTS: no automated test; a one-line lookup. Checked live 2026-12-09 (6 libraries listed; Applications found).
Usage: .venv/bin/python -m src.sharepoint.drive_id [LibraryName]
Exercise content: fictional data.
"""
from __future__ import annotations

import sys

from src.common.graph_client import Graph


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "Applications"
    g = Graph(["Sites.Selected"])
    drives = g.request("GET", f"/sites/{g.site_id()}/drives", params={"$select": "id,name,webUrl"})["value"]
    match = [d for d in drives if d["name"] == name]
    if len(match) != 1:
        raise SystemExit(f"STOP: expected one library named {name}, found {len(match)}")
    print(f"export {name.upper()}_DRIVE_ID={match[0]['id']}")
    print(f"export {name.upper()}_WEB_URL={match[0]['webUrl']}")


if __name__ == "__main__":
    main()
