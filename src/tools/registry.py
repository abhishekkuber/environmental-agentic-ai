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

    def __init__(self, cases: CaseContextProvider | None = None, search=None, embedder=None):
        self._cases, self._search, self._embedder = cases, search, embedder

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
]

BY_NAME: dict[str, ToolSpec] = {t.name: t for t in TOOLS}
