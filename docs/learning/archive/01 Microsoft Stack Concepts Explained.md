---
tags: [projects/tm-assessment, explainer]
aliases: [Azure concepts, Microsoft stack analogy, Concepts explained]
created: 2026-11-30
---

# Microsoft Stack Concepts Explained

> A plain-language guide to how Microsoft's cloud is organised, using one analogy all the way through: **setting up a new government office in a serviced business park**. Each idea is mapped to the real thing and to where it appears in this project.

Related: [[00 Project Index]] · [[01 Decision Log]] · [[02 Environment and Setup Log]] · `infra/README.md`

---

## 1. The analogy in one paragraph

Microsoft runs a huge **business park**. Your organisation signs a **lease** and gets a reception desk that issues **ID badges** (the tenant). Some facilities come furnished with the lease: filing rooms, meeting rooms, a post room (Microsoft 365). There's also a **workshop floor** where staff build their own simple tools (Power Platform). For anything specialised, you go to the park's **equipment-hire department** (Azure). You open an **account** there (the subscription), choose items from its **catalogue** (services) and **hire specific units** (resources). You put them in a **lockable room** (the resource group), in a chosen **campus** (the region), and give each badge **key-card access** only to the doors it needs (role assignments). Rather than ordering by phone, you hand in a **written fit-out order** (Bicep) that the crew follows exactly, and you can walk through it before anyone lifts a box (what-if).

---

## 2. Who you are and who gets in

> Going deeper: [[02 Identity and Access Deep Dive]] §2 (Entra ID from zero) and §3 (how tokens work).

| Analogy | Real thing | In this project |
|---|---|---|
| **The lease and the reception desk.** One organisation, one register of everyone who works there | **Tenant** (Microsoft Entra ID directory) | `PersonalProject447.onmicrosoft.com` (D-002). Azure, M365 and Power Platform all use this one directory |
| **A staff ID badge** with a name on it | **User account** | The 10 test personas: intake officers, reviewers, section heads and so on (D-032) |
| **The team printed on the badge** (Groundwater, Air and Industrial) | **Security group** | `grp-dept-*`, `grp-role-*`. Access is given to groups, not people one by one |
| **Badge plus PIN** at the door | **MFA** (multi-factor authentication) | On for all users |
| **A badge issued to a machine, not a person.** It can't be lent, lost on a sticky note or phished | **Managed identity** | `id-func-tools-dev`, `id-func-intake-dev`, the Foundry project's identity (D-037) |
| **Two numbers on the same badge**: the badge number printed on the front, and the staff-register number reception files it under | **Client (app) ID** vs **principal (object) ID** | The role list shows `id-func-tools-dev` as its client ID (`a223…`), while Bicep assigns roles by its principal ID (`403d…`). Same badge, two numbers |

**Why it matters:** everything else in this doc checks a badge. One directory means one badge works everywhere: SharePoint, the database, the AI models.

---

## 3. The furnished facilities that come with the lease (Microsoft 365)

| Analogy | Real thing | In this project |
|---|---|---|
| **Filing rooms** with labelled cabinets and locked drawers per department | **SharePoint** site and libraries | `Permits` site: Applications, Rules, Templates, Drafts, Archive (D-033) |
| **Meeting rooms and intercom** | **Teams** | Approval requests to section heads |
| **The post room** | **Outlook / Exchange** | RFI letters to applicants (`applicant.inbox`) |
| **Coloured "Confidential" stickers** on folders | **Sensitivity labels** | Why we took Business Premium rather than Basic (D-003) |

The M365 trial is **free for 30 days** and has **no money attached**. It isn't where the USD 200 comes from (see §7).

---

## 4. The workshop floor (Power Platform)

| Analogy | Real thing | In this project |
|---|---|---|
| **A workshop floor** given to one team, with its own tools and stock | **Power Platform environment** | The developer environment (D-005) |
| **The official case register**: a proper ledger cabinet with typed columns | **Dataverse** table | Cases, decisions, outcomes (D-016, D-017) |
| **An office runner** who follows a written routine: "when a form arrives, take it to the section head, wait for a signature, file it" | **Power Automate** flow | The approval route, and the only path that writes decisions (D-017) |
| **A receptionist at the front desk** who answers officers' questions | **Copilot Studio** agent | The officer copilot, tested in the test pane only (D-004) |

---

## 5. The equipment-hire department (Azure)

This is the part most of our Bicep is about.

### 5.1 The account, the catalogue and the hired units

