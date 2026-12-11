"""Create the Part F Dataverse tables in the solution PermitsUC1 (Part F step F1; D-016, D-110).

WHAT: in the Power Platform trial environment (POWERPLATFORM_ENV_URL in .env), through the Dataverse Web API:
        publisher  `tmpermits` (prefix `tm`)          solution `PermitsUC1` (version 1.0.0.0)
        tm_permitcase      one row per case: IDs, permit type, department, run, status (choice), recommendation,
                           risk tier, approver role, work-queue reason, draft paths; alternate key on the case ID
                           (so the flow can upsert by case ID)
        tm_reviewdecision  one row per approved decision: case (lookup), run, outcome (choice), approver, time,
                           reason, letter and archive links, approval ID, escalated (yes/no)
        tm_reviewfeedback  one row per officer comment: case (lookup), run, officer, requirement, action
                           (accept / edit / reject), reason, time (FR-1.16)
      Every component is created inside the solution, so `pac solution export` (F6) carries them to the repo.
      `plan` (default) only reads and prints what's missing; `--apply` creates it; safe to re-run.
WHY:  case management lives in Dataverse (brief data table), written only by the workflow after approval (D-017,
      D-110). A script, not portal clicks, so the tables can be rebuilt and reviewed (§5.2). No secrets: the
      Azure CLI sign-in (`az login`, the admin, System Administrator in the environment) gets the token.
      No applicant names or document text go into these tables: IDs, codes, paths, the officer's UPN and reason.

FLOW: GET  /api/data/v9.2/publishers?$filter=uniquename eq 'tmpermits'          → missing → POST /publishers
      GET  /solutions?$filter=uniquename eq 'PermitsUC1'                        → missing → POST /solutions
      GET  /EntityDefinitions(LogicalName='tm_permitcase')                      → 404 → POST /EntityDefinitions
           (header MSCRM.SolutionUniqueName: PermitsUC1) with the primary name column tm_caseid
      POST /EntityDefinitions(LogicalName='tm_permitcase')/Attributes          (each missing column)
      POST /RelationshipDefinitions                                             (lookup tm_case on decision, feedback)
      POST /EntityDefinitions(LogicalName='tm_permitcase')/Keys                 (alternate key tm_caseid)
      POST /PublishAllXml

TESTS: tests/test_dataverse_tables.py checks the definitions offline (prefixes, choice values in the publisher's
       range, every table has a primary name, lookups point to tm_permitcase, no column meant for applicant text).
       The live result is read back by `plan` after `--apply` (nothing missing), recorded in 02.
Usage: python -m powerplatform.dataverse_tables [--apply]
Exercise content: fictional data.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
API = "/api/data/v9.2"
SOLUTION, SOLUTION_NAME = "PermitsUC1", "Permits UC1 (fictional regulator)"
PUBLISHER, PUBLISHER_NAME, PREFIX, OPTION_PREFIX = "tmpermits", "TM Permits (fictional)", "tm", 52714


def label(text: str) -> dict:
    return {"@odata.type": "Microsoft.Dynamics.CRM.Label",
            "LocalizedLabels": [{"@odata.type": "Microsoft.Dynamics.CRM.LocalizedLabel", "Label": text,
                                 "LanguageCode": 1033}]}


def text(name, display, length=100):
    return {"@odata.type": "Microsoft.Dynamics.CRM.StringAttributeMetadata", "SchemaName": name,
            "DisplayName": label(display), "MaxLength": length, "FormatName": {"Value": "Text"},
            "RequiredLevel": {"Value": "None"}}


def memo(name, display, length=2000):
    return {"@odata.type": "Microsoft.Dynamics.CRM.MemoAttributeMetadata", "SchemaName": name,
            "DisplayName": label(display), "MaxLength": length, "Format": "TextArea",
            "RequiredLevel": {"Value": "None"}}


def when(name, display):
    return {"@odata.type": "Microsoft.Dynamics.CRM.DateTimeAttributeMetadata", "SchemaName": name,
            "DisplayName": label(display), "Format": "DateAndTime", "RequiredLevel": {"Value": "None"}}


def yes_no(name, display):
    return {"@odata.type": "Microsoft.Dynamics.CRM.BooleanAttributeMetadata", "SchemaName": name,
            "DisplayName": label(display), "RequiredLevel": {"Value": "None"}, "DefaultValue": False,
            "OptionSet": {"@odata.type": "Microsoft.Dynamics.CRM.BooleanOptionSetMetadata",
                          "TrueOption": {"Value": 1, "Label": label("Yes")},
                          "FalseOption": {"Value": 0, "Label": label("No")}}}


def choice(name, display, codes: list[str]):
    """Option values = the publisher's option prefix × 10000 + position (Dataverse's rule for custom choices)."""
    return {"@odata.type": "Microsoft.Dynamics.CRM.PicklistAttributeMetadata", "SchemaName": name,
            "DisplayName": label(display), "RequiredLevel": {"Value": "None"},
            "OptionSet": {"@odata.type": "Microsoft.Dynamics.CRM.OptionSetMetadata", "IsGlobal": False,
                          "OptionSetType": "Picklist",
                          "Options": [{"Value": OPTION_PREFIX * 10000 + i, "Label": label(c)} for i, c in enumerate(codes)]}}


CASE_STATUS = ["ready_for_review", "under_approval", "returned", "decided", "awaiting_information",
               "escalation_overdue"]
OUTCOMES = ["approve", "approve_with_conditions", "refuse", "request_information"]
ACTIONS = ["accept", "edit", "reject"]

TABLES = {
    "tm_permitcase": {
        "display": ("Permit case", "Permit cases"), "primary": ("tm_caseid", "Case ID", 20),
        "description": "One row per permit case, created by the workflow when its run is ready for review (D-110).",
        "columns": [text("tm_permittype", "Permit type", 10), text("tm_department", "Department", 30),
                    text("tm_runid", "Run ID", 36), choice("tm_status", "Status", CASE_STATUS),
                    text("tm_recommendation", "Recommendation", 30), text("tm_risktier", "Risk tier", 10),
                    text("tm_approverrole", "Approver role", 30), text("tm_workqueuereason", "Work-queue reason", 30),
                    text("tm_packpath", "Decision pack path", 400), text("tm_letterpath", "Letter path", 400),
                    text("tm_lettertype", "Letter type", 20)],
        "key": ("tm_caseid_key", "Case ID key", ["tm_caseid"]),
    },
    "tm_reviewdecision": {
        "display": ("Review decision", "Review decisions"), "primary": ("tm_name", "Name", 100),
        "description": "One row per approved decision, written by the workflow after the approval event (D-017, D-112).",
        "columns": [text("tm_runid", "Run ID", 36), choice("tm_outcome", "Outcome", OUTCOMES),
                    text("tm_approver", "Approver (UPN)", 100), when("tm_decidedat", "Decided at"),
                    memo("tm_reason", "Reason"), text("tm_letterlink", "Letter link", 500),
                    text("tm_archivelink", "Archive link", 500), text("tm_approvalid", "Approval ID", 100),
                    yes_no("tm_escalated", "Escalated")],
        "lookup": ("tm_case", "Case"),
    },
    "tm_reviewfeedback": {
        "display": ("Review feedback", "Review feedback"), "primary": ("tm_name", "Name", 100),
        "description": "One row per officer comment on a finding (FR-1.16), written by the workflow.",
        "columns": [text("tm_runid", "Run ID", 36), text("tm_officer", "Officer (UPN)", 100),
                    text("tm_requirement", "Requirement code", 50), choice("tm_action", "Action", ACTIONS),
                    memo("tm_reason", "Reason"), when("tm_submittedat", "Submitted at")],
        "lookup": ("tm_case", "Case"),
    },
}


class Dataverse:
    def __init__(self, url: str):
        self.url = url.rstrip("/")
        tok = subprocess.run(["az", "account", "get-access-token", "--resource", self.url, "--query", "accessToken",
                              "-o", "tsv"], check=True, capture_output=True, text=True).stdout.strip()
        self.h = {"Authorization": f"Bearer {tok}", "Accept": "application/json", "OData-Version": "4.0",
                  "OData-MaxVersion": "4.0", "Content-Type": "application/json; charset=utf-8"}

    def get(self, path, **params):
        return requests.get(self.url + API + path, headers=self.h, params=params, timeout=60)

    def post(self, path, body, in_solution: bool = True):
        """in_solution: the component is added to PermitsUC1 (not for the publisher and solution themselves)."""
        h = {**self.h, "MSCRM.SolutionUniqueName": SOLUTION} if in_solution else self.h
        r = requests.post(self.url + API + path, headers=h, json=body, timeout=300)
        if r.status_code >= 400:
            raise SystemExit(f"STOP: POST {path} → {r.status_code} {r.text[:600]}")
        return r


def plan(dv: Dataverse) -> list[tuple[str, str, object]]:
    """What's missing, in creation order: (kind, name, payload-or-args)."""
    todo = []
    if not dv.get("/publishers", **{"$filter": f"uniquename eq '{PUBLISHER}'"}).json().get("value"):
        todo.append(("publisher", PUBLISHER, None))
    if not dv.get("/solutions", **{"$filter": f"uniquename eq '{SOLUTION}'"}).json().get("value"):
        todo.append(("solution", SOLUTION, None))
    for name, t in TABLES.items():
        exists = dv.get(f"/EntityDefinitions(LogicalName='{name}')", **{"$select": "LogicalName"}).status_code == 200
        if not exists:
            todo.append(("table", name, t))
        have = set() if not exists else {a["LogicalName"] for a in dv.get(
            f"/EntityDefinitions(LogicalName='{name}')/Attributes", **{"$select": "LogicalName"}).json()["value"]}
        todo += [("column", f"{name}.{c['SchemaName']}", (name, c)) for c in t["columns"] if c["SchemaName"] not in have]
        if "lookup" in t and t["lookup"][0] not in have:
            todo.append(("lookup", f"{name}.{t['lookup'][0]}", (name, t["lookup"])))
        if "key" in t:
            keys = set() if not exists else {k["SchemaName"] for k in dv.get(
                f"/EntityDefinitions(LogicalName='{name}')/Keys", **{"$select": "SchemaName"}).json()["value"]}
            if t["key"][0] not in keys:
                todo.append(("key", f"{name}.{t['key'][0]}", (name, t["key"])))
    return todo


