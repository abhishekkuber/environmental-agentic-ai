---
tags: [projects/tm-assessment, learning, azure/functions, intake, sharepoint]
aliases: [Intake API, func-intake, Front desk]
created: 2026-12-09
updated: 2026-12-09
---

# Intake API

> **TL;DR:** The intake API turns a submitted application pack into a case: one SQL row, the files in SharePoint, and the first line in the audit log. It's plain code with no model (D-017), served by the Function App `func-intake`. Built and tested on the laptop (B0–B2), given its permissions (B3), running in Azure behind Entra sign-in (B4), smoke-tested (B5), with the SharePoint drop folder live (B6) and all 105 packs loaded as cases (B7, IN-001). **Part B is complete.**

Prerequisites: [[02 Identity and Access]] §3–4 (managed identities), [[05 Data and Search]] (Azure SQL, SharePoint libraries), [[06 Tools]] §2–4 (Function Apps, strict contracts, typed errors).

---

## 1. What it is and where it sits

- **What:** the front desk of the system. Brief §3.7 FR-1.1 (Must): accept a pack by REST with OpenAPI **or** by a SharePoint drop folder, and create a case.
- **In the building analogy** ([[01 Microsoft Cloud Basics]]): reception. It checks the envelope, stamps a case number on it, files the papers in the right department's cabinet, and writes one line in the register. It doesn't read the papers.
- **Why plain code, not an agent (D-017):** creating a case is a fixed procedure. Nothing in it needs judgement, so no model is involved, and a document's text can't change what happens.

| Way in | Who | What calls the intake code | Status |
|---|---|---|---|
| Portal | The applicant, through the Authority's website (simulated by a script, A-14) | `POST /api/submissions` on `func-intake` | **Built** (local) |
| Drop folder | An intake officer (e.g. `intake.air`) with a pack that came by email or on paper | A timer in `func-intake` that checks `Applications/<department>/_drop/` every 10 minutes (D-067) | Planned (B6) |

Both ways end in the **same function**, `submit()` in `src/intake/submit.py`, so every pack gets the same checks, numbering, storage and audit.

```mermaid
flowchart LR
  P[Portal] -->|POST /api/submissions| S["submit()"]
  D[Officer: _drop folder + columns] -->|timer, every 10 min| S
  S --> C[checks + fingerprint]
  C --> N[case number from SQL sequence]
  N --> F[files to SharePoint Applications/dept/case]
  F --> R[case row + audit row, one transaction]
```

## 2. What a request looks like

The request is the generator's `portal_payload` (minus `contact_email`) plus each file as base64:

```json
{"submission_id": "SUB-P1-001", "permit_type": "PT-1", "applicant_id": "APP-0233", "site_id": "SITE-0292",
 "application_date": "2026-07-20", "language": "en", "parent_case_id": null,
 "documents": [{"file_name": "application_form.pdf", "declared_type": "C1", "content_base64": "JVBERi0x…"}]}
```

What is **not** an input, on purpose:

| Not sent | Why |
|---|---|
| `department` | Derived from the permit type (PT-1 → `air_industrial`, PT-2 → `groundwater`, D-018), so nobody can file a PT-1 pack under Groundwater |
| `case_id` | Taken from a SQL sequence (D-061), so a caller can never pick or guess a case's key |
| `contact_email` | Intake doesn't need it; the registry has the applicant's details (least privilege) |

- **`base64`:** a way to write file bytes as plain text, so a PDF can travel inside JSON. About a third bigger than the file.
- **`submission_id`** doubles as the **idempotency key**: "idempotent" means sending the same thing twice has the same effect as sending it once.

## 3. The checks (before anything is stored)

Two layers, both returning **400 `invalid_input`** with every problem listed, naming the field but never echoing the value:

| Layer | Checks | Where |
|---|---|---|
| Format (Pydantic) | Unknown fields refused; ID patterns (`SUB-…`, `APP-0000`, `SITE-0000`); PT-1/PT-2; `en` only (D-020); 1–15 documents; file name = no folders, no `..`, ends `.pdf` (the same pattern `extract_document` accepts) | `src/intake/contracts.py` |
| Content | Valid base64; ≤ 20 MB per file, ≤ 100 MB per pack; starts with `%PDF-` (a real PDF, not a renamed file); no two files with the same name (ignoring case: SharePoint does); declared type on this permit's checklist; application date not in the future (D-060) | `src/intake/validate.py` |
| Resubmission | Parent case exists, same applicant, same permit type, not dated later | `src/intake/submit.py` |

What intake does **not** check: whether a document is legible, complete or consistent. That is the agents' job in Part D (`extract_document`, `check_completeness`, [[06 Tools]]).

