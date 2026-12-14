---
tags: [projects/tm-assessment, log, findings]
created: 2026-12-14
updated: 2026-12-14
---

# 08 Build Findings

> Problems found **while building**: design gaps, wrong assumptions, tools that misbehaved. One entry each: how it showed up, why it happened, the fix, and the evidence. It feeds the submission pack's "lessons and design changes" (§5.1, §5.3). Decisions stay in 01, risks in 05, test runs in 06; this log links to them.

**Kinds:**
- **Design:** the design would have done the wrong thing.
- **Integration:** two parts disagreed.
- **Tooling:** a command or service behaved unexpectedly.
- **Process:** how we worked caused it.
- **Bug:** code did the wrong thing.
- **Platform:** an Azure, Microsoft 365 or Power Platform limit or rule we hadn't known.
- **Access:** a permission or sign-in was missing or too wide.
- **Data:** the data or the search index wasn't what the code assumed.
- **Gap:** something missing, recorded and left open or accepted.

**How found:**
- **Trace:** walking every case type through the flow before testing.
- **Read-back:** checking the live state after a change.
- **Test:** an automated or manual test failed.
- **Run:** a real run showed it.

## Part G: officer copilot (handoff 2026-12-14-phase3g-copilot)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-G01 | 2026-12-14 | Design | Read-back (Azure SQL) | A1 was approved and its letter sent in Part F, but its run in SQL still said `awaiting_review`. The copilot would have offered a decided case for review | After the agent, a case's progress is written to Dataverse and the ledger, not to `work.case_runs` | `work.v_copilot_case` takes a `review_state` from the latest ledger row about the run (`not_submitted`, `submitted`, `returned`, `decided`); `submit_review` refuses decided runs. A `submitted` run can be resent, so a failed flow run doesn't block; Part F's guard stops a double approval | `infra/sql/copilot.sql`; `tests/tools/test_copilot_sql.py::test_a1_review_state_follows_the_ledger`; read as `id-func-tools-dev` in Azure (A1, A2, A6 `decided`) |
| BF-G02 | 2026-12-14 | Integration | Trace | A run with no AI recommendation (A5, `routed_to_officer`) has no decision letter, so an approval from the copilot would fail at Part F's letter step | The Draft step writes a decision letter only next to a pack with a recommendation (D-113) | `submit_review` refuses such a run (409) with a plain explanation | `test_submit_refuses_a_run_without_a_letter`; `test_a5_no_letter_so_no_submit` |
| BF-G03 | 2026-12-14 | Design | Trace | If the officer's outcome differs from the agent's recommendation, the drafted letter still states the agent's outcome, and the flow would send it | The letter is drafted before the review (D-113); Part F only finishes the notice and signature (D-120) | A reason is required, and `submit_review` returns a warning to edit the Word letter before approval. An RFI run accepts only `request_information`, and the reverse | `test_submit_differing_outcome_warns_about_the_letter`; `test_submit_rfi_run_accepts_only_request_information` |
| BF-G04 | 2026-12-14 | Tooling | Read-back (Entra) | `az ad app permission admin-consent` returned with no error but created no consent grant (empty twice) | Unknown; the command is known to be unreliable. Phase 2's ingest script already avoided it | `app-copilot-connector.sh consent` writes the two tenant-wide grants directly in Microsoft Graph (`oauth2PermissionGrants`) | 07 change history 2026-12-14; `status` read-back: 2 `AllPrincipals` grants |
| BF-G05 | 2026-12-14 | Process | Code review before running | `app-tools-api.sh create` wrote the app's role list as `Tools.Invoke` alone, so re-running it after G2 would have deleted the three new roles | The script predated more than one role | One `ROLES` list written in full by `create` and `roles`, keeping existing role IDs; a read-only `plan` step | `infra/entra/app-tools-api.sh`; preview showed `Tools.Invoke` keeps its ID |
| BF-G06 | 2026-12-14 | Design | User question | D-126 ruled out generative AI in the copilot on residency grounds, missing that D-042 already accepts cross-geo processing for the agents' models | The residency decision was read in isolation | D-127 supersedes D-126: generative AI for questions, a fixed topic for review and submit, a stated exception like D-042 | 01 D-126, D-127 |
| BF-G07 | 2026-12-14 | Design | Build (G1) | The `groups` claim would have needed full group IDs as `func-tools` settings, and full group IDs are kept out of the repo | The claim carries object IDs, not names | Department app roles assigned to the department groups (D-123 update); readable role names, no configuration | 01 D-123 update; 07 |

