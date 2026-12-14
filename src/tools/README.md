# src/tools: the agents' tools (Phase 3, Part A) and the officer copilot's tools (Part G)

The agents (Part D) and the officer copilot (Part G) act through these tools. Each one does one job, takes and returns typed JSON, and enforces its own guardrails in code (D-012), so a prompt can't talk it out of them. Plan and rules: `docs/handoffs/2026-12-07-phase3a-tools.md` (tool design standard T1–T17). Exercise content: fictional data.

## The design standard (T1–T17)
Comments in the code cite these numbers. Full text with reasons: `docs/handoffs/2026-12-07-phase3a-tools.md` §1.

| # | Practice | Where you see it |
|---|---|---|
| T1 | Typed, strict input and output (unknown fields refused, ID patterns, value lists, number bounds) | `contracts.py`; every `*Input` model |
| T2 | The schema is the documentation: OpenAPI generated from the models | `openapi.py` → `func-tools/openapi.json` |
| T3 | One job per tool, clear verb-noun name | the catalogue (§1) |
| T4 | Trusted context from the system: tools take a case ID, look up date / permit type / applicant | `case_context.py`, D-052 |
| T5 | Guardrails in code, not in the prompt | in-force filter in `search_rules`, limit and comparison in `buffer_check` |
| T6 | Safe query building: SQL parameters, validated OData values, quotes doubled | `registry_source.py`, `search_rules._odata` |
| T7 | Least privilege, read-only | Search reader, SQL `agent_reader` |
| T8 | Data minimisation: only the fields a case needs | column lists in `registry_source.py`; SQL views |
| T9 | Provenance in every result (clause, version, page, score, tool version, time) | `ToolMeta`, `Clause` |
| T10 | Untrusted content marked as data | `untrusted_text` (A5), precedents "context only" (A4) |
| T11 | Typed errors with "retry or not", no stack traces or echoed input | `ToolError`, `runner.py` |
| T12 | Bounded retries and timeouts | `http.py` (3 tries, max 8 s wait) |
| T13 | Pure core, thin transport; clients injected | `Deps`, `function_app.py`, `fakes.py` |
| T14 | Deterministic, side-effect free | read-only tools; same input → same output |
| T15 | Observable: one structured log line per call, no document text | `runner.py` |
| T16 | Versioned contract; changed contract needs a version bump | `TOOL_VERSION`, OpenAPI version guard |
| T17 | No secrets: Entra tokens only, no function keys | `DefaultAzureCredential`, D-054 |

## Files

| File | What it does | Why (brief / decision) |
|---|---|---|
| `contracts.py` | Shared models: ID types with patterns, `CallContext`, `CaseContext`, `ToolMeta`, `ToolError`, `TOOL_VERSION` | Strict input, typed errors, provenance on every result (T1, T9, T11, T16) |
| `case_context.py` | Looks up a case's permit type, department and application date: from the labels now, from SQL view `work.v_case_context` after Part B (`CASE_CONTEXT_SOURCE`) | The date that picks the rule version comes from the system, never from the model or the pack (A-12, D-052, T4) |
| `http.py` | One way to call services: timeout, at most 3 tries on 429/503, typed failures | No hanging steps; failures reach the work queue (A8, T12) |
| `registry.py` | The tool list (`ToolSpec`) and the clients tools use (`Deps`) | One list drives the routes, the OpenAPI file and the tests (T2, T13) |
| `runner.py` | Raw JSON in → validate → call → typed error mapping → one log line → JSON out | Same validation, errors and logging for every tool (T1, T11, T15) |
| `openapi.py` | Generates `func-tools/openapi.json` from the models; refuses a changed contract under an unchanged version | Tools as Functions with OpenAPI (§2.3, §3.10); contract tests (§3.12) |
| `get_case_context.py` | Tool 1: the trusted case facts | Agents plan on what intake recorded (D-052) |
| `get_applicant_history.py`, `buffer_check.py`, `registry_source.py` | Tools 3–4: registry history of the case's own applicant; distance to the nearest protected area vs the limit read from the in-force clause. Registry from CSV (offline) or the SQL views (`REGISTRY_SOURCE`) | FR-1.11; D-056, R-11; T4, T6, T8 |
| `check_completeness.py`, `config_source.py` | Tool 5: checklist status per item, cross-document issues, low-confidence fields, verdict, RFI lines. Rules from `config.checklist_items` / `config.thresholds`: the seed file offline, SQL in Azure (`CONFIG_SOURCE`) | FR-1.4, FR-1.5; D-013; P2; A-20, A-27 |
| `find_precedents.py`, `../common/precedent_facts.py` | Tool 6: up to 3 earlier decisions, searched by activity + issue found (no district), re-ordered in code on typed facts (activity, outcome reason, distance band, quantity ±25%, land use); ties → same reason. Facts defined once for index and tool | FR-1.12; D-057; A-26; T10 |
| `extract_document.py`, `document_source.py`, `document_ai.py` | Tools 7–8: list the case's files; classify one file and extract its fields with confidence, legibility and a Prompt Shields check. Files from the local pack folder or SharePoint (`DOCUMENT_SOURCE`); thin Document Intelligence and Content Safety clients | FR-1.2, FR-1.3; D-058; A-20; T4, T10 |
| `generate_pack.py`, `draft_store.py`, `../common/word_template.py` | Tool 9: the draft decision pack or RFI letter from the versioned Word template in SharePoint `Templates`, saved as a new file in `Drafts` (never overwritten, nothing sent). Refuses a pack with both or neither of a recommendation and the "No AI recommendation" banner, a met/not-met finding without a clause, an RFI case as a pack. Store: local folders or SharePoint (`DRAFTING_STORE`); links to the rule PDF and the evidence file built by the tool | FR-1.6, FR-1.14; §3.8 (no send or issue), §3.10; D-101 to D-107; T4, T5 |
| `fakes.py` | Offline Search over the real 60 clauses, for tests | T13 |
| `search_rules.py`, `azure_clients.py` | Tool 2: in-force clauses by question or ID, with cross-references; thin Search and embedding clients | FR-1.7, FR-1.8; filter in code (D-012); P1, P3 |
| `copilot.py`, `officer.py` | The officer copilot's tools (Part G): `get_case_summary`, `get_finding_evidence`, `submit_review`. Called **as the officer** (their token through the copilot's connector): `officer.py` reads the sign-in name, `Review.Act` and the department roles; another department → 403 `not_your_department`, logged. Read run results through the SQL views `work.v_copilot_*`; one ledger row per call through `audit.record_copilot_event` (`infra/sql/copilot.sql`), written before anything is returned. `submit_review` checks the review and returns what the approval flow needs; it doesn't start or decide anything | FR-1.15, FR-1.16, A7, §3.10; D-121 to D-125, D-127 |
| `func-tools/function_app.py` | Thin HTTP layer: `POST /api/tools/<name>`, `GET /api/openapi.json` | Functions only transport; logic stays testable (T13). No function keys; Entra auth before deploy (D-054) |