## 4. The same pack twice: fingerprint and idempotency

- **Fingerprint** (`pack_sha256`): a SHA-256 over the request's fields plus every file's SHA-256, files in name order.
- On arrival, intake looks up the `submission_id`:

| Seen before? | Fingerprint | Answer | Stored again? |
|---|---|---|---|
| No | n/a | **201**, new case | Yes |
| Yes | Same | **200**, same case, `duplicate: true` | No |
| Yes | Different | **409 `conflict`**: use a new submission ID for a changed pack | No |

- **Two identical requests at the same moment:** both pass the "seen before?" check; the second insert hits the primary key, and is answered like a resend (200).
- **Why it matters:** a portal that times out will resend. Without this, one application would become two cases.

## 5. Case numbers, storage and the commit point

- **Case number:** `SELECT NEXT VALUE FOR work.case_seq_pt1` → `UC1-PT1-000001`. A **sequence** is a SQL object that hands out the next number, like a ticket roll; `intake_api` may take numbers and nothing else new (B1, 07).
- **Storage:** each file goes to `Applications/<department>/<case_id>/<file>` with Microsoft Graph (`PUT …/root:/air_industrial/UC1-PT1-000001/site_plan.pdf:/content`). The path rule lives in one place, `src/common/case_paths.py`, used by intake (writer) and `extract_document` (reader). A test proves the two build the same address.
- **Commit point:** the `work.submissions` row and its audit row are inserted in **one transaction** (both or neither). So there's never a case without its first audit line (FR-1.19).

| If this fails | Result | Why it's safe |
|---|---|---|
| An upload | 503, no case row | The sender resends. The half-filled folder has no case row, so no tool can reach it |
| The audit insert | 503, the case row is rolled back | No case without an audit line |
| SQL unreachable | 503, retryable | Resending is idempotent (§4) |
| Graph says "not allowed" | 500 `misconfigured` | A missing grant is a platform problem, not the sender's |

## 6. The audit row

`src/common/audit.py` writes one row of `audit.agent_steps`, the append-only ledger (D-015): rows can be added, never changed. Built small in Part B (D-066); Part C extends it for the agents.

| Column | Intake's value |
|---|---|
| `step_name` | `intake.received` |
| `actor_type`, `actor_id` | `system`, `func-intake` |
| `input_hash` | The pack's fingerprint |
| `output_ref` | Channel, department, each file's name, type, SHA-256 and size |
| `prompt_version`, `model_deployment` | Empty: no model |

No names or document text: IDs and hashes only.

## 7. Switches, files and how it ran

| Setting | Laptop | Azure (B4) |
|---|---|---|
| `INTAKE_LEDGER` | `memory` (no SQL touched) | `sql` (as `intake_api`) |
| `INTAKE_STORE` | `local` (`data/output/intake_store/`) | `sharepoint` |
| `CONFIG_SOURCE` | `seed` | `sql` |
| `INTAKE_REQUIRE_ROLE` | `false` (no Easy Auth on the laptop) | absent, so the role check is **on** |

How it went (B0–B2, 2026-12-09):
1. **B0, Microsoft Learn:** the list-level SharePoint grant is documented, but not explicitly for `/drives/…` uploads, so it's tested live in B5 with a fallback (D-064). Granting an app on a list "breaks inheritance" (the library keeps its own copy of permissions), so B5 also checks nobody's access changed.
2. **B1, SQL:** fingerprint column, two sequences, grant; the tools' view `work.v_case_context`. Read back from `sys.database_permissions`.
3. **B2, code:** 45 tests. All 105 generated packs replayed: 105 cases, no gaps in numbering, every file byte-identical, every resubmission linked to its parent.
4. **Local run** (`func start`): new pack 201 → resend 200 `duplicate` → `../x.pdf` 400; one log line per call.

## 8. Who may call it: two checks at the door (B4, D-062, D-069)

| Check | Done by | Refuses | Status code |
|---|---|---|---|
| 1. Is there a valid Entra token, issued for this API? | **Easy Auth**: App Service's built-in sign-in, switched on in Bicep (`authsettingsV2`). Runs in front of the app | No token, a fake or expired token, a token for another API | **401**, our code never runs |
| 2. Does the token carry the `Submission.Submit` role? | **Our code**, `src/intake/caller.py` | A valid token without the role | **403** `forbidden` |

