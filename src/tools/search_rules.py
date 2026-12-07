"""Tool `search_rules`: rule clauses in force on the case's application date (FR-1.7, FR-1.8; D-012; P1).

WHAT: two ways to ask, one way to answer.
        by question   hybrid (keyword + vector) + semantic re-ranking, the production mode of RB-001;
        by clause ID  an exact lookup ("RD-01 Art.6"), no ranking: returns the version in force.
      Both use the in-force filter, built HERE from the case's date and permit type (looked up by
      case ID, D-052). The caller can't set or loosen it.
      Then one level of cross-references is followed: if a returned clause says "the one set in
      RD-01 Art. 6", that clause is added (marked `via_reference`).
WHY:  - The filter is the only reliable protection against superseded versions: without it, 96-100%
        of the 25 trap questions pulled in the old 300 m clause (RB-001). In code, a prompt can't skip it.
      - Lookup by ID fixes the buffer misses (P1): when a tool already knows which rule it needs
        (buffer_check needs RD-01 Art. 6), it shouldn't depend on ranking.
      - Both cross-references in the corpus point at clauses the baseline missed (RD-06 Art. 2 →
        RD-01 Art. 6; RD-01 Art. 9 → RD-05 Art. 2).
`search_text`, `lookup_ids` and `follow_references` take the date and permit type directly, so the
evaluation (eval/tool_retrieval.py) runs exactly this code on its test questions.

FLOW (real example: case UC1-P1-012, PT-1, submitted 12 October 2026):

  1. HTTP in       POST /api/tools/search_rules
                   {"call_context": {"case_id": "UC1-P1-012"}, "query": "how far from a wetland?"}
                       func-tools/function_app.py hands the raw body to the runner (no logic there).
  2. Validate      runner.run_tool → SearchRulesInput.model_validate_json
                       - case_id matches the UC1-… pattern; query 3-500 characters; top 1-10 (default 5);
                       - exactly one of `query` / `clause_ids` (_one_way_to_ask);
                       - any extra field, e.g. "application_date", → 400 invalid_input. Nothing below runs.
  3. Case facts    search_rules() → deps.cases.get("UC1-P1-012")
                       → CaseContext(permit_type="PT-1", application_date=2026-10-12, ...)
                       (labels file now, SQL view work.v_case_context after Part B; unknown case → 404).
  4. Filter        in_force_filter(2026-10-12, "PT-1") →
                       "permit_types/any(p: p eq 'PT-1') and language eq 'en'
                        and effective_from le 2026-10-12T00:00:00Z
                        and (effective_to eq null or effective_to gt 2026-10-12T00:00:00Z)"
  5a. By question  search_text():
                       embedder.embed(query) → 3,072 numbers (Foundry `embedding` deployment)
                       → one Search request: keyword text + vector + semantic re-rank + the filter, top 5
                       → AI Search filters FIRST (only in-force PT-1 clauses), then ranks
                       → 5 hits, each turned into a Clause by _clause() (timestamps → dates, score 0-4).
  5b. By clause ID {"clause_ids": ["RD-01 Art.6"]} instead: lookup_ids():
                       → filter "search.in(clause_id, 'RD-01 Art.6', '|') and <the in-force filter>"
                       → exactly the version in force: RD-01 Art.6 v2 ("within 500 m"); no ranking, score empty.
                       IDs with no in-force version (e.g. a PT-2 rule for this PT-1 case) → not_found_ids.
  6. References    follow_references(): scan each returned text for "RD-nn Art. n".
                       RD-06 Art.2 says "...the one set in RD-01 Art. 6" → if RD-01 Art.6 isn't already in
                       the list, lookup_ids() fetches its in-force version, marked via_reference="RD-06 Art.2 v1".
                       One level only; never a duplicate.
  7. Output        SearchRulesOutput: meta (tool, version, time), mode, filter_applied (for the audit row,
                   D-053), clauses (ranked first, then references), not_found_ids.
  8. HTTP out      runner: 200 + JSON, and one log line {tool, case_id, outcome, duration}.
                   Search or the model busy/down → call_json retries (max 3 tries) → else 503/429, retryable.

TESTS (tests/tools/test_search_rules.py, offline over the real 60 clauses via FakeSearch):
  - the in-force filter on both sides of the 1 July 2026 switch; no permit condition for cross-cutting questions;
  - quotes in IDs doubled in OData; the caller can't pass a date or a filter (400);
  - exactly one of query / clause_ids, top 1–10 (400 otherwise);
  - RD-01 Art.6 by ID → v1 "300 m" for UC1-P1-009, v2 "500 m" for UC1-P1-012;
  - unknown clause → not_found_ids (never invented); a PT-2-only clause isn't returned for a PT-1 case;
  - question mode sends hybrid + semantic with the filter (the production request body);
  - RD-06 Art.2 brings in RD-01 Art.6 via_reference, one level, no duplicates; unknown case → 404.
Exercise content: fictional data.
"""
from __future__ import annotations