def apply(dv: Dataverse, todo) -> None:
    for kind, name, arg in todo:
        if kind == "publisher":
            dv.post("/publishers", {"uniquename": PUBLISHER, "friendlyname": PUBLISHER_NAME,
                                    "customizationprefix": PREFIX, "customizationoptionvalueprefix": OPTION_PREFIX,
                                    "description": "Publisher of the TM assessment solution (fictional data)."},
                    in_solution=False)
        elif kind == "solution":
            pid = dv.get("/publishers", **{"$filter": f"uniquename eq '{PUBLISHER}'",
                                           "$select": "publisherid"}).json()["value"][0]["publisherid"]
            dv.post("/solutions", {"uniquename": SOLUTION, "friendlyname": SOLUTION_NAME, "version": "1.0.0.0",
                                   "publisherid@odata.bind": f"/publishers({pid})",
                                   "description": "UC1 permits: Dataverse tables and approval flows (Part F)."},
                    in_solution=False)
        elif kind == "table":
            pname, pdisplay, plen = arg["primary"]
            prim = {**text(pname, pdisplay, plen), "IsPrimaryName": True, "RequiredLevel": {"Value": "ApplicationRequired"}}
            dv.post("/EntityDefinitions", {
                "@odata.type": "Microsoft.Dynamics.CRM.EntityMetadata", "SchemaName": name,
                "DisplayName": label(arg["display"][0]), "DisplayCollectionName": label(arg["display"][1]),
                "Description": label(arg["description"]), "OwnershipType": "UserOwned", "IsActivity": False,
                "HasActivities": False, "HasNotes": False, "PrimaryNameAttribute": pname, "Attributes": [prim]})
        elif kind == "column":
            table, col = arg
            dv.post(f"/EntityDefinitions(LogicalName='{table}')/Attributes", col)
        elif kind == "lookup":
            table, (schema, display) = arg
            dv.post("/RelationshipDefinitions", {
                "@odata.type": "Microsoft.Dynamics.CRM.OneToManyRelationshipMetadata",
                "SchemaName": f"tm_permitcase_{table}", "ReferencedEntity": "tm_permitcase",
                "ReferencingEntity": table,
                "Lookup": {"@odata.type": "Microsoft.Dynamics.CRM.LookupAttributeMetadata", "SchemaName": schema,
                           "DisplayName": label(display), "RequiredLevel": {"Value": "ApplicationRequired"}},
                "CascadeConfiguration": {"Assign": "NoCascade", "Delete": "Restrict", "Merge": "NoCascade",
                                         "Reparent": "NoCascade", "Share": "NoCascade", "Unshare": "NoCascade"}})
        elif kind == "key":
            table, (schema, display, attrs) = arg
            dv.post(f"/EntityDefinitions(LogicalName='{table}')/Keys",
                    {"SchemaName": schema, "DisplayName": label(display), "KeyAttributes": attrs})
        print(f"created {kind:9} {name}")
    if todo:
        dv.post("/PublishAllXml", {}, in_solution=False)
        print("published")


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    url = os.environ.get("POWERPLATFORM_ENV_URL")
    if not url:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        url = os.environ.get("POWERPLATFORM_ENV_URL")
    if not url:
        raise SystemExit("STOP: set POWERPLATFORM_ENV_URL (local .env)")
    dv = Dataverse(url)
    todo = plan(dv)
    print(f"{len(todo)} missing:" if todo else "nothing missing")
    for kind, name, _ in todo:
        print(f"  {kind:9} {name}")
    if todo and "--apply" in args:
        apply(dv, todo)
        time.sleep(5)
        left = plan(Dataverse(url))
        print("after: nothing missing" if not left else f"after: still missing {[n for _, n, _ in left]}")
        return 0 if not left else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