- **Why two:** Easy Auth checks the token, not the role. Entra already gives tokens only to assigned callers ("assignment required", B3), so check 2 matters only if that switch is turned off by mistake. Defence in depth.
- **How the code knows the caller:** Easy Auth passes the token's claims to the app in a header, `X-MS-CLIENT-PRINCIPAL` (base64 JSON: `{"claims":[{"typ":"roles","val":"Submission.Submit"}, …]}`). The platform removes any copy of it a caller sends itself, so it can't be forged.
- **Two audience forms:** a version-2 token names the API by its bare client ID (`2b2b24ec-…`), not `api://2b2b24ec-…`. Easy Auth's `allowedAudiences` lists both.
- **How it went (B5, 2026-12-09):** the first two packs → 201 (`UC1-PT1-000001`, `UC1-PT2-000001`); resend → 200 duplicate; one changed byte → 409; files byte-identical in SharePoint, "created by `id-func-intake-dev`"; both sequences still at 1 (refusals take no number).
- **B4 probe:** no token → 401; fake token → 401; the admin's token → `openapi.json` 200 (identical to the repo); the admin's token with an empty body → 400 (passed both checks, then the contract refused it; nothing stored).

## 9. The drop folder (B6, D-063, D-067)

An intake officer with a paper pack, in SharePoint only:
```
Applications/air_industrial/_drop/P1-002 drop test/   ← new folder, 5 PDFs uploaded
  grid view: Permit type PT-1 · Applicant ID APP-0033 · Site ID SITE-0031 · each file's Document type · Ready = Yes
≤ 10 min: Intake status "Submitted: UC1-PT1-000002 (5 files)", Ready No, the PDFs moved into the case folder
```

- **The timer:** every 10 minutes `drop_folder_tick` lists ready folders. None → stop, no SQL, so the paused database stays paused (cost).
- **Same procedure:** the folder becomes the same request the portal sends and goes through the same `submit()`. Only the `channel` differs (`sharepoint_drop`).
- **Department guard:** the department comes from the permit type, so a PT-2 pack in the **air** drop is refused. Otherwise an air officer could create a Groundwater case.
- **Repeat-proof:** the submission ID is made from the folder's SharePoint ID, so a second tick on the same folder is a duplicate.
- **Content types:** a SharePoint folder is a "Folder" item. Its Properties pane shows only columns linked to that type, and ours couldn't be linked, so officers use **Edit in grid view**. The API doesn't care, so the timer's own writes work either way.
- **A sleeping database:** serverless Azure SQL pauses after an hour idle and takes about a minute to wake. The first pack after a quiet hour meets a sleeping database: the folder says "Waiting…" and the next tick goes through. The live test found this the hard way (first tick crashed; fixed).

## 10. The full replay (B7, IN-001)

All 105 packs went through the live API twice:
- **Pass 1:** 103 new cases, plus 2 duplicates (from B5).
- **Pass 2:** 105 duplicates, so 0 new cases.

Then Azure was read back: 105/105 rows equal the generator's facts, 574/574 files byte-identical, one audit row each, no orphan folders, no gaps in the numbering.

- **Resubmissions:** a resubmission names its earlier case by the generator's label (`UC1-P2-029`). The replay sends parents first and swaps in the real case ID each parent got (`UC1-PT2-000039`).
- **Where to find a pack's case:** the map is in `eval/results/intake-replay-2026-12-09.json`. These 106 cases are what Part D's agents will work on.

## 11. Common confusions

- **"Is the intake API an agent?"** → No. Plain code (D-017); the agents start after it, in Part D.
- **"Does intake read the PDFs?"** → It checks they are PDFs and hashes them; it never reads their content.
- **"Who chooses the case number?"** → SQL, from a sequence. The caller can't send one; it's refused as an unknown field.
- **"Why is `contact_email` refused when the portal has it?"** → The contract is strict: unknown fields are errors, so a typo is never silently dropped. The portal sends only what intake needs.
- **"Is the drop folder a different system?"** → No. Same `submit()`; only the trigger differs (a timer instead of an HTTP call).
- **"Why `ANONYMOUS` in `function_app.py` if it must be signed in?"** → It means "no function keys". Entra sign-in is switched on by the platform at deploy (D-062), before our code runs.
- **"401 and 403 are the same thing."** → 401: "I don't know who you are" (no valid token; the platform). 403: "I know who you are, and you may not" (no role; our code).
- **"The drop folder was deleted."** → Only its PDFs are cleared, after they're copied into the case folder. The empty folder stays, with its status, as the officer's receipt.
- **"Intake checked the pack, so it's complete."** → Intake checks the envelope (PDFs, sizes, declared types on the checklist, IDs, dates). Whether the documents really are what they claim, valid and complete is the Intake **agent**'s job in Part D (scenario A2 passes intake and is caught there).
- **"Who reads `openapi.json`?"** → Not our code: it checks calls against the Python models the file is generated from. Callers read it: the portal, and for the tools, the agents and the Copilot Studio connector.

