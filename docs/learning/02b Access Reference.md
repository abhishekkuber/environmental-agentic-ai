---
tags: [projects/tm-assessment, learning, azure/identity, reference]
aliases: [Access reference, Who can do what, Granted permissions]
created: 2026-12-04
updated: 2026-12-23
---

# Access Reference

> **TL;DR:** A lookup page. §1 traces each access statement in the brief to the permission that enforces it; §2–4 list every permission granted today, where it was set, and what it lets that identity do, in plain language. Why each role was picked is in [[02 Identity and Access]] §10; the evidence trail is in [[07 Identity and Access Record]].

Prerequisite: [[02 Identity and Access]].

The brief's rule behind all of this: **least privilege**, "every agent, tool and user has only the access it needs, using managed identities" (§2.4 principle 3), plus "role-based and department-based access … no shared keys or secrets in code" (§2.6, §3.11 Access).

---

## 1. From the brief to permissions (UC1)

Each row is one thing the brief says someone or something may, or may not, do. Read it left to right: the statement → who it applies to → which system enforces it, and with what permission → whether it's built. UC2 is left out (not built, D-137).

**Status:** ✅ built and tested · 🟢 built, not tested yet · 🟡 designed, not built ([[07 Identity and Access Record]]) · 🔴 gap: not designed yet

