---
tags: [projects/tm-assessment, learning, audit, azure/sql, ledger]
aliases: [Audit Ledger, audit.agent_steps, Part C]
created: 2026-12-10
updated: 2026-12-23
---

# Audit Ledger

> **TL;DR:** Every step taken on a case (each AI call, each tool call, each officer decision) is written to `audit.agent_steps`, an **append-only ledger table** in Azure SQL: rows can be added, never changed or deleted, not even by the admin. Part C built the one writer every agent will use, proved in Azure that changes are refused, and gave the auditor a way to read and check a case's trail. **Part C is complete (2026-12-10).**

Prerequisites: [[05 Data and Search]] §3–6 (Azure SQL, roles, the ledger in one line), [[06 Tools]] §2–4 (tools and their contracts), [[07 Intake API]] §6 (the first audit row).

---

## 1. What it is and why

- **Brief:** §3.7 **FR-1.19** (Must): "an immutable audit record for every agent step", so any decision can be replayed. **BR-1.5**: a complete, queryable trail of inputs, tool calls, outputs and human actions. §2.4 principle 5: "every step can be replayed from records".
- **In the building analogy** ([[01 Microsoft Cloud Basics]]): a logbook at reception written in ink. Anyone on duty adds lines; nobody can erase one, not even the building manager (the database admin). A chain of fingerprints over the pages shows if anyone tried.
- **Why it matters for a regulator:** when an applicant appeals a refusal, the Authority must show exactly what the AI read, which rules it retrieved, what it proposed, and which officer approved, as it was on the day.

What Part C built: **no new Azure service and no new Function App.** A Python writer that Part D's agent runtime calls, a prompt register, the refusal proofs, a trail view and two scripts.

| Piece | What it is | Where |
|---|---|---|
| The table | `audit.agent_steps`, `LEDGER = ON (APPEND_ONLY = ON)` (D-015) | Azure SQL, since 3 Dec |
| The writer | `AuditTrail`: one method per row kind | `src/common/audit_trail.py` |
| The prompt register | Prompt files registered by hash | `src/prompts/`, `config.prompt_versions` |
| The auditor's view | `audit.v_case_trail` + `eval/case_trail.py` | `infra/sql/audit.sql` |
| The tamper check | Digest saved in the repo, verified against the ledger | `eval/ledger_digest.py` |

## 2. What a ledger table is

- **Append-only ledger table:** a SQL Server feature. The table accepts `INSERT` only; `UPDATE`, `DELETE` and `TRUNCATE` are refused by the table itself.
- **Hash chain:** SQL groups transactions into **blocks**; each block's hash includes the previous block's hash. Change an old row and every later hash changes.
- **Ledger view:** SQL adds `audit.agent_steps_Ledger`, listing each row with the transaction that wrote it, and two hidden columns on the table (`ledger_start_transaction_id`, `ledger_start_sequence_number`).
- **Ledger transactions:** `sys.database_ledger_transactions` records each transaction's time and **who committed it** (`principal_name`).
- **Can't be undone** (Microsoft Learn, C0): a ledger table can't be turned back into a normal table; `DROP TABLE` only renames it and keeps the data.

**Two layers of refusal, and which comes first:**

| Layer | Refuses | Error | Seen in |
|---|---|---|---|
| 1. The table (ledger) | Any UPDATE or DELETE, by **anyone**, admin included | **37359** "Updates are not allowed for the append only Ledger table" | C2, C3 |
| 2. Permissions (SQL roles) | An INSERT by a role without the grant | **229** "The INSERT permission was denied" | C2, C3 |

The ledger check runs **before** permissions: a role with no UPDATE grant still gets 37359. That's why C3 showed the permission layer with a refused **INSERT**.

## 3. The rows: one per model call, a pair per tool call (D-070)

Case `UC1-PT2-000014` (groundwater) once Part D runs. Only row 1 exists today, for every case:

