---
tags: [projects/tm-assessment, project-record, security]
aliases: [Identity and access record, Access matrix, Users and groups]
created: 2026-11-30
---

# Identity and Access Record

> Who exists in the tenant, what persona each plays, which groups they're in, and what they're allowed to do in **each app**. Every permission has a status: **Implemented** (configured and checked), **In progress**, or **Planned** (designed, not yet configured). Update the status and the change history whenever access changes.
>
> Sources: brief personas (§3.3), NFR "officers see only their department's cases" (§3.11), approval and accountability (BR-1.3, BR-1.6, BR-1.7), common baseline (§2.6). Decisions D-018, D-032, D-033; assumptions A-11, A-17, A-36.

Related: [[00 Project Index]] · [[02 Environment and Setup Log]] · [[01 Decision Log]]

---

## 1. Access model in one paragraph
Every user signs in with Entra ID. Access to a case needs **two** things: membership of the case's **department group** (`grp-dept-air` for PT-1, `grp-dept-groundwater` for PT-2) **and** membership of the **role group** for the action (intake, reviewer, section head). Tools receive the officer's identity through OAuth on-behalf-of and check both groups on every call. Services never use user accounts: each runs as its own managed identity with least-privilege roles. The admin account builds and configures, and is **never** used as a demo persona.

## 2. Personas and users
Domain: `@PersonalProject447.onmicrosoft.com`. All are fictional people. Licence: M365 Business Premium trial (D-003; confirmed 2026-11-30).

| Display name | Username | Persona (brief §3.3) | Department | Why this user exists | Status |
|---|---|---|---|---|---|
| (admin) | `admin` | Builder / tenant admin | n/a | Creates and configures everything; Global Administrator | Implemented (2026-11-27) |
| Aarav Mehta | `intake.air` | Intake officer | Air and Industrial | Triage PT-1 cases | In progress |
| Sara Khan | `reviewer.air` | Technical reviewer | Air and Industrial | Review and approve low/medium-risk PT-1 cases | In progress |
| Daniel Fernandes | `head.air` | Section head | Air and Industrial | Approve high-risk PT-1 cases (reason required) | In progress |
| Meera Iyer | `intake.gw` | Intake officer | Groundwater | Triage PT-2 cases | In progress |
| Omar Siddiqui | `reviewer.gw` | Technical reviewer | Groundwater | Review and approve low/medium-risk PT-2 cases; cross-department test (A7) | In progress |
| Priya Nair | `head.gw` | Section head | Groundwater | Approve high-risk PT-2 cases (added beyond spec, D-032) | In progress |
| Leila Haddad | `policy.owner` | Policy and legal owner | Cross-department | Publish and supersede rule documents (BR-1.7) | In progress |
| Ravi Kulkarni | `platform.ops` | Platform and security owner | Platform | Read monitoring, logs and audit trail; no case access | In progress |
| Applicant Inbox | `applicant.inbox` | Applicant (simulated) | External | Mailbox that receives RFI and decision letters | In progress |
| Test Intruder | `intake.other` | Negative test user | None | Shows that a role without a department grants nothing | In progress |

## 3. Security groups (Entra ID)
Type: Security · Membership: Assigned · Entra roles assignable: No.

| Group | Description | Members | Status |
|---|---|---|---|
| `grp-dept-air` | Air and Industrial department. Grants access to PT-1 (Environmental NOC) cases. | intake.air, reviewer.air, head.air | In progress |
| `grp-dept-groundwater` | Groundwater department. Grants access to PT-2 (well drilling permit) cases. | intake.gw, reviewer.gw, head.gw | In progress |
| `grp-role-intake` | Intake officers. Can view and triage cases in their own department; cannot approve. | intake.air, intake.gw, intake.other | In progress |
| `grp-role-reviewer` | Technical reviewers. Can review, edit and approve low and medium risk cases in their own department. | reviewer.air, reviewer.gw | In progress |
| `grp-role-sectionhead` | Section heads. Can approve any case in their own department, including high risk cases (reason required). | head.air, head.gw | In progress |
| `grp-role-policy` | Policy and legal owners. Can publish, version and supersede rule documents in the SharePoint Rules library. | policy.owner | In progress |
| `grp-role-platform` | Platform and security owners. Read-only access to logs, dashboards and the audit trail; no case access. | platform.ops | In progress |
| `grp-applicants` | Simulated applicants. Receives RFI and decision letters; no access to internal cases. | applicant.inbox | In progress |
| `grp-env-permits` | Who may use the Power Platform trial environment (its required security group; Part F, D-068). Opens the environment only; department access is enforced in SQL, SharePoint and the tools. Made by `infra/entra/group-env.sh` | admin, intake.air, intake.gw, reviewer.air, reviewer.gw, head.air, head.gw | Implemented (2026-12-11) |

## 4. Business access matrix (what each persona may do)
**R** read · **W** write · **A** approve · **—** none. "Own dept" = cases of the user's department group.

| Persona | Own-dept cases | Other-dept cases | Approve low/medium | Approve high | Rule library | Audit trail | Monitoring |
|---|---|---|---|---|---|---|---|
| Intake officer | R, triage | — | — | — | R | — | — |
| Technical reviewer | R, review edits | — | A | — | R | — | — |
| Section head | R, review edits | — | A | A (reason required) | R | R (own dept) | — |
| Policy and legal owner | — | — | — | — | R, W (publish, supersede) | — | — |
| Platform and security owner | metadata only | metadata only | — | — | — | R | R |
| Simulated applicant | own letters only | — | — | — | — | — | — |
| Test intruder (`intake.other`) | — | — | — | — | R | — | — |

## 5. Permissions per app