> [!tip] The pattern to notice
> Almost no officer rule is enforced by an Azure role. "Officers see only their department's cases" is enforced by SharePoint folders, the tools (reading the officer's own token) and the approval flow's guard. Azure roles are almost all for **software**.

### People

| # | The brief says (paraphrased) | Who | Enforced in → permission | Status |
| --- | --- | --- | --- | --- |
| 1 | Applicants submit a pack and get status and letters; nothing internal (§3.3, FR-1.1) | `applicant.inbox` | SharePoint → no access. Letters by email from the approval flow, after approval | ✅ no site access · ✅ letters received (ACC-001: 2 emails) |
| 2 | Officers see only their own department's cases (§3.11 Access, §2.6, §3.10 "site permissions by department"; test A7) | `grp-dept-air`, `grp-dept-groundwater` | SharePoint → Edit on own `Applications/<dept>` and `Drafts/<dept>` folders only · Tools → the department role in the officer's own token (`Dept.AirIndustrial`, `Dept.Groundwater`, given to the department groups; D-123) · Approval flow → department guard (D-125) | ✅ SharePoint (`reviewer.gw` denied) · ✅ tools (TS-005; ACC-001 A7: `reviewer.air` refused a Groundwater case, logged) · ✅ flow guard (TS-006) |
| 3 | Intake officers triage: verdict, extracted fields and flags in the copilot (§3.3) | `grp-role-intake` + department | Built differently: intake officers drop packs in their department's SharePoint `_drop` folder and read the status there (D-063, D-067). The copilot's tools need `Review.Act`, which only reviewers and section heads hold | 🟡 copilot triage for intake officers not built |
| 4 | Reviewers review evidence and the draft, edit and decide (§3.3, FR-1.15) | `grp-role-reviewer` + department | Tools → copilot routes need `Review.Act` (given to `grp-role-reviewer`, `grp-role-sectionhead`) · the draft is edited in `Drafts` · Teams approval for low and medium risk (D-111) | ✅ (CP-001, ACC-001) |
| 5 | Higher-risk cases go to a more senior reviewer; section heads approve or return (BR-1.6, §3.3) | `grp-role-sectionhead` + department | Approval flow → approver found by tier from Entra groups (role group ∩ department group, D-116); high risk needs a reason (§3.14 automation bias); timeout → escalation, then `escalation_overdue` | ✅ (A6 → `head.air`; WF-001 run 2: no reason → sent back; ACC-001 overdue) |
| 6 | No decision without an authorised officer's approval, recorded with identity and time; the agent can't pretend to be the officer (BR-1.3, §2.4 principle 1, §3.11 Human accountability) | Reviewers, section heads | Dataverse → written only by the flows, after a Teams approval (D-110, D-112); the agent's identity has no Dataverse role at all · SQL → ledger lines can be added, never changed; the flow adds its line through a stored procedure (D-118) | ✅ (WF-001, AU-001) |
| 7 | Policy owners publish and supersede rules without developer help (BR-1.7, §3.3) | `grp-role-policy` | SharePoint → Contribute on `Rules` and `Templates`; everyone else Read | 🟢 (tested that others *can't* edit; not that policy owners *can*) · 🟡 re-index on publish (FR-1.18, Q-15 open) |
| 8 | The platform owner runs monitoring, access control and cost dashboards (§3.3) | `grp-role-platform` | Azure → Reader, Monitoring Reader, Log Analytics Reader on the resource group · SQL → `auditor` · the dashboard from logs (D-135) | ✅ audit trail read as `platform.ops` (AU-002) · 🟢 monitoring and cost · "access control" = *review* access only; changes go through Bicep (D-049) |
| 9 | The officer's own identity reaches the tools (§3.10 Entra "officer identity propagates to tools"; §2.4 principle 3) | Reviewers, section heads | The connector `app-permits-copilot-connector-dev` signs in as the officer and swaps the token on-behalf-of; the tools API reads `Review.Act` and the department role from it (D-122, D-123) | ✅ (TS-003 to TS-005; no token 401, builder's token on a copilot route 403) |

### Software

| # | The brief says (paraphrased) | Who | Enforced in → permission | Status |
| --- | --- | --- | --- | --- |
| 10 | Every agent and tool has only the access it needs, through managed identities; no shared keys or secrets in code (§2.4 principle 3, §2.6, §3.11 Access) | All software | Keys off on every service; one identity per component; roles chosen as in [[02 Identity and Access]] §10. **One stated exception:** the copilot connector's client secret (D-122, expires about 2027-01-13, R-21) | ✅ Azure refuses to hand out keys |
| 11 | Registry lookups are read-only, parameterised and use a managed identity; agents get read-only views (FR-1.11, §3.9, §3.10 Azure SQL) | `id-func-tools-dev` | SQL → `agent_reader` and `copilot_reader`: SELECT on named views and config only, personal fields masked | ✅ (load checks) |
| 12 | A submission creates one case and an audit entry (FR-1.1, `submit_application`) | `id-func-intake-dev` | SQL → `intake_api`: insert submissions and audit lines · SharePoint → write on the `Applications` library only (`Lists.SelectedOperations.Selected`, D-064) | ✅ (B5: files show "created by `id-func-intake-dev`") |
| 13 | The intake agent reads the application documents from SharePoint (§3.8 tool list) | `id-func-tools-dev` | SharePoint → read on `Applications` only (D-058, Q-14 closed) | ✅ (A6) |
| 14 | The compliance agent cites current rule versions only (§3.8, FR-1.7, A3) | `id-func-tools-dev` | Search → Index Data Reader; the date filter is inside `search_rules` (D-012) | ✅ (A3) · open point: the Foundry *project* identity can read the index without the filter; the agent's own identity can't (note 02 §11) |
| 15 | Rules are loaded and re-indexed (§3.10 AI Search "read and write", FR-1.18) | Admin, by hand; a service identity later (Q-15) | Search → Index Data Contributor (+ Service Contributor), **temporary** (D-045); removed 2026-12-07, admin read-only (D-051) | ✅ removed after load · 🟡 re-indexing by a service identity (Q-15 open) |
| 16 | The orchestrator can't call write tools; the drafting agent can't send or issue (§3.8) | Hosted agent `uc1-agent` (all steps) | Each step's **code** calls its own tools; the model never picks a tool. The steps share one agent identity, which has no Dataverse, email or Teams permission at all; `generate_pack` writes drafts only | ✅ no send permission · tool split in code (architecture §8) |
| 17 | The workflow updates the case, sends letters and archives, only after a recorded approval (§3.8, §3.9 Case management, §3.10 Dataverse, FR-1.17) | Power Automate flows | The flows run on the **admin's** connections (a demo trade-off, D-109); the SQL role `workflow_rw` exists for a production service account but has no members | ✅ (WF-001, ACC-001) · trade-off stated |
| 18 | An unchangeable audit record of every step and human action (§2.6 Audit, BR-1.5, FR-1.19) | Agent identity, intake app, tools app, flows, platform group | SQL → `agent_writer` and `intake_api` may only INSERT into the ledger; the tools and flows add lines only through stored procedures; `auditor` may only read it; nobody may UPDATE or DELETE (ledger table, append-only) | ✅ (AU-001: refused even for the admin) |
| 19 | Personal identifiers masked; little personal data sent to models (§3.11 Personal data, §2.6) | Everyone | SQL → masked columns; nobody has UNMASK | ✅ (masking check) |
| 20 | Red-team tests include cross-department access (§3.12) | Test users | The "should fail" tests in [[07 Identity and Access Record]] §6 | ✅ cross-department (TS-005, TS-006, ACC-001 A7, SharePoint) · 🟡 not run: `intake.other`, `policy.owner` opening a case, `intake.air` editing `Rules` (denied by design) |

### What the table shows
- **Built and tested:** almost all of it. Rows 2, 4–6, 9, 12, 13 and 17 were still designs when this page was first written (2026-12-04).
- **Built differently:** intake officers work in SharePoint, not the copilot (row 3).
- **Not built:** re-indexing by a service identity (rows 7, 15; Q-15). Dataverse security roles for officers: by decision, officers don't open Dataverse (D-114, §4).
- **Points to defend:** the steps are separated by their code, not by separate identities (row 16); the flows run as the admin (row 17); the one client secret (row 10); the project identity's direct index access (row 14).

---

## 2. Set where?

| Set in | How | What |
| --- | --- | --- |
| **Entra admin centre** | By hand | Users, groups, Global Administrator; app roles given to groups |
| **Entra scripts** (`infra/entra/*.sh`) | Code, run once | The app registrations (ingest, intake API, tools API, copilot connector); Graph role for the two Function Apps; the environment group |
| **SharePoint** | By hand, plus `src/sharepoint/grant_list.py` | Folder and library permissions; the apps' one-library grants |
| **Bicep** (`infra/main.bicep`) | Code, redeployed | Azure role assignments (20 declared in `main.bicep`, some only when a switch is on), SQL admin, keys off |
| **T-SQL scripts** (`infra/sql/`, `make sql-…`) | Code, run once | Database users for the apps, the agent identity and the platform group, mapped to our roles |
| **Foundry** | At the agent's first deploy | The agent's own identity; its grants by `infra/agent/deploy_agent.py grant` and Bicep's `agentPrincipalId` |
| **Power Platform** | By hand | Environment limited to `grp-env-permits`; flows' connections (the admin's); the connector shared with the officers |
| **Came with the subscription** | Automatic | Your Owner role |

