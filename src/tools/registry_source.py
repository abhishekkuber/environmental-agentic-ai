"""Where the tools read the Authority's registry: applicants, sites, licences, decisions, open cases,
protected areas (FR-1.11; §3.10 "Azure SQL: read, parameterised queries only").

WHAT: two interchangeable sources with the same six methods:
        SqlRegistry  Azure SQL, through the read-only views the tools' role `agent_reader` may read
                     (registry.v_applicant_history, v_site_licences, v_prior_decisions, v_open_cases,
                     and the protected_areas table). Every query takes the ID as a parameter (T6).
        CsvRegistry  the same data from data/output/registry/*.csv (what was loaded into SQL), for tests
                     and laptop runs without the database.
      `registry_from_env()` picks one from REGISTRY_SOURCE (csv | sql).
WHY:  tools must not depend on a live database to be tested (T13), but in Azure they read only what the
      views expose: no nationality, no national ID, no e-mail or phone (§3.11 privacy; schema.sql views).
      Both sources return the same plain dicts, so the tools can't tell them apart.
TESTS (tests/tools/test_a2_registry_tools.py):
  - the CSV registry feeds the checks on all 105 labelled packs (history, licence days, buffer);
  - the SQL registry passes values as parameters and reads only the views;
  - SQL down → retryable error.
  Live check (A2, 2026-12-07): SQL and CSV gave identical answers for 12 protected areas and 20 applicants.
Exercise content: fictional data.
"""
from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Callable

from src.tools.contracts import ToolFailure

REGISTRY_DIR = Path(__file__).resolve().parents[2] / "data" / "output" / "registry"

# The only columns the tools use. Anything else in a source is dropped here (T8).
APPLICANT = ("applicant_id", "applicant_type", "name_en")
SITE = ("site_id", "plot_id", "district", "land_use", "latitude", "longitude")
LICENCE = ("licence_number", "licence_type", "holder_name", "issue_date", "expiry_date", "status")
DECISION = ("decision_id", "site_id", "permit_type", "decision_date", "outcome", "reason_summary_en", "clauses_cited")
OPEN_CASE = ("open_case_id", "site_id", "case_type", "opened_date", "summary")
AREA = ("protected_area_id", "name_en", "area_type", "centre_latitude", "centre_longitude", "radius_m")


def _pick(row: dict, cols: tuple[str, ...]) -> dict:
    return {c: row.get(c) for c in cols}


def _clauses(value) -> list[str]:
    """clauses_cited is stored as a JSON array in a text column."""
    if not value:
        return []
    return json.loads(value) if isinstance(value, str) else list(value)


class CsvRegistry:
    """The registry CSVs, loaded once. Mirrors what the SQL views return."""

    def __init__(self, folder: Path = REGISTRY_DIR):
        read = lambda name: list(csv.DictReader((folder / f"{name}.csv").open(newline="")))
        self._applicants = {r["applicant_id"]: r for r in read("applicants")}
        self._sites, self._licences = read("sites"), read("licences")
        self._decisions, self._open = read("prior_decisions"), read("open_cases")
        self._areas = read("protected_areas")

    def applicant(self, applicant_id: str) -> dict | None:
        r = self._applicants.get(applicant_id)
        return _pick(r, APPLICANT) if r else None

    def sites(self, applicant_id: str) -> list[dict]:
        return [_pick(r, SITE) for r in self._sites if r["applicant_id"] == applicant_id]

    def licences(self, applicant_id: str) -> list[dict]:
        return [_pick(r, LICENCE) for r in self._licences if r["applicant_id"] == applicant_id]

    def decisions(self, applicant_id: str) -> list[dict]:
        return [{**_pick(r, DECISION), "clauses_cited": _clauses(r["clauses_cited"])}
                for r in self._decisions if r["applicant_id"] == applicant_id]

    def open_cases(self, applicant_id: str) -> list[dict]:
        # Same rule as the view registry.v_open_cases: status 'open' only.
        return [_pick(r, OPEN_CASE) for r in self._open if r["applicant_id"] == applicant_id and r["status"] == "open"]

    def protected_areas(self) -> list[dict]:
        return [_pick(r, AREA) for r in self._areas]


class SqlRegistry:
    """Azure SQL through the views (agent_reader). `connect` is injected (T13); one connection per call."""

    Q = {
        "applicant": "SELECT applicant_id, applicant_type, name_en FROM registry.v_applicant_history WHERE applicant_id = ?",
        # v_site_licences joins each site with the applicant's licences: one row per (site, licence).
        "site_licences": ("SELECT site_id, plot_id, district, land_use, latitude, longitude, licence_number, "
                          "licence_type, holder_name, issue_date, expiry_date, licence_status "
                          "FROM registry.v_site_licences WHERE applicant_id = ?"),
        "decisions": ("SELECT decision_id, site_id, permit_type, decision_date, outcome, reason_summary_en, clauses_cited "
                      "FROM registry.v_prior_decisions WHERE applicant_id = ?"),
        "open_cases": "SELECT open_case_id, site_id, case_type, opened_date, summary FROM registry.v_open_cases WHERE applicant_id = ?",
        "areas": ("SELECT protected_area_id, name_en, area_type, centre_latitude, centre_longitude, radius_m "
                  "FROM registry.protected_areas"),
    }

    def __init__(self, connect: Callable[[], object]):
        self._connect = connect

    def _rows(self, key: str, *params) -> list[dict]:
        try:
            cur = self._connect().cursor().execute(self.Q[key], *params)
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        except Exception:   # paused database, firewall, driver: report, don't crash (T11, T12)
            raise ToolFailure.unavailable("The registry database didn't answer; try again shortly.") from None

    def applicant(self, applicant_id):
        rows = self._rows("applicant", applicant_id)
        return rows[0] if rows else None

    def sites(self, applicant_id):
        seen, out = set(), []
        for r in self._rows("site_licences", applicant_id):
            if r["site_id"] not in seen:
                seen.add(r["site_id"])
                out.append(_pick(r, SITE))
        return out

    def licences(self, applicant_id):
        seen, out = set(), []
        for r in self._rows("site_licences", applicant_id):
            if r["licence_number"] and r["licence_number"] not in seen:
                seen.add(r["licence_number"])
                out.append({**_pick(r, LICENCE), "status": r["licence_status"]})
        return out

    def decisions(self, applicant_id):
        return [{**r, "clauses_cited": _clauses(r["clauses_cited"])} for r in self._rows("decisions", applicant_id)]

    def open_cases(self, applicant_id):
        return self._rows("open_cases", applicant_id)

    def protected_areas(self):
        return self._rows("areas")


def registry_from_env():
    """REGISTRY_SOURCE=csv (default on the laptop) or sql (Azure)."""
    source = os.environ.get("REGISTRY_SOURCE", "csv")
    if source == "sql":
        from src.common.sql import connect
        return SqlRegistry(connect)
    if source == "csv":
        return CsvRegistry()
    raise ValueError(f"REGISTRY_SOURCE must be 'csv' or 'sql', not {source!r}")
