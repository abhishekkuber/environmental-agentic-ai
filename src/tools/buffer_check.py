"""Tool `buffer_check`: is a site inside the protected-area buffer in force for this case? (§3.8 tool catalogue;
A-18 stub; D-056; P1).

WHAT: measures the distance from a point to the EDGE of the nearest protected area, reads the buffer limit
      from the RD-01 Art. 6 version in force on the application date, and compares the two in code.
WHY:  the same 447 m site is "met" on 25 June 2026 (limit 300 m, v1) and "not met" on 12 October 2026
      (limit 500 m, v2). So the limit must come from the version in force, and the comparison must be
      deterministic (D-012, D-013). D-056: the limit is read from the clause's own words, so a new rule
      version needs no extra configuration; if the words can't be read, the tool refuses (R-11).
      The brief keeps spatial work to "a stubbed buffer-distance tool" (§3.4): circles with a centre and
      radius, straight-line distance on a sphere (haversine), no GIS.

FLOW (real example: case UC1-P1-012, PT-1, submitted 12 October 2026, site at 447.5 m):

  1. HTTP in      POST /api/tools/buffer_check
                  {"call_context": {"case_id": "UC1-P1-012"}, "latitude": 25.194153, "longitude": 54.559936}
                  (coordinates from the application form, as the brief's tool takes "coordinates")
  2. Validate     latitude -90..90, longitude -180..180; extra fields → 400 invalid_input.
  3. Case facts   deps.cases.get(...) → application_date 2026-10-12, permit_type PT-1 (D-052).
  4. The rule     search_rules.lookup_ids(["RD-01 Art.6"], in force on 2026-10-12, PT-1)
                  → RD-01 Art.6 v2: "No activity … shall be located within 500 m of the boundary of a
                    protected area."   (no in-force clause → 422 rule_unreadable)
  5. The limit    read_limit(text): find "within <number> m". Exactly one → 500.
                  None or several (e.g. "three hundred metres", two distances) → 422 rule_unreadable:
                  the case goes to a person; the tool never guesses (R-11).
  6. Distance     deps.registry.protected_areas() → 12 circles. For each:
                  edge = haversine(point, centre) − radius (negative = inside the area). Keep the nearest:
                  Greywater Mangrove Reserve, 447.5 m.
  7. Compare      within_buffer = edge_distance_m < buffer_m → 447.5 < 500 → true.
                  (On 25 June the clause would be v1, limit 300 → false.)
  8. Output       meta + nearest_area, edge_distance_m, inside_area, buffer_m, clause (citable, with page),
                  within_buffer, rule ("within_buffer = edge_distance_m < buffer_m").
  9. HTTP out     runner: 200 + JSON + one log line. Search or SQL down → 503, retryable.

TESTS (tests/tools/test_a2_registry_tools.py, offline: labels + registry CSVs + FakeSearch):
  - all 105 labelled packs: edge distance within 1 m, same clause version, same met / not-met verdict;
  - UC1-P1-009 vs UC1-P1-012: ~447 m is outside the 300 m buffer (v1) and inside the 500 m one (v2);
  - both RD-01 Art.6 versions in the corpus read as 300 and 500 (the R-11 check);
  - clause reworded with no number, or with two distances → 422 rule_unreadable;
  - latitude / longitude out of range → 400.
Exercise content: fictional data.
"""
from __future__ import annotations

import math
import re

from pydantic import Field

from src.tools.contracts import CallContext, Strict, ToolFailure, ToolMeta
from src.tools.search_rules import Clause, lookup_ids

NAME = "buffer_check"
BUFFER_CLAUSE = "RD-01 Art.6"
EARTH_RADIUS_M = 6_371_008.8          # mean Earth radius; the same value the data generator used
# "within 500 m", "within 1,000 metres", "within 300 meters"
LIMIT = re.compile(r"\bwithin\s+(\d[\d,]*(?:\.\d+)?)\s*(?:m|metres|meters)\b", re.IGNORECASE)


class BufferCheckInput(Strict):
    call_context: CallContext
    latitude: float = Field(ge=-90, le=90, description="Site latitude in decimal degrees (from the application form).")
    longitude: float = Field(ge=-180, le=180, description="Site longitude in decimal degrees.")


class ProtectedArea(Strict):
    protected_area_id: str
    name: str
    area_type: str


class BufferCheckOutput(Strict):
    meta: ToolMeta
    nearest_area: ProtectedArea
    edge_distance_m: float = Field(description="Distance to the area's edge in metres; negative = inside the area.")
    inside_area: bool
    buffer_m: float = Field(description="The limit read from the clause in force on the application date.")
    clause: Clause = Field(description="The buffer clause in force: cite this.")
    within_buffer: bool = Field(description="True = the site is closer than the limit (the requirement is not met).")
    rule: str = "within_buffer = edge_distance_m < buffer_m"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance over the Earth's surface (a sphere), in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def read_limit(text: str) -> float:
    """The one distance in the clause (D-056). Anything else is refused, never guessed (R-11)."""
    found = LIMIT.findall(text)
    if len(found) != 1:
        raise ToolFailure("rule_unreadable",
                          f"The buffer clause states {len(found)} distances where exactly one was expected; "
                          "a person must read it.")
    return float(found[0].replace(",", ""))


def nearest_area(areas: list[dict], lat: float, lon: float) -> tuple[dict, float]:
    """The protected area whose EDGE is nearest, and that edge distance in metres (negative = inside).
    Shared with find_precedents (distance band), so both tools measure the same way."""
    edge = lambda a: haversine_m(lat, lon, float(a["centre_latitude"]), float(a["centre_longitude"])) - float(a["radius_m"])
    best = min(areas, key=edge)
    return best, edge(best)


def buffer_check(inp: BufferCheckInput, deps) -> BufferCheckOutput:
    case = deps.cases.get(inp.call_context.case_id)
    clauses, _ = lookup_ids(deps.search, clause_ids=[BUFFER_CLAUSE], day=case.application_date,
                            permit_type=case.permit_type)
    if not clauses:
        raise ToolFailure("rule_unreadable", f"No {BUFFER_CLAUSE} is in force for this case's date and permit type.")
    clause = clauses[0]
    limit = read_limit(clause.text)

    areas = deps.registry.protected_areas()
    if not areas:
        raise ToolFailure.unavailable("No protected areas were returned by the registry.")
    nearest, d = nearest_area(areas, inp.latitude, inp.longitude)
    d = round(d, 1)
    return BufferCheckOutput(
        meta=ToolMeta.now(NAME),
        nearest_area=ProtectedArea(protected_area_id=nearest["protected_area_id"], name=nearest["name_en"],
                                   area_type=nearest["area_type"]),
        edge_distance_m=d, inside_area=d < 0, buffer_m=limit, clause=clause, within_buffer=d < limit,
    )