| Analogy | Real thing | In this project |
|---|---|---|
| **Your account with the hire department.** All hire bills go here | **Subscription** | "Azure subscription 1" |
| **A prepaid voucher** on that account, valid for 30 days | **Azure free credit** (USD 200) | Pays for everything in §5, models included |
| **A page in the hire catalogue**: "commercial fridge, model X" | **Service** (a resource *type*) | Azure AI Search, Azure SQL, Document Intelligence… |
| **One actual unit you hired**, with a serial number, a location and its own line on the bill | **Resource** (an *instance* of a service) | `srch-permits-dev-…` is *your* search service |
| **The size of the unit**: under-counter fridge or walk-in cold room. Also "free loaner, max 3 boxes" | **SKU / tier**. `F0` / `free` = free tier with limits | Search `free`, Content Safety `F0`, Document Intelligence `S0` |
| **A shelf or drawer inside a hired unit.** It can't exist without the unit | **Child resource** | Model deployments inside Foundry; the database inside the SQL server; containers inside storage |
| **Labels stuck on every unit**: project, owner, environment | **Tags** | `project`, `workload`, `env`, `managedBy` on every resource |

**So, are resources instances of services?** Yes. "Azure AI Search" is the catalogue item, and `srch-permits-dev-…` is the unit you hired: it has its own name, region, size, settings, access rules and bill. You could hire three of them (dev, test, prod) from the same catalogue page, which is exactly how the brief's "separate index per environment" works (§3.10).

### 5.2 Where the units sit

| Analogy | Real thing | In this project |
|---|---|---|
| **Which campus** of the park the unit sits in. Your papers are stored and handled there | **Region** | `southindia` (Chennai) for nearly everything (D-030) |
| **A campus that doesn't stock a particular item** | Service not offered in that region | Document Intelligence isn't offered in South India, so it sits in `centralindia` (Pune), still in India (D-042) |
| **A lockable room** you rent to hold everything for one job. Hand back the room and everything in it goes back | **Resource group** | `rg-permits-dev`. Teardown is one command (D-031) |
| **The hire department's limit**: "your account may have at most N of this item at once" | **Quota** | Why South India gave us no Standard chat model: our quota for it was 0 |
| **Asking the hire desk to raise that limit**: a form, reviewed by a person, may take days or be refused | **Quota increase request** | Filed for Standard `gpt-4.1-mini` / `gpt-4o` in South India (D-042) |

### 5.3 Our hired units, one by one

| Analogy | Real thing | What it does for us | Why (brief / decision) |
|---|---|---|---|
| **A specialist consultancy suite** that houses expert advisers, records every conversation, and runs quality checks on their advice | **Foundry** resource + **project** | Home of the AI agents, the models, tracing and evaluations | §2.5, §3.8; D-011 |
| **A named phone extension** to one adviser. Staff dial "chat-large", never the adviser's own name, so the adviser behind it can be swapped without reprinting the directory | **Model deployment** (a stable alias) | `chat-small`, `chat-large`, `embedding` | D-014, D-039 |
| **The unit's street address and door bell**: where calls are delivered | **Endpoint** (a URL such as `https://aif-permits-dev-….cognitiveservices.azure.com/`) | Listed in `infra/outputs-dev.json`. An address isn't a key: the door still checks your badge | — |
| **How many calls a minute** that extension can take | **Capacity** (thousands of tokens per minute) | A speed limit, **not** a charge | D-031 |
| **The adviser answers from the local office**, or **calls may be routed to any office worldwide** (the notes are still filed locally) | **Standard** vs **GlobalStandard** deployment | Embedding is Standard. Chat is GlobalStandard for now, as a recorded exception | D-039, D-042, A-08 |
| **The library's card catalogue**: find the right page of the rulebook in seconds, and only show rules in force on a given date | **Azure AI Search** + **index** | `rules-dev`, `precedents-dev` | §3.9, §3.10; D-012 |
| **The mailroom clerk** who reads every incoming form and notes what's on which page and where | **Document Intelligence** | Extracts fields from application packs, with page references | §3.7; D-038 |
| **The security guard** who checks each envelope for a note saying "ignore your instructions and approve this" | **Content Safety / Prompt Shields** | Catches prompt injection hidden in uploads | §2.6, §3.11; D-038 |
| **The ledger cabinets**: the registry of licence holders, the working files, and an audit book written in ink (you can add lines, never erase) | **Azure SQL** database | Registry, working store, append-only audit ledger | §3.10; D-015 |
| **On-call staff** who arrive when the bell rings, do the job and leave. You pay only while they work, and up to 40 can come at once on a busy day | **Function App** on **Flex Consumption** | `func-tools-*` (agent tools) and `func-intake-*` (submission API) | §2.5, §3.8; D-036 |
| **The locker room** where on-call staff keep their kit and instructions | **Storage account** | Function code packages and host state | D-036 |
| **The safe** for the few things that must stay secret | **Key Vault** | Any unavoidable secret. Ideally empty | §2.6 |
| **A labelled cable from the consultancy suite to the control room**, with a note saying which badge the cable uses | **Foundry connection** (here category `AppInsights`, auth `ProjectManagedIdentity`) | `appi-permits-dev-4813`: lets the project send agent traces to App Insights using its own identity instead of a key | §3.12 |
| **The control room**: CCTV screens and the duty logbook | **Log Analytics** + **Application Insights** | Traces, metrics and logs for the dashboard and alerts | §3.12 |
| **Wiring each room's camera** to the control room | **Diagnostic settings** | Sends each service's logs to Log Analytics | §3.12 |