---

## 3. Who can do what (live)

Azure rows were first checked with `az role assignment list --all` on 2026-12-04 and re-read after each later grant ([[07 Identity and Access Record]] §7).

### Everyone, and you (admin)

| Who | Permission (scope) | Set in | In plain language, it can… | Brief |
| --- | --- | --- | --- | --- |
| **Everyone** | Keys off on Foundry, Doc Intelligence, Content Safety, Search; storage keys off; SQL Entra-only | Bicep | Nobody gets in with a key or password. Only a named identity with a role | §2.6, §3.11 "no secrets in code" |
| **admin** | Global Administrator (tenant) | Entra | Create users and groups, assign licences, change tenant settings | §2.6 Identity |
| admin | Owner (subscription) | Subscription | Create, change, delete any Azure resource, and grant roles; this includes search index *definitions*. **Not** read or write data inside them | — |
| admin | Foundry User (Foundry); Foundry Project Manager (project) | Bicep | Build agents and their versions, call models, run evaluations | §3.12 |
| admin | ~~Search Service Contributor~~, ~~Search Index Data Contributor~~ | Bicep | Created index definitions and loaded documents. **Removed 2026-12-07** (D-045); come back only for a rebuild (`indexBuilderAccess = true`) | §3.10 Search "read and write" |
| admin | Search Index Data Reader (Search) | Bicep | Query the indexes from the laptop (local tool runs, evaluations); can't change them (D-051) | §3.10 Search |
| admin | Cognitive Services User (Doc Intelligence, Content Safety) | Bicep | Run extraction and safety checks from the laptop | — |
| admin | Key Vault Secrets Officer (Key Vault) | Bicep | Add, read, delete secrets | §2.6 |
| admin | Entra SQL administrator (SQL server) | Bicep | Do anything in the database, incl. creating database users for the apps. Also what the flows run as (row 17) | — |
| admin | `Tools.Invoke` (tools API) | Entra script | Call the agents' tools from the laptop (smoke tests, local runs). Not the copilot routes: a 403 there | §2.6 |

### Software identities

