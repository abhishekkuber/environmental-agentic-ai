---
status: Open (draft, decisions C-Dec 1–7 waiting for the user)
created: 2026-12-09
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part C)
decisions: [D-015, D-053, D-065, D-066, D-031, D-037, D-030; new ones listed in C-Dec below]
assumptions: [A7]
open_questions: [none yet]
brief: [§3.7 FR-1.19, BR-1.5, §2.4 principle 5 (auditable), §3.11 Audit and Data governance]
inputs: [src/common/audit.py (Part B helper), docs/schema.sql (audit.agent_steps, config.prompt_versions, work.case_runs), infra/sql/identities.sql, 106 intake rows already in the ledger]
---

# Handoff: Phase 3 Part C, the audit ledger (FR-1.19)

## Goal

FR-1.19 (§3.7, Must): write an immutable audit record for every agent step, so that any decision can be replayed from the audit. BR-1.5 asks for the same trail to be complete and queryable: inputs, tool calls, outputs and human actions. §2.4 principle 5 says "every step can be replayed from records".

By the end of this handoff:
1. One helper writes every kind of row the runtime will need: a model call, a tool call (a "started" row and a "finished" row, D-053), a human action and a system event. Part D only has to call it.
2. Every row that names a prompt names a **registered** prompt version (`config.prompt_versions`), so a replay knows exactly which prompt text and model produced a step.
3. A test in Azure shows that **no one can change or delete a row**: not the runtime identities, and not the database admin.
4. The ledger's own tamper check (its hash chain) is run once and its result kept as evidence.
5. A script prints a case's trail in order, from `intake.received` onwards, for the auditor (`grp-role-platform`).

**Why it's a separate part:** Part D's agents write their steps through this helper. If the row shape changes after the agents exist, every agent changes with it. The umbrella handoff's order is A and C before D for this reason.

**Not in scope:**
- **Writing real agent rows.** No agent runs yet. Part D calls the helper; Part C proves it on test rows (locally) and on the 106 intake rows already in Azure.
- **The Copilot Studio audit path.** Copilot calls that don't pass through the runtime need their own path (D-053 consequence); decided in Part G.
- **The officer's approve/edit/reject rows.** The helper supports `actor_type = human` now; Part F writes them from the approval flow.
- **Retention and deletion of cases.** See C-Dec 2: the ledger can't delete, so it must not hold anything a retention rule would need to delete.

## 1. What already exists

| Ready | Where |
|---|---|
| `audit.agent_steps`, created `WITH (LEDGER = ON (APPEND_ONLY = ON))`; the load check confirms the table kind (`APPEND_ONLY_LEDGER_TABLE`) | `docs/schema.sql`; `data/loaders/load_sql_azure.py`; 03 Data Record (2026-12-03) |
| The helper `src/common/audit.py`: `AuditStep` (strict, frozen; column sizes match the table) and `write_step(cursor, step)`, one parameterised INSERT; the caller owns the transaction | D-066 (built in Part B) |
| 106 `intake.received` rows in Azure, one per case (actor `system` / `func-intake`) | Part B B5–B7; IN-001 in 06 |
| SQL roles: `agent_writer` (Foundry project identity) may INSERT into the ledger; `intake_api` (`id-func-intake-dev`) may INSERT; `agent_reader` (`id-func-tools-dev`) has no grant on `audit`; `auditor` (`grp-role-platform`) may SELECT the `audit` schema | `docs/schema.sql`; 07 (all Implemented 2026-12-03) |
| `config.prompt_versions` (prompt ID, version, model deployment, SHA-256 of the prompt file, release date, evaluation run) | `docs/schema.sql`; empty |
| `work.case_runs` (one row per run; `run_id` is what joins audit rows to a run) | `docs/schema.sql`; created by the runtime in Part D (D-065) |
| Local SQL Server 2022 in Docker (`make db-up`), which supports ledger tables | `Makefile`, `docker-compose.yml` |

**Still missing:**
- The helper only knows the intake row. It has no shape for a model call, a tool call or a human action, and nothing stops a caller putting personal data or a whole document into `output_ref`.
- No one has tried an UPDATE or DELETE on the real table. D-015 says "tested locally" only.
- No prompt is registered, and nothing checks that a prompt named in a row is registered.
- No way to read a case's trail other than writing SQL by hand.

## 2. The rows, with real examples

One agent step in Part D writes these rows (case `UC1-PT2-000014`, a groundwater case; values shortened):

