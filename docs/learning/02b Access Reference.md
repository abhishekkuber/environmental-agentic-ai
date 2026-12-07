---
tags: [projects/tm-assessment, learning, azure/identity, reference]
aliases: [Access reference, Who can do what, Granted permissions]
created: 2026-12-04
updated: 2026-12-04
---

# Access Reference

> **TL;DR:** A lookup page. §1 traces each access statement in the brief to the permission that enforces it; §2–4 list every permission granted today, where it was set, and what it lets that identity do, in plain language. Why each role was picked is in [[02 Identity and Access]] §10; the evidence trail is in [[07 Identity and Access Record]].

Prerequisite: [[02 Identity and Access]].

The brief's rule behind all of this: **least privilege**, "every agent, tool and user has only the access it needs, using managed identities" (§2.4 principle 3), plus "role-based and department-based access … no shared keys or secrets in code" (§2.6, §3.11 Access).

---

## 1. From the brief to permissions (UC1)

Each row is one thing the brief says someone or something may, or may not, do. Read it left to right: the statement → who it applies to → which system enforces it, and with what permission → whether it's built. UC2 is left out until we build it.

**Status:** ✅ built and tested · 🟢 built, not tested yet · 🟡 designed, not built ([[07 Identity and Access Record]]) · 🔴 gap: not designed yet

> [!tip] The pattern to notice
> Almost no officer rule is enforced by an Azure role. "Officers see only their department's cases" is enforced by SharePoint, our tools and Dataverse. Azure roles mostly govern **software** ([[02 Identity and Access]] §6).

### People

