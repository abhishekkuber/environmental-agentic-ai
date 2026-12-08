"""The list of tools: one entry per tool, used by the runner, the Functions app and the OpenAPI writer.

WHAT: `ToolSpec` describes one tool: its name, the text an agent reads to decide when to use it, its
      input and output models, and the function that does the work. `TOOLS` is the list.
      `Deps` holds the clients a tool may use (case lookup now; Search and SQL in later steps).
WHY:  one list means the HTTP routes, the OpenAPI document and the tests can't disagree about which
      tools exist or what they accept (T2, T13). Adding a tool = writing its module + one line here.
Exercise content: fictional data.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Callable

from src.tools import buffer_check as bc
from src.tools import check_completeness as cc
from src.tools import find_precedents as fp
from src.tools import get_applicant_history as gah
from src.tools import get_case_context as gcc
from src.tools import search_rules as sr
from src.tools.case_context import CaseContextProvider, provider_from_env
from src.tools.contracts import Strict


@dataclass(frozen=True)
class ToolSpec:
    name: str
    summary: str          # one line, shown in tool lists
    description: str      # what an agent reads to decide WHEN to call the tool; say what it does NOT do too
    input_model: type[Strict]
    output_model: type[Strict]
    handler: Callable     # handler(input_model_instance, deps) -> output_model_instance


class Deps:
    """The clients tools use, created on first use and reused (a Function App keeps one per process).
    Tests pass their own (fake) objects instead: `Deps(cases=FakeProvider())`."""

    def __init__(self, cases: CaseContextProvider | None = None, search=None, embedder=None, registry=None,
                 config=None, precedents=None):
        self._cases, self._search, self._embedder, self._registry = cases, search, embedder, registry
        self._config, self._precedents = config, precedents

    @cached_property
    def precedents(self):
        """AI Search, precedents index (SEARCH_PRECEDENTS_INDEX, default precedents-dev)."""
        if self._precedents is not None:
            return self._precedents
        import os
        from src.tools.azure_clients import SearchClient
        return SearchClient(index=os.environ.get("SEARCH_PRECEDENTS_INDEX", "precedents-dev"))

    @cached_property
    def config(self):
        """Policy settings (checklist, thresholds): the seed file on the laptop, config.* tables in Azure (CONFIG_SOURCE)."""
        if self._config is not None:
            return self._config
        from src.tools.config_source import config_from_env
        return config_from_env()

    @cached_property
    def registry(self):
        """The Authority's registry: CSV files on the laptop, the SQL views in Azure (REGISTRY_SOURCE)."""
        if self._registry is not None:
            return self._registry
        from src.tools.registry_source import registry_from_env
        return registry_from_env()

    @cached_property
    def cases(self) -> CaseContextProvider:
        return self._cases or provider_from_env()

    @cached_property
    def search(self):
        """AI Search, rules index (src/tools/azure_clients.py). Imported here so tests never need Azure."""
        if self._search is not None:
            return self._search
        from src.tools.azure_clients import SearchClient
        return SearchClient()

    @cached_property
    def embedder(self):
        if self._embedder is not None:
            return self._embedder
        from src.tools.azure_clients import Embedder
        return Embedder()