| step_seq | step_name | actor_type / actor_id | What the other columns hold |
|---|---|---|---|
| 1 | `intake.received` | system / `func-intake` | `input_hash` = pack fingerprint; `output_ref` = channel and file hashes (exists today) |
| 2 | `compliance.model_call` | agent / `compliance` | `prompt_id` `compliance.assess`, `prompt_version` `1.0.0`, `model_deployment` `chat-large`, `input_hash`, `tokens_in`/`tokens_out`, `latency_ms`, `safety_result` |
| 3 | `compliance.search_rules.started` | tool / `search_rules` | `tool_calls` = `[{"name":"search_rules","args":{"permit_type":"PT-2","query_hash":"…"}}]` |
| 4 | `compliance.search_rules.finished` | tool / `search_rules` | `retrieved_chunk_ids` = the AI Search keys of the passages returned (`<doc_id>-<version>-Art<article>`); `tool_calls` adds `result_hash`, `tool_version`; `latency_ms` |
| 5 | `compliance.findings_written` | agent / `compliance` | `output_ref` = `{"table":"work.findings","run_id":"…","ids":[…]}` (a pointer, not the text) |
| 6 | `review.decision` (Part F) | human / officer UPN | `human_action` `edit`, `human_reason` |

The "started" row is committed **before** the tool runs. If the tool or the runtime crashes, the trail still shows the call was made and never finished, which is what an auditor needs to see.

## 3. Decisions needed (C-Dec), with recommendations

