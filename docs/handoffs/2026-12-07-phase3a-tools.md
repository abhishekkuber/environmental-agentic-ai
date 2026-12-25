---
status: Done (2026-12-08; A0–A5, A6 moved to Part D by D-059; RB-003 deferred, stated in the evaluation report; parent handoff Done 2026-12-16)
created: 2026-12-07
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part A)
decisions: [D-012, D-013, D-014, D-031, D-036, D-037, D-044, D-051; new ones listed in A-Dec below]
open_questions: [Q-14 (closed: D-058), Q-16 (closed: D-057)]
brief: [§3.7 FR-1.2 to FR-1.5, FR-1.7, FR-1.8, FR-1.11, FR-1.12; §3.8 tool catalogue; §3.9; §3.10 (OpenAPI tools); §3.11; §2.4; §2.6]
inputs: [eval/README.md §9 (problems P1–P5), docs/schema.sql, data/output/labels/ (105 labelled packs), data/output/rules/config_seed.sql]
---

# Handoff: Phase 3 Part A, the agents' tools

## Goal
Build the tools the agents will call (the brief's tool catalogue, §3.8; architecture doc §8). Each tool:
- does one job;
- has typed inputs and outputs and an OpenAPI description (§3.10);
- enforces its own guardrails in code, not in a prompt (D-012).

The tools run as plain Python first, tested against the synthetic data. Then they are deployed together to `func-tools`, running as its managed identity (D-037).

**Why tools before agents.** Everything else calls them: the agents (Part D), intake (Part B) and the copilot (Part G). Every tool here can be tested without a language model, so its correctness is settled before any prompt exists. That is how the brief's "grounding enforced in code" works in practice.

**Out of scope:**
- The agents and prompts (Part D).
- Writing to `work` or `audit` (Part C; see A-Dec 2).
- Drafting (Part E).
- The copilot tools `get_case_summary`, `get_finding_evidence` and `submit_review` (Part G).

## 1. The tool design standard (applies to every tool)
These are the practices each tool follows, and why. Every tool's tests check them.

| # | Practice | What it means here | Why |
|---|---|---|---|
| T1 | **Typed input and output** | One Pydantic v2 model for the input, one for the output. `extra="forbid"` (unknown fields are refused), `Literal` for fixed values (`"PT-1" \| "PT-2"`), regex patterns for IDs (`^APP-\d{4}$`), bounds on numbers (`top: int = Field(5, ge=1, le=10)`) | The model's tool call is checked before any code runs. A malformed or invented argument is refused, not guessed at (§3.11) |
| T2 | **The schema is the documentation** | Each model and field has a `description`. The OpenAPI document is **generated** from the models (`model_json_schema()`), never written by hand | The agent reads these descriptions to decide when and how to call the tool. One source means the code and the description can't drift (§3.10) |
| T3 | **One job, a clear name** | `search_rules` searches rules; it doesn't also judge compliance. Names are verbs plus nouns | Small tools are easier to test, secure and explain; the agent picks the right one more reliably |
| T4 | **Trusted context comes from the system, not the model** | Tools take a `case_id`. The application date, permit type and department are read from the case record (A-Dec 1), never taken from the model's arguments | The model (or an injected document) can't move the date to get the old 300 m rule, or ask about another department's case (A-12, D-012, §3.11) |
| T5 | **Guardrails in code** | The in-force filter, the "context only" label on precedents, the field allow-lists in SQL results and the buffer threshold all live in the tool | A prompt can be ignored; code can't (D-012) |
| T6 | **Safe query building** | SQL: parameters only (`?`), never string building. OData filters: built only from validated values (enums, dates, IDs matching a pattern), with quotes escaped | Stops injection through a tool argument (§3.11; CLAUDE.md) |
| T7 | **Least privilege, read-only** | Every Part A tool only reads: Search reader, SQL `agent_reader` (views and `config` only), Document Intelligence user | A tool can't change a case even if misused (§2.4 principle 3) |
| T8 | **Data minimisation** | Return only the fields a case needs. The SQL views already omit nationality and ID numbers; results add no email or phone | Personal data isn't sent to the model when it isn't needed (§3.11 privacy) |
| T9 | **Provenance in every result** | Rule results carry `clause_ref`, `version`, `effective_from`/`to`, `source_path`, `page`, `score`; SQL results carry the row IDs; every result carries `tool_version` and `retrieved_at` | The agent can cite, the officer can check, and the audit row (Part C) can replay the step (FR-1.9, FR-1.19) |
| T10 | **Untrusted content is marked as data** | Document text comes back in a field named `untrusted_text`, with the delimiters the agent prompt will use. Precedents carry `usage: "context_only_not_a_rule"` | Text from applicants is never treated as instructions (A4, §3.11); precedents are never cited as rules (FR-1.12) |
| T11 | **Typed errors, not crashes** | On failure, return `ToolError {code, message, retryable}`. Codes: `invalid_input`, `not_found`, `forbidden`, `upstream_unavailable`, `rate_limited`, `rule_unreadable` (D-056). "Found nothing" is a normal empty result, not an error. No stack traces or internal names go to the model | The supervisor can retry what is retryable (max 2, architecture §7) and send the rest to the work queue (A8) |
| T12 | **Bounded retries and timeouts** | One shared HTTP helper: a timeout per call, at most 3 tries with backoff on 429/503, then `upstream_unavailable` | No step hangs. Failures are reported, not hidden (A8) |
| T13 | **Pure core, thin transport** | `src/tools/<tool>.py` holds the logic, taking its clients as arguments (dependency injection). `func-tools/function_app.py` only parses the HTTP request, calls the core and returns JSON | The same code runs in tests (with fakes), locally and in Azure; the Functions layer has no logic to test |
| T14 | **Deterministic and side-effect free** | The same input and the same index or data give the same output; reads only | Re-runs are safe; evaluations can be compared (06) |
| T15 | **Observable** | Each call takes a `call_context {case_id, run_id, step_id}` and logs one structured line (tool, duration, result count, error code) to Application Insights; no document text or personal data in logs | The run can be traced end to end without leaking data (§3.12 operations) |
| T16 | **Versioned contract** | `tool_version` (semver) in every output and in the OpenAPI document. A snapshot test fails if the generated schema changes without a version bump | The agents and the copilot connector rely on the contract; changes are visible (§5.3) |
| T17 | **No secrets** | `DefaultAzureCredential` only: `az login` locally, the managed identity in Azure. No function keys (A-Dec 3) | D-037; CLAUDE.md rule 1 |

## 2. Layout
```text
src/tools/
  __init__.py
  contracts.py        # shared models: CallContext, CaseContext, ToolError, Provenance; TOOL_VERSION
  case_context.py     # A-Dec 1: reads the trusted case record (SQL), or the labels file in tests
  http.py             # T12: timeouts, bounded retries, error mapping
  search_rules.py
  get_applicant_history.py
  buffer_check.py
  check_completeness.py
  find_precedents.py      # after Q-16
  extract_document.py     # after Q-14
  openapi.py          # builds openapi.json from the models (T2)
func-tools/
  function_app.py     # one HTTP route per tool; parse → call core → JSON (T13)
  host.json, requirements.txt
  openapi.json        # generated; checked in; snapshot-tested (T16)
tests/tools/          # one test file per tool + test_contracts.py (T1, T2, T11, T16)
```
New dependencies: `pydantic` (v2) and `azure-functions`, added to `requirements.in`.

## 3. Decisions needed (A-Dec), with recommendations

| # | Question | Recommendation | Needed before |
|---|---|---|---|
| A-Dec 1 → **D-052 accepted**: view `work.v_case_context` | **Where do tools get the case's date, permit type and department?** `agent_reader` can't read `work`, and `work.submissions` is empty until Part B | A view `work.v_case_context` (`case_id, permit_type, department, application_date, applicant_id, site_id, language`) with `GRANT SELECT` for `agent_reader` (in `schema.sql` and `infra/sql/`, recorded in 07). Before Part B, tests use a `CaseContext` provider that reads `data/output/labels/` (it has `application_date`, `department` and the permit type per case) | A0 |
| A-Dec 2 → **D-053 accepted** | **Who writes the audit row for a tool call?** The tools identity is read-only by design | The agent runtime writes it (it has `agent_writer`). Tools return everything the row needs (T9, T15). Confirm in Part C | A0 (shapes the outputs) |
| A-Dec 3 → **D-054 accepted** | **How do callers authenticate to `func-tools`?** Function keys are secrets (D-037) | Built-in App Service authentication with Entra ID: an app registration for the tools API, callers limited to the agent runtime's identity (and later the copilot through OBO, Part G). Needs a new D-0nn, a 07 entry and your approval for the app registration | A6 |
| A-Dec 4 → **D-055 accepted** | **Query embeddings at run time** (no vectorizer on the Free tier, R-10) | Grant `id-func-tools-dev` **Cognitive Services OpenAI User** on the Foundry resource (Bicep, what-if first). Locally your own sign-in already works | A6 |
| A-Dec 5 → **D-056 accepted** (option c, accepted risk R-11) | **`buffer_check` threshold** | Take the in-force RD-01 Art. 6 by ID (P1) and read the distance from its text with a pattern (exactly one `<number> m`). None or several → `ToolError rule_unreadable` → work queue, never a guess. Test: reads 300 from v1 and 500 from v2; verdicts match the 105 labels. No config row to maintain | A2 |

## 4. Steps

### A0: the skeleton and the shared contract
- **Build:**
  - `contracts.py`, `case_context.py`, `http.py`, `openapi.py`;
  - an empty `func-tools/function_app.py`;
  - `func start` runs locally.
- **Tests:**
  - an unknown field is refused (T1);
  - a bad ID pattern is refused;
  - the error codes serialise (T11);
  - the OpenAPI document is generated and matches the snapshot (T2, T16).
- **Stop point:** show the contract models before building tools on them.

### A1: `search_rules` (FR-1.7, FR-1.8; D-012; P1)

| | Fields |
|---|---|
| **Input** | `call_context`; `query: str` (1–500 characters); `top: int = 5` (1–10); optional `clause_ids: list[str]` (each `^RD-\d{2} Art\.\d+$`) for **lookup by ID** |
| **Output** | `clauses: list[{clause_ref, doc_id, doc_title, article, title, version, effective_from, effective_to, permit_types, text, source_path, page, score}]`, `filter_applied: str`, `mode: "hybrid+semantic" \| "id_lookup"`, `tool_version`, `retrieved_at` |

- **Behaviour:**
  - Reads the date and permit type from `CaseContext` and builds the in-force filter itself.
  - Search mode: hybrid + semantic, the production mode of RB-001.
  - With `clause_ids`, it runs a filter-only query (`clause_id eq …` plus the in-force filter) and returns the version in force. No ranking.
  - Follows cross-references (P1): if a returned clause's text names another clause ("set in RD-01 Art. 6"), it adds that clause by ID (one level, in force, marked `via_reference`).
- **Moves out of `eval/`** into the tool: the filter code and the query-vector code (`embed`). The baseline script then calls the tool, so evaluation measures what production runs.
- **Tests (no network):**
  - the filter for PT-1/PT-2, for "any", and for dates on both sides of 1 July 2026;
  - a quote in an argument is escaped;
  - ID lookup returns v1 on 30 June and v2 on 1 July;
  - a cross-reference adds RD-01 Art. 6.
- **Check (network, read-only, about 330 semantic queries):**
  - re-run `eval/retrieval_baseline.py` through the tool;
  - recall@5 ≥ **0.957**, superseded **0**;
  - the 4 buffer misses (RQ-034, 095, 103, 104) re-checked;
  - record as RB-003 in 06.
- **Stop point:** before the full re-run (it uses about a third of the month's free semantic quota).

### A2: `get_applicant_history` and `buffer_check` (FR-1.11; A-18; P1)
**`get_applicant_history`**

| | Fields |
|---|---|
| **Input** | `call_context`, `applicant_id` (pattern), optional `site_id` |
| **Output** | Applicant summary (`v_applicant_history`); licences (`v_site_licences`) with `days_valid_after_application`, computed against the case date; prior decisions (`v_prior_decisions`), only those decided **before** the application date; open cases (`v_open_cases`) |

- Parameterised SQL only; `agent_reader`.
- **Scope check:** `applicant_id` (and `site_id`) must be the ones on the case record. A different applicant is refused with `forbidden`, so the tool can't be used to browse other applicants (T4).

**`buffer_check`**

| | Fields |
|---|---|
| **Input** | `call_context`; `site_id` or `{latitude, longitude}` (bounded ranges) |
| **Output** | Nearest protected area (`id`, `name`, `area_type`), `edge_distance_m`, `buffer_m`, `clause_ref` (in-force RD-01 Art. 6), `within_buffer: bool` |

- `edge_distance_m` = haversine distance to the area's centre minus its radius (A-18).
- `buffer_m` is read from the in-force clause's text (D-056); an unreadable clause returns `rule_unreadable` (R-11).

**Tests:**
- **Oracle:** the 105 labelled packs. The `buffer_distance` finding's `edge_distance_m` matches within 1 m, and its verdict matches.
- Licence validity matches the `licence_validity` findings.
- No personal fields beyond the view.

### A3: `check_completeness` (FR-1.4, FR-1.5; D-013; P2)

| | Fields |
|---|---|
| **Input** | `call_context`; `documents: list[{doc_type, fields: {name: {value, confidence}}}]`. In this step the fields come from the labels, standing in for `extract_document` |
| **Output** | Per checklist item (`config.checklist_items`): `present \| missing \| invalid`, with reasons and `source_clause_id`; `issues: list[{check, fields, values, clause_ref}]` |

- **Rules only, no model** (D-013). Thresholds come from `config.thresholds`.
- **Validation checks:**
  - formats;
  - certificate expiry against the case date;
  - coordinates within `coord_tolerance_m` across documents;
  - the same value across documents (the consistency check, which **cites RD-07 Art. 5 by ID**: P2);
  - fields with confidence below `low_conf_field` are flagged.
- **Oracle:** `completeness` and `completeness_reasons` in the 105 labels.
- **Target:** ≥ 95% agreement per item (FR-1.5), reported in 06.

### A4: `find_precedents` (FR-1.12; Q-16; P5)
**Q-16 decided (2026-12-08): D-057**, (a) + (b), ties broken on the same outcome reason.
- **Query:** search on the activity plus the issue found, with no district.
- **Index:** add numeric fields to `precedents.json` (quantity, distance band, decision driver) and rebuild (60 rows, about €0).
- **Ranking:** re-order the top results in code by closeness; ties → same outcome reason first.
- **Stated:** the re-ranker shares criteria with the gold rule (A-26), so PB-002 is optimistic; the FR-1.12 result is reviewer judgement (Phase 4).

| | Fields |
|---|---|
| **Input** | `call_context`, `activity`, `issues: list[str]`, optional quantities |
| **Output** | Up to 3 precedents with `usage: "context_only_not_a_rule"` (T10), only decisions dated before the application date, plus `why_similar` |

**Check:**
- Design on 10 of the 20 gold cases, then measure on the other 10 (no tuning to the test).
- Record as PB-002.

### A5: `extract_document` (FR-1.2, FR-1.3; Q-14)
**Q-14 decided (2026-12-08): D-058**, option (a): `id-func-tools-dev` reads the document from SharePoint itself; narrowest Graph scope that works for a managed identity (list-level if supported). The path comes from the case record, never from the model. Microsoft Learn confirms list-level app-only grants (`Lists.SelectedOperations.Selected`, read on `Applications` only); the grant is made and tested with A6 in Part D. In A5 the tool reads the local pack PDFs (`DOCUMENT_SOURCE=local`); the SharePoint source is built and tested against a fake. Then a small Document Intelligence check on 3 sample packs (cost shown first).

| | Fields |
|---|---|
| **Input** | `call_context`, a document reference (per Q-14) |
| **Output** | `doc_type` with confidence; `fields: {name: {value, confidence, page}}`; `untrusted_text` (T10); `prompt_shield: {attack_detected, …}` from Content Safety |

**Oracle:** the label fields per document. Report extraction accuracy separately; it feeds A3 instead of the labels.

### A6: deploy to `func-tools` (moved to the start of Part D, D-059)
**Moved (2026-12-08):** runs as Part D's first step, after Part B has put real cases in `work.submissions` and the runtime identity (D-011) is known. Content unchanged:
**Done early (2026-12-09, Part B B3; D-059 update):** the Graph role and the **read** grant on `Applications` for `id-func-tools-dev`. A6 tests them with a real download.
- **Stop points:**
  - A-Dec 3 and A-Dec 4 approved;
  - Bicep what-if shown, then deploy approved;
  - code deployment (zip to the app's own storage, D-043).
- **Smoke test** from the laptop with your token: one call per tool. A call without a token gets 401; a call to another department's case is refused.
- `openapi.json` is published with the app for Part D and the copilot connector.

## 5. Done when
- A0–A5 are done (A6 moved to Part D, D-059).
- `pytest tests/tools` passes with no network.
- **RB-003:** recall@5 ≥ 0.957 and superseded 0 through the tool.
- **Labels:** `buffer_check` and licence validity match the labels; completeness ≥ 95% per item.
- Every tool follows T1–T17 (a checklist in the Result, one line per practice).
- ~~`func-tools` answers only with an Entra token.~~ Moved to Part D with A6 (D-059).

## 6. Cost (D-031)
| Item | Cost |
|---|---|
| Functions on Flex Consumption | Pay per call, about €0 at this volume |
| Query embeddings | Under €0.01 per baseline run |
| Semantic ranker | Free 1,000 a month, about 360 used; RB-003 uses about 330. Partial re-runs while fixing |
| Document Intelligence (A5) | Per page: about 3 packs × up to 30 pages for the check; estimated before running |

## 7. Record
| Log | What goes in |
|---|---|
| 01 | A-Dec 1–5 as decisions |
| 02 | Deploy and role changes |
| 04 | One line per step |
| 05 | Close Q-14 and Q-16 when decided |
| 06 | RB-003, completeness, PB-002, extraction |
| 07 | `agent_reader` on `work.submissions`, the tools API app, the Foundry role |
| Docs | `src/tools/README.md` (what and why per tool, §5.3); learning note 06 started (tools and contracts) |

## Result

**Status:** In progress. A0 done (2026-12-07); A1 built (2026-12-07), RB-003 deferred; A2 done (2026-12-07); A3 done (2026-12-07); A4 done (2026-12-08); A5 done (2026-12-08). Part A complete except RB-003 (deferred) and the full FR-1.2/1.3 run (paid, awaiting approval). A6 moved to the start of Part D (D-059).

### A0: done (2026-12-07)
- **Code:** `src/tools/` (`contracts`, `case_context`, `http`, `registry`, `runner`, `openapi`, `get_case_context`), `src/common/sql.py`, `func-tools/` (`function_app.py`, `host.json`, `requirements.txt`, `local.settings.example.json`; `local.settings.json` git-ignored), `src/tools/README.md`. New packages: `pydantic` 2.14.4, `azure-functions` 1.26.0.
- **First tool `get_case_context`** added to A0 so the whole path (contract → runner → Functions → OpenAPI) is proven with something real.
- **Tests:** `tests/tools/test_contracts.py` 22 pass (unknown field refused, bad IDs refused, input not echoed in errors, typed errors, crash → safe 503, one log line per call, labels provider covers all 105 packs, SQL provider uses a parameter, bounded retries, OpenAPI current, version guard). Whole suite 53 pass.
- **Found by the tests:** red-team case IDs have 2 digits (`UC1-RT-02`); `CaseId` pattern widened to `\d{2,6}`. The OpenAPI version guard then refused to rewrite the contract under 0.1.0, as designed; 0.1.0 had never been published, so the file was regenerated instead of bumping.
- **Local run (`func start`):** valid call 200 with the case facts (UC1-P1-012: PT-1, 2026-10-12); a call adding `application_date` → 400 `invalid_input` ("Extra inputs are not permitted"); unknown case → 404 `not_found`; `GET /api/openapi.json` 200; one JSON log line per call.
- **D-052 SQL change written, not applied:** view `work.v_case_context` + `GRANT SELECT … TO agent_reader` in `docs/schema.sql` and `infra/sql/case_context_view.sql` (re-runnable), applied with `make sql-case-context` (new `--apply` option in `data/loaders/load_sql_azure.py`). Waiting for approval; not needed until Part B (tests use the labels).

### A1: built (2026-12-07); RB-003 deferred
- **Code:** `src/tools/search_rules.py` (question search = hybrid + semantic with the in-force filter built in code; lookup by clause ID with `search.in`; one level of cross-references, marked `via_reference`; `not_found_ids`), `src/tools/azure_clients.py` (Search and embedding clients through the tools' retry helper; addresses from app settings in Azure, `infra/outputs-dev.json` on the laptop). Registered in `registry.py` with an agent-facing description (ask by question *or* ID; one search per requirement, P3; "cannot determine" when the rules are silent, P4; cite `clause_ref`, quote `text`). Module docstrings now carry a FLOW section (real example from HTTP in to HTTP out).
- **Contract 0.1.0 → 0.2.0** (a tool added; 0.1.0 was committed, so bumped rather than regenerated).
- **Tests:** `tests/tools/test_search_rules.py` 16 (fake index built from the real 60 parsed clauses): filter on both sides of 1 July; no permit condition for cross-cutting questions; quotes doubled; caller can't pass a date or filter; query xor IDs; v1/v2 by case date; PT-2 clause refused for a PT-1 case; unknown IDs reported; RD-06 Art.2 → RD-01 Art.6 added once. Tool tests 38 pass.
- **Live (1 semantic query):** UC1-P1-009 (25 June) `RD-01 Art.6` → v1 "300 m", p. 2; UC1-P1-012 (12 Oct) → v2 "500 m", and `RD-04 Art.3` (PT-2) in `not_found_ids`; the wetland question (RQ-095 wording, which missed in RB-001) → RD-01 Art.6 v2 ranked 3rd.
- **Found while building:** the corpus has exactly two cross-references, and both point at clauses RB-001 missed (RD-06 Art. 2 → RD-01 Art. 6: the buffer misses; RD-01 Art. 9 → RD-05 Art. 2: RQ-092).
- **RB-003 deferred (user decision, 2026-12-07):** `eval/tool_retrieval.py` is written (ranked top 5 vs RB-001, plus "delivered" with references) but not run, to keep the Free tier's semantic queries (1,000 a month, about 360 used) for end-to-end testing in Parts D–H. Run it when the quota allows (e.g. after the monthly reset) and before the Phase 4 evaluation report; until then the A1 "done when" item "RB-003 recall@5 ≥ 0.957" is open.

### A2: built (2026-12-07)
- **Code:** `src/tools/get_applicant_history.py`, `src/tools/buffer_check.py`, `src/tools/registry_source.py` (`CsvRegistry` for offline, `SqlRegistry` over the views `registry.v_applicant_history`, `v_site_licences`, `v_prior_decisions`, `v_open_cases` and `registry.protected_areas`, parameterised; `REGISTRY_SOURCE` csv | sql), `src/tools/fakes.py` (offline Search over the real 60 clauses, now shared by all tool tests). Both tools have a FLOW docstring.
- **Change from the draft:** `get_applicant_history` takes **only** the call context (no `applicant_id` argument): the applicant is the case's own. Stricter than "take an ID and check it", because the caller can't name another applicant at all (T4).
- **No hindsight:** prior decisions are only those dated before the application date. No conflict with the labels (no labelled case has a later decision or enforcement case).
- **`buffer_check`:** haversine to each circle's centre minus its radius (the generator's formula and Earth radius); limit read from the in-force RD-01 Art. 6 text (D-056); `within_buffer = edge < limit`; exactly one readable distance or `rule_unreadable` (R-11).
- **Contract 0.2.0 → 0.3.0** (the version guard refused the changed contract until bumped).
- **Tests:** `tests/tools/test_a2_registry_tools.py` 15 tests. **All 105 labelled packs:** buffer edge distance within 1 m, same clause version, same verdict; prior-refusal and open-enforcement counts ↔ the labels' risk factors. **Licence days** equal the labels' "(N days after the application date)" for every case with a registry licence (the 2 seeded absent licences, RS-003 and RS-011, correctly missing). Also: the UC1-P1-009 / UC1-P1-012 pair (300 m met, 500 m not met); both corpus versions read (300, 500); reworded clause (no number / two distances) → 422 `rule_unreadable`; no personal fields in the output; another applicant's ID refused; SQL uses parameters; SQL outage → retryable 503. Tool tests 53, whole suite 84 pass.
- **SQL live check: passed (2026-12-07).** First attempts timed out at login: this machine's IP had changed (firewall rule `BuilderMachine` updated with `make sql-allow-my-ip`, approved), and then the serverless database was resuming from auto-pause (60-minute delay; `master` answered first, the database a minute later). Then: `SqlRegistry` vs `CsvRegistry` identical for all 12 protected areas and 20 applicants × 5 lookups (100, 0 mismatches); `get_applicant_history` with `REGISTRY_SOURCE=sql` → 200, UC1-P1-001 = APP-0233, 1 prior refusal, licence 577 days. On the way, the tool returned a generic retryable 503 without internal details, as designed (T11).

### A3: done (2026-12-07)
- **Code:** `src/tools/check_completeness.py` (rules engine: per checklist item, `validation_rules` keys run in a fixed order; first problem = reason, every problem = `issues`; low-confidence fields flagged; verdict and RFI lines), `src/tools/config_source.py` (`SeedConfig` parses `data/output/rules/config_seed.sql`, the file loaded into SQL; `SqlConfig` reads `config.checklist_items` / `config.thresholds` with parameters; `CONFIG_SOURCE` seed | sql). `Deps.config` added; `REGISTRY_SOURCE` and `CONFIG_SOURCE` added to `local.settings.example.json`.
- **Rules only (D-013).** Tolerance 50 m and confidence floor 0.8 from `config.thresholds`; consistency issues carry `RD-07 Art.5` by ID (P2). **Fail closed:** a `validation_rules` key the code doesn't know → 422 `rule_unreadable` (same idea as R-11).
- **Not in the config tables:** the Authority's bounding box and the A-27 legal-suffix list are constants in the tool, and a test checks they equal `config.yaml`. If the policy owner needs to change them, they become `config.thresholds` rows.
- **Config gap found:** the labeller also compares the site plan's plot ID with the form's, but C2's `validation_rules` have no such key, so the tool (following config) doesn't check it. No labelled pack hits it. Worth adding `plot_id_matches: "C1"` to C2 in a later config change.
- **Contract 0.3.0 → 0.4.0.**
- **Tests:** `tests/tools/test_check_completeness.py` 14 tests. **All 105 labelled packs (577 items): 100% agreement** on status and reason text per item, and on verdict and RFI lines (FR-1.5 target ≥ 95%; run TC-001 in log 06). Also: P2-026 issue cites RD-07 Art.5 against C1 and C2; two problems → both in issues, first is the reason; confidence 0.55 flagged without changing status (A-20); missing / illegible; numbers as text; unexpected document; 4 kinds of bad input → 400; unknown rule key → 422; constants equal `config.yaml`; `SqlConfig` parameterised. Tool tests 67, whole suite 98 pass.
- **Docstrings:** every tool module now has a **TESTS** section after FLOW (which test file, one line per thing checked), at the user's request; added to "Adding a tool" in the README.

### A4: done (2026-12-08)
- **Q-16 decided:** D-057, (a) + (b), ties on the same outcome reason (worked example P2-004 in the decision).
- **Code:** `src/tools/find_precedents.py` (FLOW and TESTS in the docstring); `src/common/precedent_facts.py` (main quantity, distance band, outcome reason from findings or key factors; one definition for index and tool); `buffer_check.nearest_area` extracted and shared; `Deps.precedents` (`SEARCH_PRECEDENTS_INDEX`, already a Bicep app setting); `FakePrecedents` in `fakes.py`.
- **Index:** 6 typed fields added to `src/search/indexes/precedents.json` (`main_quantity`, `main_quantity_unit`, `edge_distance_m`, `distance_band`, `land_use`, `outcome_driver`). The loader used to upload only when a summary changed, so new fields would never have arrived; it now merges changed fields **without re-embedding**.
- **Changes from the draft contract:** input takes `findings` (requirement + verdict, typed) instead of free-text `issues`, so the outcome reason is derived in code; optional `monitoring_condition`; `top` 1–5. Search is keyword + vector **without** the semantic ranker (the code re-orders anyway; 0 semantic quota).
- **Live (approved):** deploy `core-20261208-1133` with `indexBuilderAccess=true` → `build_indexes` (60 merged, 0 embedded, all checks good, freshness 8/8) → PB-002 → write roles deleted (Search: 3 readers). Details in 02 and 07.
- **PB-002:** 20/20 gold cases ≥ 2 of 3 expected (PB-001: 6/20); close match 20/20; decoys 0; design and test halves equal. **Optimistic by construction** (re-ranker shares the gold criteria, A-26); FR-1.12 is reviewer judgement in Phase 4.
- **Found on a design case (P1-011):** with 20 candidates, PREC-0100 was #1 on keywords but 21st after the hybrid RRF merge (not in the vector top 20). Candidates widened to 50; test half unchanged.
- **Contract 0.4.0 → 0.5.0.** Tests: `tests/tools/test_find_precedents.py` 23 (one real bug caught: requirement codes contain digits, `pm10_cap`). Whole suite 121 pass.
- **For Part D:** `find_precedents` must be called after the Compliance step (it needs the findings); the workflow is Records ‖ Compliance → precedents → Drafting.

### A5: done (2026-12-08)
- **Q-14 decided:** D-058, option (a); Learn check: list-level app-only grant `Lists.SelectedOperations.Selected`, read on `Applications`; grant and test with A6 (Part D).
- **Code:** `src/tools/document_source.py` (`LocalDocuments`, `SharePointDocuments` over Graph `/drives/{APPLICATIONS_DRIVE_ID}/root:/<department>/<case_id>/<file>:/content`, typed errors, 20 MB cap; `DOCUMENT_SOURCE` local | sharepoint), `src/tools/document_ai.py` (layout `2024-11-30` with key-value pairs, async poll; Prompt Shields `2024-09-01`), `src/tools/extract_document.py` (two tools: `list_case_documents`, `extract_document`). `Deps.documents/analyzer/shield`; `FakeAnalyzer` replays saved DI answers by file hash; `FakeShield`. `DOCUMENT_SOURCE`, `APPLICATIONS_DRIVE_ID` in `local.settings.example.json`.
- **Changes from the draft contract:** input is a bare `file_name` (no folders, no `..`); the folder comes from the trusted case facts (T4). Output adds `legible`, `mean_word_confidence`, `missing_fields`, `low_confidence_fields`; `prompt_shield` became one boolean `attack_detected`. `check_completeness` input gained an optional `page`, so extraction output feeds it unchanged.
- **DI-001 (approved, ≈ $0.51, 32 pages, packs P2-004, P1-027, P1-028; `eval/di_check.py`):** 16/16 types right; every labelled field equal on the 15 legible documents; the illegible scan (mean word confidence 0.28 vs ≥ 0.98 elsewhere) marked illegible with no fields; P1-028's injected page flagged by Prompt Shields; extract → `check_completeness` reproduces the labelled completeness and verdict of all 3 packs. Raw answers in `data/output/di_check/` (git-ignored).
- **Found by DI-001:** DI's key-value pairs miss some rows (tables have them all, so tables are read first); signatures are images (an unsigned form still prints "Signed by: <name>"), so `signature_present` = a figure on that page; bullet symbols read at low confidence and are excluded; the illegible scan's title still matched C4 by fuzzy match (≥ 0.85).
- **Contract 0.5.0 → 0.6.0.** Tests: `tests/tools/test_extract_document.py` 44. Whole suite 165 pass.
- **Still open:** FR-1.2 (≥ 95%) and FR-1.3 (F1 ≥ 0.92) on all labelled packs: 60 core packs 682 pages ≈ $7–11, all 105 packs 1,283 pages ≈ $13–21; needs approval. That run must also confirm the unsigned-form check (e.g. P1-026). `OCR_FLOOR` (0.60) should move to `config.thresholds`.
- **For Part B:** the intake API must store files at exactly `Applications/<department>/<case_id>/<file_name>`. **For Part D (A6):** app settings `DOCUMENT_SOURCE=sharepoint`, `APPLICATIONS_DRIVE_ID`; the Graph grant; test whether a list grant covers `/drives` downloads.
