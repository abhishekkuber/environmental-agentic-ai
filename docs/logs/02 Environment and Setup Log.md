---
tags: [projects/tm-assessment, project-record]
aliases: [Setup log, Environment log]
created: 2026-11-30
---

# Environment and Setup Log

> What exists in Microsoft 365, Azure and Power Platform, when it was created, and how, so the environment can be rebuilt. **Never record passwords, keys, card or tax details here.** Items marked _to fill_ need the real value.

Related: [[00 Project Index]] · [[01 Decision Log]]

## Trial clocks
| Item | Started | Ends | Notes |
|---|---|---|---|
| M365 Business trial (plan: **Business Premium**, D-003) | 2026-11-27 | ~2026-12-27 (30 days) | Recurring billing turned off: **Yes** |
| Azure subscription (USD 200 credit / 30 days) | 2026-11-27 | ~2026-12-27 (credit) | Then pay-as-you-go |
| Power Apps Developer Plan | _to fill_ | ~~No time limit~~ Environment suspended from 15 Dec 2026 (R-12) | Replaced by a trial environment at Part F (D-068) |
| Power Platform trial environment | **Created 2026-12-11** (D-068): `permits-dev-trial`, Trial, India, Dataverse, English, INR, no Dynamics 365 apps, security group `grp-env-permits`; URL `orga58f…crm8.dynamics.com` (full address in local `.env` as `POWERPLATFORM_ENV_URL`) | **29 days left on 2026-12-11 → about 9 Jan 2027**; one self-service 30-day extension in the last 7 days (→ about 8 Feb 2027) | Parts F and G |
| Power Automate Premium trial (admin, flow owner) | **Started 2026-12-11** (D-068) by the admin in the Microsoft 365 admin center (Billing → Purchase services), licence assigned to the admin | Admin-started trial: 30 days (Microsoft blog: one extension to 60); check the end date in Billing → Your products. **Recurring billing had to be ticked at purchase: turn it Off** (Billing → Your products → the trial → Billing settings → Edit recurring billing → Off); the trial then runs to its end date and expires with no charge (Microsoft Learn, try-or-buy) | Needed for premium connectors (SQL Server, Dataverse) and, per Microsoft Learn, to create a standard trial environment |
| Copilot Studio trial | **Not started** (D-005, D-068) | | Start once backend works; select the **trial** environment (D-068) |
| Dynamics 365 Field Service trial | **Not started** | | UC2 only |

## Tenant
| Setting | Value |
|---|---|
| Tenant domain | `PersonalProject447.onmicrosoft.com` |
| Admin account | `admin@PersonalProject447.onmicrosoft.com` (builder only; not used as a demo persona) |
| MFA | Microsoft Authenticator |

## Azure
| Setting | Value | Status |
|---|---|---|
| Subscription | _to fill_ | Done (2026-11-30) |
| Budget alert | Monthly, alerts at 50 / 80 / 100% | Done (2026-11-30) |
| Region | South India (`southindia`) (D-030) | Chosen (2026-11-30) |
| Resource group | `rg-permits-dev` | Done (2026-11-30) |
| Resources | Created by Bicep (`infra/main.bicep`, D-035); see the table below | Written and compiled (2026-11-30); not deployed |

## Core Azure resources (Bicep, D-035 to D-039, D-042)
Template: `infra/main.bicep` + `infra/modules/functionApp.bicep` + `infra/main.bicepparam`. Names end in a `uniqueString` suffix (`umnsbntb7zmxm`, shortened where name limits apply). Names and endpoints are in `infra/outputs-dev.json` (no keys). Identity values for the parameter file come from `infra/env.sh` (git-ignored, looks them up live).

