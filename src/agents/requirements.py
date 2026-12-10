"""The requirement catalogue and its "when it applies" conditions (Part D step D2; D-081, D-085).

WHAT: - `Requirement`: one row of config.requirements (infra/sql/requirements.sql): permit type, code, the
        question for search_rules, the governing clauses, where the evidence is, and an optional condition.
      - `Condition`: the only three forms allowed (D-085), checked when the catalogue is read:
            {"field": "P1-1.liquid_waste", "equals": true}
            {"field": "C1.declared.abstraction_m3_per_year", "above_param": "pumping_test_above_m3_per_year"}
            {"field": ..., "below_param": ...}
        Anything else (two operators, an unknown key, a field not shaped `<doc>.<field>`, a parameter with no
        reading pattern in PARAM_PATTERNS) is refused.
      - `applies(requirement, docs, clause_texts)` → `Applies(result, reason)`: True (assess it), False (skip it,
        the rule doesn't ask for it), or None (can't tell, so a person decides; never guessed). None when:
        the field is missing; its extraction confidence is below `low_conf` (0.80, config low_conf_field);
        the number can't be read from the clause text.
      - `read_param(name, clause_texts)`: the threshold read from the text of the clause in force, with one
        pattern per parameter; exactly one number must match, otherwise None.
      - `SeedCatalogue` reads the INSERT lines of infra/sql/requirements.sql (tests, laptop without a database);
        `SqlCatalogue` reads the table (Azure or the laptop database). Both return the same objects.
WHY:  Compliance must assess a fixed, policy-owned list, never one the model makes up (D-081, BR-1.7). Two
      requirements apply only sometimes; deciding that is a numeric or yes/no test, so it's code, not a model
      (D-082), and a document's text can't argue around it (A4). A threshold is NAMED, not copied: its number is
      read from the text of the clause in force on the application date (what search_rules returns), as
      buffer_check reads the buffer (D-056), so a new rule version applies from its effective date with no
      catalogue edit. A value read with low confidence must not silently skip a check (§3.8: unsure → a person).

FLOW (real example, PT-2 pack P2-004, from its facts; application date in 2026, RD-05 v1 in force):
      the field: extract_document read C1 with Document Intelligence; its row "Planned annual abstraction"
        → docs["C1"]["declared"] = {"value": {"abstraction_m3_per_year": 66000}, "confidence": 0.98}
      the threshold: search_rules returns RD-05 Art.5 v1, text "Where the planned abstraction exceeds
        20,000 m³ per year, the survey shall include a pumping test ..." → read_param → 20000
      → 66000 > 20000 → Applies(True, "abstraction_m3_per_year 66000 above pumping_test_above_m3_per_year 20000")
      P2-021 declares 11,000 m³ → Applies(False, ...): no pumping_test finding, as its label expects
      C1 unreadable, or read at 0.45 confidence → Applies(None, ...) → not assessed, to a person
      Over the 105 labels: pumping_test True on 33/33 packs with the finding, False on 18/18 without; P2-022 has no
      survey (P2-2), so its label says "not assessed": the missing-document path, not the condition.
      secondary_containment True on 2/2, False on 51/51.

TESTS (tests/agents/test_requirements.py):
  - the seed covers exactly the requirement codes of the 105 labels per permit type (activity_not_covered
    excluded: that is what Compliance reports when nothing covers an activity), with the labels' clause and
    evidence document;
  - every clause ID exists in the rule chunks; every named parameter has a pattern that reads, from the clause
    text, the same number the rule's metadata holds;
  - on every labelled pack, with the threshold read from the in-force clause TEXT, the condition gives True
    exactly where the label has the finding;
  - refused conditions: no operator, two operators, unknown key, bad field path, parameter without a pattern;
  - None when the field is missing, below 0.80 confidence, not a number, or the clause text has no number or
    two; `declared` values unwrapped; the SQL reader passes the permit type as a parameter and builds the same
    objects.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

SEED_FILE = Path(__file__).resolve().parents[2] / "infra" / "sql" / "requirements.sql"
COLS = ("permit_type", "requirement_code", "title_en", "search_query", "clause_ids", "evidence_doc",
        "evidence_fields", "applies_when", "active", "sort_order")
_LITERAL = re.compile(r"N'((?:[^']|'')*)'|(NULL)|(-?\d+(?:\.\d+)?)")
_MISSING = object()
LOW_CONF = 0.80      # config.thresholds low_conf_field (A-20); the runtime passes the configured value
_NUM = r"(\d[\d,]*(?:\.\d+)?)"
# One reading pattern per named parameter (D-085 update, as D-056 does for the buffer). A new parameter needs a
# pattern and a test here before a catalogue row may name it.
PARAM_PATTERNS: dict[str, re.Pattern] = {
    "pumping_test_above_m3_per_year": re.compile(r"\bexceeds\s+" + _NUM + r"\s*m(?:³|3)\s+per\s+year", re.I),
    # Compliance's double-check of the model on number rules (D3d, D-092): one pattern per limit.
    "licence_min_remaining_days": re.compile(r"\bvalid\s+for\s+at\s+least\s+" + _NUM + r"\s+days\b", re.I),
    "pm10_cap_t_per_year": re.compile(r"\bshall\s+not\s+exceed\s+" + _NUM + r"\s*t/yr", re.I),
    "waste_storage_max_days": re.compile(r"\bfor\s+more\s+than\s+" + _NUM + r"\s+days\b", re.I),
    "abstraction_cap_m3_per_year": re.compile(r"\bshall\s+not\s+exceed\s+" + _NUM + r"\s*m(?:³|3)", re.I),
    "casing_grout_min_depth_m": re.compile(r"\bgrouted\s+from\s+the\s+surface\s+to\s+at\s+least\s+" + _NUM + r"\s*m\b", re.I),
    "pumping_test_min_hours": re.compile(r"\bpumping\s+test\s+lasting\s+at\s+least\s+" + _NUM + r"\s+hours\b", re.I),
    "monitoring_trigger_share_of_cap": re.compile(r"\bexceed\s+" + _NUM + r"\s*%\s+of\s+the\s+limit", re.I),
}
# A number printed as a percentage but held as a share ("75%" → 0.75).
PARAM_SCALE: dict[str, float] = {"monitoring_trigger_share_of_cap": 0.01}


class Condition(BaseModel):
    """One condition (D-085). Exactly one of equals / above_param / below_param."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    field: str = Field(pattern=r"^(C\d|P\d-\d)\.[a-z_]+(\.[a-z0-9_]+)*$")
    equals: bool | str | int | float | None = None
    above_param: str | None = Field(default=None, pattern=r"^[a-z0-9_]+$")
    below_param: str | None = Field(default=None, pattern=r"^[a-z0-9_]+$")

    @model_validator(mode="after")
    def _one_operator(self):
        ops = [k for k in ("equals", "above_param", "below_param") if k in self.model_fields_set]
        if len(ops) != 1:
            raise ValueError(f"a condition needs exactly one of equals / above_param / below_param, got {ops or 'none'}")
        if self.param and self.param not in PARAM_PATTERNS:
            raise ValueError(f"no reading pattern for rule parameter {self.param!r} (add one with a test)")
        return self

    @property
    def doc(self) -> str:
        return self.field.split(".", 1)[0]

    @property
    def param(self) -> str | None:
        return self.above_param or self.below_param


class Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    permit_type: str = Field(pattern=r"^PT-[12]$")
    requirement_code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")
    title_en: str
    search_query: str
    clause_ids: tuple[str, ...] = Field(min_length=1)
    evidence_doc: str = Field(pattern=r"^(C\d|P\d-\d)$")
    evidence_fields: tuple[str, ...] = Field(min_length=1)
    applies_when: Condition | None = None
    active: bool = True
    sort_order: int


@dataclass(frozen=True)
class Applies:
    result: bool | None     # True assess · False the rule doesn't ask for it · None can't tell, to a person
    reason: str


def _lookup(node: Any, key: str) -> tuple[Any, float | None]:
    """One step down a path, unwrapping extract_document's {"value": ..., "confidence": ...}.
    Returns the child and the confidence of the extracted field it sits in (None if not given)."""
    if isinstance(node, Mapping):
        if key in node:
            return node[key], None
        if isinstance(node.get("value"), Mapping) and key in node["value"]:
            return node["value"][key], node.get("confidence")
    return _MISSING, None


def field_value(docs: Mapping[str, Mapping[str, Any]], path: str) -> tuple[Any, float | None]:
    """`docs` maps a document code to its extracted fields. Returns (plain value or _MISSING, confidence)."""
    node: Any = docs
    conf: float | None = None
    for part in path.split("."):
        node, c = _lookup(node, part)
        conf = c if c is not None else conf
        if node is _MISSING:
            return _MISSING, None
    if isinstance(node, Mapping) and "value" in node:
        conf = node.get("confidence", conf)
        node = node["value"]
    return (_MISSING if node is None else node), conf