## Part F: approval and Dataverse (handoff 2026-12-12-phase3f-approval)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-F01 | 2026-12-14 | Design | Run (F4b, A1) | The letter the applicant received still said "Draft: requires officer approval" and "[Name of approving officer]" | The agent drafts before approval; nothing changed the document afterwards | D-120: content controls `Notice` and `Signature`, filled by the flow after approval, then converted to PDF | 06 DR-003, WF-001; R-18 closed |
| BF-F02 | 2026-12-13 | Design | Review of F4b steps | An officer's edit to the Word letter would not reach the applicant: the flow sent the PDF made at drafting time | The PDF copy was made by the agent, before any edit | Same fix as BF-F01: the PDF is made from the Word file at send time | R-18 (closed); WF-001 A6 (edit in the sent letter) |
| BF-F03 | 2026-12-14 | Tooling | Spike | *Populate a Microsoft Word template* lost its fields when its File was an expression | The action reads the fields from a file picked at design time | A fixed working file, `Drafts/_work/letter.docx`, filled after a per-case copy; R-19 (two approvals at once) accepted for the demo | 11b Power Automate; R-19 |
| BF-F04 | 2026-12-14 | Integration | Run (F5, A2) | `Archive pack` failed on A2 (`replace` on null) | An RFI case has no decision pack | Condition `Has pack` around the pack steps | WF-001 |
| BF-F05 | 2026-12-14 | Tooling | Run (F5, A6) | The SQL connector failed: "expects parameter '@comment'" on a return without a comment | Power Automate's SQL connector leaves out parameters whose value is empty | `@comment` and `@decision_row_id` optional (default NULL) in `audit.record_decision`; Azure applied | `test_return_with_comment_and_row_left_out` |
| BF-F06 | 2026-12-14 | Tooling | Run (F5 retry) | A retry failed on a Word Online lock on the partly archived file | The failed run left the file open in Word Online | Delete partial archive files before a retry (manual); noted in 11b | 11b lessons |
| BF-F07 | 2026-12-12 | Design | Cost check (F2) | Polling the review queue every 5 minutes would keep the serverless database awake and use the month's free compute in about 2 days | Serverless SQL pauses only when idle | D-115: "Case ready" is off except during sessions; R-17 | 01 D-115; 05 R-17 |
| BF-F08 | 2026-12-14 | Process | User question | Claude Code recommended trigger concurrency 1 for R-19; it would have queued every later submission behind an unanswered approval, beyond the copilot's 100-second wait | The effect on the "submitted" reply wasn't traced | Not applied; R-19 accepted for the demo; the real fix (a child flow with concurrency 1 around the letter steps) recorded | 05 R-19 |

## Part E: drafting (handoff 2026-12-11-phase3e-drafting)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-E01 | 2026-12-11 | Bug | Test | `generate_pack` refused catalogue field names with a dot (for example `site.plot_id`) | The input pattern allowed letters, digits and underscores only | Pattern widened; `TOOL_VERSION` 0.7.1, OpenAPI regenerated | Handoff E2 result |
| BF-E02 | 2026-12-11 | Platform | Research (Learn) | Making the PDF copy through Graph `?format=pdf` needs `Files.ReadWrite.All` or `Sites.ReadWrite.All` for an app: tenant-wide write | Graph lists no selected-sites scope for the conversion | Not granted (least privilege, D-037); D-104 records the route taken. Part F later made the PDF in the flow at send time (D-120) | D-104, D-120 |
| BF-E03 | 2026-12-11 | Platform | Run (DR-001, A5) | A5's first hosted run stopped on a 401 "Principal does not have access" from the model service, minutes after A1 passed with the same identity and role | Transient: a fresh container's token was refused once; not reproduced | The run stopped safely (`failed_to_queue`, a work-queue item); the re-run passed. Watched as R-16 | 06 DR-001; R-16 |
| BF-E04 | 2026-12-11 | Gap | Review | The reasons a refused AI summary was replaced by the fixed text stay in the run's notes, not in a table | Not designed in | Accepted as a known gap: the pack and the ledger's model-call row show the fixed text was used | Handoff E result (known gap) |