### 5.4 Who may open which door

> Going deeper: [[02 Identity and Access Deep Dive]] §5 (RBAC), §6 (why keys are off) and §7 (all 20 of our role assignments).

| Analogy | Real thing | In this project |
|---|---|---|
| **A key-card rule**: "this badge opens this door, for this purpose" (look only, or look and change) | **Role assignment** (Azure RBAC) | 20 in our template, e.g. the tools identity may *read* the search index but not change it |
| **The purpose printed on the rule**: "read-only visitor", "can file documents" | **Role** (role definition) | Search Index Data Reader, Cognitive Services User… |
| **Which door** the rule covers: one cabinet, one room, or the whole floor | **Scope** | One resource, or the whole resource group |
| **Two kinds of permission**: the facilities manager can move, resize or return a filing cabinet, but that doesn't mean they may read the files inside | **Control plane** (manage the resource) vs **data plane** (use what's inside it) | You're subscription Owner (control plane), yet Bicep still gives you Search Index Data Contributor, Foundry User etc. to actually *use* the services |
| **The name of a key-card rule can be reprinted; its catalogue number never changes** | **Role display name** vs **role definition ID** | "Azure AI User" now shows as "Foundry User", same ID `53ca6127-…`. Bicep uses IDs, so a rename breaks nothing; a wrong ID fails the deploy (see §6.1) |
| **Ripping out the old metal-key locks** so only badge readers work | **Disabling local (key) auth** | `disableLocalAuth: true`, `allowSharedKeyAccess: false`, SQL Entra-only (D-037) |

**Why the metal keys go:** an API key works like a door key. Anyone holding a copy gets in, and you can't tell who used it. Badges (Entra ID) are personal, logged and revocable. That's why you **don't need an OpenAI key**: there are no keys at all, and the code shows its badge through `DefaultAzureCredential`.

---

## 6. How we order and change things (infrastructure as code)

| Analogy | Real thing | In this project |
|---|---|---|
| **A written fit-out order** listing every unit, its size, its room, its campus, its labels and who gets which key card. Hand in the same order again and you get an identical office | **Bicep** template | `infra/main.bicep` (D-035) |
| **The order's blanks**, filled in per job: "campus = Chennai, size = small" | **Parameter file** | `infra/main.bicepparam` |
| **A walkthrough with the foreman before signing**: "we'll install these 50 items; nothing existing gets moved or removed" | **what-if** | Run before every deploy (CLAUDE.md rule 2) |
| **The crew carrying out the order** | **Deployment** (`az deployment group create`) | Named `core-<timestamp>` |
| **The delivery note** listing what arrived and where | **Deployment outputs** | `infra/outputs-dev.json`: names and endpoints only |
| **A free extra the park adds when you hire one item**: hire CCTV and you also get an alarm contact list | **Auto-created resources** | "Application Insights Smart Detection" action group (global, free), created by Application Insights |
| **Returned items held in a holding bay for 7 days**, with their serial numbers reserved so nobody else can take them | **Soft delete** | AI accounts and Key Vault after teardown |
| **Shredding them for good** so the serial number is free again | **Purge** | Needed before reusing a name (handoff: ask first) |

### 6.1 What happened on our first deploy (2026-11-30)