| seq | step_name | actor | What's recorded |
|---|---|---|---|
| 1 | `intake.received` | system / `func-intake` | Pack fingerprint; file names and hashes (note 07 §6) |
| 2 | `compliance.model_call` | agent / `compliance` | Prompt `compliance.assess` v1.0.0, model `chat-large`, tokens, safety result, **the tools the model asked for** |
| 3 | `compliance.search_rules.started` | tool / `search_rules` | `call_id`; arguments (the question only as a hash) |
| 4 | `compliance.search_rules.finished` | tool / `search_rules` | Same `call_id`; IDs of the clauses returned; result hash; time taken |
| 5 | `compliance.findings_written` | agent / `compliance` | A **pointer** to the `work.findings` rows |
| 6 | `review.decision` (Part F) | human / officer's sign-in | `approve` / `edit` / `reject` / `return`, and the reason |

- **Started before the tool runs:** the started row is committed first. If the tool or runtime crashes, the trail still shows a call that never finished.
- **No call without rows:** if the started row can't be written, the tool **doesn't run**. Every tool call goes through `tool_call`, the runtime's one dispatcher, and `func-tools` accepts only the runtime's identity (D-054).
- **Optional and repeated calls:** one `search_rules` per requirement, one `extract_document` per PDF; a skipped `find_precedents` has no rows, which is itself evidence.
- **Parallel calls:** Records and Compliance run at the same time, so rows interleave. The `call_id` (the model's own tool-call ID) pairs each started row with its finished row.
- **Failures:** a tool that raises still gets its finished row, with the error **code** only (`{"error":"upstream_unavailable"}`), never the error text.

```python
with trail.tool_call("compliance", "search_rules", args, call_id="call_9f2") as call:   # started row committed
    out = run_tool(args)
    call.done(out, retrieved=["RD-02 Art.4 v1"])                                        # finished row on exit
```

## 4. What may go in: hashes and pointers only (D-071, A-37)

- **The tension:** ledger rows can never be deleted, but §3.11 (Data governance) asks for retention, deletion and minimisation.
- **The answer:** the ledger keeps **proof**, not content. Content stays in `work.*` and SharePoint, where retention rules can delete it.

| Kept as it is | Stored as a SHA-256 | Pointer only |
|---|---|---|
| IDs (`case_id`, `run_id`), codes (`permit_type`, `document_type`, `clause_ids`), counts and flags (`top`), file names | Search questions, activity text, coordinates, document lists, findings, the model's input | Results: `{"table":"work.findings","ids":[…]}` |

- The writer enforces it: arguments outside an allow-list (`ARG_ALLOW`) become `{"sha256": …}`; a JSON column over **4,096 characters** is refused.
- **Staff identity is kept on purpose:** an officer's sign-in name and typed reason, because the brief asks who approved. The rule is about applicant data and document text.
- **Why a hash still helps the replay:** the same input always gives the same hash, so a replay can prove the arguments were identical without the ledger holding them.

## 5. Prompt versions (D-072)

- A replay must know the **exact words** the model was given.
- Prompts are files: `prompts/<prompt_id>/<version>.md`. The builder registers each version in `config.prompt_versions` with its SHA-256, the model it was evaluated with and the evaluation run (`python -m src.prompts.register … --apply`; a dry run without `--apply`).
- Before writing a model-call row, the writer checks three things, or refuses:
  1. that version is registered;
  2. for this model;
  3. the file still has the registered hash. An edited prompt without a new version would make the replay lie.
- The runtime only **reads** the register (`agent_writer` has SELECT on `config`). Part D registered the real prompts: `intake.classify`, `compliance.assess`, `compliance.coverage`, `drafting.summary` (`prompts/`).

## 6. Who may do what

| Identity | SQL role | Audit rights | Proved |
|---|---|---|---|
| `id-func-intake-dev` | `intake_api` | INSERT | Writes the 106 `intake.received` rows (B5–B7) |
| Foundry project identity (the agent runtime, Part D) | `agent_writer` | INSERT | UPDATE/DELETE refused 37359 (C3) |
| `id-func-tools-dev` | `agent_reader` | None | INSERT refused 229; UPDATE/DELETE 37359 (C3). Tools stay read-only (D-053) |
| `grp-role-platform` (`platform.ops`) | `auditor` | SELECT on `audit`; **VIEW LEDGER CONTENT** (D-077) | Reads trails and verifies the ledger; case data refused 229 (C4c) |
| The builder (database admin) | owner | Everything SQL allows, which excludes changing ledger rows | UPDATE/DELETE refused 37359 (C3) |

- **VIEW LEDGER CONTENT** lets the auditor read who committed each row and run the tamper check. Granted so that the person checking the ledger isn't only the admin who could tamper with it (separation of duties, §3.11).
- **Refused calls** go to Application Insights; a ledger row is written only when the refusal belongs to a case (D-076).

## 7. Reading and checking a trail (D-075)

**The view `audit.v_case_trail`** = every ledger row, plus:
- `commit_time` and `committed_by`, from the ledger's own transaction records;
- the registered model and hash of the prompt the row names.

| Column | Comes from | What it is |
|---|---|---|
| `actor_id` = `func-intake` | Our code | A **claim**: what the code wrote |
| `committed_by` = `id-func-intake-dev` | The database | **Evidence**: which identity signed in and saved it |

The ledger stores a managed identity as `<client ID>@<tenant ID>`; `case_trail.py` shows its name instead and never saves the tenant ID.

**`eval/case_trail.py <case_id>`** prints the timeline and checks:
- every tool the model asked for started, every start finished, nothing finished without starting (paired by run **and** `call_id`);
- every prompt is registered for the model used, and the repo's file still matches.

## 8. The tamper check: digests (D-074)

- **Digest:** a small JSON from `sys.sp_generate_database_ledger_digest`: the latest **block**, its **hash** and two times. Our Azure digest: block 2, up to the end of the B7 replay.
- **Verify:** `sys.sp_verify_database_ledger` recomputes the chain up to that block and compares.
- **Why keep it outside the database:** someone with full control of the database could rebuild the whole chain. A copy of the fingerprint kept elsewhere (here, the repo, whose git history makes it hard to alter quietly) can't be rebuilt from inside, so a mismatch shows.
- **Production setting (roadmap):** automatic digests every 30 seconds into **locked** immutable Blob Storage. Not used here: a locked policy can't be removed, and it adds a storage account (D-031).

> [!warning] Two conditions for verification (found in C2)
> Snapshot isolation must be on (error **37498** otherwise; it was already on in our Azure SQL, C3), and the procedure can't run inside a transaction (error **574**).

## 9. How we proved it

| Step | Where | Result |
|---|---|---|
| C0 | Microsoft Learn | Ledger can't be reverted; DROP renames; TRUNCATE refused; verification needs VIEW LEDGER CONTENT; no error text documented |
| C1 | Laptop | Writer, register and checks: 17 tests (18 after C4a; 248 in the repo) |
| C2 (AU-000) | Docker SQL, test rows | 5 rows written as `agent_writer`; UPDATE/DELETE **37359** for admin and all roles; TRUNCATE **13545**; INSERT as `agent_reader` **229**; digest verified |
| C3 (AU-001) | **Azure**, no inserts | UPDATE/DELETE **37359** for the admin and the three service identities; INSERT **229**; 106 rows and the oldest row's fingerprint identical before and after |
| C4 (AU-002) | **Azure** | View and grant applied; digest saved and **verified**, by the builder and by `platform.ops`; both intake cases' trails: committed by `id-func-intake-dev`, 0 problems; `platform.ops` refused case data (**229**) |

**What only the live runs revealed:**
1. The ledger refuses **before** permissions are checked (C2).
2. The ledger names the real sign-in, not an impersonated user (`ORIGINAL_LOGIN()`), so impersonation can't fake a writer (C2).
3. SQL can't impersonate a **group**, so the auditor's "can't change rows" couldn't be tried in C3 (error 15517); its rights are read-only anyway, and C4c tested it as the real person.
4. Pairing tool calls by `call_id` alone let one run hide another run's gap; fixed to run + `call_id` (C4a).
5. `platform.ops` sign-in was blocked (AADSTS530035): the VPN's IP made a first sign-in look risky ([[02 Identity and Access]] §8).

## 10. Built, limited, not built

| | Status |
|---|---|
| Writer, prompt register, content rules | **Built**; used by the hosted agent since 2026-12-11 (AG-002: 38 rows committed by the agent's own identity) |
| Ledger refusal for every identity | **Proved** in Azure (AU-001) |
| Trail view, digest, auditor access | **Built and proved** (AU-002) |
| Real agent rows, real prompts | **Built** (Part D): every step and model call, with its prompt version |
| Officer decision rows | **Built** (Part F): the approval flow adds `workflow.decision_recorded` through the procedure `audit.record_decision` (D-112, D-118; WF-001) |
| Copilot Studio calls outside the runtime | **Built** (Part G): `audit.record_copilot_event`, written by the tools for each copilot call, refusals included (D-124) |
| Re-running a step from its recorded inputs | **Not built**: no tool re-runs a step. The ledger records which prompt version and model each step used (§5) |
| Automatic digest storage | **Roadmap** (D-074) |
| A tampered row being caught | **Not shown**: it would mean editing database files by hand; verification shows the chain is intact |

## 11. Common confusions

- **"Append-only means nobody *should* update it."** → SQL **can't**: the table refuses (37359). Permissions are a second, separate layer (229).
- **"Audit means logs in Application Insights."** → Application Insights is for tracing and keeps data only for a set retention period; the ledger is the evidence. Tools log to Application Insights. The ledger is written by the agent, intake, and (through stored procedures only) the copilot tools and the approval flow.
- **"Put everything in the ledger, to be safe."** → The opposite: anything in it stays for ever, so personal data would break retention rules (D-071).
- **"`actor_id` proves who wrote the row."** → It's what the code said. `committed_by` is what the database recorded.
- **"The hash chain alone proves nothing was changed."** → Only against a fingerprint kept outside the database: the digest.
- **"Part C runs the agents."** → No. Part C built what they write with; Part D builds the agents.

## 12. Code reading order

Read each file's docstring first (WHAT, WHY, FLOW, TESTS), then the code. About 1 hour.

1. [schema.sql](../schema.sql): search `CREATE TABLE audit.agent_steps` (the columns, `LEDGER = ON (APPEND_ONLY = ON)`), `config.prompt_versions`, the roles `agent_writer` and `auditor`, and `audit.v_case_trail`.
2. [audit.py](../../src/common/audit.py): one row; the 4,096-character check on the JSON columns.
3. [audit_trail.py](../../src/common/audit_trail.py): FLOW first, then `tool_call` (the started/finished pair), `mask_args` with `ARG_ALLOW`, and `trail_problems`.
4. [registry.py](../../src/prompts/registry.py), then [register.py](../../src/prompts/register.py): the three conditions on a prompt; dry run first.
5. [test_audit.py](../../tests/audit/test_audit.py): each decision as a test; `test_complete_trail_with_parallel_calls_of_the_same_tool` shows `call_id` at work.
6. [ledger_check.py](../../eval/ledger_check.py): `attempt()` (run a statement that should fail, always roll back, record the error); `run_local()` (C2) and `run_azure()` with `baseline()` (C3).
7. [audit.sql](../../infra/sql/audit.sql): the view and the grant.
8. [case_trail.py](../../eval/case_trail.py) and [ledger_digest.py](../../eval/ledger_digest.py): how the auditor reads and checks.

**The JSON files** (what each is for; skim):

9. The JSON inside a row: `tool_calls` on a model-call row `{"requested":[{"call_id","name"}]}`; on a started row `{"call_id","name","args"}` (hashed where needed); on a finished row `{"call_id","name","result_hash","tool_version"}`. `retrieved_chunk_ids`: a list such as `["RD-02 Art.4 v1"]`. `output_ref`: a pointer or `{"error": code}`.
10. [ledger-local-2026-12-10.json](../../eval/results/ledger-local-2026-12-10.json) (AU-000): `change_attempts` with their error numbers; `ledger` (view name, hidden columns, who committed); `digest_check`.
11. [ledger-azure-2026-12-10.json](../../eval/results/ledger-azure-2026-12-10.json) (AU-001): `roles`, `before`/`after` (identical), `change_attempts`, `not_impersonable`.
12. [ledger-digest-2026-12-10.json](../../eval/results/ledger-digest-2026-12-10.json): `block_id`, `hash`, times.
13. [case-trail-UC1-PT1-000002-auditor-2026-12-10.json](../../eval/results/case-trail-UC1-PT1-000002-auditor-2026-12-10.json) (AU-002): the drop-folder case's trail as `platform.ops` read it, with `case_data_read` refused.

Self-check: why can't the C3 test insert rows into the Azure ledger? Why does a role with no UPDATE grant get 37359, not 229? Why is the digest saved outside the database?
