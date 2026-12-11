"""Create the department folders in the `Drafts` library (Part E, E4; D-105).

WHAT: makes `Drafts/air_industrial` and `Drafts/groundwater` if missing (`status` only reads). Then the admin gives
      each folder its department group in SharePoint (break inheritance, keep only grp-dept-air or
      grp-dept-groundwater with Edit), as was done for `Applications` on 2026-11-30.
WHY:  generate_pack saves to `Drafts/<department>/<case_id>/` (D-105). Graph would create the folders on the first
      draft, but then they'd inherit the library's permissions; created now, each gets its department group first, so
      a groundwater officer never sees an air draft (§3.3 department isolation, A7).
      Uses the build app's sign-in (`Sites.Selected`, write on the Permits site; D-048, D-050): no extra permission.

FLOW: GET  /sites/{Permits}/drives → the "Drafts" drive
      GET  /drives/{d}/root/children                                            → which folders exist
      POST /drives/{d}/root/children {"name":"air_industrial","folder":{},"@microsoft.graph.conflictBehavior":"fail"} → 201

TESTS: no automated test; a one-off admin step. Its evidence is the `status` listing (recorded in 02).
Usage: .venv/bin/python -m src.sharepoint.drafts_folders status|create
Exercise content: fictional data.
"""
from __future__ import annotations

import sys

from src.common.graph_client import Graph

LIBRARY = "Drafts"
DEPARTMENTS = ("air_industrial", "groundwater")      # the case's department, as in Applications (D-033)


def main() -> None:
    mode = (sys.argv[1:] or ["status"])[0]
    if mode not in ("status", "create"):
        raise SystemExit("usage: drafts_folders status|create")
    g = Graph(["Sites.Selected"])
    drives = [d["id"] for d in g.request("GET", f"/sites/{g.site_id()}/drives", params={"$select": "id,name"})["value"]
              if d["name"] == LIBRARY]
    if len(drives) != 1:
        raise SystemExit(f"STOP: expected one library named {LIBRARY}, found {len(drives)}")
    drive = drives[0]
    have = {k["name"] for k in g.request("GET", f"/drives/{drive}/root/children",
                                         params={"$select": "name,folder"})["value"] if "folder" in k}
    for dept in DEPARTMENTS:
        if dept in have:
            print(f"{LIBRARY}/{dept}: present")
        elif mode == "create":
            g.request("POST", f"/drives/{drive}/root/children",
                      json={"name": dept, "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
            print(f"{LIBRARY}/{dept}: created")
        else:
            print(f"{LIBRARY}/{dept}: missing")
    others = sorted(have - set(DEPARTMENTS))
    print("other folders:", others or "none")


if __name__ == "__main__":
    main()