## Tools so far

| Tool | Step | Status |
|---|---|---|
| `get_case_context` | A0 | Done |
| `search_rules` | A1 | Built; RB-003 (`eval/tool_retrieval.py`) deferred to save semantic quota |
| `get_applicant_history`, `buffer_check` | A2 | Built; checked against all 105 labelled packs; SQL source checked live (identical to the CSVs) |
| `check_completeness` | A3 | Built; 100% agreement with all 105 labelled packs (status and reason per item, verdict, RFI lines) |
| `find_precedents` | A4 | Built (D-057); PB-002 live: 20/20 gold cases ≥ 2 of 3 expected (PB-001: 6/20), stated as optimistic (shares the gold criteria) |
| `list_case_documents`, `extract_document` | A5 | Built (D-058); DI-001: 16/16 documents typed correctly, every labelled field equal; FR-1.2/1.3 run on all packs pending (paid) |
| `generate_pack` | Part E E2 | Built 2026-12-11 (D-101 to D-107): fills the Word template, saves a new draft in `Drafts/<department>/<case_id>/`; drafting rules enforced in code; 26 offline tests. Not deployed yet (E5) |
| `get_case_summary`, `get_finding_evidence`, `submit_review` (copilot) | Part G G1 | Built 2026-12-14 (D-121 to D-125): 35 offline tests, 12 against local SQL (A1 summary/evidence/submit, A2 RFI, A5 no letter, A7 refusal logged, procedure refusals, role grants). Review state from the ledger (decided runs refused). TOOL_VERSION 0.10.1; deployed 2026-12-14, TS-002 passed |

## Run

```bash
.venv/bin/python -m pytest -q tests/tools            # no network, no Azure
.venv/bin/python -m src.tools.openapi --write        # after changing any model (bump TOOL_VERSION if the contract changed)
cd func-tools && cp local.settings.example.json local.settings.json   # once
source ../.venv/bin/activate && func start           # then:
curl -X POST localhost:7071/api/tools/get_case_context -d '{"call_context":{"case_id":"UC1-P1-012"}}'
```

## Adding a tool
1. `src/tools/<name>.py` (a copilot tool: `audience="officer"` in `COPILOT_TOOLS`, no `call_context`, `handler(inp, deps, officer)`): a module docstring with WHAT, WHY and a **FLOW** section (a real example traced from HTTP in to HTTP out: validation, lookups, external calls, output, errors); then a short **TESTS** section (which test file, and one line per thing it checks); input model (starts with `call_context: CallContext`), output model (starts with `meta: ToolMeta`), and `handler(inp, deps)`. Raise `ToolFailure` for expected problems.
2. One `ToolSpec` line in `registry.py`. The description says when to use it and what it does *not* do.
3. Tests in `tests/tools/`, then `python -m src.tools.openapi --write`.