| # | Question | Recommendation | Needed before |
|---|---|---|---|
| C-Dec 1 | **How is a step split into rows?** D-053 (accepted) fixes a started and a finished row per tool call; not yet fixed: model calls and the step names | **One row per model call** (actor `agent`: prompt, model, tokens, safety result) and **a started/finished pair per tool call** (actor `tool`). Step names `<agent>.<action>`, e.g. `compliance.model_call`, `compliance.search_rules.started`. A failed call writes a finished row with `output_ref = {"error": "<code>"}`. The helper gives Part D one call per kind (`model_call`, `tool_call` as a context manager that writes both rows and times the call, `human_action`, `system_event`) so the agents can't invent their own shapes | C1 |
| C-Dec 2 | **What may go into the ledger?** Rows can never be deleted, but §3.11 Data governance asks for retention and deletion rules and minimisation | **No personal data and no document text in the ledger; hashes and pointers only.** Tool arguments are kept only for an allow-list of non-personal fields (`case_id`, `permit_type`, `document_type`, `top_k`, …); free text such as a search query is stored as its SHA-256. Results are stored as a hash plus a pointer to the `work.*` rows. The helper enforces it (unknown argument → hashed; `output_ref` over 4 KB → refused). The replay rebuilds the content from `work.*` and SharePoint, which do follow retention rules. Recorded as a new D-0nn; A-note in the Assumption Log | C1 |
| C-Dec 3 | **How are prompt versions registered and checked?** `config.prompt_versions` is empty, and prompts are written in Part D | **Prompts are files in the repo** (`prompts/<prompt_id>/<version>.md`); a script registers one (ID, version, model, SHA-256 of the file, evaluation run ID). Before writing a model-call row, the helper checks the prompt ID and version are registered **and** that the file's hash still matches; if not, it refuses (a prompt edited without a new version would otherwise make replay lie). Part C builds the script and the check and tests them locally with a test prompt; Part D registers the real prompts. Who may register: the builder, not the runtime (`agent_writer` keeps SELECT only on `config`) | C1 |
| C-Dec 4 | **How do we prove rows can't be changed, without leaving test rows behind?** A row inserted into the Azure ledger stays for ever | **Two places, two tests.** Locally (Docker SQL, free): insert, then UPDATE and DELETE are refused, every row kind round-trips. **In Azure, no inserts:** try an UPDATE and a DELETE on an existing intake row (a) as the admin, refused by the ledger itself, and (b) as each service identity with `EXECUTE AS USER` (`agent_writer`, `intake_api`, `agent_reader`), refused by permissions. Each attempt runs inside a transaction that is rolled back, as a second guard. Error numbers and messages saved to `eval/results/` as evaluation AU-001. **Not tried:** `DROP TABLE` (a dropped ledger table is kept by SQL but renamed; hard to undo, and not needed to show the point) | C3 |
| C-Dec 5 | **How is the hash chain checked?** A ledger table keeps a chain of hashes; `sys.sp_verify_database_ledger` checks the table against a saved **digest** | **(b) a digest saved by hand:** generate a digest (`sys.sp_generate_database_ledger_digest`), save it to `eval/results/`, verify against it at the end of Part C and again before the demo. No new resources, no cost. **(a) automatic digests** to immutable Azure Blob Storage is what a real regulator would use; it needs a storage container with an immutability policy and a role for the SQL server, and a locked immutability policy can't be removed. Named in the roadmap. **(c) none** loses the "tamper-evident" claim. To check on Learn in C0 | C4 |
| C-Dec 6 | **How does the auditor read a case's trail?** FR-1.19's acceptance is "any decision can be replayed from the audit" | **A view `audit.v_case_trail`** (the ledger rows in order, plus the transaction time from the ledger's own history view) **and a script `eval/case_trail.py <case_id>`** that prints it as a timeline and checks it is complete: every started row has a finished row, every prompt is registered. Run as `platform.ops` (role `auditor`) to show the role works. Full replay (re-running a step from its inputs) needs the agents, so it's Part H | C4 |
| C-Dec 7 | **Where are refused calls recorded?** 07 lists "denied calls logged to the audit ledger (A7)" as Planned. A 401 never reaches our code, and a 403 often names no case, but `case_id` is required | **Refused calls go to Application Insights** (one log line with identity and reason; intake already does this for 403). **The ledger records a refusal only when it belongs to a case**, e.g. a tool refusing the runtime for a case in another department, as a `system` row. 07 row updated to say so | C1 |

## 4. Steps

### C0: checks on Microsoft Learn (no cost)
- Append-only ledger tables: the exact errors for UPDATE and DELETE, and that they apply to `db_owner` and the server admin.
- `EXECUTE AS USER` for contained Entra users in Azure SQL Database (needed for C-Dec 4 b).
- `sys.sp_generate_database_ledger_digest` and `sys.sp_verify_database_ledger`: permissions, output, and whether they run on serverless without extra resources.
- The ledger history view for an append-only table (`<table>_Ledger`) and `sys.database_ledger_transactions`: what C-Dec 6's view can read (transaction time, who committed).

**Stop and report** if a check fails; the fallback becomes a recorded decision.

### C1: helper, offline (no cost)
- `src/common/audit.py`: the four row kinds (C-Dec 1), the content rules (C-Dec 2), the prompt check (C-Dec 3). `write_step` stays for intake, unchanged in behaviour, so Part B's tests still pass.
- `src/prompts/registry.py`: read `prompts/`, hash a file, check against `config.prompt_versions`.
- `src/prompts/register.py`: register one prompt version (prints the INSERT it will run; `--apply` to run it).
- Tests with a fake connection: each row kind; a tool call that raises still writes its finished row; personal fields are hashed; a too-large `output_ref` is refused; an unregistered prompt and an edited prompt are refused.

### C2: local ledger tests (Docker SQL, no cost)
- `make db-up`, load the schema, insert one row of each kind through the helper, then UPDATE and DELETE: both refused; rows read back equal what was written.
- `sp_generate_database_ledger_digest` then `sp_verify_database_ledger` locally, to learn the procedure before running it in Azure.

### C3: the refusal proof in Azure (approval: SQL wakes; read-only apart from the view in C4)
- `eval/ledger_refusal.py`: for one existing intake row, UPDATE and DELETE as admin and as each service user (`EXECUTE AS USER`), each in a rolled-back transaction. Expected: all refused. Results to `eval/results/ledger-refusal-<date>.json`; evaluation **AU-001** in 06.
- Confirms the row count before and after is the same (106 intake rows plus any new cases).

### C4: trail view, digest and auditor check (approval: one view created in Azure SQL)
- `infra/sql/audit.sql` (re-runnable; mirrored in `docs/schema.sql`): `audit.v_case_trail`; SELECT for `auditor` comes from the schema grant.
- `make sql-audit`; `eval/case_trail.py UC1-PT1-000001` as the builder and as `platform.ops`.
- Digest generated and verified (C-Dec 5); saved to `eval/results/`.

## 5. Done when
- FR-1.19 groundwork: the helper writes every row kind Part D needs, with registered prompt versions, and no personal data.
- AU-001: every UPDATE and DELETE on the Azure ledger is refused, for the admin and for each service identity; no row changed.
- The digest check passes, and its evidence is saved.
- `eval/case_trail.py` prints a case's trail as `platform.ops`.
- Part D can start (A6, then the agents) with no change to the audit shape expected.

## 6. Cost (D-031)

| Item | Estimate |
|---|---|
| Azure SQL serverless: wakes for C3 and C4 | A few cents of vCore time (estimated, not metered); auto-pause after 60 minutes |
| Local tests (Docker) | None |
| Digest storage | None with C-Dec 5 (b); a few cents a month with (a) |
| AI services | None |

## 7. Record

| File | What |
|---|---|
| 01 | C-Dec 1–7 as D-0nn |
| 02 | `audit.v_case_trail` created (C4) |
| 04 | One line per step |
| 06 | AU-001 (refusal proof); digest verification |
| 07 | "Denied calls" row reworded (C-Dec 7); `auditor` checked in use |
| Assumption Log | Ledger minimisation (C-Dec 2) |
| Umbrella handoff | Part C status |
| Docs | `docs/learning/_Audit Ledger (temporary).md` at the start; learning note on the audit ledger at the end of Part C |

## Result

**Status:** Open (draft). Waiting for C-Dec 1–7.
