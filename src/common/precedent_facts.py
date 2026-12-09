"""The facts two decisions are compared on, computed the same way for a past decision (when the index is
built) and for a new application (when `find_precedents` runs) (D-057; A-26; FR-1.12).

WHAT: - main_quantity: PM10 t/yr (Particulate Matter 10 in metric tons per year) for PT-1, abstraction m3/yr
        (a measure of the annual volume of water removed or diverted from a source—such as a groundwater well, 
        borehole, river, lake, or stream—for use over a year) for PT-2 (the quantity each permit caps);
      - distance_band: inside < 300 m ≤ between < 500 m ≤ near < 700 m ≤ far, from the protected-area edge
        (the bands config.yaml uses; they straddle the two buffer versions, 300 and 500 m);
      - outcome reason ("driver"): for a past decision, read from its key factors ("driver: cap");
        for a new application, derived from the Compliance findings (DRIVER_OF).
WHY:  one definition for both sides, so "same band" or "same reason" can't drift between the index and
      the tool. Kept in src/common because both src/search (index build) and src/tools use it.
TESTS (tests/tools/test_find_precedents.py):
  - findings and key factors turn into the right outcome reason (several examples);
  - distances fall into the right band, including inside the area (-5 m) and at the edges (299.9, 300, 650, 700 m);
  - the P2-004 example: the close match comes first, and a tie goes to the same reason.
Exercise content: fictional data.
"""
from __future__ import annotations

MAIN_QUANTITY = {"PT-1": "pm10_t_per_year", "PT-2": "abstraction_m3_per_year"}
UNIT = {"PT-1": "t/yr PM10", "PT-2": "m3/yr"}
BANDS = ((300, "inside"), (500, "between"), (700, "near"))   # upper bounds; anything further is "far"

# Compliance finding (requirement, verdict) → outcome reason it would drive. A not-met requirement is the
# reason a decision turns on; an unclear one is settled by the officer, usually with conditions
# ("monitoring"); nothing open → "all met".
DRIVER_OF = {"abstraction_cap": "cap", "pm10_cap": "cap", "waste_storage": "waste storage",
             "buffer_distance": "buffer", "survey_age": "survey update", "secondary_containment": "containment",
             "licence_validity": "licence"}
DRIVERS = ("all met", "monitoring", "cap", "waste storage", "buffer", "survey update", "containment", "licence")
# How each reason is said in a search query (the words past decision summaries use).
DRIVER_WORDS = {"all met": "all requirements met, approved", "monitoring": "approved with monitoring conditions",
                "cap": "quantity above the limit, refused", "waste storage": "waste storage longer than allowed",
                "buffer": "within the protected-area buffer", "survey update": "hydrogeological survey out of date",
                "containment": "secondary containment for liquid waste", "licence": "trade licence validity"}


def distance_band(edge_m: float | None) -> str | None:
    if edge_m is None:
        return None
    for upper, name in BANDS:
        if edge_m < upper:
            return name
    return "far"


def driver_from_key_factors(key_factors: list[str]) -> str | None:
    """'driver: cap' → 'cap'."""
    return next((k.split(":", 1)[1].strip() for k in key_factors if k.startswith("driver:")), None)


def drivers_from_findings(findings: list[tuple[str, str]], monitoring_condition: bool = False) -> list[str]:
    """[('abstraction_cap', 'not_met'), ('survey_age', 'not_met')] → ['cap', 'survey update']."""
    not_met = [DRIVER_OF.get(r.split(":")[0]) for r, v in findings if v == "not_met"]
    out = list(dict.fromkeys(d for d in not_met if d))
    if out:
        return out
    if monitoring_condition or any(v == "unclear" for _, v in findings):
        return ["monitoring"]
    return ["all met"]