| Resource | Name | Region | Tier / setting | Status |
|---|---|---|---|---|
| Log Analytics | `log-permits-dev` | southindia | PerGB2018, 30-day retention, 1 GB/day cap | Deployed (2026-11-30) |
| Application Insights | `appi-permits-dev` | southindia | Workspace-based. Azure also created the "Application Insights Smart Detection" action group (global, free) | Deployed (2026-11-30) |
| Key Vault | `kv-permits-dev-umnsbn` | southindia | Standard, RBAC (checked), soft delete 7 days, no purge protection (dev) | Deployed (2026-11-30) |
| Storage | `stpermitsdevumnsbntb` | southindia | Standard LRS, shared key off (checked); containers `deploy-func-tools`, `deploy-func-intake` | Deployed (2026-11-30) |
| Foundry resource + project | `aif-permits-dev-umnsbntb7zmxm` / `proj-permits-dev` | southindia | AIServices S0, key auth off (checked) | Deployed (2026-11-30) |
| Model deployments | `chat-small`, `chat-large`, `embedding` | southindia | `gpt-4.1-mini` 2025-04-14 GlobalStandard 30K TPM; `gpt-5-mini` 2025-08-07 GlobalStandard 50K TPM; `text-embedding-3-large` 1 **Standard** 50K TPM; all `NoAutoUpgrade` (D-039, D-042) | Deployed (2026-11-30) |
| Document Intelligence | `di-permits-dev-umnsbntb7zmxm` | **centralindia** | S0, key auth off (checked); not offered in southindia (D-042) | Deployed (2026-11-30) |
| Content Safety | `cs-permits-dev-umnsbntb7zmxm` | southindia | F0, key auth off (checked) | Deployed (2026-11-30) |
| AI Search | `srch-permits-dev-umnsbntb7zmxm` | southindia | Free, Entra-only (checked) | Deployed (2026-11-30) |
| Azure SQL | `sql-permits-dev-umnsbntb7zmxm` / `sqldb-permits-dev` | southindia | Free offer (checked: `useFreeLimit`, `AutoPause`), serverless GP Gen5 2 vCore; Entra-only admin (checked); firewall: Azure services + builder IP | Deployed (2026-11-30) |
| Managed identities | `id-func-tools-dev`, `id-func-intake-dev` | southindia | User-assigned | Deployed (2026-11-30) |
| Function Apps | `func-tools-permits-dev-umnsbn`, `func-intake-permits-dev-umnsbn` (plans `plan-func-*`) | southindia | Flex Consumption (FC1), Python 3.11, max 40 instances. `func-intake`: Easy Auth on, intake code 0.2.0 deployed 2026-12-09 (`func azure functionapp publish --build remote` from a build folder: `func-intake/` + `src/{common,intake,tools}`; functions `submit_application`, `openapi`). `func-intake` 2026-12-09 B6: timer `drop_folder_tick` (every 10 min) added; republished 14:34 UTC with the sleeping-database fix. `func-tools`: no code yet (A6) | Deployed (2026-11-30) |
| Diagnostic settings | Foundry, Search, DI, Content Safety, Key Vault → Log Analytics | n/a | allLogs (Key Vault: audit) + metrics | Deployed (2026-11-30) |

**Pre-deploy checks (2026-11-30, `southindia`):**
| Check | Result |
|---|---|
| Tenant / subscription | PersonalProject447.onmicrosoft.com; "Azure subscription 1" (only subscription) |
| Chat models, Standard SKU | Listed: `gpt-4.1-mini` 2025-04-14 and `gpt-4o` 2024-11-20 (both Legacy, retire 2027-04-14); `gpt-4.1` has no Standard SKU. **Standard quota = 0** for both |
| Chat models, any quota | GlobalStandard only: `gpt-4.1-mini` 200K TPM, `gpt-5-mini` 500K, `o4-mini` 100K (deprecated 2026-11-19), `gpt-oss-120b`. `gpt-4.1`, `gpt-5`, `gpt-5.x`, `gpt-6.x` all 0 |
| Embedding | `text-embedding-3-large` 1: Standard, 350K TPM. `text-embedding-3-small`: no Standard SKU |
| Flex Consumption | Offered in southindia |
| Document Intelligence | **Not offered in southindia**; F0/S0 in centralindia and jioindiawest |
| Content Safety | F0 and S0 in southindia; no F0 in the subscription |
| AI Search Free | Offered in South India; no search service in the subscription |
| SQL free offer | No SQL servers in the subscription (unused) |
| Soft-deleted AI accounts | None |
| Central India as fallback | Document Intelligence yes; Content Safety no; model quota 0. Not usable for models |

