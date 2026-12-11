"""The real set-ups (D4b), built offline: the right piece in each slot, no network.

TESTS: see the TESTS section of src/agents/azure.py; eval/agent_runs.py's plan.
Exercise content: fictional data.
"""
from __future__ import annotations

from src.agents import azure
from src.agents.fakes import FactsExtract
from src.agents.model_client import FakeBackend, FoundryBackend
from src.agents.requirements import SeedCatalogue, SqlCatalogue
from src.agents.store import MemoryStore, SqlStore
from src.agents.tool_client import Http, InProcess
from src.common.audit_trail import MemorySink, SqlSink
from src.prompts.registry import MemoryPromptRegistry, SqlPromptRegistry
from src.tools.azure_clients import Embedder, SearchClient
from src.tools.case_context import LabelsProvider, SqlProvider
from src.tools.config_source import SeedConfig, SqlConfig


def test_ai_check_changes_only_the_model_and_search():
    rt = azure.ai_check_runtime(backend=FakeBackend(lambda *a: {}))
    assert isinstance(rt.transport, FactsExtract) and isinstance(rt.transport.inner, InProcess)   # documents: labels
    deps = rt.transport.inner.deps
    assert isinstance(deps.search, SearchClient) and isinstance(deps.embedder, Embedder)       # real search
    assert deps.precedents.index == "precedents-dev" and deps.search.index == "rules-dev"
    assert isinstance(rt.store, MemoryStore) and isinstance(rt.sink, MemorySink)               # nothing written
    assert isinstance(rt.prompts, MemoryPromptRegistry) and isinstance(rt.cases, LabelsProvider)
    assert isinstance(rt.catalogue, SeedCatalogue) and isinstance(rt.config, SeedConfig)


def test_ai_check_default_model_is_foundry():
    assert isinstance(azure.ai_check_runtime().backend, FoundryBackend)


def test_recorded_everything_real_and_in_azure_sql():
    connect = lambda: None
    rt = azure.recorded_runtime(connect=connect, faults={"extract_document": "upstream_unavailable"})
    assert isinstance(rt.transport, Http) and rt.transport.base.endswith(".azurewebsites.net/api")
    assert isinstance(rt.backend, FoundryBackend) and rt.backend.endpoint.endswith(".cognitiveservices.azure.com/")
    assert isinstance(rt.store, SqlStore) and isinstance(rt.sink, SqlSink)
    assert isinstance(rt.prompts, SqlPromptRegistry) and isinstance(rt.catalogue, SqlCatalogue)
    assert isinstance(rt.config, SqlConfig) and isinstance(rt.cases, SqlProvider)
    assert rt.faults == {"extract_document": "upstream_unavailable"}


def test_plan_counts_pages_queries_and_calls():
    from eval.agent_runs import plan
    p = plan(["A1", "A2", "A8"])
    assert p == {"scenarios": ["A1", "A2", "A8"], "document_pages_recorded": 18, "semantic_queries": 1,
                 "model_calls_about": 5}