## Part D: agents (handoff 2026-12-10-phase3d-agents)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-D01 | 2026-12-10 | Design | Run (AG-000, AI check) | A1, A3 and A4 got "no rule covers the activity" for activities the rules do cover: 3 of 6 passed | The 2.0 score cut-off (D-091) stopped the question before the model saw the clauses | D-093: no cut-off, the model always reads the clauses; D-094: the scope clauses list their activities (rules v1.1, prompt 1.1.0). AG-000d 6 of 6 | D-091, D-093, D-094; 06 AG-000 |
| BF-D02 | 2026-12-10 | Bug | Run (AG-000) | Token counts in the run record were wrong | Read from the wrong field of the model reply | Fixed in `model_client.py` | 06 AG-000 |
| BF-D03 | 2026-12-11 | Data | Search check (SC-001) | After D-094, 16 of 30 unanswerable questions rank a scope clause (an activity list) in their top 5 | A list of activities looks like an answer to a search | Recorded as R-15; the model judges coverage, not the rank | R-15 |
| BF-D04 | 2026-12-11 | Design | Reading AG-001's trail | Several endings were unclear: an uncovered activity still got a recommendation; the last ledger row was named like a tool call | Rules written before real trails existed | D-095 to D-100 (for example D-095: uncovered activity → no recommendation, `routed_to_officer`; D-096: last row `workflow.run_ended`) | D-095 to D-100 |
| BF-D05 | 2026-12-10 | Data | Catalogue test | The pumping-test threshold was read from `params`, which isn't in the search index | The catalogue assumed a field the index doesn't keep | D-085 update: the threshold is read from the in-force clause text; a condition field below 0.80 confidence goes to a person | D-085; R-11 |
| BF-D06 | 2026-12-11 | Platform | Deploy (D5b) | Foundry refused `FOUNDRY_ENDPOINT` as a hosted-agent setting | The name is reserved by the platform | The runtime reads `PERMITS_FOUNDRY_ENDPOINT`; image rebuilt | Handoff D5b; 02 |
| BF-D07 | 2026-12-11 | Access | Run (AG-002, A1 run 1) | The hosted agent stopped at its first model call with 401, and traces got 403 | A hosted agent has its own Entra identity, with model access only through the project endpoint by default | `core-20261211-1445`: Cognitive Services OpenAI User and Monitoring Metrics Publisher for the agent identity. Run 2 passed | 06 AG-002; R-14 |
| BF-D08 | 2026-12-10 | Design | Research (D0) | Hosted agents are deployed by `azd`/SDK, not Bicep, and the identity exists only after the first deploy | Platform design | D-086: registry in Bicep, agent deployed by script (`infra/agent/deploy_agent.py`), roles added after first deploy | D-078, D-086; R-14 |

## Part C: audit ledger (handoff 2026-12-09-phase3c-audit-ledger)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-C01 | 2026-12-09 | Bug | Live run (C2) | `trail_problems` reported false gaps in C2's runs | It paired started/finished calls by `call_id` only, and C2's runs reused one `call_id` | Pairs by run and `call_id` | Handoff C result |
| BF-C02 | 2026-12-09 | Process | Test | The "cannot write the ledger" check showed the ledger's own refusal (37359), not the permission layer | The ledger check runs before permissions | The permission test uses an INSERT refusal (error 229) instead | Handoff C result |
| BF-C03 | 2026-12-09 | Platform | Test | Under `EXECUTE AS`, the name to record is the original caller, and a group can't be impersonated (15517) | SQL Server behaviour | `ORIGINAL_LOGIN()` for the actor; tests impersonate users, not groups | Handoff C result |

## Part B: intake (handoff 2026-12-08-phase3b-intake)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-B01 | 2026-12-08 | Bug | Live run | The drop tick crashed when the serverless database was asleep | An uncaught tools error type | Caught and retried; the tick finishes | Handoff B result |
| BF-B02 | 2026-12-08 | Process | Review | Two tests passed for the wrong reason | Their assertions were too loose | Tightened | Handoff B result |
| BF-B03 | 2026-12-08 | Access | Read-back | Granting intake access broke inheritance on `Applications`; Permits Visitors had read on the department folders (group empty) | SharePoint grants copy permissions when inheritance is broken | Visitors removed from the department folders; checked with a read-back | 07 |
| BF-B04 | 2026-12-08 | Platform | Portal | The folder Properties pane shows only Folder content-type columns, and the Graph link was refused | SharePoint UI behaviour | Edit the columns in grid view | Handoff B result |
| BF-B05 | 2026-12-08 | Tooling | Test | `/usr/bin/timeout` dropped `DYLD_LIBRARY_PATH`, giving an SSL Provider error; the SQL firewall refused a changed IP | macOS strips that variable for system binaries; dynamic home IP | Run tests without `timeout`; `make sql-allow-my-ip` when the IP changes | Handoff B result |