| Who | Permission (scope) | Set in | In plain language, it can… | Brief |
| --- | --- | --- | --- | --- |
| **Hosted agent identity** (`uc1-agent`) | Cognitive Services OpenAI User (Foundry) | Bicep | Call `chat-small` / `chat-large`. Can't redeploy or delete them | §2.4 principle 3 |
| Hosted agent identity | Monitoring Metrics Publisher (App Insights) | Bicep | Send its traces | §3.12 Monitoring |
| Hosted agent identity | SQL role `agent_writer` | T-SQL | Write working tables; **add** ledger lines, never change them; end stalled runs (`work.close_stalled_runs`, D-138) | §3.11 Human accountability |
| Hosted agent identity | `Tools.Invoke` (tools API) | `deploy_agent.py grant` | Call the agents' 9 tools; not the copilot's 3 | §2.4 principle 3 |
| **Foundry project** (`proj-permits-dev`) | AcrPull (container registry) | Bicep | Pull the agent's image | — |
| Foundry project | Search Index Data Reader (Search); Monitoring Metrics Publisher; Cognitive Services OpenAI User | Bicep | Query the indexes directly (open point, [[02 Identity and Access]] §11); send traces; call models. Left from before we knew the agent has its own identity | — |
| **`id-func-tools-dev`** (tools) | Search Index Data Reader (Search) | Bicep | `search_rules`, `find_precedents` read rules. Can't change them | §2.4 principle 2, BR-1.7 |
| `id-func-tools-dev` | Cognitive Services OpenAI User (Foundry) | Bicep | Embed the query text for search (D-055) | — |
| `id-func-tools-dev` | Cognitive Services User (Doc Intelligence, Content Safety) | Bicep | `extract_document` reads uploads; Prompt Shields screens text | §2.4 principle 4, §2.5 |
| `id-func-tools-dev` | Key Vault Secrets User (Key Vault) | Bicep | Read secrets, not change them (none stored) | §2.6 |
| `id-func-tools-dev` | SQL roles `agent_reader`, `copilot_reader` | T-SQL | Read named views and config; the views leave out email, national ID and phone. Add copilot ledger lines through one procedure | FR-1.11 "read-only … managed identity" |
| `id-func-tools-dev` | SharePoint: read `Applications`, `Templates`; write `Drafts` (one library each) | Graph + `grant_list.py` | Read the packs and the Word templates; save drafts | §3.10 SharePoint |
| **`id-func-intake-dev`** (intake) | SQL role `intake_api` | T-SQL | Insert new submissions and audit lines; read the checklist; nothing else | §3.10 |
| `id-func-intake-dev` | SharePoint: write `Applications` only | Graph + `grant_list.py` | Store submitted packs; move dropped files into the case folder | §3.10 SharePoint |
| `id-func-tools-dev`, `id-func-intake-dev` | Storage Blob Data Owner, Storage Table Data Contributor, **each on its own** storage account | Bicep | Plumbing: load their own code and keep host state. No case data here (D-043) | — |

### People, through groups

| Who | Permission (scope) | Set in | In plain language, it can… | Brief |
| --- | --- | --- | --- | --- |
| **`grp-role-platform`** | Reader, Monitoring Reader, Log Analytics Reader (resource group) | Bicep | See every resource's settings, metrics, logs and cost. Can't read the index, secrets, files or cases | §3.3 platform owner; §3.12 |
| `grp-role-platform` | SQL role `auditor` | T-SQL | Read the audit tables and verify the ledger, not case or registry data | §3.3 |
| **`grp-role-reviewer`**, **`grp-role-sectionhead`** | `Review.Act` (tools API) | Entra | Use the copilot's 3 tools. Intake officers don't hold it | §3.3, §3.10 |
| **`grp-dept-air`** / **`grp-dept-groundwater`** | `Dept.AirIndustrial` / `Dept.Groundwater` (tools API) | Entra | Tell the tools which department's cases this officer may see | §3.11 Access; A7 |
| **Site members** (officers, policy, platform) | Edit (site); Read (`Rules`, `Templates`) | SharePoint | Open the site; read every rule and template | §3.10 SharePoint |
| **`grp-dept-air`** / **`grp-dept-groundwater`** | Edit on own `Applications/<dept>` and `Drafts/<dept>` folders, inheritance broken | SharePoint | Open and edit their department's files only. `reviewer.gw` can't open `air_industrial` (tested) | §3.10 "site permissions by department"; §3.11 Access; A7 |
| **`grp-role-policy`** | Contribute (`Rules`, `Templates`) | SharePoint | Add, edit, supersede rule documents. Can't change library settings or permissions | BR-1.7 |
| **`grp-env-permits`** | Member of the Power Platform environment's security group | Power Platform | Open the environment at all (D-068). Department access is enforced elsewhere | §2.6 |
| `applicant.inbox` | Nothing on the site | SharePoint | Receives letters by email only | §3.3 |

**Officers have no Azure role and no database user.** Their access is SharePoint folders, two app roles on the tools API, and Teams approvals.

---

## 4. Designed, not built

| Who | Permission | Why not built | Brief |
| --- | --- | --- | --- |
| Department teams | Dataverse security roles (Officer, Reviewer, Section Head), rows owned by the department's team | Officers don't open Dataverse in the demo; they see cases in Teams and the copilot (D-114). Kept as the production design ([[07 Identity and Access Record]] §5.4) | BR-1.3, BR-1.6, §3.11 Access |
| Flows | A service account with SQL `workflow_rw`, instead of the admin's connections | Demo trade-off (D-109); the role exists with no members | §2.4 principle 3 |
| Re-indexing | A service identity with Search write and `Sites.Selected` read | Q-15 open; the admin rebuilds by hand (§10.3 of note 02) | FR-1.18 |
| `Applications` | Sensitivity label "Confidential" (Purview) | Not done; in the security pack's open items | §2.6 |

## Related
- Why each role: [[02 Identity and Access]] §10
- Evidence and change history: [[07 Identity and Access Record]]
