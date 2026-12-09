"""Create the drop folder's SharePoint columns and the two `_drop` folders (Part B, B6; D-063).

WHAT: on the `Applications` library, creates the columns an intake officer fills in for a dropped pack:
        Permit type (choice PT-1 / PT-2), Applicant ID, Site ID, Ready (yes/no), Intake status (written by intake)
        on the folder, and Document type (choice "C1 Application form" … "P2-2 Hydrogeological survey report")
        on each file. Then creates `air_industrial/_drop` and `groundwater/_drop`.
      Links the five folder columns to the library's **Folder** content type and only Document type to the
      **Document** (file) content type: SharePoint's Properties pane shows only the columns linked to the item's
      content type. Found in the B6 live test (2026-12-09): new library columns are linked to Document only, so
      a folder's Properties showed just "Name".
      `status` only reads (columns, links and folders present?); `create` adds what's missing. Safe to re-run.
WHY:  officers aren't assumed to be technical (D-063): choice columns prevent typos, and the codes come with
      their plain names. The `_drop` folders sit inside each department folder, so they inherit its permissions:
      only that department's group can drop there (D-033), which the timer's department guard relies on.
      Column internal names are what src/intake/drop.py reads (PermitType, ApplicantID, SiteID, Ready,
      IntakeStatus, DocumentType). Done by script, not by hand, so the library can be rebuilt (§5.2).
      Creating columns needs more than the build app's "write" on the site, so `create` runs inside the
      temporary window: infra/entra/app-ingest.sh fullcontrol-on → this → fullcontrol-off (as B3).

FLOW: GET  /sites/{Permits}/lists?$filter=displayName eq 'Applications'  → list ID
      GET  …/lists/{id}/columns                                         → which of the 6 exist
      POST …/lists/{id}/columns {"name":"PermitType","displayName":"Permit type","choice":{…}}  → 201 (each missing one)
      POST …/lists/{id}/contentTypes/{Folder}/columns {"sourceColumn@odata.bind": "…/lists/{id}/columns/{col}"}
           → 400 "Invalid request" (2026-12-09): done by hand in Library settings instead (B6 Result)
      DELETE …/lists/{id}/contentTypes/{Document}/columns/{col}   (the five folder columns)
      POST /drives/{drive}/root:/air_industrial:/children {"name":"_drop","folder":{}}             → 201

TESTS: no unit test; a one-off admin step. Evidence: the `status` listing before and after (recorded in 02),
       and B6's live test (an officer fills the columns in the SharePoint screen).
Usage: .venv/bin/python -m src.sharepoint.drop_columns status|create
Exercise content: fictional data.
"""
from __future__ import annotations

import sys

from src.common.graph_client import Graph

LIBRARY = "Applications"
DEPARTMENTS = ["air_industrial", "groundwater"]
DOC_CHOICES = ["C1 Application form", "C2 Site plan", "C3 Trade licence", "C4 Evidence of land ownership",
               "P1-1 Emissions and waste summary", "P2-1 Well design statement", "P2-2 Hydrogeological survey report"]
COLUMNS = [
    {"name": "PermitType", "displayName": "Permit type", "description": "PT-1 air/industrial NOC, PT-2 groundwater well",
     "choice": {"choices": ["PT-1", "PT-2"], "displayAs": "dropDownMenu", "allowTextEntry": False}},
    {"name": "ApplicantID", "displayName": "Applicant ID", "description": "e.g. APP-0233", "text": {"maxLength": 20}},
    {"name": "SiteID", "displayName": "Site ID", "description": "e.g. SITE-0292", "text": {"maxLength": 20}},
    {"name": "Ready", "displayName": "Ready", "description": "Set to Yes when the pack is complete",
     "boolean": {}, "defaultValue": {"value": "0"}},
    {"name": "IntakeStatus", "displayName": "Intake status", "description": "Written by intake: case number or reason",
     "text": {"maxLength": 255}},
    {"name": "DocumentType", "displayName": "Document type", "description": "What each file is",
     "choice": {"choices": DOC_CHOICES, "displayAs": "dropDownMenu", "allowTextEntry": False}},
]


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "status"
    if mode not in ("status", "create"):
        raise SystemExit("usage: status|create")
    g = Graph(["Sites.FullControl.All"] if mode == "create" else ["Sites.Selected"])
    site = g.site_id()
    lists = g.request("GET", f"/sites/{site}/lists", params={"$filter": f"displayName eq '{LIBRARY}'"})["value"]
    if len(lists) != 1:
        raise SystemExit(f"STOP: expected one list named {LIBRARY}, found {len(lists)}")
    lst = lists[0]["id"]
    have = {c["name"] for c in g.request("GET", f"/sites/{site}/lists/{lst}/columns")["value"]}
    drive = g.request("GET", f"/sites/{site}/lists/{lst}/drive", params={"$select": "id"})["id"]
    for col in COLUMNS:
        if col["name"] in have:
            print(f"column {col['displayName']}: present")
        elif mode == "create":
            g.request("POST", f"/sites/{site}/lists/{lst}/columns", json=col)
            print(f"column {col['displayName']}: created")
        else:
            print(f"column {col['displayName']}: missing")
    cols = {c["name"]: c["id"] for c in g.request("GET", f"/sites/{site}/lists/{lst}/columns")["value"]}
    folder_cols = [c["name"] for c in COLUMNS if c["name"] != "DocumentType"]
    want = {"Folder": set(folder_cols), "Document": {"DocumentType"}}
    for ct in g.request("GET", f"/sites/{site}/lists/{lst}/contentTypes")["value"]:
        if ct["name"] not in want:
            continue
        base = f"/sites/{site}/lists/{lst}/contentTypes/{ct['id']}/columns"
        linked = {c["name"] for c in g.request("GET", base)["value"]}
        ours = {c["name"] for c in COLUMNS}
        add = sorted(want[ct["name"]] - linked)
        drop = sorted((linked & ours) - want[ct["name"]])
        print(f"content type {ct['name']}: linked {sorted(linked & ours)}; to add {add}; to remove {drop}")
        if mode == "create":
            for name in add:
                try:
                    g.request("POST", base, json={"sourceColumn@odata.bind":
                              f"https://graph.microsoft.com/v1.0/sites/{site}/lists/{lst}/columns/{cols[name]}"})
                    print(f"  linked {name} to {ct['name']}")
                except RuntimeError as e:
                    # 2026-12-09: Graph answered 400 "Invalid request" for linking a LIST column to the list's Folder
                    # content type. Done by hand instead (README: Library settings → Folder → add list columns).
                    print(f"  could NOT link {name} to {ct['name']} ({str(e)[-80:]}); link it by hand, see "
                          "src/sharepoint/README or the B6 Result in the Part B handoff")
                    break
            for name in drop:
                g.request("DELETE", f"{base}/{cols[name]}")
                print(f"  unlinked {name} from {ct['name']}")
    for dept in DEPARTMENTS:
        kids = g.request("GET", f"/drives/{drive}/root:/{dept}:/children", params={"$select": "name,folder"})["value"]
        if any(k["name"] == "_drop" and "folder" in k for k in kids):
            print(f"folder {dept}/_drop: present")
        elif mode == "create":
            g.request("POST", f"/drives/{drive}/root:/{dept}:/children",
                      json={"name": "_drop", "folder": {}, "@microsoft.graph.conflictBehavior": "fail"})
            print(f"folder {dept}/_drop: created")
        else:
            print(f"folder {dept}/_drop: missing")


if __name__ == "__main__":
    main()