def read_param(name: str, clause_texts: Sequence[str]) -> float | None:
    """The threshold from the in-force clause text: exactly one match across the clauses, else None."""
    found = [m for t in clause_texts for m in PARAM_PATTERNS[name].findall(t or "")]
    if len(found) != 1:
        return None
    return float(found[0].replace(",", "")) * PARAM_SCALE.get(name, 1)


def applies(req: Requirement, docs: Mapping[str, Mapping[str, Any]], clause_texts: Sequence[str] = (),
            low_conf: float = LOW_CONF) -> Applies:
    """`clause_texts`: the text of the requirement's clauses in force on the application date (search_rules)."""
    c = req.applies_when
    if c is None:
        return Applies(True, "always assessed")
    value, conf = field_value(docs, c.field)
    if value is _MISSING:
        return Applies(None, f"{c.field} not available")
    if conf is not None and conf < low_conf:
        return Applies(None, f"{c.field} read with confidence {conf} (below {low_conf}): a person must confirm it")
    if "equals" in c.model_fields_set:
        hit = value == c.equals
        return Applies(hit, f"{c.field} is {value!r}" + ("" if hit else f", not {c.equals!r}"))
    limit = read_param(c.param, clause_texts)
    if limit is None:
        return Applies(None, f"{c.param} could not be read from the clause in force")
    try:
        x = float(value)
    except (TypeError, ValueError):
        return Applies(None, f"{c.field} is not a number: {value!r}")
    name, lim = c.field.rsplit(".", 1)[-1], f"{limit:g}"
    if c.above_param:
        return Applies(x > limit, f"{name} {value} {'above' if x > limit else 'not above'} {c.param} {lim}")
    return Applies(x < limit, f"{name} {value} {'below' if x < limit else 'not below'} {c.param} {lim}")


def _requirement(row: Mapping[str, Any]) -> Requirement:
    """Same shape from both sources: JSON columns parsed, codes trimmed (CHAR(4) pads)."""
    def js(v):
        return json.loads(v) if isinstance(v, str) else v
    return Requirement(permit_type=str(row["permit_type"]).strip(), requirement_code=row["requirement_code"],
                       title_en=row["title_en"], search_query=row["search_query"],
                       clause_ids=tuple(js(row["clause_ids"])), evidence_doc=str(row["evidence_doc"]).strip(),
                       evidence_fields=tuple(js(row["evidence_fields"])),
                       applies_when=js(row["applies_when"]) if row["applies_when"] else None,
                       active=bool(int(row["active"])), sort_order=int(row["sort_order"]))


class SeedCatalogue:
    """infra/sql/requirements.sql's INSERT lines: the exact rows the SQL script loads."""

    def __init__(self, path: Path = SEED_FILE):
        self._rows: list[Requirement] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if "INSERT INTO config.requirements" in line:
                body = line.split("VALUES", 1)[1]
                vals = [None if n else (num if num else t.replace("''", "'")) for t, n, num in _LITERAL.findall(body)]
                self._rows.append(_requirement(dict(zip(COLS, vals))))

    def for_permit(self, permit_type: str) -> list[Requirement]:
        return sorted((r for r in self._rows if r.permit_type == permit_type and r.active), key=lambda r: r.sort_order)


class SqlCatalogue:
    """config.requirements; `connect` is injected. Parameterised query only."""

    Q = ("SELECT permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, "
         "applies_when, active, sort_order FROM config.requirements WHERE permit_type = ? AND active = 1 "
         "ORDER BY sort_order")

    def __init__(self, connect: Callable[[], Any]):
        self._connect = connect

    def for_permit(self, permit_type: str) -> list[Requirement]:
        cur = self._connect().cursor().execute(self.Q, permit_type)
        cols = [d[0] for d in cur.description]
        return [_requirement(dict(zip(cols, row))) for row in cur.fetchall()]