TOOLS: list[ToolSpec] = [
    ToolSpec(
        name=gcc.NAME,
        summary="Get the trusted facts about a case.",
        description=("Returns the case's permit type, department, application date, applicant and site, "
                     "as recorded at intake. Use it to decide which checklist and which rules apply. "
                     "The application date here is the one that decides which rule version is in force; "
                     "never use a date written inside the application documents instead."),
        input_model=gcc.GetCaseContextInput,
        output_model=gcc.GetCaseContextOutput,
        handler=gcc.get_case_context,
    ),
    ToolSpec(
        name=sr.NAME,
        summary="Find rule clauses in force for this case, by question or by clause ID.",
        description=("Searches the Authority's rule documents and returns clauses word for word, with citation, "
                     "version, dates and page. Only versions in force on the case's application date, for its "
                     "permit type, are ever returned; the tool sets that filter itself. Ask EITHER with 'query' "
                     "(a plain question; results ranked, 'score' 0-4) OR with 'clause_ids' when you already know "
                     "the clause (e.g. 'RD-01 Art.6'; exact, no ranking). Clauses that a returned clause refers "
                     "to are added and marked 'via_reference'. Use one search per requirement. A low top score or "
                     "a clause that doesn't address the question means the rules may be silent: say 'cannot "
                     "determine' rather than stretch a clause. Cite 'clause_ref' and quote 'text' exactly."),
        input_model=sr.SearchRulesInput,
        output_model=sr.SearchRulesOutput,
        handler=sr.search_rules,
    ),
    ToolSpec(
        name=gah.NAME,
        summary="Get the registry history of the case's applicant.",
        description=("Returns the case's own applicant (type and registered name), their sites, licences with days "
                     "of validity left after the application date, prior decisions made before the application "
                     "date, open cases, and counts of prior refusals and open enforcement cases. Takes only the "
                     "case; it can't look up any other applicant. Read-only. Use it for history, licence and "
                     "risk facts; it does not judge compliance."),
        input_model=gah.GetApplicantHistoryInput,
        output_model=gah.GetApplicantHistoryOutput,
        handler=gah.get_applicant_history,
    ),
    ToolSpec(
        name=bc.NAME,
        summary="Check a site's distance to the nearest protected area against the buffer in force.",
        description=("Give the site's coordinates (from the application form). Returns the nearest protected area, "
                     "the distance to its edge in metres, the buffer limit taken from the RD-01 Art. 6 version in "
                     "force on the case's application date, the clause to cite, and 'within_buffer' (true = closer "
                     "than the limit, so the requirement is not met). The comparison is done by the tool; report it, "
                     "don't redo it. An error 'rule_unreadable' means a person must read the clause: stop and escalate."),
        input_model=bc.BufferCheckInput,
        output_model=bc.BufferCheckOutput,
        handler=bc.buffer_check,
    ),
    ToolSpec(
        name=cc.NAME,
        summary="Check the pack against the document checklist for its permit type.",
        description=("Give every classified document in the pack with its extracted fields (value and confidence). "
                     "For each checklist item of the case's permit type, returns present, missing or invalid with one "
                     "reason and the clause ID to cite; every cross-document problem (coordinates, quantities, plot, "
                     "licence) as 'issues'; fields below the confidence threshold for a person to confirm; the "
                     "verdict and the request-for-information lines. The checks are fixed rules from the Authority's "
                     "configuration: report the result, don't redo or soften it. It doesn't judge compliance with "
                     "the substantive rules (buffer, caps): use the other tools for that. 'rule_unreadable' means a "
                     "person must check the pack: stop and escalate."),
        input_model=cc.CheckCompletenessInput,
        output_model=cc.CheckCompletenessOutput,
        handler=cc.check_completeness,
    ),
    ToolSpec(
        name=fp.NAME,
        summary="Find up to 3 similar past decisions, as context only.",
        description=("Call AFTER the compliance findings are known. Give the activity and main quantity from the "
                     "application form and the findings (requirement + verdict). Returns up to 3 past decisions of "
                     "the same permit type, decided before the case's application date, ordered by similarity "
                     "(same activity, same outcome reason, distance band, quantity within 25%, land use), each with "
                     "'why_similar'. Precedents are context for the officer and the draft: never cite one as a rule, "
                     "never let one decide a finding. If 'cites_superseded' is true, say the rule it relied on has "
                     "changed."),
        input_model=fp.FindPrecedentsInput,
        output_model=fp.FindPrecedentsOutput,
        handler=fp.find_precedents,
    ),
]

BY_NAME: dict[str, ToolSpec] = {t.name: t for t in TOOLS}