import re
from datetime import date

from pydantic import Field, model_validator

from src.tools.contracts import CallContext, ClauseId, Strict, ToolMeta

NAME = "search_rules"
RULES_LANGUAGE = "en"   # the rule corpus is English only for now (D-020: secondary language deferred)
SELECT = ("id,clause_id,clause_ref,doc_id,doc_title,article,title,version,effective_from,effective_to,"
          "permit_types,text,source_path,page")
# "RD-01 Art. 6", "RD-01 Art.6", "RD-01 Art 6" in a clause's text → a cross-reference.
REFERENCE = re.compile(r"\b(RD-\d{2})\s+Art\.?\s*(\d{1,3})\b")


class SearchRulesInput(Strict):
    """Give EITHER a question OR clause IDs. The date and permit type come from the case, not from here."""
    call_context: CallContext
    query: str | None = Field(None, min_length=3, max_length=500,
                              description="A question about the rules, in plain words.")
    clause_ids: list[ClauseId] | None = Field(None, min_length=1, max_length=10,
                                              description="Exact clauses to fetch, without version, e.g. 'RD-01 Art.6'.")
    top: int = Field(5, ge=1, le=10, description="How many ranked clauses to return for a question.")

    @model_validator(mode="after")
    def _one_way_to_ask(self):
        if (self.query is None) == (self.clause_ids is None):
            raise ValueError("give exactly one of 'query' or 'clause_ids'")
        return self


class Clause(Strict):
    """One rule clause as the agent may cite it (T9): reference, version, dates, verbatim text, page."""
    clause_ref: str = Field(description="What to cite, e.g. 'RD-01 Art.6 v2'.")
    clause_id: str
    doc_id: str
    doc_title: str
    article: str
    title: str
    version: str
    effective_from: date
    effective_to: date | None = Field(description="First day it no longer applies; empty = still in force.")
    permit_types: list[str]
    text: str = Field(description="The clause word for word. Quotes must match it exactly.")
    source_path: str = Field(description="The PDF in SharePoint a citation links to.")
    page: int
    score: float | None = Field(description="Semantic relevance 0-4 for question searches; empty for lookups.")
    via_reference: str | None = Field(None, description="Set when added because another clause refers to it.")


class SearchRulesOutput(Strict):
    meta: ToolMeta
    mode: str = Field(description="'hybrid+semantic' for a question, 'id_lookup' for clause IDs.")
    filter_applied: str = Field(description="The in-force filter the tool used (for the audit record).")
    clauses: list[Clause] = Field(description="Ranked clauses first, then any added through references.")
    not_found_ids: list[str] = Field(default_factory=list,
                                     description="Requested clause IDs with no version in force for this case.")


# ---------- the filter (T5, T6) ----------
def _odata(value: str) -> str:
    """A string literal for an OData filter: wrapped in quotes, inner quotes doubled. The values are
    already pattern-checked; this is a second lock."""
    return "'" + value.replace("'", "''") + "'"


def in_force_filter(day: date, permit_type: str | None) -> str:
    """The brief's filter (§3.9): permit type, language, and in force on the application date.
    permit_type None = no permit condition (used only by the evaluation's cross-cutting questions)."""
    d = f"{day.isoformat()}T00:00:00Z"
    parts = [] if permit_type is None else [f"permit_types/any(p: p eq {_odata(permit_type)})"]
    parts += [f"language eq {_odata(RULES_LANGUAGE)}", f"effective_from le {d}",
              f"(effective_to eq null or effective_to gt {d})"]
    return " and ".join(parts)


def _clause(hit: dict, via: str | None = None) -> Clause:
    """An index document → a Clause. Search returns dates as '2026-07-01T00:00:00Z'."""
    day = lambda v: date.fromisoformat(v[:10]) if v else None
    return Clause(clause_ref=hit["clause_ref"], clause_id=hit["clause_id"], doc_id=hit["doc_id"],
                  doc_title=hit["doc_title"], article=hit["article"], title=hit["title"],
                  version=hit["version"], effective_from=day(hit["effective_from"]),
                  effective_to=day(hit.get("effective_to")), permit_types=hit["permit_types"],
                  text=hit["text"], source_path=hit["source_path"], page=hit["page"],
                  score=hit.get("@search.rerankerScore"), via_reference=via)