## 12. Code reading order
Read each file's docstring first (WHAT, WHY, FLOW, TESTS), then the code. About 2 hours for all of it.

**B2: the API itself, in the order a submission runs**

1. [case_paths.py](../../src/common/case_paths.py): one path rule for the writer (intake) and the reader (`extract_document`).
2. [contracts.py](../../src/intake/contracts.py): what the portal may send; department and case ID are not inputs.
3. [validate.py](../../src/intake/validate.py): content checks and the pack fingerprint.
4. [audit.py](../../src/common/audit.py): one audit row (D-066).
5. [ledger.py](../../src/intake/ledger.py): SQL: find, parent, next number, case + audit in one transaction.
6. [store.py](../../src/intake/store.py): SharePoint or a local folder.
7. [submit.py](../../src/intake/submit.py): the procedure both channels share (read its FLOW first).
8. [function_app.py](../../func-intake/function_app.py), then [test_intake.py](../../tests/intake/test_intake.py).

**The JSON files around it** (what each is for; skim, don't study)

9. A request body: one pack's `portal_payload` plus each file as base64. Example in [[07 Intake API]] §2. This is what the portal sends.
10. [openapi.json](../../func-intake/openapi.json): the API's contract, **generated** from `contracts.py` by [openapi.py](../../src/intake/openapi.py), never hand-written. Look at one thing: `DocumentIn` shows the limits (`maxLength` of the base64 = 20 MB file) and the allowed `declared_type` codes. Callers (the portal, later a connector) read this file to know what to send.
11. [host.json](../../func-intake/host.json): settings for the whole Function App. Only three matter: log levels (our `intake` logger at Information), `routePrefix: api` (why URLs start `/api/`), and `functionTimeout` 2 minutes (a hung upload stops instead of running up cost).
12. [local.settings.example.json](../../func-intake/local.settings.example.json): the app settings for a laptop run, all switched to local (`INTAKE_LEDGER=memory`, `INTAKE_STORE=local`, `CONFIG_SOURCE=seed`). You copy it to `local.settings.json` (git-ignored). In Azure the same names are set by Bicep (B4) with the real values.
13. [outputs-intake-api.json](../../infra/entra/outputs-intake-api.json): IDs written by the B3 script (client ID, app role ID, scope ID, service principal). B4 passes the client ID to Bicep as a parameter. IDs, not secrets.

**B1: the database**

14. [intake.sql](../../infra/sql/intake.sql): the fingerprint column, the two case-number sequences, the grants.

**B3: who may call it, and what it may touch**

15. [app-intake-api.sh](../../infra/entra/app-intake-api.sh): the API's app registration (the "door" Entra checks tokens against).
16. [grant-graph-mi.sh](../../infra/entra/grant-graph-mi.sh): gives a managed identity the Graph permission "lists named one by one".
17. [grant_list.py](../../src/sharepoint/grant_list.py): names the one list each identity may use, and how (write or read).

**B4: into Azure**

18. [caller.py](../../src/intake/caller.py): the role check behind Easy Auth (403 without `Submission.Submit`).
19. [functionApp.bicep](../../infra/modules/functionApp.bicep): the `auth` resource at the end (Easy Auth: sign-in required, 401, two audiences).
20. [main.bicep](../../infra/main.bicep): search `funcIntake`: the four intake app settings; and the two new parameters at the top.
21. [main.bicepparam](../../infra/main.bicepparam): where those parameters come from (environment variables, no default).
22. [drive_id.py](../../src/sharepoint/drive_id.py): looks up the `Applications` library's ID for the settings.

**B5: the smoke test**

23. [send_packs.py](../../src/intake/send_packs.py): sends a generated pack to the live API the way the portal would (also used for B7).

**B6: the drop folder**

24. [drop.py](../../src/intake/drop.py): one timer tick: ready folders → checks → same `submit()` → status → clear. Read its WHY for the department guard and the order of writes.
25. [function_app.py](../../func-intake/function_app.py): `drop_folder_tick` at the bottom (the timer schedule `0 */10 * * * *`).
26. [test_drop.py](../../tests/intake/test_drop.py): the fake SharePoint built from real packs; each officer mistake as a test.
27. [drop_columns.py](../../src/sharepoint/drop_columns.py): the six columns, the `_drop` folders, the content-type links (and the one Graph refused).

**B7: the replay**

28. [replay_intake.py](../../eval/replay_intake.py): IN-001, all 105 packs through the live API, then Azure read back.

Self-check: why are `department` and `case_id` **not** in the request body? And why does an empty body with your token get 400, not 401?