| #   | The brief says (paraphrased)                                                                                                                                                            | Who                                    | Enforced in → permission                                                                                                                                           | Status                                                                                                    |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------- |
| 1   | Applicants submit a pack and get status and letters; nothing internal (§3.3, FR-1.1)                                                                                                    | `applicant.inbox`                      | SharePoint → no access. Letters by email from the approval flow                                                                                                    | ✅ no site access · 🟡 letters                                                                             |
| 2   | Officers see only their own department's cases (§3.11 Access, §2.6, §3.10 "site permissions by department"; test A7)                                                                    | `grp-dept-air`, `grp-dept-groundwater` | SharePoint → Edit on own `Applications/<dept>` folder only · Tools → department check on the officer's own token · Dataverse → rows owned by the department's team | ✅ SharePoint (`reviewer.gw` denied) · 🟡 tools, Dataverse, test A7                                        |
| 3   | Intake officers triage: verdict, extracted fields and flags in the copilot (§3.3)                                                                                                       | `grp-role-intake` + department         | Tools → case summary only if in the case's department **and** an officer role group · Dataverse → "Permit Officer" role (read)                                     | 🟡                                                                                                        |
| 4   | Reviewers review evidence and the draft, edit and decide (§3.3, FR-1.15)                                                                                                                | `grp-role-reviewer` + department       | Tools → `submit_review` may approve low and medium risk · Dataverse → "Permit Reviewer" role (update review fields)                                                | 🟡                                                                                                        |
| 5   | Higher-risk cases go to a more senior reviewer; section heads approve or return (BR-1.6, §3.3)                                                                                          | `grp-role-sectionhead` + department    | Tools → high risk approved only by a section head, reason required (§3.14 automation bias) · Approval flow → routes by risk tier                                   | 🟡                                                                                                        |
| 6   | No decision without an authorised officer's approval, recorded with identity and time; the agent can't pretend to be the officer (BR-1.3, §2.4 principle 1, §3.11 Human accountability) | Reviewers, section heads               | Dataverse → the agents' identity has **no** write role; only the approval flow writes, after approval · SQL → audit lines can be added, never changed              | ✅ audit append-only · 🟡 Dataverse, flow                                                                  |
| 7   | Policy owners publish and supersede rules without developer help (BR-1.7, §3.3)                                                                                                         | `grp-role-policy`                      | SharePoint → Contribute on `Rules` and `Templates`; everyone else Read                                                                                             | 🟢 (tested that others *can't* edit; not yet that policy owners *can*) · 🟡 re-index on publish (FR-1.18) |
| 8   | The platform owner runs monitoring, access control and cost dashboards (§3.3)                                                                                                           | `grp-role-platform`                    | Azure → Reader, Monitoring Reader, Log Analytics Reader on the resource group · SQL → `auditor`                                                                    | 🟢 monitoring, cost · "access control" = *review* access only; changes go through Bicep (D-049)           |
| 9   | The officer's own identity reaches the tools (§3.10 Entra "officer identity propagates to tools"; §2.4 principle 3)                                                                     | All officers                           | An app registration for the tools API; Copilot Studio passes the officer's token (on-behalf-of)                                                                    | 🟡                                                                                                        |

### Software

| #   | The brief says (paraphrased)                                                                                                                            | Who                                         | Enforced in → permission                                                                                                                      | Status                                                                                                            |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 10  | Every agent and tool has only the access it needs, through managed identities; no shared keys or secrets in code (§2.4 principle 3, §2.6, §3.11 Access) | All software                                | Keys off on every service; one managed identity per component; roles chosen as in [[02 Identity and Access]] §10                              | ✅ Azure refuses to hand out keys                                                                                  |
| 11  | Registry lookups are read-only, parameterised and use a managed identity; agents get read-only views (FR-1.11, §3.9, §3.10 Azure SQL)                   | `id-func-tools-dev`                         | SQL → `agent_reader`: SELECT on the views and config only, personal fields masked                                                             | ✅ (load checks)                                                                                                   |
| 12  | A submission creates one case and an audit entry (FR-1.1, `submit_application`)                                                                         | `id-func-intake-dev`                        | SQL → `intake_api`: insert submissions and audit lines · SharePoint → write to `Permits` only (`Sites.Selected`)                              | 🟢 SQL · 🟡 SharePoint (proposed D-048)                                                                           |
| 13  | The intake agent reads the application documents from SharePoint (§3.8 tool list)                                                                       | Not decided                                 | No identity has SharePoint read for application packs yet                                                                                     | 🔴 (Q-14: leaning towards read for the tools app via `Sites.Selected`; decided in Phase 3)                                                                                                         |
| 14  | The compliance agent cites current rule versions only (§3.8, FR-1.7, A3)                                                                                | `id-func-tools-dev`                         | Search → Index Data Reader; the date filter is inside `search_rules` (D-012)                                                                  | 🟢 role · 🟡 tool · open point: the Foundry project can read the index directly, without the filter (note 02 §11) |
| 15  | Rules are loaded and re-indexed (§3.10 AI Search "read and write", FR-1.18)                                                                             | Admin now; a service identity later         | Search → Index Data Contributor (+ Service Contributor), **temporary** (D-045); removed 2026-12-07, admin read-only (D-051)                                                           | 🟢 · ✅ removed after load                                                                                        |
| 16  | The orchestrator can't call write tools; the drafting agent can't send or issue (§3.8)                                                                  | Foundry project (all agents)                | Each agent's **tool list**, not its identity: the agents share one identity. That identity has no Dataverse, email or Teams permission at all | 🟢 no send permissions · 🟡 tool lists                                                                            |
| 17  | The workflow updates the case, sends letters and archives, only after a recorded approval (§3.8, §3.9 Case management, §3.10 Dataverse, FR-1.17)        | Power Automate connection                   | Dataverse write through the flow's connection; the trigger is the approval event                                                              | 🟡                                                                                                                |
| 18  | An unchangeable audit record of every step and human action (§2.6 Audit, BR-1.5, FR-1.19)                                                               | Foundry project, intake app, platform group | SQL → `agent_writer` and `intake_api` may only INSERT into the audit table; `auditor` may only read it; nobody may UPDATE or DELETE           | ✅ (append-only check)                                                                                             |
| 19  | Personal identifiers masked; little personal data sent to models (§3.11 Personal data, §2.6)                                                            | Everyone                                    | SQL → masked columns; nobody has UNMASK                                                                                                       | ✅ (masking check)                                                                                                 |
| 20  | Red-team tests include cross-department access (§3.12)                                                                                                  | Test users                                  | The "should fail" tests in [[07 Identity and Access Record]] §6                                                                               | 🟡                                                                                                                |

### What the table shows
- **Built:** the software side (rows 10–12, 14, 18, 19) and SharePoint's department split (row 2).
- **Still to build:** what officers may *do* to a case (rows 3–6, 9, 17). It arrives with the tools, Dataverse and Power Automate.
- **Gaps found while writing this:** no identity yet reads application packs from SharePoint (row 13, Q-14, leaning (a)). The platform owner's "access control" (row 8) was settled as read-only (D-049).
- **Points to defend:** the agents are separated by their tool lists, not by separate identities (row 16; architecture §8). The Foundry project's direct index access (row 14).

---

## 2. Set where?

| Set in                                                               | How              | What                                             |
| -------------------------------------------------------------------- | ---------------- | ------------------------------------------------ |
| **Entra admin centre**                                               | By hand          | Users, groups, Global Administrator              |
| **SharePoint site settings**                                         | By hand          | Folder and library permissions                   |
| **Bicep** (`infra/main.bicep`)                                       | Code, redeployed | 20 Azure role assignments, SQL admin, keys off   |
| **T-SQL script** (`infra/sql/identities.sql`, `make sql-identities`) | Code, run once   | 4 database users mapped to our database roles    |
| **Came with the subscription**                                       | Automatic        | Your Owner role                                  |
| Foundry portal                                                       | Nothing now      | The tracing role it once created is now in Bicep |
| Power Platform, Graph                                                | Nothing yet      | See §4                                           |

---

## 3. Who can do what (live)

Azure rows checked with `az role assignment list --all` on 2026-12-04: 20 assignments plus your Owner role, matching the [[07 Identity and Access Record]]. SQL and SharePoint rows are as recorded there (checked 2026-12-03 and 2026-11-30).

### Everyone, and you (admin)

| Who | Permission (scope) | Set in | In plain language, it can… | Brief |
|---|---|---|---|---|
| **Everyone** | Keys off on Foundry, Doc Intelligence, Content Safety, Search, storage; SQL Entra-only; Key Vault uses roles | Bicep | Nobody gets in with a key or password. Only a named identity with a role | §2.6, §3.11 "no secrets in code" |
| **admin** | Global Administrator (tenant) | Entra | Create users and groups, assign licences, change tenant settings | §2.6 Identity |
| admin | Owner (subscription) | Subscription | Create, change, delete any Azure resource, and grant roles; this includes search index *definitions*. **Not** read or write data inside them | — |
| admin | Foundry User (Foundry) | Bicep | Build agents, call models, run evaluations | §3.12 |
| admin | ~~Search Service Contributor~~, ~~Search Index Data Contributor~~ (Search) | Bicep | Created index definitions and loaded documents. **Removed 2026-12-07** (D-045, Part F); come back only for a rebuild (`indexBuilderAccess = true`) | §3.10 Search "read and write" |
| admin | Search Index Data Reader (Search) | Bicep | Query the indexes from the laptop (local tool runs, evaluations); can't change them (D-051) | §3.10 Search |
| admin | Cognitive Services User (Doc Intelligence, Content Safety) | Bicep | Run extraction and safety checks from the laptop | — |
| admin | Key Vault Secrets Officer (Key Vault) | Bicep | Add, read, delete secrets | §2.6 |
| admin | Entra SQL administrator (SQL server) | Bicep | Do anything in the database, incl. creating database users for the apps | — |

### Software identities

| Who                                       | Permission (scope)                                                                           | Set in | In plain language, it can…                                                   | Brief                                  |
| ----------------------------------------- | -------------------------------------------------------------------------------------------- | ------ | ---------------------------------------------------------------------------- | -------------------------------------- |
| **Foundry project** (agents)              | Cognitive Services OpenAI User (Foundry)                                                     | Bicep  | Call `chat-small` / `chat-large`. Can't redeploy or delete them              | §2.4 principle 3                       |
| Foundry project                           | Search Index Data Reader (Search)                                                            | Bicep  | Query the indexes directly (open point, [[02 Identity and Access]] §11)      | §2.4 principle 2                       |
| Foundry project                           | Monitoring Metrics Publisher (App Insights)                                                  | Bicep  | Send agent traces to App Insights                                            | §3.12 Monitoring                       |
| Foundry project                           | SQL role `agent_writer`                                                                      | T-SQL  | Write working tables; **add** audit lines, never change them                 | §3.11 Human accountability             |
| **`id-func-tools-dev`** (tools)           | Search Index Data Reader (Search)                                                            | Bicep  | `search_rules`, `find_precedents` read rules. Can't change them              | §2.4 principle 2, BR-1.7               |
| `id-func-tools-dev`                       | Cognitive Services User (Doc Intelligence, Content Safety)                                   | Bicep  | `extract_document` reads uploads; Prompt Shields screens text                | §2.4 principle 4, §2.5                 |
| `id-func-tools-dev`                       | Key Vault Secrets User (Key Vault)                                                           | Bicep  | Read secrets, not change them (none stored yet)                              | §2.6                                   |
| `id-func-tools-dev`                       | SQL role `agent_reader`                                                                      | T-SQL  | Read the registry views and config; the views leave out email, national ID and phone                  | FR-1.11 "read-only … managed identity" |
| **`id-func-intake-dev`** (intake)         | SQL role `intake_api`                                                                        | T-SQL  | Insert new submissions and audit lines; read nothing else                    | §3.10                                  |
| `id-func-tools-dev`, `id-func-intake-dev` | Storage Blob Data Owner, Storage Table Data Contributor, **each on its own** storage account | Bicep  | Plumbing: load their own code and keep host state. No case data here (D-043) | —                                      |

### People, through groups

| Who | Permission (scope) | Set in | In plain language, it can… | Brief |
|---|---|---|---|---|
| **`grp-role-platform`** | Reader, Monitoring Reader, Log Analytics Reader (resource group) | Bicep | See every resource's settings, metrics, logs and cost. Can't read the index, secrets, files or cases | §3.3 platform owner; §3.12 |
| `grp-role-platform` | SQL role `auditor` | T-SQL | Read the audit tables, not case or registry data | §3.3 |
| **Site members** (officers, policy, platform) | Edit (site); Read (`Rules`, `Templates`) | SharePoint | Open the site; read every rule and template | §3.10 SharePoint |
| **`grp-dept-air`** / **`grp-dept-groundwater`** | Edit on own `Applications/<dept>` folder, inheritance broken | SharePoint | Open and edit their department's application files only. `reviewer.gw` can't open `air_industrial` (tested) | §3.10 "site permissions by department"; §3.11 Access; A7 |
| **`grp-role-policy`** | Contribute (`Rules`, `Templates`) | SharePoint | Add, edit, supersede rule documents. Can't change library settings or permissions | BR-1.7 |
| `applicant.inbox` | Nothing on the site | SharePoint | Receives letters by email only | §3.3 |

**Officers have no Azure role and no database user.** Their access is SharePoint today; tools and Dataverse later.

---

## 4. Not set yet (designed, in [[07 Identity and Access Record]])

| Who | Permission | Set in | It will let them… | Brief |
|---|---|---|---|---|
| admin | Remove both Search roles | `az role assignment delete`, after approval (D-045) | Nobody keeps write access to the rules once the indexes are loaded | BR-1.7 |
| Build scripts (`app-permits-ingest-dev`) | App registration with limited SharePoint access | Script in repo (proposed D-048) | Upload the synthetic files to `Permits` | §3.10 |
| `id-func-intake-dev` | SharePoint write via Graph | Graph grant (proposed D-048) | Upload submitted files to one site | §3.10 |
| Department teams | Dataverse security roles (Officer, Reviewer, Section Head) | Power Platform admin | See and act on their own department's cases; section heads approve high risk | BR-1.3, BR-1.6, §3.11 Access |
| Approval flow connection | Dataverse write | Power Automate | Write the decision **only after** a human approves | FR-1.17, BR-1.3 |
| Officers | OBO token passed to tools | App registration + Copilot Studio | Tools check *that officer's* department and role groups | §3.10 Entra "officer identity propagates to tools"; A7 |

## Related
- Why each role: [[02 Identity and Access]] §10
- Evidence and change history: [[07 Identity and Access Record]]