Deployment history:
| Deployment | Date | What-if | Result |
|---|---|---|---|
| `core-20261130-1203` | 2026-11-30 | 50 Create, nothing else | **Failed (partial).** All resources and 16 of 20 role assignments created; 4 Cognitive Services User assignments failed with `RoleDefinitionDoesNotExist` (wrong role ID in `main.bicep`). Fixed to `a97b65f3-24c7-4388-baec-2e87135dc908` |
| `core-20261130-1213` | 2026-11-30 | 4 Create (the missing role assignments); 27 Modify, all server-populated or runtime values (no real change); 19 NoChange; 1 Ignore | **Succeeded.** Verified: 18 resources (+ Smart Detection action group), 3 model deployments, 20 role assignments, key auth off everywhere, SQL Entra-only |
| `core-20261203-1820` | 2026-12-03 | Data-load handoff Part A (D-043, D-045, tracing role). 12 Create (2 per-app storage accounts + containers, 4 storage roles, admin Search Service Contributor, project Monitoring Metrics Publisher); real Modify: Search `semanticSearch` disabled → free, both Function Apps' storage, SQL `BuilderMachine` IP; 17 Modify server-populated; 3 Ignore (incl. old shared storage) | **Failed (partial).** Search rejected: "Semantic Search is not available in 'southindia' region". Everything not depending on Search succeeded, incl. the Bicep-managed tracing role (`b92ee7f0…`; the portal-made one was deleted just before, with approval). Storage accounts, Function App changes and the new Search role were not reached; Search unchanged (`semanticSearch: disabled`). `infra/outputs-dev.json` was overwritten with empty output by the deploy script and restored from `core-20261130-1213` |
| `core-20261203-1834` | 2026-12-03 | After D-047 and the approved delete of the empty South India search service: 16 Create (Search in Central India Free with semantic `free`, its 4 role assignments and diagnostic setting; 2 per-app storage accounts + containers + 4 roles); real Modify: both Function Apps' deployment storage; 17 Modify server-populated; 3 Ignore (incl. old shared storage) | **Succeeded.** Verified: Search Central India, Free, `semanticSearch: free`, keys off, running; both Function Apps Running, deployment storage and `AzureWebJobsStorage__accountName` on their own accounts; each identity has Blob Data Owner + Table Data Contributor on its own account only (shared keys off, no public blob, TLS 1.2); Search roles: 2 readers (tools, project) + admin Index Data Contributor + Service Contributor |
| `core-20261207-1245` | 2026-12-07 | Data-load handoff Part F with D-051 (`indexBuilderAccess = false`, new `builderReadAccess = true`): **1 Create** (admin Search Index Data Reader, `c4e93b90-…`); real Modify: SQL `BuilderMachine` IP → current IP; 29 Modify server-populated; 0 Delete (incremental mode); 2 Ignore (Smart Detection action group, SQL `master`) | **Succeeded.** Outputs unchanged (written through a temporary file first). Then the two admin write roles on Search (`11266238-…` Index Data Contributor, `4725b42f-…` Service Contributor) were deleted with `az role assignment delete` (D-045 exception, approved; run by the user). Search roles now: 3 Search Index Data Reader (tools, Foundry project, admin) |
| `core-20261208-1133` | 2026-12-08 | Phase 3 A4 (D-057, D-045): `indexBuilderAccess=true` set on the command line (param file stays `false`): **2 Create** (admin Search Index Data Contributor `11266238-…`, Search Service Contributor `4725b42f-…`, the same IDs as Phase 2); real Modify: SQL `BuilderMachine` IP → current IP (`106.219.134.190`); 29 Modify server-populated; 0 Delete | **Succeeded.** Outputs identical (written through a temporary file). Then `python -m src.search.build_indexes`: index definitions updated in place (6 new fields in `precedents-dev`), rules 8 files unchanged, precedents **60 merged, 0 embedded**, verify all good, freshness 8/8. Then the two write roles deleted with `az role assignment delete` (D-045 exception, approved): Search back to 3 Search Index Data Readers (tools, Foundry project, admin) |
| `core-20261209-1836` | 2026-12-09 | Phase 3 Part B B4 (D-062, D-069): Easy Auth (`authsettingsV2`) on `func-intake`; intake app settings `INTAKE_LEDGER=sql`, `INTAKE_STORE=sharepoint`, `CONFIG_SOURCE=sql`, `APPLICATIONS_DRIVE_ID`. What-if: 0 Create, 0 Delete, 31 Modify (real: auth settings off → on; SQL `BuilderMachine` → `106.219.134.190`; app settings not shown by what-if), 21 NoChange, 2 Ignore | **Succeeded.** Read back: the 4 settings; auth on, require authentication, Return401, issuer `login.microsoftonline.com/<tenant>/v2.0`, audiences = client ID and `api://` client ID |
| `core-20261210-1333` | 2026-12-10 | Phase 3 Part D D1c (D-054, D-055): Easy Auth on `func-tools` with `app-permits-tools-api-dev` (audiences = client ID and `api://` client ID, Return401); `id-func-tools-dev` Cognitive Services OpenAI User on Foundry; tools app settings `CASE_CONTEXT_SOURCE`/`REGISTRY_SOURCE`/`CONFIG_SOURCE=sql`, `DOCUMENT_SOURCE=sharepoint`, `APPLICATIONS_DRIVE_ID`, `FOUNDRY_ENDPOINT`; SQL firewall `BuilderMachine` to current IP. What-if: 1 Create (the role), 31 Modify (auth settings and firewall real; the rest Azure-filled noise), 0 Delete. Read back: settings present, auth on, role listed. Probe: no token 401; fake token 401 (one 400 on the first request after deploy, then 401). Old code still deployed until D1d | Succeeded |
| `core-20261211-1151` | 2026-12-11 | Part D D4c, D-094 rules re-index (D-045): `indexBuilderAccess=true` on the command line (param file stays `false`): **2 Create** (admin Search Index Data Contributor `11266238-…`, Search Service Contributor `4725b42f-…`, the same IDs as before); 30 Modify server-populated; 24 NoChange; 0 Delete; 2 Ignore | **Succeeded.** Outputs unchanged. `build_indexes`: 3 rule documents re-indexed (28 chunks replaced), 5 unchanged, precedents 60 unchanged; verify 60/60 + 60/60, in-force both dates, verbatim 60/60, freshness 8/8. Then both roles deleted with `az role assignment delete`; role list on the search service: 3 Search Index Data Readers (tools identity, Foundry project, admin), no writers |
| `core-20261211-1433` | 2026-12-11 | Part D D5 (D-078 (a), D-086): container registry `crpermitsdevumnsbn` (Basic, no admin user), project identity AcrPull on it, builder Foundry Project Manager on the project; outputs `acrName`, `acrLoginServer`. What-if: **3 Create**, 30 Modify (Azure-filled noise), 0 Delete | Succeeded |
| `core-20261211-1445` | 2026-12-11 | Part D D5: parameter `agentPrincipalId` (from `infra/agent/outputs-agent.json` via `infra/env.sh`): hosted agent identity Cognitive Services OpenAI User on Foundry and Monitoring Metrics Publisher on Application Insights. What-if: **2 Create**, 32 Modify (noise, incl. the registry's defaults), 0 Delete. Read back | Succeeded |
| `core-20261211-1859` | 2026-12-11 | Part E E5: `func-tools` app settings `DRAFTING_STORE=sharepoint`, `TEMPLATES_DRIVE_ID`, `DRAFTS_DRIVE_ID`, `RULES_WEB_URL`, `APPLICATIONS_WEB_URL` (parameters from `infra/env.sh`, looked up live by `src/sharepoint/drive_id.py`). What-if: **0 Create, 0 Delete**, 32 Modify (noise: values Azure fills in; app-setting values are masked `*******` in what-if, so the 5 settings were read back by name after), 27 NoChange. Result: **Succeeded**; the 5 setting names present | Done |

Old shared storage account `stpermitsdevumnsbntb` deleted 2026-12-03 (handoff A5, approved; held only the two empty Bicep-made deploy containers). No orphaned role assignments left at its scope.

Azure SQL loaded 2026-12-03 (handoff Part B): `make sql-load-azure` applied `docs/schema.sql` and loaded the registry and config as the Entra admin (token auth, no password); 22/22 checks. `make sql-identities` created 4 contained Entra users from `infra/sql/identities.sql` (`FROM EXTERNAL PROVIDER` worked without extra Graph permissions); re-run is a no-op. SQL firewall rule `BuilderMachine` is kept current with `make sql-allow-my-ip` while travelling (recorded exception to CLAUDE.md rule 2, approved 2026-12-03; Bicep sets the same rule on deploy). 2026-12-07: updated to `187.13.247.240` (approved) for the A2 live check; the serverless database took about a minute to resume from auto-pause (logins time out meanwhile; `master` answers first). 2026-12-09: updated to `187.13.247.217` (Part B, B1), then `106.219.134.190` (B4). **B4 (2026-12-09, approved):** `make sql-intake` re-run for `GRANT SELECT ON config.checklist_items TO intake_api` (D-069); read back. **Part B B1 (2026-12-09, approved):** `make sql-intake` (`infra/sql/intake.sql`: `work.submissions.pack_sha256 CHAR(64) NOT NULL`; sequences `work.case_seq_pt1`, `work.case_seq_pt2`, start 1, no cache; UPDATE on both to `intake_api`) and `make sql-case-context` (view `work.v_case_context`, SELECT to `agent_reader`, D-052). Read back: column present, both sequences at 1, view has its 7 columns, `work.submissions` empty, grants as below (07). `make sql-verify-azure` 22/22.

SQL firewall rule `BuilderMachine` pointed at the builder's current public IP on 2026-12-10 (`make sql-allow-my-ip`, the recorded exception to rule 2; approved) before Part C step C3. No other change; the next Bicep deploy sets the same rule from `CLIENT_IP`. C3 itself changed nothing (AU-001: no inserts, every attempt rolled back).

Azure SQL 2026-12-10 (Part C C4b, approved): `make sql-audit` applied `infra/sql/audit.sql`: view `audit.v_case_trail` created, `VIEW LEDGER CONTENT` granted to `auditor` (D-075, D-077). No table or ledger row changed. Ledger digest saved (`eval/results/ledger-digest-2026-12-10.json`, block 2) and verified.

Azure SQL 2026-12-10 (Part D D2, approved): `make sql-requirements` applied `infra/sql/requirements.sql`: table `config.requirements` created, 11 rows seeded (PT-1 5, PT-2 6). Read back equal to the seed; re-run changes nothing. No permission change: `agent_writer` reads it through SELECT on schema `config`. Firewall already matched the current IP.

Azure SQL 2026-12-11 (Part D D4a, approved): `make sql-run-status` (`infra/sql/run_status.sql`: status CHECK replaced by `ck_case_runs_status`, now allowing `routed_to_officer`, D-087); `make sql-findings-answer` (`infra/sql/findings_model_answer.sql`: `work.findings.model_answer` NVARCHAR(4000) NULL, D-089); prompts registered with `src/prompts/register.py --apply` in `config.prompt_versions` for `chat-small`, eval run AG-001: `intake.classify` 1.0.0 `277b6117…`, `compliance.assess` 1.0.0 `284bc148…`, `compliance.coverage` 1.0.0 `2bb76856…` (D-072). Read back: constraint definition, column type, 3 rows; the runtime's `SqlPromptRegistry.check` passes all three. Both scripts re-run: no change. No permission change. Firewall already matched the current IP.

Part D D4e, 2026-12-11: `infra/sql/queue_reason_and_cost.sql` (work-queue reason CHECK replaced by `ck_work_queue_reason`, adding `activity_not_covered`, D-095; `work.case_runs.cost_estimate_usd` loses its DEFAULT 0 and allows NULL, D-099), with `make sql-queue-cost-local` and `make sql-queue-cost`. Mirrored in `docs/schema.sql`. **Applied 2026-12-11 (approved):** laptop database, then Azure SQL (firewall rule `BuilderMachine` already matched this IP; no change). Read back in both: `ck_work_queue_reason` includes `activity_not_covered`; `cost_estimate_usd` nullable, no default. Re-run: no change. Azure: the 6 AG-001 rows keep cost 0 (D-099). No permission change.

Azure SQL 2026-12-11 (Part D D-094 step 6, approved): `compliance.coverage` 1.1.0 registered in `config.prompt_versions` for `chat-small`, eval run AG-001, hash `68b499fa…` (`src/prompts/register.py --apply`). Read back: `SqlPromptRegistry.check` passes for all 4 versions (intake.classify 1.0.0, compliance.assess 1.0.0, compliance.coverage 1.0.0 and 1.1.0). The first attempt failed before connecting ("SSL Provider: OpenSSL library could not be loaded"): run outside `make`, the SQL driver loads Homebrew's default OpenSSL 4; re-run with `DYLD_LIBRARY_PATH=/opt/homebrew/opt/openssl@3/lib` (infra/README.md). No permission change.
Firewall rule `BuilderMachine` refreshed again 2026-12-10 before C4c (VPN switched off, new public IP; approved).

Manual follow-up after deploy: connect Application Insights to the Foundry project for tracing. **Done (2026-11-30)** in the Foundry portal (project → Tracing → existing resource `appi-permits-dev`), auth type **Project managed identity** (not API key; D-037, brief §2.6). Verified via the project connections API: connection `appi-permits-dev-4813`, category `AppInsights`, `authType: ProjectManagedIdentity`, default. The portal also granted the project identity **Monitoring Metrics Publisher** on `appi-permits-dev`; that assignment is to be replaced by a Bicep-managed one (handoff 2026-11-30-data-load-and-index, Part A).

Open: Standard quota request for `gpt-4.1-mini` and `gpt-4o` in southindia (portal, by the admin), to move chat to regional processing (D-042).

## Power Platform
| Setting | Value | Status |
|---|---|---|
| Environment | Developer type, with Dataverse; name: Abhishek Kuber's Environment; **Managed: No** (checked by the user in the admin center, 2026-12-09) | Done (2026-11-30). **Affected by R-12:** unmanaged developer environments are suspended from 15 Dec 2026 and deleted from 15 Jan 2027. Nothing is built in it yet |
| Geography | India | Done (2026-11-30) |

## Hosted agent (Part D D5; D-078 (a), D-086)
- **Registry** `crpermitsdevumnsbn.azurecr.io` (Bicep). Image `uc1-agent:<commit>` built on the laptop for linux/amd64 (`infra/agent/Dockerfile`), pushed with Entra (`az acr login`). ACR Tasks not used (paused on free-credit subscriptions).
- **Agent** `uc1-agent` in `proj-permits-dev`, version 1 (2026-12-11): image `uc1-agent:23a89d6-dirty` (pushed twice under that tag; the second build reads `PERMITS_FOUNDRY_ENDPOINT`, because Foundry refuses `FOUNDRY_*` and `AGENT_*` variables), 0.5 vCPU / 1 GiB, Invocations protocol 2.0.0, idle timeout 120 s, settings `SQL_SERVER`, `SQL_DATABASE`. Created with `infra/agent/deploy_agent.py deploy` (azure-ai-projects 2.12.0). Status active.
- **Agent identity** created by Foundry with the agent; its grants are in 07. Read: `deploy_agent.py status`. Stop new requests: `deploy_agent.py disable`.
- Container log: harmless `ModuleNotFoundError: No module named 'agents'` at start (the platform's optional instrumentation for another agent library).

## Users, groups and permissions
Recorded in full in [[07 Identity and Access Record]] (personas, group membership, per-app permissions, access tests, change history).

## SharePoint (D-033)
| Item | Setting | Status |
|---|---|---|
| Site | `Permits`, Team site, **Standard team** template, Private | Done (2026-11-30) |
| Libraries | Applications, Rules, Templates, Drafts, Archive | Done (2026-11-30) |
| Folders | Applications/`air_industrial` (grp-dept-air), Applications/`groundwater` (grp-dept-groundwater); inheritance broken | Done (2026-11-30) |
| Rules / Templates permissions | Inheritance broken; members Read; `grp-role-policy` Contribute | Done (2026-11-30) |
| Check | `reviewer.gw` can't open `air_industrial` or edit `Rules` | Passed (2026-11-30) |
| Content | `Rules`: 16 files (RD-01 v1/v2 … RD-07, DOCX + PDF); `Templates`: 9 files (3 examples × DOCX/PDF/JSON), uploaded by `src/sharepoint/upload.py` as `app-permits-ingest-dev`. Verify 25/25; re-run uploads 0 (idempotent). `RD-01_v1.docx` has SharePoint version 2.0 from a re-upload before the Word-metadata fix (same content) | Done (2026-12-06) |
| Rules v1.1 (2026-12-11, approved; D-094) | `src/sharepoint/upload.py` as `app-permits-ingest-dev`: **6 uploaded** (RD-01_v1, RD-01_v2, RD-04_v1 as DOCX and PDF; SharePoint versions 2.0, except RD-01_v1.docx 3.0 because of the 2026-12-06 re-upload), 19 unchanged and skipped. `--verify`: 25/25 equal, footer present. Old versions kept by library versioning. `rules-dev` still indexes v1.0 until the re-index | Done |
| `Applications` list grants (B3c) | Intake identity **write**, tools identity **read**, by `src/sharepoint/grant_list.py` inside the `fullcontrol-on/off` window (removed after). List ID `1e6db1b9-…`. Inheritance now broken on the library (site groups copied) | Done (2026-12-09) |
| Drop folder (B6, D-063) | `Applications` columns **Permit type** (choice PT-1/PT-2), **Applicant ID**, **Site ID**, **Ready** (yes/no, default no), **Intake status** (text, written by intake), **Document type** (choice "C1 Application form" … "P2-2 Hydrogeological survey report"); folders `air_industrial/_drop`, `groundwater/_drop` (inherit their department's permissions). Created by `src/sharepoint/drop_columns.py create` inside the FullControl window (removed after). Content types: the five folder columns unlinked from **Document** (files show Document type only); linking them to **Folder** was refused by Graph (400 Invalid request) and can't be done from Library settings (Folder isn't listed), so officers fill folder details in **Edit in grid view** (works; the timer writes through the API regardless). "Allow management of content types" turned on and back off by the admin (no change left) | Done (2026-12-09) |
| Templates v1.0 (2026-12-11, approved; Part E E1, D-103) | `src/sharepoint/upload.py` as `app-permits-ingest-dev`: **12 uploaded**: Word templates `decision_pack.docx`, `rfi_letter.docx` (SharePoint version 1.0), new A5 example `decision_pack_P1-010` (.docx/.pdf/.json, 1.0), changed examples P1-001 and P1-002 (3 files each, 2.0) and `rfi_letter_P2-023.docx` (2.0, now filled from the template); 18 unchanged skipped. `--verify`: all good (`Templates` 14 files, `Rules` 16) | Done |
| `Drafts` folders (2026-12-11; Part E E4, D-105) | `Drafts/air_industrial`, `Drafts/groundwater` created by `src/sharepoint/drafts_folders.py create` as `app-permits-ingest-dev` (`Sites.Selected`, write on the site; no extra permission); `status` read back: both present, no other folders. Department permissions by the admin (2026-12-11): each folder `grp-dept-air` / `grp-dept-groundwater` Edit, inheritance broken, as `Applications`. Check: `reviewer.gw` can't see `Drafts/air_industrial` | Done |
| `Drafts` / `Templates` list grants (2026-12-11; Part E E4, D-105) | Tools identity **write** on `Drafts`, **read** on `Templates`, by `src/sharepoint/grant_list.py <library> id-func-tools-dev:<role>` inside the `fullcontrol-on/off` window (closed after; consent read back `Sites.Selected`). List IDs `b56f6a20-…` (Drafts), `1abc6a69-…` (Templates). `Drafts` inheritance now broken (site groups copied) | Done |
| Part E E5 code and data (2026-12-11, approved) | Azure SQL: `work.proposed_conditions` created (`make sql-conditions`, run twice: the second changed nothing); prompt `drafting.summary` 1.0.0 registered (chat-small, sha256 `91da965c…`). `func-tools` published (tool 9 `generate_pack`; contract 0.7.1 read back with a token: 9 tools). Hosted agent `uc1-agent` **version 2** (image `414b7d7-dirty`, the Draft step), active; agent identity unchanged, so its grants carry over. E6: `func-tools` republished with `generate_pack` 0.8.0 (PDF copy, D-104) | Done |
| Part F F1 (2026-12-11) | **Local SQL:** view `work.v_review_queue` and role `workflow_rw` (SELECT on the view, INSERT on the ledger; no member yet) applied with `make sql-review-queue-local` (twice; second changed nothing); Azure SQL in F2 (approval). **Dataverse** (`permits-dev-trial`), by `powerplatform/dataverse_tables.py --apply` as the admin (Azure CLI token, no app or secret): publisher `tmpermits` (prefix `tm`, option prefix 52714), solution **`PermitsUC1`** 1.0.0.0 (unmanaged), tables `tm_permitcase` (11 columns + alternate key `tm_caseid_key`, Active), `tm_reviewdecision` (9 columns + lookup `tm_case`), `tm_reviewfeedback` (6 columns + lookup `tm_case`); read back: nothing missing; `pac solution list` shows PermitsUC1. Laptop: .NET 11 (Homebrew) and `pac` 2.17.1 (`dotnet tool`, run with `DOTNET_ROLL_FORWARD=Major`), profile `permits-dev-trial` | Done |
| Part F F2 (2026-12-12) | **Azure SQL:** `make sql-review-queue` applied the view and role `workflow_rw` (read back: 3 rows, 2 grants, no members). **Firewall:** no change; `AllowAzureServices` already admits Power Platform. **Flow `Case ready`** in solution `PermitsUC1` (`permits-dev-trial`), owner the admin; connections (admin's sign-in): SQL Server (Entra ID Integrated, `sql-permits-dev-…`/`sqldb-permits-dev`), Microsoft Dataverse, Microsoft Teams. Saved **Off** except during sessions (D-115, R-17). First run: 3 Permit case rows, 3 Teams messages | Done |
| Part F F4a (2026-12-13, approved) | **SharePoint:** `decision_letter.docx` v1.0 uploaded to `Templates` by `src/sharepoint/upload.py` as `app-permits-ingest-dev` (1 uploaded, 30 unchanged skipped; `--verify` all good, `Templates` 15 files). **Azure SQL:** `make sql-record-decision` applied `review_queue.sql` (no INSERT grant any more) and `record_decision.sql`: procedure `audit.record_decision`; `workflow_rw` read back = SELECT `work.v_review_queue` + EXECUTE `audit.record_decision` (raw INSERT on the ledger revoked). **func-tools** republished (build folder, `--build remote --python`): live contract **0.9.0**, 9 tools, `decision_letter` present. **Hosted agent `uc1-agent` version 3**: image `uc1-agent:12fb985-dirty` (`deploy_agent.py push`, `deploy`), identity unchanged (`6cfe89ae…`), so its SQL user and Tools.Invoke carry over | Done |
| Part F F4b (2026-12-13, portal, admin) | Flow `Review and approval` edited and saved in `PermitsUC1`: guard `Case is ready` also accepts `returned` (D-119); on approval (branch `High risk without reason` → False): `Letter file`, `Pack file` (SharePoint *Get file content using path*, PDFs from `Drafts`) → `Archive letter`, `Archive pack` (*Create file* to `Archive/<department>/<case_id>/`) → `Email applicant` (*Send an email (V2)*, letter PDF attached, to `applicant.inbox`) → `Outcome map`, `Proposed outcome` (Compose) → `Add decision` (Review decision row) → `Set decided` → `Record in ledger` (*Execute stored procedure (V2)* `audit.record_decision`, server and database typed as custom values) → `Tell officer approved`. Not run yet | Saved, untested |
| Versioning (E3) | `Rules` and `Templates`: **Create major versions**, limit **500** (Library settings → Versioning settings; checked by the admin 2026-12-06). Uploads show version 1.0; already on, nothing changed | Done (2026-12-06) |

## AI Search indexes (D-044; data-load handoff Part C)
Index definitions are code (`src/search/indexes/*.json`), created by `src/search/build_indexes.py` over the REST API (`2025-09-01`) with the admin's Entra token (temporary roles, D-045). No Bicep: indexes are data-plane objects, not Azure resources.

| Item | Setting | Status |
|---|---|---|
| `rules-dev` | 22 fields (FR-1.7 metadata, verbatim `text` with `en.microsoft`, `text_vector` 3072 HNSW cosine, freshness fields `source_*`, `indexed_at`, plus `source_path` + `page` for citations); semantic config `rules-semantic` (title `title`, content `text`, keywords `doc_title`, `article`); no vectorizer (query vectors client-side, R-10) | Done (2026-12-06): 60 documents |
| `precedents-dev` | 14 fields (`summary` + `summary_vector` 3072, filterable permit type, outcome, district, date, `usage` = context only); semantic config `precedents-semantic` | Done (2026-12-06): 60 documents |
| Storage | 4.8 MB of Free's 50 MB; 2 of 3 indexes | Checked (2026-12-06) |
| Checks (C3) | Counts 60/60; in-force: 2026-06-30 → `RD-01-v1-Art6` top, v2 not in top 5; 2026-07-01 → `RD-01-v2-Art6` top, v1 not in top 5 (hybrid + semantic); verbatim text 60/60; freshness 8/8 fresh; re-run: 8 files unchanged, 0 uploads | Passed (2026-12-06) |

## Entra app registrations (`infra/entra/`, D-048)
| Item | Setting | Status |
|---|---|---|
| `app-permits-ingest-dev` | App registration + service principal, created by `infra/entra/app-ingest.sh create`. Client ID `b15c06b2-6470-44ef-9a22-3ae757f83e5b`; registration object ID `dcbb18d9-…`; service principal object ID `8c393ef2-…`. Public client flows on, redirect URI `http://localhost` (browser sign-in, D-050), audience this tenant only, **0 secrets, 0 certificates** | Done (2026-12-06) |
| Requested permission | Microsoft Graph, delegated `Sites.Selected` (Graph lists it as user-consent) | Done (2026-12-06) |
| Consent | Tenant-wide grant, scope `Sites.Selected` (`app-ingest.sh consent`); reaches no site until the site grant | Done (2026-12-06) |
| Site grant | `write` on `Permits` only (`src/sharepoint/grant_site.py`, Graph `POST /sites/{id}/permissions`), made with `Sites.FullControl.All` consented temporarily, then removed (consent back to `Sites.Selected`) | Done (2026-12-06) |
| Proof | Fresh token `scp` = `Sites.Selected`: `Permits` 200, root site 403. First sign-in attempt by device code blocked by security defaults (AADSTS530035) → D-050 | Passed (2026-12-06) |
| `app-permits-intake-api-dev` (Part B B3a, D-062) | Created by `infra/entra/app-intake-api.sh create`, `assign`. Client ID `2b2b24ec-4f16-41da-9b75-e88d80e9f4ae`, identifier `api://<client ID>`; service principal `4ca1ca1b-…`; app role `Submission.Submit`, scope `user_impersonation`; Azure CLI pre-authorised; assignment required, admin assigned; 0 secrets. IDs in `infra/entra/outputs-intake-api.json`. Token check: `aud` = bare client ID (version-2 token), so B4 allows both audiences | Done (2026-12-09) |
| `app-permits-tools-api-dev` (Part D D1a, D-054) | Created by `infra/entra/app-tools-api.sh create`, `assign` (2026-12-10). Client ID `fab406ab-852a-44d8-b43b-469fc58bb6e7`, identifier `api://<client ID>`; service principal `1e608fa9-…`; app role `Tools.Invoke` (users and applications), scope `user_impersonation`; Azure CLI pre-authorised; assignment required, admin assigned; 0 secrets. IDs in `infra/entra/outputs-tools-api.json`. Token check: `aud` = bare client ID, `roles` = [Tools.Invoke]. Not yet enforced on `func-tools` (D1c) | Done (2026-12-10) |
| Managed identities' Graph role (B3b) | `Lists.SelectedOperations.Selected` on `id-func-intake-dev` (client `dc76bcd2-…`) and `id-func-tools-dev` (client `a2231183-…`), by `infra/entra/grant-graph-mi.sh <identity> grant` | Done (2026-12-09) |

## Local tools
VS Code, Python 3.11+, Azure CLI (with `az login --tenant`), Azure Functions Core Tools, Bicep, Power Platform CLI (`pac`), Microsoft 365 Agents Toolkit. Status: Done (2026-11-30). Functions Core Tools needed `brew link --overwrite azure-functions-core-tools@4` after install. `az login --tenant` done; CLI defaults set (region, `rg-permits-dev`); resource providers registered: CognitiveServices, Search, Sql, Web, KeyVault, Insights, OperationalInsights, Storage, MachineLearningServices, App.

## Teardown (end of project)
Delete `rg-permits-dev`; purge soft-deleted Foundry/DI/Content Safety accounts and the Key Vault (`infra/README.md`); delete the Power Platform environment; cancel the M365 and other trials.