# ---------- the three operations ----------
def search_text(search, embedder, *, query: str, top: int, day: date, permit_type: str | None) -> list[Clause]:
    """Hybrid + semantic with the filter inside the query (filter first, then rank)."""
    body = {
        "search": query,                                                  # keyword half (BM25)
        "vectorQueries": [{"kind": "vector", "vector": embedder.embed(query),   # vector half
                           "fields": "text_vector", "k": 50}],
        "queryType": "semantic", "semanticConfiguration": "rules-semantic",     # re-rank the merged list
        "filter": in_force_filter(day, permit_type),
        "top": top, "select": SELECT,
    }
    return [_clause(h) for h in search.query(body)]


def lookup_ids(search, *, clause_ids: list[str], day: date, permit_type: str | None,
               via: str | None = None) -> tuple[list[Clause], list[str]]:
    """Exact lookup: the in-force version of each clause ID, no ranking. Returns (clauses, IDs not found)."""
    # search.in(field, 'a|b', '|') = "field is one of a, b": one request for several IDs.
    ids = "|".join(clause_ids)
    body = {"search": "*", "filter": f"search.in(clause_id, {_odata(ids)}, '|') and {in_force_filter(day, permit_type)}",
            "top": len(clause_ids), "select": SELECT}
    found = [_clause(h, via) for h in search.query(body)]
    order = {cid: i for i, cid in enumerate(clause_ids)}
    found.sort(key=lambda c: order.get(c.clause_id, 99))                 # same order as asked
    missing = [cid for cid in clause_ids if cid not in {c.clause_id for c in found}]
    return found, missing


def follow_references(search, clauses: list[Clause], *, day: date, permit_type: str | None) -> list[Clause]:
    """Add the clauses that the returned clauses point to.

    Why: some clauses don't hold the answer themselves; they point elsewhere. RD-06 Art. 2 ("Measuring
    the distance") ends with "The buffer distance that applies is the one set in RD-01 Art. 6." Search
    often finds RD-06 Art. 2 for buffer questions, but the number (300 m / 500 m) is in RD-01 Art. 6.
    Without this step the agent could get "the limit is somewhere else" and never see the limit.

    What it does, in four steps:
      1. Read the text of every clause about to be returned, looking for mentions like "RD-01 Art. 6".
      2. For each mention, check whether that clause is already in the results; if so, do nothing.
      3. If not, fetch it by its ID with the SAME in-force filter (lookup_ids), so a case submitted on
         12 October 2026 gets RD-01 Art. 6 v2 (500 m), never the old v1 (300 m).
      4. Add it at the end of the results, marked via_reference="RD-06 Art.2 v1": "not a search hit;
         added because RD-06 Art. 2 points to it", so the agent and the officer can tell the two apart.

    One level only: if an added clause points somewhere else again, that second pointer is NOT followed,
    so the answer stays short and predictable (no chains, no loops). Never a duplicate.
    Like a clerk who reads "see clause 14", staples clause 14 on, but doesn't chase what clause 14 mentions.
    The corpus has two such pointers today: RD-06 Art. 2 → RD-01 Art. 6, and RD-01 Art. 9 → RD-05 Art. 2."""
    have = {c.clause_id for c in clauses}
    wanted: dict[str, str] = {}                                           # referenced id -> who refers to it
    for c in clauses:
        for doc, art in REFERENCE.findall(c.text):
            ref = f"{doc} Art.{art}"
            if ref not in have and ref not in wanted:
                wanted[ref] = c.clause_ref
    added = []
    for ref, source in wanted.items():
        found, _ = lookup_ids(search, clause_ids=[ref], day=day, permit_type=permit_type, via=source)
        added += found
    return added


def search_rules(inp: SearchRulesInput, deps) -> SearchRulesOutput:
    case = deps.cases.get(inp.call_context.case_id)                       # trusted date and permit type (D-052)
    day, permit = case.application_date, case.permit_type
    if inp.query is not None:
        mode = "hybrid+semantic"
        clauses, missing = search_text(deps.search, deps.embedder, query=inp.query, top=inp.top,
                                       day=day, permit_type=permit), []
    else:
        mode = "id_lookup"
        clauses, missing = lookup_ids(deps.search, clause_ids=list(inp.clause_ids), day=day, permit_type=permit)
    clauses += follow_references(deps.search, clauses, day=day, permit_type=permit)
    return SearchRulesOutput(meta=ToolMeta.now(NAME), mode=mode, filter_applied=in_force_filter(day, permit),
                             clauses=clauses, not_found_ids=missing)
