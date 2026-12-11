"""The runtime's two real set-ups, built from infra/outputs-dev.json and your sign-in (Part D step D4b; D-037, D-083).

WHAT: two functions return a `workflow.Runtime` (the same workflow as the tests, other pieces plugged in):

      ai_check_runtime()   D4c, "does the real AI judge our cases right?". Real: chat-small (Foundry), AI Search
                           (rules by ID, the activity question, precedents), embeddings. Still the laptop's:
                           documents read from the labels (FactsExtract: no Document Intelligence cost), case facts
                           from the labels, registry CSVs, config seed, prompts from the repo files. Results stay in
                           memory: nothing is written to any database or ledger.
      recorded_runtime()   D4d, the recorded scenario runs (AG-001). Everything real: the tools are the deployed
                           func-tools, called over HTTPS with a token for the tools APP REGISTRATION
                           (app-permits-tools-api-dev; your account holds its Tools.Invoke role, D1); the tools reach
                           SQL, SharePoint, Document Intelligence and Search with THEIR managed identity
                           (id-func-tools-dev). The runtime itself writes work.* and the audit ledger in Azure SQL,
                           and reads the prompt register and the catalogue there, with your sign-in (the database
                           admin). In D5 the hosted agent's own identity replaces yours.
WHY:  one workflow, three set-ups (tests, AI check, recorded), so what was tested is what runs (D-083). The AI check
      changes ONE thing from the tests: the stand-in AI becomes the real one, so a difference is the model's.
      Secrets: none. Endpoints and names come from the deploy outputs; every call signs in with Entra (D-037).
TESTS (tests/agents/test_azure_wiring.py, offline): each set-up has the right pieces in each slot (real model and
      search, label documents and memory store for the AI check; HTTP tools, SQL store, SQL ledger, SQL prompt
      register for recorded runs), built with fake connections, no network.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from src.agents.workflow import Runtime

ROOT = Path(__file__).resolve().parents[2]


def outputs() -> dict:
    return {k: v["value"] for k, v in json.loads((ROOT / "infra" / "outputs-dev.json").read_text()).items()}


def sql_connect():
    """Azure SQL with your Entra sign-in (src/common/sql.py); server and database from the deploy outputs."""
    from src.common.sql import connect
    o = outputs()
    server, db = os.environ.get("SQL_SERVER", o["sqlServerFqdn"]), os.environ.get("SQL_DATABASE", o["sqlDatabaseName"])
    return lambda: connect(server, db)


def foundry_backend(credential=None):
    from src.agents.model_client import FoundryBackend
    # Not FOUNDRY_ENDPOINT: Foundry reserves FOUNDRY_* and AGENT_* names inside a hosted agent (D5); the endpoint
    # comes from the deploy outputs, which the image carries.
    return FoundryBackend(os.environ.get("PERMITS_FOUNDRY_ENDPOINT", outputs()["foundryEndpoint"]), credential=credential)


def ai_check_runtime(backend=None, search=None, embedder=None, precedents=None, deployment="chat-small") -> Runtime:
    from src.agents.fakes import FactsExtract, local_prompts
    from src.agents.requirements import SeedCatalogue
    from src.agents.store import MemoryStore
    from src.agents.tool_client import InProcess
    from src.common.audit_trail import MemorySink
    from src.tools.azure_clients import Embedder, SearchClient
    from src.tools.case_context import LabelsProvider
    from src.tools.config_source import SeedConfig
    from src.tools.document_source import LocalDocuments
    from src.tools.registry import Deps
    from src.tools.registry_source import CsvRegistry
    cases, config = LabelsProvider(), SeedConfig()
    deps = Deps(cases=cases, config=config, registry=CsvRegistry(), documents=LocalDocuments(),
                search=search or SearchClient(), embedder=embedder or Embedder(),
                precedents=precedents or SearchClient(index=os.environ.get("SEARCH_PRECEDENTS_INDEX", "precedents-dev")))
    return Runtime(store=MemoryStore(), sink=MemorySink(), transport=FactsExtract(InProcess(deps)),
                   backend=backend or foundry_backend(), prompts=local_prompts(deployment), catalogue=SeedCatalogue(),
                   config=config, cases=cases)


def recorded_runtime(connect=None, transport=None, backend=None, faults=None) -> Runtime:
    from src.agents.requirements import SqlCatalogue
    from src.agents.store import SqlStore
    from src.agents.tool_client import http_from_outputs
    from src.common.audit_trail import SqlSink
    from src.prompts.registry import SqlPromptRegistry
    from src.tools.case_context import SqlProvider
    from src.tools.config_source import SqlConfig
    connect = connect or sql_connect()
    return Runtime(store=SqlStore(connect), sink=SqlSink(connect), transport=transport or http_from_outputs(),
                   backend=backend or foundry_backend(), prompts=SqlPromptRegistry(connect),
                   catalogue=SqlCatalogue(connect), config=SqlConfig(connect), cases=SqlProvider(connect),
                   faults=dict(faults or {}))
