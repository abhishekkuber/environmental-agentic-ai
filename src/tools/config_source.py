"""Where the tools read the Authority's policy settings: the document checklist per permit type and the
numeric thresholds (§3.10 "config: checklists, thresholds, policy-owned"; schema.sql CONFIG section).

WHAT: two interchangeable sources with the same four methods (checklist items, thresholds, and, for the Risk
      step of the agent runtime, the risk factors and tiers; A-16, FR-1.13):
        SqlConfig   Azure SQL tables config.checklist_items and config.thresholds (agent_reader may
                    read the config schema; schema.sql GRANT). Parameterised queries only (T6).
        SeedConfig  the same rows from data/output/rules/config_seed.sql, the exact file loaded into SQL,
                    for tests and laptop runs without the database.
      `config_from_env()` picks one from CONFIG_SOURCE (seed | sql).
WHY:  the policy owner changes a tolerance or adds a checklist item in one table, and every tool sees it
      without a code release (D-013 rules come from config, not from the prompt). Reading the seed file
      offline means the tests run against the very rows Azure holds (T13).
TESTS (tests/tools/test_check_completeness.py):
  - the seed file gives the same checklist and thresholds as the generator's config;
  - the SQL version passes values as parameters;
  - used by the extract_document and intake tests for the checklist codes;
  - risk factors and tiers equal the seed rows (7 factors, 3 tiers), SQL passes no values (tests/agents/test_steps.py).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable

from src.tools.contracts import ToolFailure

SEED_FILE = Path(__file__).resolve().parents[2] / "data" / "output" / "rules" / "config_seed.sql"
ITEM_COLS = ("permit_type", "item_code", "item_name_en", "item_name_ar", "required", "source_clause_id",
             "validation_rules")
# One SQL literal: N'text with '' escaped quotes' | NULL | a number.
_LITERAL = re.compile(r"N'((?:[^']|'')*)'|(NULL)|(-?\d+(?:\.\d+)?)")


def _item(row: dict) -> dict:
    """Same shape from both sources: trimmed codes, bool `required`, rules parsed from JSON."""
    rules = row["validation_rules"]
    return {"permit_type": row["permit_type"].strip(), "item_code": row["item_code"].strip(),
            "item_name_en": row["item_name_en"], "required": bool(int(row["required"])),
            "source_clause_id": row["source_clause_id"],
            "validation_rules": json.loads(rules) if isinstance(rules, str) and rules else (rules or {})}


def _factor(row: dict) -> dict:
    return {"factor_code": row["factor_code"].strip(), "weight": float(row["weight"]), "active": bool(int(row["active"]))}


def _tier(row: dict) -> dict:
    return {"tier": row["tier"].strip(), "min_score": float(row["min_score"]), "approver_role": row["approver_role"].strip()}


def _values(line: str) -> list:
    body = line.split("VALUES", 1)[1]
    out = []
    for text, null, num in _LITERAL.findall(body):
        out.append(None if null else (num if num else text.replace("''", "'")))
    return out


class SeedConfig:
    """config_seed.sql parsed once. Only the two INSERT kinds the tools need are read."""

    def __init__(self, path: Path = SEED_FILE):
        self._items, self._thresholds, self._factors, self._tiers = [], {}, [], []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("INSERT INTO config.checklist_items"):
                self._items.append(_item(dict(zip(ITEM_COLS, _values(line)))))
            elif line.startswith("INSERT INTO config.thresholds"):
                code, value, *_ = _values(line)
                self._thresholds[code] = float(value)
            elif line.startswith("INSERT INTO config.risk_factors"):
                code, _desc, weight, active = _values(line)
                self._factors.append(_factor({"factor_code": code, "weight": weight, "active": active}))
            elif line.startswith("INSERT INTO config.risk_tiers"):
                tier, min_score, role = _values(line)
                self._tiers.append(_tier({"tier": tier, "min_score": min_score, "approver_role": role}))

    def items(self, permit_type: str) -> list[dict]:
        return [i for i in self._items if i["permit_type"] == permit_type]

    def risk_factors(self) -> list[dict]:
        return list(self._factors)

    def risk_tiers(self) -> list[dict]:
        return list(self._tiers)

    def threshold(self, code: str) -> float:
        if code not in self._thresholds:
            raise ToolFailure("rule_unreadable", f"Threshold '{code}' is not configured; a person must set it.")
        return self._thresholds[code]


class SqlConfig:
    """Azure SQL config tables. `connect` is injected (T13); one connection per call."""

    Q_ITEMS = ("SELECT permit_type, item_code, item_name_en, item_name_ar, required, source_clause_id, "
               "validation_rules FROM config.checklist_items WHERE permit_type = ? ORDER BY item_code")
    Q_THRESHOLD = "SELECT value_numeric FROM config.thresholds WHERE threshold_code = ?"
    Q_FACTORS = "SELECT factor_code, weight, active FROM config.risk_factors ORDER BY factor_code"
    Q_TIERS = "SELECT tier, min_score, approver_role FROM config.risk_tiers ORDER BY min_score"

    def __init__(self, connect: Callable[[], object]):
        self._connect = connect

    def _rows(self, sql: str, *params) -> list[dict]:
        try:
            cur = self._connect().cursor().execute(sql, *params)
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        except Exception:   # paused database, firewall, driver (T11, T12)
            raise ToolFailure.unavailable("The configuration database didn't answer; try again shortly.") from None

    def items(self, permit_type):
        return [_item(r) for r in self._rows(self.Q_ITEMS, permit_type)]

    def risk_factors(self):
        return [_factor(r) for r in self._rows(self.Q_FACTORS)]

    def risk_tiers(self):
        return [_tier(r) for r in self._rows(self.Q_TIERS)]

    def threshold(self, code):
        rows = self._rows(self.Q_THRESHOLD, code)
        if not rows:
            raise ToolFailure("rule_unreadable", f"Threshold '{code}' is not configured; a person must set it.")
        return float(rows[0]["value_numeric"])


def config_from_env():
    """CONFIG_SOURCE=seed (default on the laptop) or sql (Azure)."""
    source = os.environ.get("CONFIG_SOURCE", "seed")
    if source == "sql":
        from src.common.sql import connect
        return SqlConfig(connect)
    if source == "seed":
        return SeedConfig()
    raise ValueError(f"CONFIG_SOURCE must be 'seed' or 'sql', not {source!r}")