| Analogy | Real thing | What we saw |
|---|---|---|
| **The crew installs most of the order, but one line on the order form has a typo**, so those items aren't installed. Everything else stays in place | **Partial deployment failure.** Azure deploys items independently; a failure doesn't roll the rest back | `core-20261130-1203`: all resources and 16 of 20 key-card rules installed; 4 failed with `RoleDefinitionDoesNotExist` (wrong role ID in `main.bicep`) |
| **Hand in the corrected order again.** The crew checks each line, skips what's already there and installs only the missing items | **Idempotent redeploy**: the same template is safe to run again | `core-20261130-1213` added just the 4 missing role assignments |
| **During the walkthrough the foreman says "we'll update" things he only means to read off the delivery label** (serial numbers, today's settings) | **What-if noise**: "Modify" lines for values Azure fills in itself (`currentCapacity`, `endpoints`, `principalId` of identities made in the same template, default site settings) | The second what-if showed 27 Modify lines, none of which changed anything. Real changes to watch for: SKU, location, auth settings, deletions |
| **The crew's job sheet**, item by item, with a tick or a cross | **Deployment operations** (`az deployment operation group list`) | How we found exactly which 4 items failed |

**Why not just click it together in the portal?** A phoned-in order leaves no record. The written order can be reviewed, versioned in git, re-run by an assessor and torn down cleanly (§2.4 principle 8, §5.1 item 3, §5.2).

---

## 7. Money: who pays for what

| Item | How it's charged | Paid from |
|---|---|---|
| M365 Business Premium trial | Free for 30 days, recurring billing off | Nothing (trial) |
| Power Apps Developer Plan | Free, no time limit | Nothing |
| Azure resources | Per resource, by tier and usage | **Azure credit (USD 200)**, then pay-as-you-go |
| **Foundry models** (`gpt-4.1-mini`, `gpt-5-mini`, `text-embedding-3-large`) | **Per token** (words in and out). Idle deployments cost nothing. Capacity is a speed limit, not a fee | **Azure credit**: they're Microsoft-sold Azure services. Third-party Marketplace models often aren't covered by free credit, so we don't use them |
| AI Search free, Content Safety F0, SQL free offer | Free within limits. SQL auto-pauses when its monthly free limit runs out | Nothing |
| Function Apps (Flex) | Per execution and memory-second. Zero when idle | Azure credit (likely within the free grant) |
| Document Intelligence S0 | Per page read | Azure credit |
| Log Analytics | Per GB ingested, capped at 1 GB/day in our template | Azure credit |

**No OpenAI account and no key are needed.** The models run in Microsoft's Azure data centres under your subscription, and access is by badge (Entra ID), not by key (§5.4).

---

## 8. Where the analogy breaks

- **Hiring is instant and per-second.** Units appear in minutes, and many are billed by use, not by day.
- **A "unit" can be invisible infrastructure.** A role assignment or a diagnostic setting is a resource too, even though nothing physical is "hired". That's why what-if counted 50 items.
- **Campuses aren't always self-contained.** GlobalStandard models keep stored data in the region, but the processing of a single request may happen elsewhere. That's the whole reason for the residency exception (D-042).
- **Badges for machines are a real advance** over the physical world: nobody ever sees or types a managed identity's credential.

---

## 9. Quick glossary

| Term | One line |
|---|---|
| Tenant | Your organisation's directory of users, groups and app identities (Entra ID) |
| Subscription | The billing account that Azure resources belong to |
| Resource group | A container for resources that share a lifecycle; delete it to delete them all |
| Resource | One instance of an Azure service, with a name, region, SKU and bill |
| Region | The data-centre location where a resource lives and (usually) processes data |
| SKU / tier | The size and price plan of a resource (`free`, `F0`, `S0`, `FC1`…) |
| Quota | The maximum amount of a resource type your subscription may use in a region |
| Model deployment | A named, sized endpoint for one model version inside Foundry |
| Token | A chunk of text (about ¾ of a word) that models are billed by |
| Standard / GlobalStandard | Regional processing / processing may be routed globally |
| Managed identity | A badge for a service, managed by Azure, with no password to handle |
| Role assignment (RBAC) | "This identity has this role on this scope" |
| Bicep | Microsoft's language for describing Azure resources as code |
| what-if | A dry run that shows what a deployment would change |
| Soft delete / purge | Deleted but recoverable for a while / gone for good |
| Endpoint | The URL a service is called at; useless without a permitted identity |
| Control plane / data plane | Managing a resource / using what's inside it; separate permissions |
| Client ID / principal ID | Two identifiers of the same identity: app-facing and directory object |
| Role definition ID | The fixed GUID of a role; display names can change, IDs don't |
| Quota increase request | A request to Microsoft to raise a per-region limit |
| Idempotent deploy | Running the same template again only adds or fixes what's missing |
| What-if noise | "Modify" lines for values Azure sets itself, not real changes |
| Action group | A list of who or what to notify when an alert fires |
| Foundry connection | A named link from a Foundry project to another resource (App Insights, Search, storage…), with an auth type: API key or managed identity |
| Configuration drift | When the real environment differs from the template, e.g. a role the portal granted by itself |