### 5.1 Entra ID and Microsoft 365
| Who | Permission | Purpose | Status |
|---|---|---|---|
| admin | Global Administrator | Tenant setup | Implemented |
| All 10 test users | No admin roles | Least privilege | In progress |
| All 10 test users | M365 Business Premium licence | Teams, mailbox, SharePoint | In progress |
| All users | MFA (Microsoft Authenticator, security defaults) | Common baseline §2.6 | In progress (first sign-ins). Registered 2026-12-06: admin, `intake.air`, `reviewer.air`, `reviewer.gw`. Sign in once as each other user at https://aka.ms/mysecurityinfo before using them |
| `app-permits-ingest-dev` (build scripts; public client, no secret) | Microsoft Graph delegated `Sites.Selected`, tenant consent; acts as the signed-in builder, never more | Upload rules and templates; read Rules for ingestion (D-048) | Implemented (2026-12-06), incl. site grant `write` on `Permits` only; browser sign-in (D-050) |
| `app-permits-intake-api-dev` (the intake API's registration; no secret) | Exposes app role `Submission.Submit` (users and apps) and scope `user_impersonation`; **assignment required**; Azure CLI pre-authorised. Assigned: admin only (the stand-in for the portal, D-062) | Only holders of the role get a token the API accepts (§3.7 FR-1.1, §3.11) | Implemented (2026-12-09); token checked: `aud` = client ID, `roles` = [Submission.Submit]. Enforced on `func-intake` 2026-12-09: Easy Auth (401 without a valid token) + role check in code (403 without the role, D-069) |
| `app-permits-tools-api-dev` (the tools API's registration; no secret) | Exposes app role `Tools.Invoke` (users and apps) and scope `user_impersonation`; **assignment required**; Azure CLI pre-authorised. Assigned: admin only (smoke tests and laptop runs); the hosted agents' own identities are added in D5 | Only holders of the role get a token for the tools, which read case data, registry records and documents (§2.6, §3.10, §3.11; D-054) | Implemented (2026-12-10); token checked: `aud` = client ID, `roles` = [Tools.Invoke]. Easy Auth on `func-tools` 2026-12-10 (`core-20261210-1333`): no token 401, fake token 401. Role check in code (D1b) live after D1d |
| `app-permits-tools-api-dev`: copilot roles (Part G, D-123 as updated in G1) | App roles **`Review.Act`** (copilot tools), **`Dept.AirIndustrial`**, **`Dept.Groundwater`** (the officer's department), users only. Assigned to groups: `grp-role-reviewer` and `grp-role-sectionhead` → `Review.Act`; `grp-dept-air` → `Dept.AirIndustrial`; `grp-dept-groundwater` → `Dept.Groundwater` (group assignment: Entra ID P1, in Business Premium). Side effect: intake officers (`intake.air`, `intake.gw`) can now get a token for the API through their department role, but every tool refuses them (no `Tools.Invoke`, no `Review.Act`) | The copilot tools run as the officer and open only the officer's department's cases; the refusal is logged (§2.6, §3.10, §3.11, A7). Officers can't call the agents' tools; agents can't submit reviews | **Implemented (2026-12-14)**, `infra/entra/app-tools-api.sh roles`, `assign-groups`; read back: 4 roles enabled, 4 group assignments; admin token still `roles` = [Tools.Invoke]. Officer tokens checked in G3 (connector sign-in) |
| `app-permits-copilot-connector-dev` (the copilot connector's registration; Part G, D-122) | Single tenant; client ID `8b1ca7bd-…`; exposes `access_as_user` with Azure API Connections (`fe053c5f-…`) as authorised client; delegated permissions **tools API `user_impersonation`** and **Graph `User.Read`**, both admin-consented for all users (`AllPrincipals`). **1 secret** (added by the admin in the portal in G3, 30-day expiry, pasted into the connector only; never seen by Claude, the repo or `.env`; D-122, exception to D-037); one web redirect: the connector's consent URL (`https://global.consent.azure-apim.net/redirect/…`) | The connector asks Entra for a token to the tools API **on behalf of** the signed-in officer (OBO), so the tools see the officer (§2.6, §3.10, A7). It gets no more than the officer has: the tools still check `Review.Act` and the department role | **Implemented (2026-12-14)**, `infra/entra/app-copilot-connector.sh create`, `consent`; read back: permissions, scope, authorised client, 2 grants; G3 2026-12-14: `redirect` step, read back 1 redirect, 1 secret, single tenant |
| `id-func-intake-dev` (managed identity) | Microsoft Graph application role `Lists.SelectedOperations.Selected` | Reaches only lists granted by name (D-064) | Implemented (2026-12-09) |
| `id-func-tools-dev` (managed identity) | Microsoft Graph application role `Lists.SelectedOperations.Selected` | Same, for `extract_document` (D-058) | Implemented (2026-12-09) |

### 5.2 SharePoint (site `Permits`, D-033)
| Location | Who | Level | Purpose | Status |
|---|---|---|---|---|
| Site | Officers, policy.owner, platform.ops (site members) | Member (Edit) by default | Base access | Implemented (2026-11-30) |
| Site | applicant.inbox | No access | Applicants never see internal content | Implemented (2026-11-30) |
| `Applications/air_industrial` | `grp-dept-air` | Edit; inheritance broken | Department isolation | Implemented (2026-11-30) |
| `Applications/groundwater` | `grp-dept-groundwater` | Edit; inheritance broken | Department isolation | Implemented (2026-11-30) |
| `Rules` | Site members | Read; inheritance broken | Everyone reads rules | Implemented (2026-11-30) |
| `Rules` | `grp-role-policy` | **Contribute** (add, edit, delete documents; can't change library settings or permissions) | Only policy owners change rules (BR-1.7, threat T-14) | Implemented (2026-11-30) |
| `Templates` | Site members Read; `grp-role-policy` **Contribute** | | Versioned templates | Implemented (2026-11-30) |
| `Drafts`, `Archive` | Department scoping by folder (as Applications) | Edit for officers; write by service identity | Drafts and approved outputs | `Drafts`: folders `air_industrial`, `groundwater` created and tools write granted (2026-12-11, E4); department permissions set by the admin (inheritance broken; `grp-dept-air` / `grp-dept-groundwater` Edit, as `Applications`); `reviewer.gw` can't see `Drafts/air_industrial` (2026-12-11). `Archive`: **Read** for officers, not Edit (changed 2026-12-14, user: archived letters are the record of what was sent; only the approval flow, as the admin, writes there). Folders `air_industrial`, `groundwater`: inheritance broken, Owners + `grp-dept-air` / `grp-dept-groundwater` **Read**; case folders inherit (set by the admin, 2026-12-14) | 
| `Applications` (list grant) | `id-func-intake-dev` | **write** | Intake stores packs (D-064) | Implemented (2026-12-09); `/drives` upload **passed** in B5 (files show "created by `id-func-intake-dev`") |
| `Applications` (list grant) | `id-func-tools-dev` | **read** | `extract_document` reads packs (D-058) | Implemented (2026-12-09); download tested in A6 |
| `Drafts` (list grant) | `id-func-tools-dev` | **write** | `generate_pack` saves drafts in `Drafts/<department>/<case_id>/` (D-105) | Implemented (2026-12-11, E4); before: no apps, after: tools write. Live save tested in E6 |
| `Templates` (list grant) | `id-func-tools-dev` | **read** | `generate_pack` reads the Word templates (Part E E0) | Implemented (2026-12-11, E4); before: no apps, after: tools read. Live read tested in E6 |
| `Applications` (library) | Inheritance broken by the list grant: own copy of site Owners (owner), Members (write), Visitors (read) and the owner user | Same people as before | Side effect of the grant (B0) | **Checked 2026-12-09 (B5):** department folders and new case folders keep their own permissions (department group write; Owners; Visitors read, group **empty**, checked by the admin; the two app grants); `Rules` unchanged |
| Other libraries | Service identities (Drafts, Archive; Power Automate connection) | Scoped app access | Drafts and archive | Planned |
| `Applications` | Sensitivity label "Confidential" (Purview) | Label | Common baseline §2.6 | Planned |

**Check:** `reviewer.gw` can't open `air_industrial` and can't edit `Rules`. Status: **Passed (2026-11-30)**.

### 5.3 Teams
| Who | Permission | Purpose | Status |
|---|---|---|---|
| All officers | Teams access (licence) | Copilot and approval cards | In progress |
| Reviewers / section heads | Receive approval cards for their department's cases | Human approval (FR-1.17) | Planned |
| applicant.inbox | Email only (no internal Teams) | Simulated external party | Planned |

### 5.4 Dataverse (Power Platform trial environment, created at Part F; D-068)
| Item | Design | Status |
|---|---|---|
| Business units / teams | One Dataverse team per department group (`grp-dept-air`, `grp-dept-groundwater`), linked to the Entra group | Planned |
| Security role "Permit Officer" | Read `permit_case` rows owned by own team | Planned |
| Security role "Permit Reviewer" | Read + update review fields on own team's rows | Planned |
| Security role "Section Head" | As reviewer, plus approve high-risk | Planned |
| Row ownership | Each `permit_case` owned by its department team, so rows are scoped automatically | Planned |
| Writes to decisions | Power Automate connection only, after an approval event (D-017) | Planned |

### 5.5 Power Automate
| Flow | Who triggers / approves | Identity it runs as | Status |
|---|---|---|---|
| Review/approval flow | Approvers resolved from case department + risk tier (reviewer or section head) | Flow connection (service account or admin connection, documented) | Planned |
| RFI / decision letter send | Runs only after a recorded approval | Same | Planned |
| Rule re-index (Should) | Triggered by policy owner publishing to `Rules` | Same | Planned |

### 5.6 Copilot Studio (test pane only, D-004)
| Who | Permission | Purpose | Status |
|---|---|---|---|
| admin | Maker (author) | Builds the officer copilot | Implemented (2026-12-14, Part G; trial licence) |
| Officers | End-user sign-in with Entra; their token is passed to tools (OBO through `app-permits-copilot-connector-dev`, D-122) | Department-scoped answers | Implemented (2026-12-15, G7; tested TS-005, ACC-001 A7). Demo deviation: test officers are editors so they can use the test pane (D-004, D-122) |
| Others | No maker rights | Least privilege | Planned |

### 5.7 Azure resources (RBAC on `rg-permits-dev`; defined in `infra/main.bicep`, D-037)
Key (local) auth is disabled on Foundry, Document Intelligence, Content Safety and AI Search, and storage shared keys are off, so these role assignments are the **only** way in. Verified 2026-11-30 (`core-20261130-1213`): 20 assignments in `rg-permits-dev`, matched to identities by client ID (tools 7, intake 3, Foundry project 2, admin 5, `grp-role-platform` 3), plus the Entra-only SQL admin.

| Principal | Role | Scope | Purpose | Status |
|---|---|---|---|---|
| admin | Owner | Subscription | Build and manage | Implemented (subscription owner; _confirm_) |
| admin | Azure AI User (now displayed as **Foundry User**) | Foundry resource | Build agents, call models, run evaluations (data plane) | Implemented (2026-11-30) |
| admin | Search Index Data Contributor | AI Search (Central India, D-047) | One-off index builder: load documents; **temporary (D-045)**, granted while `indexBuilderAccess = true`, deleted after the indexes are loaded | **Removed 2026-12-07** (handoff Part F; `indexBuilderAccess = false`, assignment deleted with `az`, approved). Re-enable through the parameter for a rebuild. Granted again 2026-12-08 for the D-057 index update (`core-20261208-1133`) and removed the same day |
| admin | Search Service Contributor | AI Search | One-off index builder: create index definitions; **temporary (D-045)**. Correction 2026-12-07: redundant for the admin, who as Owner can already manage index definitions (management permission `Microsoft.Search/searchServices/*` ⊂ Owner `*`) | **Removed 2026-12-07** (as above) |
| admin | Search Index Data Reader | AI Search | Query the indexes from the laptop (local tool runs, evaluations); read-only, can't change what the agent sees (D-051) | Implemented (2026-12-07, `core-20261207-1245`; `builderReadAccess = true`, dev only) |
| admin | Cognitive Services User | Document Intelligence, Content Safety | Baseline runs from the build machine | Implemented (2026-11-30) |
| admin | Key Vault Secrets Officer | Key Vault | Manage the few secrets left (none planned yet) | Implemented (2026-11-30) |
| admin | Entra-only SQL administrator | Azure SQL server | Load schema and data; create database users for identities | Implemented (2026-11-30) |
| `grp-role-platform` (platform.ops) | Reader; Monitoring Reader; Log Analytics Reader | Resource group | Read dashboards and logs; no data-plane access | Implemented (2026-11-30) |
| Foundry project identity (`proj-permits-dev`, system-assigned; agent runtime when hosted in Foundry, D-011) | Cognitive Services OpenAI User | Foundry resource | Call models | Implemented (2026-11-30) |
| `id-func-tools-dev` (tools Function App) | Cognitive Services OpenAI User | Foundry resource | `search_rules`, `find_precedents` embed the query text (`embedding` deployment, D-055) | Implemented (2026-12-10, `core-20261210-1333`; read back) |
| Foundry project identity | Search Index Data Reader | AI Search | Query indexes, knowledge grounding | Implemented (2026-11-30) |
| Foundry project identity | Monitoring Metrics Publisher | Application Insights `appi-permits-dev` | Send agent traces with Entra auth (Tracing connection uses Project managed identity) | Implemented (2026-11-30) by the portal; **now Bicep-managed** (2026-12-03, `core-20261203-1820`: portal assignment deleted with approval, recreated by Bicep as `projectTracing`) |
| `id-func-tools-dev` (tools Function App) | Search Index Data Reader | AI Search | `search_rules`, `find_precedents` | Implemented (2026-11-30) |
| `id-func-tools-dev` | Cognitive Services User | Document Intelligence, Content Safety | `extract_document`; Prompt Shields | Implemented (2026-11-30) |
| `id-func-tools-dev` | Key Vault Secrets User | Key Vault | Read secrets, if any | Implemented (2026-11-30) |
| `id-func-tools-dev`, `id-func-intake-dev` | Storage Blob Data Owner; Table Data Contributor | **Each on its own** storage account (`stfntools…`, `stfnintake…`; D-043) | Functions host state and deployment package. No Queue role (only for blob/queue triggers) | Implemented (2026-12-03, `core-20261203-1834`). The 6 old roles on the shared account (incl. Queue) were removed with it on 2026-12-03 (handoff A5); no orphans |
| `id-func-intake-dev` (intake Function App) | SharePoint write via Graph app permission `Lists.SelectedOperations.Selected`, list grant **write** on `Applications` only (D-064); SQL `intake_api` | `Applications` library; SQL | Create cases | Implemented (2026-12-09, B3b and B3c; outside Bicep: Graph grant and T-SQL; see §4 and §5.8) |
| admin | **Foundry Project Manager** | Foundry project `proj-permits-dev` | Create the hosted agent and its versions (agents/write is a data action Owner doesn't include; D5) | Implemented (2026-12-11, `core-20261211-1433`) |
| Foundry project identity | **AcrPull** | Container registry `crpermitsdevumnsbn` | Pull the hosted agent's image (infrastructure only; not the agent's runtime identity) | Implemented (2026-12-11, `core-20261211-1433`) |
| **Hosted agent identity** (`…-proj-permits-dev-uc1-agent-AgentIdentity`, Entra agent identity created by Foundry at the first deploy of `uc1-agent`; ID in `infra/agent/outputs-agent.json`) | Cognitive Services OpenAI User | Foundry resource | Call `chat-small` on the account endpoint (default access covers only the project endpoint; first hosted run got 401) | Implemented (2026-12-11, `core-20261211-1445`, parameter `agentPrincipalId`; read back) |
| Hosted agent identity | Monitoring Metrics Publisher | Application Insights `appi-permits-dev` | Send its traces (the platform's exporter got 403 without it; §3.12) | Implemented (2026-12-11, `core-20261211-1445`; read back) |
| Container Apps identity (only if the D-011 fallback is used) | Same as the Foundry project identity | | | Not needed (D-078 (a) built) |

### 5.8 Azure SQL (roles from `schema.sql`)
| Database role | Granted to | Allows | Status |
|---|---|---|---|
| `agent_reader` | Tools Function identity (`id-func-tools-dev`) | SELECT on registry views + config only | Implemented (2026-12-03) |
| `agent_reader` (addition) | Tools Function identity (`id-func-tools-dev`) | + SELECT on view `work.v_case_context` (7 columns: case ID, permit type, department, application date, applicant, site, language), D-052 | **Implemented (2026-12-09)**, `make sql-case-context`; read back: `agent_reader` = SELECT on 5 registry objects, schema `config`, `work.v_case_context` |
| `agent_reader` (addition) | Tools Function identity (`id-func-tools-dev`) | + SELECT on view `work.v_declared_documents` (case ID, file name, declared type, from the intake API's `intake.received` ledger row; nothing else from the ledger), D-128 | **Implemented (2026-12-16)**, `make sql-declared-docs`; read back: `agent_reader` = SELECT on `work.v_declared_documents`, no other principal |
| `copilot_reader` (Part G, D-124) | Tools Function identity (`id-func-tools-dev`) | SELECT on views `work.v_copilot_case` (latest run per case + review state from the ledger), `work.v_copilot_findings`, `work.v_copilot_details`, `work.v_case_context`; EXECUTE on `audit.record_copilot_event`. No table grant: the ledger is read only through the view (ownership chaining) | **Implemented (2026-12-14)**, `make sql-copilot`; read back: 5 grants, member `id-func-tools-dev`; as that user, the view answers and a direct ledger SELECT is refused |
| `agent_writer` | Agent runtime identity: Foundry project (`aif-permits-dev-…/projects/proj-permits-dev`) | Write `work.*`, INSERT `audit.agent_steps` | Implemented (2026-12-03); not the runtime after all: a hosted agent has its own identity (R-14) |
| `agent_writer` | **Hosted agent identity** (`…-uc1-agent-AgentIdentity`) | Read/write `work.*`, INSERT `audit.agent_steps`, read `config` | **Implemented (2026-12-11)**, `infra/agent/deploy_agent.py grant`; read back: member of `agent_writer` only. AG-002: its 38 ledger rows are committed by this identity |
| `agent_writer` (addition) | **Hosted agent identity** | + EXECUTE on procedure `work.close_stalled_runs` (ends runs silent for 15 minutes and queues their cases, D-138); nothing else | **Implemented (2026-12-19)**, `make sql-stalled-runs`; first used by version 10 (AG-003h: 5 frozen runs ended, queue items 27–31) |
| `intake_api` | Intake Function identity (`id-func-intake-dev`) | INSERT `work.submissions`, INSERT audit | Implemented (2026-12-03) |
| `intake_api` (addition) | Intake Function identity (`id-func-intake-dev`) | + UPDATE on sequences `work.case_seq_pt1`, `work.case_seq_pt2` (needed for `NEXT VALUE FOR`; D-061). Nothing else in `work` | **Implemented (2026-12-09)**, `make sql-intake`; read back: INSERT audit, UPDATE ×2 sequences, INSERT + SELECT `work.submissions` |
| `intake_api` (addition, B4) | Intake Function identity (`id-func-intake-dev`) | + SELECT on `config.checklist_items` only (the checklist `check_completeness` reads, D-069) | **Implemented (2026-12-09)**, `make sql-intake`; read back: 6 permissions |
| `auditor` | `grp-role-platform` (Entra group in DB; platform.ops is its member) | SELECT on `audit` schema (incl. view `audit.v_case_trail`); **VIEW LEDGER CONTENT** (read the ledger's transaction records, run `sp_verify_database_ledger`; D-077) | SELECT Implemented (2026-12-03); VIEW LEDGER CONTENT Implemented (2026-12-10; checked as platform.ops in C4c: reads `audit.v_case_trail`, verifies the ledger, refused `work.submissions` 229) |
| UNMASK | Nobody | Masked PII stays masked | Implemented (2026-12-03; masking verified in Azure SQL) |

### 5.9 Tools (application-level checks)
| Tool | Check on every call | Status |
|---|---|---|
| `get_case_summary`, `get_finding_evidence` | Caller in case's department group **and** any officer role group | Planned |
| `submit_review` (approve low/medium) | Department group **and** `grp-role-reviewer` or `grp-role-sectionhead` | Planned |
| `submit_review` (approve high) | Department group **and** `grp-role-sectionhead`, reason required | Planned |
| Any denied call | Logged to Application Insights with identity and reason; also a `system` row in the audit ledger when the refusal belongs to a case (A7; D-076, 2026-12-10, reworded from "logged to the audit ledger") | Planned |

## 6. Access tests (evidence for the security pack)
| Test | Expected | Brief link | Status |
|---|---|---|---|
| `reviewer.gw` opens `Applications/air_industrial` (with the B5 case `UC1-PT1-000001` in it) in SharePoint | Denied | A7 at storage level | **Passed (2026-12-09)**, by the admin signed in as `reviewer.gw` |
| `reviewer.gw` opens a PT-1 case in the copilot | Denied, logged | A7 | **Passed in the other direction**: `reviewer.air` asked for the Groundwater case `UC1-PT2-000069` and was refused, logged as `copilot.access_denied` (ACC-001 A7, 2026-12-17 to 18, ledger rows 4697, 4698; also TS-005). `reviewer.gw` on a PT-1 case was not run in the copilot (same code path) |
| `intake.other` opens any case | Denied, logged | A7 variant | Planned |
| `reviewer.air` approves a high-risk PT-1 case | Blocked; routed to `head.air` | BR-1.6 | Planned |
| `head.air` approves high-risk without a reason | Blocked until a reason is given | §3.14 automation bias | Planned |
| `intake.air` edits `Rules` | Denied | BR-1.7, T-14 | Planned |
| `policy.owner` opens a case | Denied | Access matrix | Planned |
| `platform.ops` reads the audit table but not case content | Allowed / denied as designed | Access matrix | Planned |
| Agent identity tries a Dataverse decision write | Denied (no role) | D-017, T-08 | Planned |

## 7. Change history
| Date | Change | By |
|---|---|---|
| 2026-11-27 | Tenant created; admin account (Global Administrator) | Abhishek |
| 2026-11-27 | Persona design: 10 users and 8 groups (D-032); `head.gw`, `intake.other`, `platform.ops`, `applicant.inbox` added beyond the data spec | Abhishek |
| 2026-11-30 | User and group creation in progress; SharePoint permission scheme designed (D-033) | Abhishek |
| 2026-11-30 | Rules and Templates: `grp-role-policy` set to **Contribute** instead of Edit (least privilege: documents only, no library settings or permissions) | Abhishek |
| 2026-11-30 | SharePoint site `Permits`, five libraries, department folders and Rules/Templates permissions configured | Abhishek |
| 2026-11-30 | SharePoint access check passed (`reviewer.gw`) | Abhishek |
| 2026-11-30 | Azure RBAC defined as code (D-037): builder data-plane roles, platform group read-only roles, Foundry project identity, `id-func-tools-dev`, `id-func-intake-dev`; key auth disabled on AI services and Search; SQL Entra-only. Not yet deployed | Abhishek |
| 2026-11-30 | Azure RBAC deployed (`core-20261130-1213`): 20 role assignments and the Entra-only SQL admin verified; key auth off on Foundry, Document Intelligence, Content Safety and Search; storage shared key off. First deploy's 4 Cognitive Services User assignments failed on a wrong role ID, fixed and redeployed. "Azure AI User" now shows as "Foundry User" (same ID) | Claude Code (approved by Abhishek) |
| 2026-11-30 | Foundry Tracing connected to `appi-permits-dev` with **Project managed identity** auth; the portal granted the project identity Monitoring Metrics Publisher on App Insights (to be brought under Bicep) | Abhishek (portal), verified by Claude Code |
| 2026-12-03 | Tracing role brought under Bicep: portal-made Monitoring Metrics Publisher assignment deleted, recreated by `core-20261203-1820` (that deploy otherwise failed on Search; per-app storage roles and admin Search Service Contributor not yet created) | Claude Code (approved by Abhishek) |
| 2026-12-03 | Azure SQL: 4 contained Entra users mapped to `agent_reader`, `intake_api`, `agent_writer`, `auditor` (`infra/sql/identities.sql`); old shared storage account and its 6 roles deleted (A5) | Claude Code (approved by Abhishek) |
| 2026-12-03 | `core-20261203-1834`: per-app storage roles (D-043, no Queue role); Search moved to Central India (D-047) and its role assignments recreated; admin Search Service Contributor added (temporary, D-045) | Claude Code (approved by Abhishek) |
| 2026-12-06 | App registration `app-permits-ingest-dev` created (public client, 0 secrets) with delegated `Sites.Selected`; tenant consent granted (`infra/entra/app-ingest.sh`, D-048). Site grant on `Permits` pending (G3) | Claude Code (approved by Abhishek) |
| 2026-12-06 | Site grant: `app-permits-ingest-dev` → `write` on `Permits` (Graph site permission). `Sites.FullControl.All` consented for the grant only, then removed; verified with a fresh token: `Permits` 200, root site 403. Device-code sign-in blocked by security defaults (AADSTS530035); switched to browser sign-in (D-050) | Claude Code (approved by Abhishek) |
| 2026-12-06 | `reviewer.gw` blocked at first sign-in (AADSTS530035 "blocked by security defaults", 4 attempts, browser): no MFA registered and the sign-in judged unsafe, so registration itself was refused. Resolved by the admin in the Entra admin centre (Identity Protection, risky users); MFA then registered. No access was changed | Abhishek (admin, portal) |
| 2026-12-06 | Access test: `reviewer.gw` reads `Rules`, refused `Applications/air_industrial` (D-033) after the SharePoint uploads; nothing changed | Abhishek (test), Claude Code (record) |
| 2026-12-07 | Data-load handoff Part F: admin **Search Index Data Reader** added by Bicep (`core-20261207-1245`, D-051) before removing the write roles; `indexBuilderAccess = false`; admin **Search Index Data Contributor** and **Search Service Contributor** deleted with `az role assignment delete` (D-045). Role list verified: Search now has 3 readers (tools, Foundry project, admin), no writers. Access probe: query **200**, document write **403** ✅; index-definition PUT **allowed**, because Owner covers index management (D-045's "Owner can't" was wrong; document write is the protection that matters) | Claude Code (deploy), Abhishek (delete, run in their own terminal after the command check failed) |
| 2026-12-08 | A4 index update (D-057): admin **Search Index Data Contributor** and **Search Service Contributor** granted by Bicep (`core-20261208-1133`, `indexBuilderAccess=true` on the command line), used for one `build_indexes` run, then deleted with `az role assignment delete` (D-045). Role list verified: 3 readers (tools, Foundry project, admin), no writers | Claude Code (approved by Abhishek) |
| 2026-12-09 | Azure SQL: `intake_api` may take case numbers (UPDATE on 2 sequences, D-061); `agent_reader` may read `work.v_case_context` (D-052). Both read back from `sys.database_permissions` | Claude Code (approved by Abhishek) |
| 2026-12-09 | Part B B3a: app registration `app-permits-intake-api-dev` (client ID `2b2b24ec-…`), app role `Submission.Submit`, scope `user_impersonation`, assignment required, admin assigned (`infra/entra/app-intake-api.sh`, D-062). Token decoded: version 2, `aud` = bare client ID | Claude Code (approved by Abhishek) |
| 2026-12-09 | Part B B3b: Graph app role `Lists.SelectedOperations.Selected` assigned to `id-func-intake-dev` and `id-func-tools-dev` (`infra/entra/grant-graph-mi.sh`); read back from `appRoleAssignments` | Claude Code (approved by Abhishek) |
| 2026-12-09 | Part B B3c: list grants on `Applications`: intake **write**, tools **read** (`src/sharepoint/grant_list.py`; tools grant brought forward from A6, D-059 update). `Sites.FullControl.All` consented on `app-permits-ingest-dev` for the grant only, then removed (consent back to `Sites.Selected`). Verified by decoding the permission IDs to the two client IDs. Inheritance on `Applications` now broken (site groups copied; no one's access changed) | Claude Code (approved by Abhishek) |
| 2026-12-09 | Part B B4 (D-069): Azure SQL `intake_api` + SELECT on `config.checklist_items` (read back: 6 permissions). `func-intake` Easy Auth on (`core-20261209-1836`), audiences = client ID and `api://` client ID; role `Submission.Submit` also checked in code. Probe: no token 401, fake token 401, admin token 200 | Claude Code (approved by Abhishek) |
| 2026-12-09 | Part B B5 checks, nothing changed: list grant works for intake uploads; folder permissions read back (no person gained access from the B3 grant); Permits Visitors group checked empty (admin); `reviewer.gw` denied `air_industrial` (A7, storage level) | Abhishek (browser checks), Claude Code (API checks, record) |
| 2026-12-09 | Part B B6: `Sites.FullControl.All` consented on `app-permits-ingest-dev` twice for `drop_columns.py` (columns + `_drop` folders; then content-type links), removed each time (consent back to `Sites.Selected`). `_drop` folders read back: department group write, Owners, Visitors (empty) read, intake app write, tools app read. Drop test done as `intake.air` (department member). "Allow management of content types" on `Applications` toggled on and off by the admin | Claude Code (approved by Abhishek), Abhishek (portal) |
| 2026-12-10 | Part C C4b: `GRANT VIEW LEDGER CONTENT TO auditor` in Azure SQL (`make sql-audit`, D-077); no other permission changed. C3 before it changed nothing (AU-001, all attempts rolled back) | Claude Code (approved by Abhishek) |
| 2026-12-10 | Part C C4c checks as `platform.ops` (Azure CLI profile of its own): signed in to Azure SQL through `grp-role-platform`; read two case trails; verified the ledger against the saved digest; `work.submissions` refused (229). First CLI sign-in was blocked (AADSTS530035) from a VPN IP; fine with the VPN off. No access changed | Abhishek (sign-in), Claude Code (checks) |
| 2026-12-10 | Part D D1a: app registration `app-permits-tools-api-dev` (client ID `fab406ab-…`), app role `Tools.Invoke`, scope `user_impersonation`, assignment required, admin assigned (`infra/entra/app-tools-api.sh`, D-054). Token decoded: `aud` = bare client ID, `roles` = [Tools.Invoke] | Claude Code (approved by Abhishek) |
| 2026-12-10 | Part D D1c (`core-20261210-1333`): `func-tools` Easy Auth on with `app-permits-tools-api-dev`; `id-func-tools-dev` Cognitive Services OpenAI User on Foundry (D-055). Read back; probe no token 401, fake token 401 | Claude Code (approved by Abhishek) |
| 2026-12-11 | D-094 rules re-index: admin **Search Index Data Contributor** and **Search Service Contributor** granted by Bicep (`core-20261211-1151`, `indexBuilderAccess=true` on the command line), used for one `build_indexes` run, then deleted with `az role assignment delete` (D-045). Role list verified: 3 readers (tools, Foundry project, admin), no writers | Claude Code (approved by Abhishek) |
| 2026-12-11 | Part D D5 (approved): builder **Foundry Project Manager** on the project and the project identity **AcrPull** on the new registry (`core-20261211-1433`); hosted agent `uc1-agent` created, Foundry made its agent identity; that identity got SQL `agent_writer` and the app role **Tools.Invoke** on `app-permits-tools-api-dev` (`deploy_agent.py grant`; an agent identity can hold an app role), then **Cognitive Services OpenAI User** on Foundry and **Monitoring Metrics Publisher** on Application Insights (`core-20261211-1445`). All read back. The builder keeps Tools.Invoke for laptop runs |
| 2026-12-11 | Part E E4 (approved): `Sites.FullControl.All` consented on `app-permits-ingest-dev` for the grants only; list grants `id-func-tools-dev` → **write** on `Drafts`, **read** on `Templates` (`src/sharepoint/grant_list.py`, before: none on either, after: the tools client ID with that role); window closed (`fullcontrol-off`); read back: app permissions and consent `Sites.Selected` only. The `Drafts` grant broke the library's inheritance (site groups copied) | Claude Code (approved by Abhishek) |
| 2026-12-11 | Part E E5: hosted agent `uc1-agent` version 2 deployed; the agent identity is unchanged (same principal), so its 4 grants carry over; nothing granted or removed | Claude Code (approved by Abhishek) |
| 2026-12-11 | Part E E4: `Drafts/air_industrial` → `grp-dept-air` Edit, `Drafts/groundwater` → `grp-dept-groundwater` Edit (inheritance broken, site groups removed, as `Applications`), by the admin in SharePoint. Check: `reviewer.gw` can't see `Drafts/air_industrial` (A7) **Passed** | Abhishek (portal, test), Claude Code (record) |
| 2026-12-11 | Part F F0: security group `grp-env-permits` created (`infra/entra/group-env.sh`, re-run changed nothing): admin, both intake officers, both reviewers, both section heads; not intake.other, policy.owner, platform.ops, applicant.inbox. Admin given a **Power Automate Premium** trial licence (Microsoft 365 admin center, Purchase services) | Claude Code (group, approved by Abhishek); Abhishek (trial) |
| 2026-12-12 | Part F F2: flow `Case ready` (owner: admin) uses three connections signed in as the **admin**: SQL Server (Entra ID Integrated; reads `work.v_review_queue` as the SQL Entra admin, D-109 trade-off; role `workflow_rw` created in Azure SQL with no members, for a production service account), Microsoft Dataverse (writes `tm_permitcase`), Microsoft Teams (Flow bot chats to reviewer.air and reviewer.gw). No new Entra users, groups or app roles | Abhishek (portal); Claude Code (SQL, approved) |
| 2026-12-13 | Part F F3: flow `Review and approval` (owner: admin) adds a **Microsoft Entra ID** connection signed in as the admin (user sign-in, not a service principal; reads members of `grp-dept-air`, `grp-dept-groundwater`, `grp-role-reviewer`, `grp-role-sectionhead` to find the approver, D-116) and an **Approvals** connection (admin). Approvers answer as themselves in Teams. No new users, groups or roles | Abhishek (portal) |
| 2026-12-13 | Part F F4b: flow `Review and approval` adds an **Office 365 Outlook** connection signed in as the admin: the letter is emailed from the admin's mailbox to `applicant.inbox` (D-111). Reuses the SharePoint (admin; reads `Drafts`, writes `Archive`), Dataverse and SQL Server (admin, Entra sign-in) connections. `Archive` department folders and permissions still Planned. No new users, groups or roles | Abhishek (portal) |
| 2026-12-14 | D-120: `Review and approval` adds a **Word Online (Business)** connection (admin; premium, trial). SharePoint folder `Drafts/_work` (the flow's working copy of the letter being finished): inheritance broken, **site owners only**, so officers can't see other departments' letters there. No new users, groups or roles | Abhishek (portal) |
| 2026-12-14 | `Archive` department folders: inheritance broken; Members and Visitors removed; `grp-dept-air` → `air_industrial`, `grp-dept-groundwater` → `groundwater`, **Read** (officers read archived decisions; only the flow writes). Change from the matrix's "Edit" for Archive | Abhishek (portal) |
| 2026-12-14 | Part G G2 step 1: `app-permits-tools-api-dev` gets app roles `Review.Act`, `Dept.AirIndustrial`, `Dept.Groundwater` (users only; `Tools.Invoke` kept with its ID) and four group assignments (role groups → `Review.Act`, department groups → department roles); script `infra/entra/app-tools-api.sh` (`plan`, `roles`, `assign-groups`; `create` now writes the full role list). Read back: roles enabled, assignments present, admin token unchanged | Claude Code (approved by Abhishek) |
| 2026-12-15 | Part G G4 E1: custom connector **Permits copilot tools** shared with `reviewer.air` and `reviewer.gw`, **Can view** (read on that one connector record, so each can create their own connection; BF-G10). Not Can edit (could change the connector), not a business-unit role. reviewer.air's own connection created; first call ran as reviewer.air |
| 2026-12-14 | Part G G4 E0 (D-122): Copilot Studio User License (trial) assigned to `reviewer.air` and `reviewer.gw` (admin center); both shared on agent `Permits officer copilot` as editors (co-authors), so they can open it and test as themselves; the tools still check `Review.Act` and the department role on every call |
| 2026-12-14 | Part G G3: the admin created the connector's client secret in the portal (30-day expiry, pasted into the connector only); `app-copilot-connector.sh redirect` added the connector's redirect URL as a web redirect. Read back: 1 redirect, 1 secret, `AzureADMyOrg` |
| 2026-12-14 | Part G G2 step 2: app registration `app-permits-copilot-connector-dev` (single tenant, scope `access_as_user`, Azure API Connections authorised) with delegated tools API `user_impersonation` and Graph `User.Read`, tenant-wide consent. `az ad app permission admin-consent` returned without error but created no grant; consent written directly as two `oauth2PermissionGrants` (as `app-ingest.sh` does; script fixed). Read back. No secret yet | Claude Code (approved by Abhishek) |
| 2026-12-14 | Part G G2 step 3: Azure SQL role `copilot_reader` (views + `audit.record_copilot_event`), `id-func-tools-dev` added (`make sql-copilot`, after `make sql-allow-my-ip`); view updated the same day with the review state from the ledger; read back as `id-func-tools-dev` | Claude Code (approved by Abhishek) |
| 2026-12-15 | Part G closed (G7): final copilot access. Officers reviewer.air and reviewer.gw: Copilot Studio User License (trial), editors on the agent (test pane only, D-004), connector shared Can view; roles `Review.Act` and their department role through groups; on-behalf-of through `app-permits-copilot-connector-dev` (one secret, expires about 2027-01-13, R-21). Flows Review and approval and Send to approval run on the admin's connections (D-109). Draft agent deleted. Read back: Dataverse `bots` holds one agent | Claude Code (read back); Abhishek (portal) |
| 2026-12-16 | Phase 4 P2d (D-128): Azure SQL role `agent_reader` to get **SELECT on `work.v_declared_documents`** (file names and declared types per case). Applied and read back (`sys.database_permissions`) | Claude Code (approved) |
| 2026-12-15 | Part G G5 (D-125): Azure SQL role `workflow_rw` granted **EXECUTE on `audit.record_copilot_event`**, for the department guard in "Review and approval" (writes `access_denied`). Applied with `make sql-copilot` after `make sql-allow-my-ip`; read back: workflow_rw has record_decision and record_copilot_event, copilot_reader unchanged. Still no members: in the demo the flow signs in as the admin (D-109) | Claude Code (approved by Abhishek) |
| 2026-12-13 | Part F F4a (D-118): Azure SQL role `workflow_rw` changed: **INSERT on `audit.agent_steps` revoked**, **EXECUTE on `audit.record_decision`** granted (it keeps SELECT on `work.v_review_queue`); read back. Still no members (D-109). Hosted agent version 3 keeps the same identity (`6cfe89ae…`) and grants | Claude Code (approved) |
| 2026-12-19 | D-138 (approved): Azure SQL role `agent_writer` granted **EXECUTE on `work.close_stalled_runs`** (`make sql-stalled-runs`, after `make sql-allow-my-ip`); read back. Nothing else changed | Claude Code (approved by Abhishek) |
| 2026-12-23 | Record brought up to date (no access changed): §5.6 copilot rows and the intake SharePoint row flipped to Implemented (from G7 and B3c); A7 copilot test marked Passed in the other direction (ACC-001: `reviewer.air` on a Groundwater case) | Claude Code |
