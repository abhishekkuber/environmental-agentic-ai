"""Look up the trusted facts about a case (D-052; design standard T4).

WHAT: two interchangeable "providers" answer one question: given a case ID, what are its permit type,
      department, application date, applicant and site?
        LabelsProvider  reads data/output/labels/<pack>.json (the synthetic answer key). Used in tests
                        and locally until the intake API exists (Part B), because no case is in SQL yet.
        SqlProvider     reads the view work.v_case_context in Azure SQL, written by the intake API.
      `provider_from_env()` picks one from the setting CASE_CONTEXT_SOURCE (labels | sql).
      Both also answer `declared_types(case_id)`: file name → the type the applicant declared at upload (D-128). The
      labels provider reads it from the pack's portal payload; the SQL provider from work.v_declared_documents, which
      reads the intake API's own ledger row. extract_document uses it only for an illegible file with an unreadable
      title (BF-V04).
WHY:  the application date decides which rule version is in force (A-12, FR-1.7). If the model could pass
      it in, a sentence in a document could steer it to the old 300 m rule. So tools take only a case ID
      and look the rest up themselves. Swapping the provider after Part B changes no tool code.
TESTS (tests/tools/test_contracts.py):
  - the labels provider gives the right facts for a known case, and covers all 105 packs;
  - the SQL provider passes the case ID as a parameter and trims padded CHAR columns;
  - SQL provider: unknown case → not_found; database down → retryable error;
  - declared types: the labels provider gives the portal payload's types (P2-028: ownership_evidence.pdf → C4); the
    SQL provider reads the view with the case ID as a parameter; database down → retryable error.
Exercise content: fictional data.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Callable, Protocol

from src.tools.contracts import CaseContext, ToolFailure

ROOT = Path(__file__).resolve().parents[2]   # the repo root (src/tools/ -> src/ -> repo)
LABELS_DIR = ROOT / "data" / "output" / "labels"
SITES_CSV = ROOT / "data" / "output" / "registry" / "sites.csv"


class CaseContextProvider(Protocol):
    """Anything with this one method can serve case context (a "protocol": duck typing with a name)."""

    def get(self, case_id: str) -> CaseContext: ...


class LabelsProvider:
    """Case context from the labelled synthetic packs (stand-in until Part B).
    The labels carry the case ID, date, permit type and department directly. The applicant ID is on the
    application form's fields; the site is found from the form's plot ID in the registry's sites.csv
    (the same lookup the intake API will do when it creates the case)."""

    def __init__(self, labels_dir: Path = LABELS_DIR, sites_csv: Path = SITES_CSV):
        with sites_csv.open(newline="") as f:
            site_by_plot = {r["plot_id"]: r["site_id"] for r in csv.DictReader(f)}
        self._cases: dict[str, CaseContext] = {}
        for path in sorted(labels_dir.glob("*.json")):
            label = json.loads(path.read_text())
            form = next((d["fields"] for d in label["documents"] if "applicant_id" in d.get("fields", {})), {})
            self._cases[label["case_id"]] = CaseContext(
                case_id=label["case_id"],
                permit_type=label["permit_type"],
                department=label["department"],
                application_date=label["application_date"],
                applicant_id=form.get("applicant_id"),
                site_id=site_by_plot.get(form.get("plot_id")),
                language=label.get("language", "en"),
            )

    def get(self, case_id: str) -> CaseContext:
        try:
            return self._cases[case_id]
        except KeyError:
            raise ToolFailure.not_found(f"No case {case_id}.") from None

    def declared_types(self, case_id: str) -> dict[str, str]:
        """File name → declared type, from the pack's portal payload (what the intake API received)."""
        facts = ROOT / "data" / "output" / "packs" / case_id.removeprefix("UC1-") / "facts.json"
        if not facts.is_file():
            return {}
        docs = json.loads(facts.read_text()).get("portal_payload", {}).get("documents", [])
        return {d["filename"]: d["declared_type"] for d in docs}


class SqlProvider:
    """Case context from Azure SQL (after Part B). Reads one row of the view work.v_case_context, which
    exposes only the seven columns a tool needs (least privilege, D-052).
    `connect` is passed in (dependency injection, T13), so tests can use a fake database."""

    QUERY = ("SELECT case_id, permit_type, department, application_date, applicant_id, site_id, language "
             "FROM work.v_case_context WHERE case_id = ?")   # `?` = parameter, never string building (T6)

    def __init__(self, connect: Callable[[], object]):
        self._connect = connect

    def get(self, case_id: str) -> CaseContext:
        try:
            conn = self._connect()
            row = conn.cursor().execute(self.QUERY, case_id).fetchone()
        except ToolFailure:
            raise
        except Exception:  # driver errors, paused database, firewall: report, don't crash (T11, T12)
            raise ToolFailure.unavailable("The case database didn't answer; try again shortly.") from None
        if row is None:
            raise ToolFailure.not_found(f"No case {case_id}.")
        cols = ["case_id", "permit_type", "department", "application_date", "applicant_id", "site_id", "language"]
        values = dict(zip(cols, row))
        values["permit_type"] = values["permit_type"].strip()   # CHAR(4) comes back padded
        values["language"] = values["language"].strip()        # CHAR(5) likewise
        return CaseContext(**values)

    DECLARED = "SELECT file_name, declared_type FROM work.v_declared_documents WHERE case_id = ?"   # D-128

    def declared_types(self, case_id: str) -> dict[str, str]:
        try:
            rows = self._connect().cursor().execute(self.DECLARED, case_id).fetchall()
        except ToolFailure:
            raise
        except Exception:
            raise ToolFailure.unavailable("The case database didn't answer; try again shortly.") from None
        return {r[0]: r[1].strip() for r in rows if r[1]}


def provider_from_env() -> CaseContextProvider:
    """CASE_CONTEXT_SOURCE=labels (default, laptop) or sql (Azure, after Part B)."""
    source = os.environ.get("CASE_CONTEXT_SOURCE", "labels")
    if source == "sql":
        from src.common.sql import connect
        return SqlProvider(connect)
    if source == "labels":
        return LabelsProvider()
    raise ValueError(f"CASE_CONTEXT_SOURCE must be 'labels' or 'sql', not {source!r}")