## Part A: tools (handoff 2026-12-07-phase3a-tools)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-A01 | 2026-12-07 | Bug | Red-team cases | Red-team case IDs have 2 digits and were refused | The CaseId pattern assumed 3 | Pattern widened | Handoff A result |
| BF-A02 | 2026-12-07 | Design | Precedent check | PREC-0100 ranked 21st after the RRF merge and fell out of the results | Too few candidates before the merge | Candidates widened to 50 | Handoff A result |
| BF-A03 | 2026-12-07 | Data | Document Intelligence check (DI-001) | Key-value pairs missed table rows; signatures are images; bullets read at low confidence; an illegible scan matched C4 by fuzzy match | How the layout model reads these documents | Read tables first; signatures not read as text; low confidence goes to a person | 06 DI-001 |
| BF-A04 | 2026-12-07 | Gap | Corpus check (RB-001) | The corpus's two cross-references point at clauses the rules check missed | The check didn't follow cross-references | Recorded; covered in later rule checks | 06 RB-001 |
| BF-A05 | 2026-12-07 | Gap | Config review | No plot-ID check for C2 | Missing from the config | Open: optional config change `plot_id_matches` (carry-over) | 00 Project Index |

## Phases 1–2: infrastructure, data and SharePoint (handoffs 2026-11-30, 2026-12-03)

| ID | Date | Kind | Found by | What happened | Why | Fix | Evidence |
|---|---|---|---|---|---|---|---|
| BF-P01 | 2026-11-30 | Bug | Deploy (`core-20261130-1203`) | Partly failed: 4 role assignments `RoleDefinitionDoesNotExist` | A wrong role definition ID in Bicep | ID corrected, redeployed | 02 |
| BF-P02 | 2026-11-30 | Platform | Deploy | No Standard chat-model quota in South India; Document Intelligence not offered there | Regional availability | D-042: GlobalStandard chat models, Document Intelligence in Central India (stated residency exception) | D-042 |
| BF-P03 | 2026-12-03 | Platform | Deploy (`core-20261203-1820`) | Failed: "Semantic Search is not available in 'southindia'" | Regional availability | D-047: AI Search in Central India; the empty service deleted | D-047 |
| BF-P04 | 2026-12-03 | Tooling | Deploy | The failed deploy blanked `infra/outputs-dev.json` | The command wrote outputs even on failure | Restored; outputs saved only on success (infra/README) | 02 |
| BF-P05 | 2026-12-03 | Platform | Load | Free AI Search can't call the embedding model with a managed identity (keys off, D-037) | Free tier limit | Our code computes query vectors | R-10 |
| BF-P06 | 2026-12-03 | Design | Test | D-045's premise "Owner can't create search objects" was wrong | Owner can; the protection is on writing documents | D-045 premise corrected | D-045 |
| BF-P07 | 2026-12-03 | Bug | In-force check | First run: the hybrid top hit was `RD-06-v1-Art2`; a `permit_type: "any"` filter bug | The check used its own query, not the configured one; filter treated "any" as a value | Check uses the configured query; filter fixed before the run | 06 |
| BF-P08 | 2026-12-03 | Access | Sign-in | Device-code sign-in blocked by security defaults (AADSTS530035); `reviewer.gw`'s first sign-in blocked as risky (no MFA) | Tenant security defaults; Identity Protection | D-050: browser sign-in; risk dismissed in Identity Protection | D-050; 07 |
| BF-P09 | 2026-12-03 | Data | Upload check | Uploaded `.docx` bytes differed from the originals | SharePoint property promotion rewrites the file | Compare the `word/` parts, not the whole file | 03 |
| BF-P10 | 2026-12-03 | Tooling | CLI | `az ad app permission add` doesn't de-duplicate; `az role assignment list -g … --all` was rejected; "Azure AI User" now shows as "Foundry User" | CLI and portal behaviour | Scripts read back before adding; names checked by role ID | 02, 07 |
