---
status: Done (2026-12-09)
created: 2026-12-08
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part B)
decisions: [D-060 to D-066 (this handoff), D-015, D-017, D-018, D-031, D-033, D-036, D-037, D-043, D-048, D-052, D-054, D-058; new ones listed in B-Dec below]
assumptions: [A-11, A-12, A-15]
open_questions: [none open; Q-17 closed by D-067; R-12 mitigated by D-068]
brief: [§3.7 FR-1.1, §3.9, §3.11, §2.4, §2.6, §5.1 item 3]
inputs: [data/output/packs/*/facts.json (portal_payload, 105 packs), docs/schema.sql, infra/sql/, src/tools/ (contract pattern), func-tools/ (Functions layout)]
---

# Handoff: Phase 3 Part B, intake API in `func-intake` (FR-1.1)

## Goal

FR-1.1 (§3.7, Must): accept an application pack through a REST API described by OpenAPI, and through a SharePoint drop folder, and create a case.

By the end of this handoff:
1. A pack sent to `POST /api/submissions` is checked, stored in SharePoint at `Applications/<department>/<case_id>/<file>`, and recorded as one row in `work.submissions`.
2. An `intake.received` row is written to `audit.agent_steps` (FR-1.19).
3. Sending the same pack again returns the same case. It does not create a second one.
4. A pack dropped into the department's drop folder takes the same path.
5. All 105 synthetic packs have been submitted to the deployed API, so Part D has real cases to work on (D-059).

**Why it's code, not an agent (D-017, A-15):** creating a case is a fixed procedure: check, store, record. Nothing in it needs judgement, so no model is involved, and a document's text can't change what happens.

**Not in scope:**
- **Starting the agent run.** Part D decides how a new case starts the workflow, and the runtime creates the `work.case_runs` row (see B-Dec 6).
- **The Dataverse case record** (A-15). Part F builds the Dataverse tables, then adds the case row at submission.
- **Reading or classifying documents.** That is `extract_document` in the Intake step (Part D). Intake stores the files as received.
- **Virus scanning.** SharePoint Online scans uploaded files itself; anything more goes in the roadmap.

## 1. What already exists

| Ready | Where |
|---|---|
| `func-intake` Function App (Flex Consumption, no code), identity `id-func-intake-dev`, its own storage account | `infra/main.bicep` (D-036, D-043) |
| SQL role `intake_api`: INSERT and SELECT on `work.submissions`, INSERT on `audit.agent_steps`; mapped to `id-func-intake-dev` | `docs/schema.sql`, `infra/sql/identities.sql`; 07 (Implemented 2026-12-03) |
| `Applications` library with `air_industrial` and `groundwater` folders, each limited to its department group | D-033; handoff 2026-12-03 |
| The portal's request for each pack: `portal_payload` in `facts.json` (submission ID `SUB-P1-001`, applicant, site, permit type, application date, document list with declared types, `parent_case_id` for the 15 resubmissions) | `data/output/packs/` (105 packs, 574 PDFs, largest 2.5 MB, average pack 0.57 MB) |
| A typed contract pattern to copy (strict Pydantic models, generated OpenAPI, typed errors, one log line per call) | `src/tools/contracts.py`, `runner.py`, `openapi.py` |
| The file path `extract_document` reads: `<department>/<case_id>/<file_name>` in `Applications`, and its file-name pattern | `src/tools/document_source.py`, `extract_document.py` (D-058) |
| The view the tools read, `work.v_case_context`, written but not applied (`make sql-case-context`) | D-052; handoff 2026-12-07-phase3a-tools A0 |

**Still missing:**
- `id-func-intake-dev` can't write to SharePoint yet. 07 lists that grant as "Planned".
- `func-intake` has no sign-in in front of it.
- `work.submissions` has no column that tells a retry apart from a changed pack.

## 2. The request and the response

The request body is `portal_payload` plus the files, so the synthetic packs can be replayed exactly as generated:

```json
{
  "submission_id": "SUB-P1-001",
  "permit_type": "PT-1",
  "applicant_id": "APP-0233",
  "site_id": "SITE-0292",
  "application_date": "2026-07-20",
  "language": "en",
  "parent_case_id": null,
  "documents": [
    {"file_name": "application_form.pdf", "declared_type": "C1", "content_base64": "JVBERi0xLjcK…"}
  ]
}
```

- **The department isn't an input.** It's derived from the permit type (D-018), so a caller can't file a PT-1 pack under Groundwater.
- **The case ID isn't an input.** Intake allocates it (B-Dec 2).
- **`contact_email` is dropped.** The payload has it, but intake doesn't need it, and the registry already holds the applicant's details (least privilege).

**Checks, before anything is stored.** A failure returns 400 with a typed error, as the tools do (T1, T11):
- unknown fields are refused;
- the IDs must match their patterns (`SUB-…`, `APP-\d{4}`, `SITE-\d{4}`);
- the permit type must be PT-1 or PT-2;
- the language must be `en` (D-020);
- the application date can't be in the future (B-Dec 1);
- 1–15 documents;
- each file name must match `extract_document`'s pattern (no folders, no `..`), and names must be unique;
- each file must start with `%PDF-` and be at most 20 MB, the same limit as `extract_document`;
- the declared type must be one of that permit's checklist codes;
- a `parent_case_id` must exist with the same applicant and permit type.

**Response:**
- **201 (new case):** `{case_id, submission_id, department, status: "received", documents: [{file_name, sha256, size_bytes}]}`.
- **200 (the same submission again):** the same body plus `duplicate: true`.
- **409 `conflict`:** the same `submission_id` with different content.

**Order of work, and what happens if a step fails:**
1. Check the request.
2. Look up the `submission_id`.
3. Allocate the case ID.
4. Upload the files.
5. Insert the `work.submissions` row. **This is the commit point.**
6. Write the audit row.

- **The upload fails:** no row is written, and the caller retries. A folder left behind by a failed attempt has no case row, so no tool can reach it (the tools only open folders of cases in `work.v_case_context`). The B7 check lists any such folders.
- **The row insert fails because the `submission_id` already exists** (two requests at once): the request is answered as a duplicate.

## 3. Decisions needed (B-Dec), with recommendations

| # | Question | Recommendation | Needed before |
|---|---|---|---|
| B-Dec 1 → **D-060 accepted** | **Where does the application date come from?** A-12 says "the submission timestamp". The payloads carry fixed dates (11 March to 16 November 2026; 10 before 1 July). If intake stamped today's date, every case would get the 500 m rule (v2), and the 300 m tests would be lost | **Take `application_date` from the portal.** The portal is the Authority's own system, authenticated (B-Dec 3), and it records when the applicant submitted; intake doesn't trust the applicant, it trusts the portal. Checks: not in the future, and not before the parent case's date. `received_at` keeps the real arrival time, so any gap is visible. The drop folder has no portal, so its date is the day the pack was dropped. A-12 is reworded to "the submission timestamp recorded by the portal" (new D-0nn) | B2 |
| B-Dec 2 → **D-061 accepted** | **Who sets the case ID?** The labels use `UC1-P1-001`; the payload has no case ID | **Intake allocates it from a SQL sequence:** `UC1-PT1-000001` / `UC1-PT2-000001`, which matches the tools' `CaseId` pattern. The caller never chooses a case ID. Evaluation maps case → pack through `submission_id` (`SUB-P1-001` ↔ pack `P1-001`). Replay translates `parent_case_id` from the pack's ID to the allocated one | B1 |
| B-Dec 3 → **D-062 accepted** | **How do callers sign in to `func-intake`?** Function keys are secrets (D-037). D-054 left API Management to Part B | **Built-in Entra authentication, as D-054** (an app registration for the intake API, with callers listed). Allowed callers: the replay script (the builder's sign-in, standing in for the portal) and the drop-folder route (B-Dec 4). **No API Management now:** it adds cost and setup (D-031) for rate limiting and a public portal front door. Named in the roadmap as the production front door; a stated deviation | B4 |
| B-Dec 4 → **D-063 accepted** (officer side: SharePoint columns, not a JSON file; user decision); pick-up: **D-067 accepted**, timer Function (Q-17 closed). The text in this row is the original proposal; D-063 and D-067 supersede it | **The SharePoint drop folder: how is a dropped pack picked up?** A drop has no portal metadata (permit type, applicant, site) | Drop folder per department: `Applications/<department>/_drop/<any name>/` (the department's permissions already apply). The officer drops the PDFs plus a `submission.json` with the same fields as the API (no file contents). **Recommended trigger: Power Automate** "when a file is created" (the manifest) → calls the same API with `channel = sharepoint_drop`. It's the brief's low-code tool and is exported with the solution (§5.1 item 3). **Check in B0:** that a flow can call an Entra-protected API **without a secret** (the "HTTP with Microsoft Entra ID (preauthorized)" connector, with the connection owner's sign-in, in a Developer environment). **Fallback, if not:** a timer Function (every 10 minutes) with its managed identity reads the drop folders through Graph and touches SQL only when it finds a manifest (so the serverless database doesn't stay awake). The drop is then moved into the case folder | B6 |
| B-Dec 5 → **D-064 accepted** | **How narrow is the intake identity's SharePoint grant?** 07 plans `Sites.Selected` (whole `Permits` site) | **List-level write on `Applications` only** (`Lists.SelectedOperations.Selected`, application mode), the same route as D-058 for the tools' read. Granted with the temporary `Sites.FullControl.All` pattern of D-048, removed after; tested from Azure in B5 | B4 |
| B-Dec 6 → **D-065 accepted** | **Who creates the case run?** The main handoff says intake does, but `intake_api` has no grant on `work.case_runs`, and a run needs `prompt_bundle_ver`, which only the runtime knows | **The agent runtime creates it when the run starts (Part D).** Intake stops at the submission row and the audit row. The main handoff's Part B line is corrected | B2 |
| B-Dec 7 → **D-066 accepted** | **Where does the audit helper come from?** Part C builds `audit.write_step`, but intake needs it first | **Build the helper in B** (`src/common/audit.py`, one parameterised INSERT; fields not used by intake stay NULL). Part C keeps the rest: the agent fields, the "update is refused" proof (D-015) and the runtime's use | B2 |

## 4. Steps

### B0: checks on Microsoft Learn (no cost)
- `Lists.SelectedOperations.Selected` with **write** for a managed identity (application mode), and whether it covers creating folders and uploading under `/drives/{id}/root:/…`.
- Graph simple upload size limit (each file ≤ 2.5 MB here, but record the limit).
- The request body limit on Flex Consumption HTTP triggers. The largest pack is about 4 MB as base64.
- Graph: reading and writing SharePoint column values on folders and files, filtering on Ready, and moving files, with the list-level grant (D-064, D-067).

**Stop and report** if a check fails; the fallback becomes a recorded decision.

### B1: SQL changes (approval: applied to Azure SQL)
`infra/sql/intake.sql` (re-runnable), mirrored in `docs/schema.sql`:
- `work.submissions.pack_sha256 CHAR(64) NOT NULL`: a hash over the payload fields and every file's hash, used to tell a retry from a changed pack. The table is empty, so `NOT NULL` is safe.
- `CREATE SEQUENCE work.case_seq_pt1`, `work.case_seq_pt2`; `GRANT UPDATE` on both to `intake_api` (needed for `NEXT VALUE FOR`).
- Apply `make sql-case-context` too (the D-052 view and its grant, written in A0); the tools need it from Part D.

Check afterwards: the view's columns and grant; `intake_api` can take a sequence value but can't read any other `work` table.

### B2: code, offline
`src/intake/`:

| File | What |
|---|---|
| `contracts.py` | `SubmissionRequest` / `SubmissionResponse` (strict, `extra=forbid`); OpenAPI generated with a version, as the tools do |
| `validate.py` | The checks in §2 |
| `store.py` | `SharePointStore` (Graph PUT to `Applications/<department>/<case_id>/<file>`) and `LocalStore` (a folder under `data/output/`), switched by `INTAKE_STORE` (local \| sharepoint) |
| `ledger.py` | SQL: duplicate lookup, sequence, insert (all parameterised); `FakeLedger` for tests |
| `submit.py` | The order of work in §2 |

Also:
- `src/common/audit.py`: `write_step(...)` (B-Dec 7).
- `func-intake/function_app.py`: thin HTTP layer (`POST /api/submissions`, `GET /api/openapi.json`).
- `func-intake/README.md` with the what and why of each piece.

**Tests** (`tests/intake/`), against fakes:
- every check in §2 refuses with a typed 400;
- a duplicate gives the same case; a changed pack gives 409; two requests at once give one case;
- the department follows the permit type;
- the stored path equals what `document_source.py` reads (a test feeds an intake-stored pack to `extract_document`'s `LocalDocuments`);
- an upload failure writes no row;
- the audit row's fields;
- all 105 `portal_payload`s are accepted, and a resubmission's parent is found.

### B3: identity (approval: tenant changes; recorded in 07)
- An app registration for the intake API, with an app role that callers must hold (B-Dec 3).
- Graph app role `Lists.SelectedOperations.Selected` for `id-func-intake-dev`; a list grant, **write** on `Applications` (B-Dec 5). The temporary `Sites.FullControl.All` is removed after.

### B4: Bicep and deploy (approval: what-if shown, then deploy; then the code deploy)
- **`func-intake` app settings:** `SQL_SERVER`, `SQL_DATABASE`, `INTAKE_STORE=sharepoint`, `APPLICATIONS_DRIVE_ID`, `PERMITS_SITE_ID`.
- **Authentication settings** (from the B3 app registration).
- **Code:** zip deploy to the app's own storage (D-043).

### B5: smoke test (from the laptop, with your token)
- One PT-1 and one PT-2 pack → 201.
- Repeat → 200 duplicate. Changed file → 409. No token → 401.
- In SharePoint: the files are in `Applications/<department>/<case_id>/`, and their SHA-256 equals the pack's.
- In SQL: the row is there, and the case appears in `work.v_case_context`.
- In the audit table: an `intake.received` row.
- **The department test (A7 at storage level):** `reviewer.gw` can't open the new `air_industrial` case folder.
- **The grant didn't change anyone's access** (B0: a list-level app grant breaks the list's permission inheritance): `Rules` still editable only by `grp-role-policy`; each department folder still limited to its group.
- **The list-level grant works on the endpoints intake uses** (B0 couldn't confirm it from the docs): upload, create folder, move, update column values. If any is refused, fall back to `Sites.Selected` write on `Permits` (D-064's accepted-risk route) and record it.

### B6: drop folder (D-063, D-067)
- **SharePoint columns** on `Applications` (added through Graph by the build script, recorded in 02):
  - on the folder: Permit type (choice), Applicant ID, Site ID, Ready (yes/no), Status (text, written by intake);
  - on each file: Document type (choice of checklist codes).
- **Timer Function** in `func-intake` (every 10 minutes):
  - lists `_drop` folders with Ready = Yes through Graph;
  - builds the same request as the API from the columns and files;
  - runs the same intake code (`channel = sharepoint_drop`);
  - moves the files to the case folder;
  - writes Status ("Submitted: UC1-PT1-000107" or a plain-language reason) and sets Ready back to No.

  It touches SQL only when a folder is ready.
- **Tests:** offline with a fake Graph (ready, not ready, a missing column, an unknown applicant → readable Status, a repeat tick → no second case). Live: one pack dropped as `intake.air`, filled in through the SharePoint screen.

### B7: replay all 105 packs (evaluation IN-001)
`eval/replay_intake.py` submits every pack's `portal_payload` in order, parents before resubmissions, and saves the mapping `pack → case_id` to `eval/results/`.

Checks:
- 105 cases, 0 duplicates;
- every row equals its `facts.json`;
- every file's hash equals the pack's;
- 105 audit rows;
- re-running the whole replay creates 0 new cases;
- no orphan folders.

This gives Part D its real cases (D-059).

## 5. Done when
- FR-1.1: both channels create a case; the same pack twice gives one case; the files, the case row and the audit row exist (main handoff, Part B).
- `func-intake` answers only with an Entra token; its identity writes only to `Applications`.
- The 105 packs are replayed, and their mapping is saved for evaluation.
- `make sql-case-context` is applied, ready for A6 at the start of Part D.

## 6. Cost (D-031)

| Item | Estimate |
|---|---|
| Functions (Flex Consumption): ~200 calls | Within the free grant |
| Azure SQL serverless: resumes for the replay and tests | A few cents of vCore time; auto-pause after 60 minutes |
| SharePoint, Graph, Entra app registration | No charge |
| Timer Function: 6 checks an hour, Graph only | Within the free grant; SQL stays paused |
| AI services | None: intake reads no document |

## 7. Record

| File | What |
|---|---|
| 01 | B-Dec 1–7 as D-0nn (A-12 reworded by B-Dec 1) |
| 02 | Deploy (name, what-if, result); app settings |
| 04 | One line per step |
| 06 | IN-001 (replay checks) |
| 07 | App registration, Graph list grant, sequence grant, view grant; `intake_api` → Implemented after B5 |
| Assumption Log | A-12 wording; A-15 note (the Dataverse row comes in Part F) |
| Main handoff | Part B line corrected (no case run, B-Dec 6) |
| Docs | `func-intake/README.md`; learning note on the intake API (end of Part B) |

## Result

**Status:** In progress. Decisions D-060 to D-068 accepted 2026-12-09. **Done 2026-12-09:** B0–B7 complete; every "Done when" item met (below). Next: Part C (audit ledger), then Part D starting with A6 (order from handoff 2026-12-07-phase3-agents-and-tools).

### B0: done (2026-12-09), Microsoft Learn checks (no cost, no changes)
| Check | Finding (page, last updated) | Effect on the build |
|---|---|---|
| `Lists.SelectedOperations.Selected` roles | Four roles: read, write, owner, fullcontrol. "write" = "Read and modify the metadata and contents of the resource". Grant: `POST /sites/{site}/lists/{list}/permissions`; consent + grant + token, or no access (Selected permissions overview, 2026-02-26) | `write` on `Applications` (D-064) |
| Does a list grant cover `/drives/...` calls? | Not stated for list grants. The page says access depends on "the destination", not on whether the `/drives/...` or `/sites/.../lists/...` path is used. Each API page (upload, move, create folder, update item, list items) lists only tenant-wide permissions; Selected scopes are not listed there | **Unverified: tested in B5.** Evidence it's likely: the site-level Selected grant worked for uploads through `/drives` on 2026-12-03 (build app). Fallback: `Sites.Selected` write (D-064) |
| Granting an app on a list | "breaks inheritance on the assigned resource" (same page) | New B5 check: no one's access changed (department folders already have their own permissions, D-033) |
| Creating columns | `POST /lists/{id}/columns` needs `Sites.Manage.All` (list-post-columns, 2025-07-23) | Columns are a one-off build step by the admin (B6). If the build app's site `write` grant can't create them, ask for approval of a temporary owner grant, or create them in the SharePoint screen and record in 02 |
| Filter on a custom column | "Filtering works best on indexed columns" (listitem-list, 2025-07-23) | No server filter: list the children of the two `_drop` folders with their fields and check Ready in code (a few folders at most) |
| Upload size | Simple upload "only supports files up to 250 MB" (driveitem-put-content, 2026-08-11) | Our limit is 20 MB per file: simple upload is enough |
| Move a file | `PATCH /drives/{id}/items/{id}` with `parentReference`; same drive only (driveitem-move, 2025-07-23) | Drop → case folder is in the same library ✅ |
| Flex Consumption limits | Max request 210 MB; an HTTP call must answer within 230 s (functions-scale, 2026-11-17). "Code-package apps support all triggers" (flex-consumption-plan, 2026-11-19). Timer: one instance runs it; no retry after a failure; time zone settings unsupported, so cron is UTC (timer binding, 2026-08-27) | Largest pack ≈ 4 MB as base64 ✅. A failed tick is retried by the next tick |
| Free grant | On-demand: 250,000 executions and 100,000 GB-s a month per subscription, paid subscriptions only (Azure Functions pricing page) | Timer: 4,320 runs a month. Cost ≈ 0 |
| Graph permission for a managed identity | Assigned as an app role on the Microsoft Graph service principal (`appRoleAssignedTo`); the admin needs `AppRoleAssignment.ReadWrite.All` + `Application.Read.All` (Assign a managed identity to an application role using Azure CLI; Graph API reference) | B3 uses `az rest`, with approval |

### B1: done (2026-12-09), SQL changes applied (approved)
- `make sql-intake` (`infra/sql/intake.sql`, mirrored in `docs/schema.sql`) and `make sql-case-context`. First attempt refused by the SQL firewall (IP changed); `make sql-allow-my-ip` → `187.13.247.217`, as allowed in the stop point.
- **Read back:**
  - `pack_sha256` CHAR(64) NOT NULL;
  - `work.case_seq_pt1` and `work.case_seq_pt2` at 1, no cache;
  - `work.v_case_context` has its 7 columns;
  - `work.submissions` has 0 rows;
  - `intake_api` = INSERT audit, UPDATE on the 2 sequences, INSERT + SELECT `work.submissions`;
  - `agent_reader` = SELECT on 5 registry objects, schema `config`, `work.v_case_context`.
- `make sql-verify-azure` 22/22.
- **Lesson:** running Python under `timeout` (`/usr/bin/timeout`, a macOS system program) drops `DYLD_LIBRARY_PATH`, so the SQL driver can't load OpenSSL ("SSL Provider" error). Put the variable after `timeout` with `env`, or use the `make` targets. Added to `infra/README.md`.

### B2: done (2026-12-09), code and tests on the laptop
- **Code:** `src/intake/` (`contracts`, `validate`, `ledger`, `store`, `submit`, `openapi`), `src/common/audit.py` (D-066), `src/common/case_paths.py` (one path rule; `document_source.py` now uses it), `func-intake/` (`function_app.py`, `openapi.json` 0.1.0, `host.json`, `requirements.txt`, `local.settings.example.json`, `README.md`). `func-intake/local.settings.json` added to `.gitignore` (it wasn't covered).
- **Changes from the handoff:**
  - The case row and its audit row are written in **one transaction**, so neither exists without the other.
  - Graph refusing a write is `misconfigured` (500, not retryable): a missing grant is a platform fault, not the sender's.
  - Laptop switches: `INTAKE_LEDGER` (memory | sql) and `INTAKE_STORE` (local | sharepoint).
- **Tests:** `tests/intake/test_intake.py` 45. Whole suite 210 pass.
  - **All 105 packs:** 105 cases, numbering without gaps, rows equal `facts.json`, files byte-identical, 105 audit rows, the 15 resubmissions linked to their parent.
  - **Resends:** the same pack twice gives one case; the same files in another order are still the same pack; a changed pack gives 409; two requests at once are handled.
  - **Checks:** 17 bad-pack cases, each refused naming the field, never echoing the value.
  - **Resubmission rules.**
  - **Failures:** an upload failure leaves no row; a failed audit insert rolls back; a duplicate key is handled; the sequence name never comes from input; SQL down → 503; a crash → safe 503.
  - **Storage:** the SharePoint write URL equals `extract_document`'s read URL.
  - **The contract:** the OpenAPI file is current.
- **Found while testing:** two tests passed for the wrong reason (5 × 3 = 15 documents is allowed; "documents" matched any message). Tightened to the exact messages.
- **Local run** (`func start`, memory ledger, local store): P1-001 → 201 `UC1-PT1-000001`, 5 files in `air_industrial/UC1-PT1-000001/`; resend → 200 `duplicate`; `../x.pdf` → 400; one log line per call. Local files removed afterwards.
- **Docs:** learning note `07 Intake API.md` (new; Learning Path updated); `func-intake/README.md`.

### B3: done (2026-12-09), identity (approved, option a: both identities' grants in one window)
- **B3a, app registration** `app-permits-intake-api-dev` (`infra/entra/app-intake-api.sh create`, `assign`): client ID `2b2b24ec-…`, identifier `api://<client ID>`, app role `Submission.Submit`, scope `user_impersonation`, Azure CLI pre-authorised, **assignment required**, admin assigned; 0 secrets. IDs in `infra/entra/outputs-intake-api.json` (not secrets).
  - **Token check:** version 2, `aud` = the **bare client ID** (not `api://…`), `azp` = Azure CLI, `roles` = [Submission.Submit]. **For B4:** Easy Auth `allowedAudiences` must list both forms.
- **B3b, Graph role:** `Lists.SelectedOperations.Selected` for `id-func-intake-dev` and `id-func-tools-dev` (`infra/entra/grant-graph-mi.sh`); read back.
- **B3c, list grants** on `Applications` (`src/sharepoint/grant_list.py`), inside `app-ingest.sh fullcontrol-on` … `fullcontrol-off`: intake **write**, tools **read**. The tools' grant is brought forward from A6 (D-059 update) so the FullControl window opens once. FullControl removed; consent back to `Sites.Selected`.
- **Found:**
  - The list answer doesn't name apps in `grantedToIdentitiesV2` (Learn's example does). The client ID is inside the base64 permission ID (`i:0i.t|ms.sp.ext|<client ID>@<tenant>`). The script's first "after" listing was empty for that reason; decoding showed both grants. `grant_list.py` now decodes the ID (checked offline on the real ID).
  - As B0 predicted, the grant broke inheritance on `Applications`: it now holds its own copy of the site Owners, Members and Visitors groups and the owner user. Nobody's access changed. B5 checks that department isolation still holds.
- **Still to test live:** that a list grant covers `/drives` uploads (B5) and downloads (A6).
- **Records:** 02, 07 (§5.1, §5.2, change history), 01 (D-059 update), 04; `infra/entra/README.md`; learning: tools reading order moved to note 06 §10, new `docs/learning/_Intake API (temporary).md`.

### B4: done (2026-12-09), `func-intake` in Azure (approved: options 1a, 2a, 3a → D-069)
- **Learn checks:** the `authsettingsV2` shape and the v2 issuer (`login.microsoftonline.com/<tenant>/v2.0`) confirmed. **Not documented:** Easy Auth on Flex Consumption (proved by the probe below) and ODBC Driver 18 in the Flex Python image (R-13, checked at B5).
- **SQL:** `make sql-intake` added `GRANT SELECT ON config.checklist_items TO intake_api`; read back, 6 permissions.
- **Code:** `src/intake/caller.py` (role check, 403 `forbidden`; off only with `INTAKE_REQUIRE_ROLE=false` on the laptop); contract **0.2.0** (401 and 403 added); 6 new tests, 51 intake tests pass.
- **Bicep** (`core-20261209-1836`, Succeeded): `authsettingsV2` in `modules/functionApp.bicep` (on when `authClientId` is set; Return401; audiences = client ID and `api://` client ID; no token store); intake settings `INTAKE_LEDGER=sql`, `INTAKE_STORE=sharepoint`, `CONFIG_SOURCE=sql`, `APPLICATIONS_DRIVE_ID`. The two IDs come from `infra/env.sh` (live lookups, `src/sharepoint/drive_id.py`) with no default, so a deploy without them stops. Changed from the handoff: no `PERMITS_SITE_ID` (the store writes by drive ID only).
- **Code deploy:** build folder = `func-intake/` + `src/{common,intake,tools}` (316 KB); `func azure functionapp publish … --build remote`; both functions listed; host Running.
- **Probe:** no token → 401 (both paths); fake token → 401; admin token → `openapi.json` 200, version 0.2.0, byte-identical to the repo; admin token + empty body → 400 `invalid_input` (the role check passed; nothing stored).

### B5: done (2026-12-09), smoke test in Azure (IN-000 in 06)
- **Client:** `src/intake/send_packs.py` builds the same request as the tests' `payload()` and posts it with an `az` token; reused in B7. (B7 note: resubmissions need the parent's real case ID mapped in, as the tests do.)
- **API:** P1-001 → **201 `UC1-PT1-000001`**; P2-001 → **201 `UC1-PT2-000001`**; P1-001 again → 200 duplicate; P1-001 with one byte changed in `site_plan.pdf` → 409 conflict; P2-001 without a token → 401. First call ~10 s (cold start).
- **SharePoint:** 5 + 6 files, all byte-identical to the packs, "created by `id-func-intake-dev`". So the list-level grant covers `/drives` uploads (B0's open point); no fallback to `Sites.Selected` needed.
- **SQL:** 2 rows in `work.submissions` (department, portal date, path, fingerprint), both in `work.v_case_context`, 2 `intake.received` audit rows (input hash = pack fingerprint), both sequences still at 1 (duplicate and conflict took no number). **R-13 closed:** the ODBC driver is in the Flex Python image. The view's `language` is `CHAR(5)`, padded; the tools already strip it.
- **Access:** case folders carry their department's permissions; `Rules` unchanged. Found **Permits Visitors = read** on both department folders (from the 2026-11-30 setup); the admin checked the group is **empty**, so nobody gains access. `reviewer.gw` can't open `air_industrial` (A7, storage level), checked by the admin in a browser. The two app grants also appear on each folder with its own permissions (expected).
- **Not tested here:** move and column updates (only the drop folder uses them) → B6.

### B6: done (2026-12-09), drop folder (D-063, D-067; choices 1a copy-then-clear, 2a script)
- **Code:** `src/intake/drop.py`: each tick lists `<department>/_drop` folders with Ready = Yes (filter in code, B0); nothing ready → no SQL. Per folder: columns → **department guard** (a permit type from another department is refused, else an air officer could create a Groundwater case; D-018, A7) → same `submit()` (channel `sharepoint_drop`; submission ID `SUB-DROP-` + 16 hex of the folder ID, so a repeat tick is a duplicate; application date = the folder's last change, D-060) → Intake status + Ready No → delete the PDFs (status first, so a failed status write retries as a duplicate, not a 409). Retryable errors → "Waiting: …", Ready kept. Timer `drop_folder_tick` (`0 */10 * * * *`). Tests: `tests/intake/test_drop.py` 14 (a deliberately disabled guard failed exactly the two cross-department tests).
- **SharePoint:** 6 columns and both `_drop` folders by `src/sharepoint/drop_columns.py` (FullControl window, removed). **Found:** a folder's Properties pane shows only columns linked to the Folder content type; Graph refused the link (400) and Library settings doesn't list Folder. Officers fill folder details in **Edit in grid view** (confirmed). Files show Document type only.
- **Live test** (admin as `intake.air`, P1-002): 14:20 tick **crashed**: the serverless database was asleep and the checklist reader raised the tools' error type, which the drop code didn't catch (nothing stored, Ready kept). 14:30 tick: "Submitted: UC1-PT1-000002 (5 files)", PDFs cleared, folder kept as the receipt; 5 files byte-identical; row channel `sharepoint_drop`; audit row. **Fix:** `submit()` maps that error to `upstream_unavailable` (both channels); per-folder safety net; 2 tests; republished 14:34.
- **Limits:** resubmissions only through the API (no "earlier case" column); grid view, not Properties.
- **B7 note:** P1-002 now has a drop case; the API replay (`SUB-P1-002`) makes another, so B7 ends with 106 cases + 2 from B5 counted in.

### B7: done (2026-12-09), replay of all 105 packs (IN-001)
- **Script:** `eval/replay_intake.py` (`--plan`, `--send`, `--verify`); requests from `send_packs.request_for` (resubmission parents mapped to real case IDs); retries a 503 (a waking database) up to 5 × 20 s; none was needed.
- **Pass 1:** 103 × 201, 2 × 200 duplicate (P1-001 and P2-001 from B5). **Pass 2:** 105 × 200 duplicate, 0 new cases. 547 s.
- **Verify:** 105/105 rows equal `facts.json` (incl. the 15 mapped parents); one `intake.received` audit row per case; 574/574 files byte-identical; 0 orphan folders; 0 numbering gaps. SQL 106 rows (the B6 drop case for P1-002 is a separate submission).
- **Mapping saved:** `eval/results/intake-replay-2026-12-09.json` (pack → case), for Part D and the evaluations.

### Done-when check (2026-12-09)
- FR-1.1, both channels create a case; same pack twice = one case; files, row and audit exist: **met** (B5, B6, B7).
- Only an Entra token gets in; the identity writes only to `Applications`: **met** (B4 probe; D-064 list grant; Easy Auth 401; role check 403).
- 105 packs replayed, mapping saved: **met** (IN-001).
- `make sql-case-context` applied: **met** (B1); the 105 cases are visible in `work.v_case_context`.
