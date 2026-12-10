---
status: Done (2026-12-10)
created: 2026-12-09
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part C)
decisions: [D-070 to D-077 (this handoff), D-015, D-053, D-054, D-065, D-066, D-031, D-037, D-030]
assumptions: [A7, A-37]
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
| C-Dec 1 → **D-070 accepted** | **How is a step split into rows?** D-053 (accepted) fixes a started and a finished row per tool call; not yet fixed: model calls and the step names | **One row per model call** (actor `agent`: prompt, model, tokens, safety result) and **a started/finished pair per tool call** (actor `tool`). Step names `<agent>.<action>`, e.g. `compliance.model_call`, `compliance.search_rules.started`. A failed call writes a finished row with `output_ref = {"error": "<code>"}`. The helper gives Part D one call per kind (`model_call`, `tool_call` as a context manager that writes both rows and times the call, `human_action`, `system_event`) so the agents can't invent their own shapes. **Added in review (2026-12-10):** the model-call row lists the tools the model requested; each tool call has a `call_id` in `tool_calls` on both rows, so parallel calls (Records ‖ Compliance) pair up; every tool call goes through the runtime's one dispatcher, wrapped by the helper, so optional calls (e.g. `find_precedents`) are recorded exactly when they happen | C1 |
| C-Dec 2 → **D-071 accepted** | **What may go into the ledger?** Rows can never be deleted, but §3.11 Data governance asks for retention and deletion rules and minimisation | **No personal data and no document text in the ledger; hashes and pointers only.** Tool arguments are kept only for an allow-list of non-personal fields (`case_id`, `permit_type`, `document_type`, `top_k`, …); free text such as a search query is stored as its SHA-256. Results are stored as a hash plus a pointer to the `work.*` rows. The helper enforces it (unknown argument → hashed; `output_ref` over 4 KB → refused). The replay rebuilds the content from `work.*` and SharePoint, which do follow retention rules. Recorded as a new D-0nn; A-note in the Assumption Log | C1 |
| C-Dec 3 → **D-072 accepted** | **How are prompt versions registered and checked?** `config.prompt_versions` is empty, and prompts are written in Part D | **Prompts are files in the repo** (`prompts/<prompt_id>/<version>.md`); a script registers one (ID, version, model, SHA-256 of the file, evaluation run ID). Before writing a model-call row, the helper checks the prompt ID and version are registered **and** that the file's hash still matches; if not, it refuses (a prompt edited without a new version would otherwise make replay lie). Part C builds the script and the check and tests them locally with a test prompt; Part D registers the real prompts. Who may register: the builder, not the runtime (`agent_writer` keeps SELECT only on `config`) | C1 |
| C-Dec 4 → **D-073 accepted** | **How do we prove rows can't be changed, without leaving test rows behind?** A row inserted into the Azure ledger stays for ever | **Two places, two tests.** Locally (Docker SQL, free): insert, then UPDATE and DELETE are refused, every row kind round-trips. **In Azure, no inserts:** try an UPDATE and a DELETE on an existing intake row (a) as the admin, refused by the ledger itself, and (b) as each service identity with `EXECUTE AS USER` (`agent_writer`, `intake_api`, `agent_reader`), refused by permissions. Each attempt runs inside a transaction that is rolled back, as a second guard. Error numbers and messages saved to `eval/results/` as evaluation AU-001. **Not tried:** `DROP TABLE` (a dropped ledger table is kept by SQL but renamed; hard to undo, and not needed to show the point) | C3 |
| C-Dec 5 → **D-074 accepted** | **How is the hash chain checked?** A ledger table keeps a chain of hashes; `sys.sp_verify_database_ledger` checks the table against a saved **digest** | **(b) a digest saved by hand:** generate a digest (`sys.sp_generate_database_ledger_digest`), save it to `eval/results/`, verify against it at the end of Part C and again before the demo. No new resources, no cost. **(a) automatic digests** to immutable Azure Blob Storage is what a real regulator would use; it needs a storage container with an immutability policy and a role for the SQL server, and a locked immutability policy can't be removed. Named in the roadmap. **(c) none** loses the "tamper-evident" claim. To check on Learn in C0 | C4 |
| C-Dec 6 → **D-075 accepted** | **How does the auditor read a case's trail?** FR-1.19's acceptance is "any decision can be replayed from the audit" | **A view `audit.v_case_trail`** (the ledger rows in order, plus the transaction time from the ledger's own history view) **and a script `eval/case_trail.py <case_id>`** that prints it as a timeline and checks it is complete: every tool the model requested has a started row, every started row has a finished row (matched by `call_id`), every prompt is registered. Run as `platform.ops` (role `auditor`) to show the role works. Full replay (re-running a step from its inputs) needs the agents, so it's Part H | C4 |
| C-Dec 7 → **D-076 accepted** | **Where are refused calls recorded?** 07 lists "denied calls logged to the audit ledger (A7)" as Planned. A 401 never reaches our code, and a 403 often names no case, but `case_id` is required | **Refused calls go to Application Insights** (one log line with identity and reason; intake already does this for 403). **The ledger records a refusal only when it belongs to a case**, e.g. a tool refusing the runtime for a case in another department, as a `system` row. 07 row updated to say so | C1 |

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

**Status:** In progress. C-Dec 1–7 accepted 2026-12-10 as D-070 to D-076 (C-Dec 1 amended in review: requested tools listed on the model-call row, `call_id` per tool call, one dispatcher). C0–C3 and C4a done 2026-12-10 (D-077 accepted: auditor gets VIEW LEDGER CONTENT). C4b and C4c done 2026-12-10. **Done 2026-12-10:** every "Done when" item met (below). Next: Part D, starting with A6 (handoff 2026-12-07-phase3a-tools §4 A6).

### C0: done (2026-12-10), Microsoft Learn checks (no cost, no changes)

| Check | Finding | Source |
|---|---|---|
| UPDATE / DELETE on an append-only table | "Append-only ledger tables allow only `INSERT` operations"; designed so "privileged users such as database administrators can't alter data". **No error number or text given**, and "applies to the admin" isn't stated word for word: C2 records the real errors locally, C3 in Azure | [Append-only ledger tables](https://learn.microsoft.com/en-us/sql/relational-databases/security/ledger/ledger-append-only-ledger-tables) |
| Hidden columns and ledger view | Two hidden columns, `ledger_start_transaction_id` and `ledger_start_sequence_number`; a **ledger view** with `ledger_transaction_id`, `ledger_sequence_number`, `ledger_operation_type(_desc)`. No history table for append-only. View name pattern not stated: read from `sys.tables` in C2 | same |
| Can it be undone? | A ledger table "can't be reverted" to a normal one; `DROP TABLE` only renames it (`MSSQL_DroppedLedgerTable_<name>_<GUID>`) and keeps the data; `TRUNCATE TABLE` not supported; deleting old rows not supported | [Ledger limits](https://learn.microsoft.com/en-us/sql/relational-databases/security/ledger/ledger-limits) |
| Who committed a row | `sys.database_ledger_transactions`: `transaction_id`, `commit_time`, `principal_name` (from `ORIGINAL_LOGIN()`), `table_hashes`. Needs **VIEW LEDGER CONTENT** | [sys.database_ledger_transactions](https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-database-ledger-transactions-transact-sql) |
| Digest | `sys.sp_generate_database_ledger_digest`: any user (`public`); returns JSON (`block_id`, `hash`, `last_transaction_commit_time`, `digest_time`). Supported in Azure SQL Database | [sp_generate_database_ledger_digest](https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sys-sp-generate-database-ledger-digest-transact-sql) |
| Verify | `sys.sp_verify_database_ledger @digests [, @table_name]`; 0 and "Ledger verification successful", or 1 and the mismatching block. Needs **VIEW LEDGER CONTENT**. A database option must be enabled first; the page links to `ALTER DATABASE SET` without naming it in the text: C2 finds out locally | [sp_verify_database_ledger](https://learn.microsoft.com/en-us/sql/relational-databases/system-stored-procedures/sys-sp-verify-database-ledger-transact-sql), [Verify a ledger table](https://learn.microsoft.com/en-us/sql/relational-databases/security/ledger/ledger-verify-database) |
| Automatic digests (D-074 option a) | Immutable Blob Storage or Azure Confidential Ledger; the server's identity needs Storage Blob Data Contributor; the immutability policy must be **locked**; LRS not allowed. Confirms D-074 (b) for now | [Digest management](https://learn.microsoft.com/en-us/sql/relational-databases/security/ledger/ledger-digest-management) |
| `EXECUTE AS USER` | Supported in Azure SQL Database (`EXECUTE AS LOGIN` is not). Needs IMPERSONATE on the user (the admin, as `dbo`, has it); `REVERT` returns | [EXECUTE AS](https://learn.microsoft.com/en-us/sql/t-sql/statements/execute-as-transact-sql) |

**What changes because of C0:**
- **D-073 (C3):** `principal_name` records `ORIGINAL_LOGIN()`, so under `EXECUTE AS USER` the ledger still names the admin. No effect, because C3 inserts nothing, but worth knowing: impersonation can't be used to fake a writer.
- **D-075 (C4):** reading who committed each row, and running the verification, need **VIEW LEDGER CONTENT**, which `auditor` lacks. C4 proposes granting it to `auditor` (read-only, no data change); the SQL is shown to you before it's applied.
- **C2** must record: the exact UPDATE/DELETE errors, the ledger view's name, and the database option verification needs.

### C1: done (2026-12-10), the helper on the laptop (no cost, nothing in Azure)

| File | What |
|---|---|
| `src/common/audit.py` | Unchanged for intake; the three JSON columns must now be valid JSON and at most 4,096 characters (D-071) |
| `src/common/audit_trail.py` (new; the handoff said `audit.py`, split to keep each file readable) | `AuditTrail` with the four row kinds (D-070): `model_call`, `tool_call` (context manager: started row committed before the tool runs, finished row after, paired by `call_id`; a failure writes its error code and re-raises; if the started row can't be written the tool doesn't run), `human_action`, `system_event`. Argument masking by allow-list (D-071). `trail_problems` (D-075). `SqlSink` commits each row on its own; `MemorySink` for tests |
| `src/prompts/registry.py`, `src/prompts/register.py` (new) | Prompt files `prompts/<id>/<version>.md`; the register check (registered, same model, same file hash); the builder's register script (dry run by default, `--apply` to write) (D-072) |
| `tests/audit/test_audit.py` (new) | 17 tests; full suite **247 passed** (230 before) |

- **Allow-list** (from the Part A tool inputs): IDs (`case_id`, `run_id`, `step_id`), codes (`permit_type`, `department`, `language`, `document_type`, `clause_ids`, `file_name`), the application date, counts and flags (`top`, `main_quantity`, `monitoring_condition`). Hashed: search questions, activity text, coordinates, document lists, findings.
- **Clarified while building (for D-071):** a human row keeps the officer's sign-in name as `actor_id`, and the reason they typed. That is staff identity, which FR-1.19 and §3.11 need ("who approved"); D-071 is about applicant data and document text. Agreed by the user 2026-12-10; recorded under D-071.
- **For Part D:** the runtime package must ship the `prompts/` folder; every tool call must go through `tool_call`; the model's own tool-call IDs are used as `call_id`.
- `python -m src.prompts.register compliance.assess 1.0.0 --model chat-large` → "refused: … not found" (no prompts exist yet, as expected).

### C2: done (2026-12-10), the ledger on the local SQL Server (no cost, nothing in Azure)

`eval/ledger_check.py --local` (`make ledger-local`); evaluation **AU-000** in 06; evidence `eval/results/ledger-local-2026-12-10.json`.

| Attempt | As | Result |
|---|---|---|
| Write 5 rows (one of each kind) through `AuditTrail` + `SqlSink` | `agent_writer` stand-in | Written, read back unchanged after every attempt below |
| INSERT | `agent_reader` stand-in | Refused, **229** (no INSERT permission) |
| UPDATE, DELETE | admin (`sa`) | Refused, **37359** "Updates are not allowed for the append only Ledger table 'audit.agent_steps'" |
| TRUNCATE | admin | Refused, **13545** (not supported on a ledger table) |
| UPDATE, DELETE | each of `agent_writer`, `intake_api`, `agent_reader`, `auditor` stand-ins | Refused, **37359** |
| Digest, then verify | admin | **Verified** (block 1), after two conditions found on the way |

**What C2 found** (C0's open points):
- **The error:** 37359 for both UPDATE and DELETE, for everyone including the admin. It's checked **before** permissions: a role with no UPDATE grant still gets 37359, not a permission error. So in C3 the permission layer is shown by a refused **INSERT** as `agent_reader` (refused, so nothing is written).
- **The ledger view:** `audit.agent_steps_Ledger`; the two hidden columns are `ledger_start_transaction_id` and `ledger_start_sequence_number`.
- **Who committed:** `principal_name` is the admin (`sa`) even for rows written under `EXECUTE AS USER`: the ledger records the real sign-in (`ORIGINAL_LOGIN()`), as C0 read.
- **Verification needs:** snapshot isolation on (**37498** otherwise) and no open transaction (**574** otherwise). Locally `ALLOW_SNAPSHOT_ISOLATION` was turned on (local database only). **For C3/C4:** read Azure SQL's `snapshot_isolation_state` first (read-only); if it's off, turning it on is a database setting change and needs the user's approval.
- **Not shown:** an actual tamper being caught. That would mean editing the database files by hand; verification here proves the chain is intact, which is what the evidence needs.

### C3: done (2026-12-10), the refusal proof in Azure (approved; no inserts)

`eval/ledger_check.py --azure` (`make ledger-azure`); evaluation **AU-001** in 06; evidence `eval/results/ledger-azure-2026-12-10.json`. First `make sql-allow-my-ip` (the IP had changed; recorded exception to rule 2).

| Attempt on step_seq 1 (`UC1-PT1-000001`, `intake.received`) | As | Result |
|---|---|---|
| UPDATE, DELETE | admin (builder) | Refused, **37359** |
| UPDATE, DELETE | `id-func-tools-dev` (`agent_reader`) | Refused, **37359** |
| UPDATE, DELETE | `id-func-intake-dev` (`intake_api`) | Refused, **37359** |
| UPDATE, DELETE | Foundry project identity (`agent_writer`) | Refused, **37359** |
| UPDATE, DELETE | `grp-role-platform` (`auditor`) | **Not impersonable** (15517: SQL can't act as a group). The role has SELECT on `audit` only; its read is checked in C4 |
| INSERT | `id-func-tools-dev` (`agent_reader`) | Refused, **229** (permission layer) |
| Before vs after | admin | **Identical:** 106 rows, highest step_seq 106, the target row's SHA-256 `7d461b18…` |

- **Snapshot isolation is ON** in Azure SQL, so the C4 verification needs no database setting change.
- The results file names the admin only as "builder (database admin)"; no sign-in name is stored.
- Cost: the serverless database woke for about 3 minutes (estimated a few cents) and pauses itself after an hour.

### C4a: done (2026-12-10), trail view and scripts, tried on the local database (no cost)

Decision **D-077** accepted (option a): `auditor` gets `VIEW LEDGER CONTENT`, so the auditor, not only the admin, can see who committed each row and verify the ledger.

| File | What |
|---|---|
| `infra/sql/audit.sql` (new; mirrored in `docs/schema.sql`) | View `audit.v_case_trail`: every ledger row plus `commit_time` and `committed_by` (from `sys.database_ledger_transactions`) and the registered model and hash of its prompt (from `config.prompt_versions`, readable through the view only); `GRANT VIEW LEDGER CONTENT TO auditor`. `make sql-audit` applies it in Azure |
| `eval/case_trail.py` (new) | Prints a case's trail; runs `trail_problems` and the prompt checks; `--try-case-data` tries to read `work.submissions` (the auditor must be refused) |
| `eval/ledger_digest.py` (new) | `save` a digest to `eval/results/`; `verify` the ledger against a saved one |
| `src/common/audit_trail.py` | `trail_problems` now pairs calls by run **and** `call_id`: found while reading C2's three runs, which reused one `call_id`; a second run could otherwise hide a missing finish. One test added (18 in `tests/audit`, **248** in all) |

**Local checks** (Docker; the view applied without reloading, so C2's rows stayed):
- `case_trail.py LOCAL-C2-TEST --local`: 15 rows (C2's three runs), **0 problems**; `committed_by` = `sa`.
- Digest saved (`eval/results/ledger-digest-local-2026-12-10.json`, block 2) and **verified**.
- As the `auditor` stand-in (`EXECUTE AS USER = 'c2_auditor'`): reads the view (15 rows, `committed_by` visible thanks to the grant); **verifies** the ledger; reading `work.submissions` **refused (229)**.

### C4b: done (2026-12-10), in Azure as the builder (approved)

| Step | Result |
|---|---|
| `make sql-audit` | View `audit.v_case_trail` created; `VIEW LEDGER CONTENT` granted to `auditor`. No ledger row touched |
| `eval/ledger_digest.py save` | `eval/results/ledger-digest-2026-12-10.json`: database `sqldb-permits-dev`, **block 2**, last transaction 2026-12-09 14:50 (the end of the B7 replay) |
| `eval/ledger_digest.py verify` | **Verified** (last verified block 2) |
| `eval/case_trail.py UC1-PT1-000001` (REST API case) | 1 row, `intake.received`, **committed by `id-func-intake-dev`**, 0 problems |
| `eval/case_trail.py UC1-PT1-000002` (drop-folder case) | 1 row (step_seq 3), **committed by `id-func-intake-dev`**, 0 problems |

- **`committed_by` is the ledger's own proof** of who wrote each row: the row's `actor_id` ("func-intake") is what the code *says*; the ledger's record shows which identity actually signed in and committed it.
- **A detail found here:** the ledger stores a managed identity as `<client ID>@<tenant ID>`. `case_trail.py` now shows the identity's name (looked up in Entra) and never saves the tenant ID; the saved trails are `eval/results/case-trail-UC1-PT1-00000{1,2}-builder-2026-12-10.json`.

### C4c: done (2026-12-10), as `platform.ops` (the user signed in)

- The user signed in as `platform.ops` in a separate Azure CLI profile (`AZURE_CONFIG_DIR=~/.azure-platformops`). The first try was blocked (AADSTS530035) from a VPN exit IP; with the VPN off it worked. The SQL firewall rule was refreshed for the new IP (`make sql-allow-my-ip`, approved).
- Signed in to Azure SQL through the group `grp-role-platform` (role `auditor`).

| Check | Result |
|---|---|
| `case_trail.py UC1-PT1-000002 --try-case-data` | Trail read (1 row, committed by `id-func-intake-dev`, 0 problems); `work.submissions` **refused, 229** |
| `case_trail.py UC1-PT1-000001` | Trail read, 0 problems |
| `ledger_digest.py verify eval/results/ledger-digest-2026-12-10.json` | **Verified** (block 2): the auditor can check the ledger, not only the admin (D-077) |

Evaluation **AU-002** in 06.

### Done-when check (2026-12-10)

| Done when | Met by |
|---|---|
| The helper writes every row kind Part D needs, with registered prompt versions, and no personal data | C1: four row kinds, prompt register, allow-list and size limit; 18 tests |
| AU-001: every UPDATE and DELETE on the Azure ledger refused, for the admin and each service identity; no row changed | C3: all 37359; 106 rows and the target fingerprint identical (the platform group can't be impersonated; read-only, checked in C4c) |
| The digest check passes, and its evidence is saved | C4b and C4c: block 2 verified; `eval/results/ledger-digest-2026-12-10.json` |
| `eval/case_trail.py` prints a case's trail as `platform.ops` | C4c (AU-002) |
| Part D can start with no change to the audit shape expected | The writer is ready; Part D's tasks for it: ship `prompts/`, call every tool through `tool_call`, use the model's tool-call IDs as `call_id` |

Learning note: `docs/learning/08 Audit Ledger.md` (the temporary note's content moved there; temporary note deleted).

