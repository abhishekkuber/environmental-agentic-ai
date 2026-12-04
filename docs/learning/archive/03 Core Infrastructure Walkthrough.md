---
tags: [projects/tm-assessment, learning, interview-prep, azure, bicep, infrastructure]
aliases: [Infrastructure walkthrough, Bicep walkthrough, Azure resources explained]
created: 2026-11-30
updated: 2026-11-30
---

# Core Infrastructure Walkthrough

> **Who this is for:** someone new to Azure who must explain every resource in our deployment, every setting in our Bicep, and how we deployed it, at interview depth.
> **What it covers:** `infra/main.bicep`, `infra/modules/functionApp.bicep`, `infra/main.bicepparam`, and the deployment of 2026-11-30 (`core-20261130-1213`).
> **How it's built:** settings are quoted from our Bicep; deployed values were read back from Azure; service facts are checked against Microsoft Learn (§12). Unverified statements are marked.
> **Analogy:** the business park from [[01 Microsoft Stack Concepts Explained]]. Identity and permissions are covered in depth in [[02 Identity and Access Deep Dive]]; this doc points there rather than repeating it.

Related: [[01 Decision Log]] (D-030, D-031, D-035 to D-039, D-042) · [[02 Environment and Setup Log]] (what was deployed, check results) · `infra/README.md` · handoff `docs/handoffs/2026-11-30-core-infra-deploy.md`

**Markers:** **Edge:** detail that sets you apart · **Gotcha:** a common or real mistake · **Check it yourself:** portal path or read-only command · **Q:** interview question, answered in §10.

**Planned change (not yet applied):** handoff `2026-11-30-data-load-and-index` replaces the shared storage account with **one storage account per Function App** and drops the Queue role (proposed D-043). §4.4 and §4.13 describe today's deployment and note the change.

---

## Contents
0. [The one-page summary](#0-the-one-page-summary)
1. [The shape of the system](#1-the-shape-of-the-system)
2. [Bicep crash course, using our code](#2-bicep-crash-course-using-our-code)
3. [Names, tags and regions](#3-names-tags-and-regions)
4. [Every resource, one by one](#4-every-resource-one-by-one)
5. [How we deployed it, step by step](#5-how-we-deployed-it-step-by-step)
6. [What it costs, and why it's cheap](#6-what-it-costs-and-why-its-cheap)
7. [Deferred on purpose, and what production adds](#7-deferred-on-purpose-and-what-production-adds)
8. [Gotchas](#8-gotchas)
9. [Hands-on labs](#9-hands-on-labs)
10. [Interview questions and answers](#10-interview-questions-and-answers)
11. [Glossary](#11-glossary)
12. [Sources](#12-sources)

---

## 0. The one-page summary

1. **One Bicep template describes the whole platform.** It's 18 resources (plus one Azure adds by itself), 20 role assignments and 5 log connections, all in resource group `rg-permits-dev`, all in South India except Document Intelligence (Central India, D-042).
2. **Five layers:**
   - **brains** (Foundry + 3 models)
   - **senses** (Document Intelligence, Content Safety)
   - **memory** (AI Search, Azure SQL)
   - **hands** (2 Function Apps)
   - **security and eyes** (identities, Key Vault, Log Analytics, App Insights)

   Each exists because the brief asks for something specific (§1).
3. **Bicep is declarative:** you describe the end state and Azure works out the steps. Running it twice is safe (idempotent), and **what-if** previews every change before anything happens.
4. **The parameter file holds no tenant data.** Your IDs come from environment variables at deploy time, so the repo can be rebuilt in any tenant (§5.2 of the brief).
5. **Every cost setting leans to zero when idle:**
   - pay-per-token models
   - Free Search and Content Safety
   - SQL free offer that pauses instead of billing
   - Flex Functions that scale to zero
   - a 1 GB/day log cap

   Nothing is "always on" (D-031).
6. **Every security setting leans to identity-only:** keys disabled, SQL Entra-only, storage shared keys off, Key Vault on RBAC, HTTPS and TLS 1.2 everywhere.
7. **The deployment went: region checks → STOP conditions → decision D-042 → template changes → what-if → deploy (partial failure: wrong role ID) → fix → what-if → redeploy → verify from Azure itself.**

---

## 1. The shape of the system

```
 ┌─ BRAINS ─────────── Foundry account aif-permits-dev-…  (AIServices, S0)
 │                       ├─ project proj-permits-dev     (agents, tracing, evaluations)
 │                       └─ deployments chat-small · chat-large · embedding
 ├─ SENSES ─────────── Document Intelligence di-permits-dev-…  (S0, Central India)
 │                      Content Safety       cs-permits-dev-…  (F0)
 ├─ MEMORY ─────────── AI Search srch-permits-dev-…  (Free)   → rules-dev, precedents-dev (next handoff)
 │                      Azure SQL sql-permits-dev-… / sqldb-permits-dev  (serverless, free offer)
 ├─ HANDS ──────────── Function Apps func-tools-… · func-intake-…  (Flex Consumption, Python 3.11)
 │                       each with its own plan, identity, and (soon) storage account
 ├─ SECURITY ───────── managed identities id-func-tools-dev · id-func-intake-dev  + 20 role assignments
 │                      Key Vault kv-permits-dev-…  (RBAC)
 └─ EYES ───────────── Log Analytics log-permits-dev · App Insights appi-permits-dev
                        + 5 diagnostic settings, + "Application Insights Smart Detection" (auto-created)
```

**Why each layer exists (brief):**

| Layer | Brief requirement it serves |
|---|---|
| Brains | §2.5 agent runtime and models; §3.8 supervisor + specialist agents; §3.14 cost via model tiers (D-014) |
| Senses | §3.7 extraction with page references; §2.6 and §3.11 prompt-injection resistance |
| Memory | §2.4 principle 2 grounded answers, §3.9 citations, §3.10 applicant history and separate index per environment; §2.6 audit (append-only ledger, D-015) |
| Hands | §2.5 tools and workflow; §3.8 tool catalogue; separate write/read identities (§2.4 principle 3) |
| Security | §2.6 identity, no secrets; §3.11 access; §5.2 rebuildable without secrets |
| Eyes | §3.12 monitoring, dashboard and alerts; §5.1 item 8 operations pack |

*Analogy:* the consultancy suite (brains), the mailroom clerk and the security guard (senses), the library catalogue and the ledger cabinets (memory), the on-call staff (hands), badges, key cards and the safe (security), the control room (eyes).

---

## 2. Bicep crash course, using our code

### 2.1 What Bicep is

- **Azure Resource Manager (ARM)** is the single front door for every change in Azure: the portal, `az` and Bicep all send requests to it (`https://management.azure.com`). It authenticates you, checks RBAC, and passes the request to each service's resource provider (`Microsoft.Search`, `Microsoft.Sql`, …).
- An **ARM template** is a JSON document describing resources. It's precise but verbose.
- **Bicep** is Microsoft's language that **compiles to an ARM template**. `az bicep build --file infra/main.bicep` produces the JSON. Same engine, much easier to read.
- **Declarative**, not imperative. You write *what should exist* ("a search service named X, Free tier, keys off"), not *the steps* ("create, then set keys off"). ARM compares what you declared with what exists and makes the difference.

*Analogy:* an architect's fit-out order ("this room should contain a walk-in fridge, model S0, labelled 'dev'"), not a list of instructions to the crew.

> **Edge:** "Why Bicep over Terraform?" (D-035) Bicep has **no state file**: Azure itself is the state, so there's nothing to store, lock or corrupt. New Azure resource types and properties work on day one (Bicep reads the same API definitions as ARM). And `what-if` is built in. Terraform's advantage is multi-cloud and a huge provider ecosystem. For an Azure-only solution where an assessor must rebuild from the repo, Bicep removes a moving part. Saying both sides of the trade-off is what scores.

### 2.2 Anatomy of `main.bicep`

**1. Target scope**
```bicep
targetScope = 'resourceGroup'
```
The template deploys *into* one resource group. Other options are `subscription`, `managementGroup`, `tenant`. Resource-group scope means teardown is one `az group delete` (D-031).

**2. Parameters**: the knobs, with **decorators** that document and validate
```bicep
@description('AI Search tier. free now; basic when the semantic ranker is needed (D-031).')
@allowed(['free', 'basic'])
param searchSku string = 'free'
```
- `@allowed` rejects a typo such as `'Free'` or `'standard'` **before** anything is deployed.
- `@description` shows up in tooling and in the portal's deployment view.
- `= 'free'` is the default if the parameter file doesn't set it.

**3. Variables**: computed values, not inputs
```bicep
var suffix = uniqueString(subscription().id, resourceGroup().id, env)
var names = { search: 'srch-${base}-${suffix}', … }
```

**4. Resources**: `resource <symbolic name> '<type>@<API version>' = { … }`
```bicep
resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: names.search
  location: location
  sku: { name: searchSku }
  properties: { disableLocalAuth: true, … }
}
```
- **Symbolic name** (`search`): how *the template* refers to it (`search.id`, `search.name`).
- **Type** (`Microsoft.Search/searchServices`): resource provider + resource type.
- **API version** (`2024-06-01-preview`): which version of the provider's schema you're writing against. Pinning it keeps the template stable when Microsoft adds features. Preview versions expose newer properties but can change.

**5. Child resources** with `parent:`
```bicep
resource project 'Microsoft.CognitiveServices/accounts/projects@2025-04-01-preview' = {
  parent: foundry
  name: names.project
  …
}
```
The project lives *inside* the Foundry account; Bicep builds its full name and ID from the parent.

**6. Dependencies: implicit and explicit**
- **Implicit:** when one resource *mentions* another, Bicep orders them automatically. `commonSettings` uses `search.name`, so the Function Apps are created after Search.
- **Explicit:** `dependsOn: [toolsStorageRoles]` on the tools Function App. Nothing in the app's properties mentions the role assignments, but the app must not start before its identity can reach storage (§4.13).
- **Everything else runs in parallel.** That's why a 50-resource deployment takes minutes, not an hour.

**7. Loops**
```bicep
@batchSize(1)
resource deployments '…/deployments@…' = [for d in modelDeployments: { … }]
```
One resource per item in the array. `@batchSize(1)` makes them run **one at a time**, because Azure rejects concurrent deployment operations on the same Foundry account.

**8. Conditions**
```bicep
resource sqlAllowClient '…/firewallRules@…' = if (!empty(clientIpAddress)) { … }
```
Created only if the parameter has a value. Same pattern for the platform group's roles.

**9. Modules**: a reusable sub-template, here used twice
```bicep
module funcTools 'modules/functionApp.bicep' = {
  name: 'func-tools'
  params: { name: names.funcTools, identityId: idTools.id, … }
}
```
A module is its own nested deployment, visible as a separate entry in the portal's deployment history. UC2's ingestion app will reuse it.

**10. Outputs**: values handed back after deployment
```bicep
output searchEndpoint string = 'https://${search.name}.search.windows.net'
```
We output **names and endpoints only**, never keys. Saved to `infra/outputs-dev.json` for later scripts.

**11. Functions we use**

| Function | What it does | Where |
|---|---|---|
| `uniqueString(...)` | Deterministic 13-character hash of its inputs | Name suffix (§3.1) |
| `guid(...)` | Deterministic GUID (36 characters) from its inputs | Role assignment names (§5.6 of doc 02) |
| `take(s, n)` | First *n* characters | Shorten names to fit length limits |
| `replace(s, a, b)` | Replace text | Strip hyphens for the storage name |
| `union(a, b)` | Merge objects | Add `role` to the tags on each Function App |
| `concat(a, b)` | Join arrays | Common + app-specific app settings |
| `subscription()`, `resourceGroup()`, `tenant()` | Information about the deployment context | IDs, tenant ID for SQL and Key Vault |
| `subscriptionResourceId(type, id)` | Builds a full resource ID | Role definition IDs |
| `environment().suffixes.storage` | Cloud-specific DNS suffix (`core.windows.net` in public Azure) | Storage URL in the module, so it works in sovereign clouds too |
| `json('0.5')` | Turns text into a number | SQL `minCapacity` (Bicep has no decimal literal) |
| `d.?sku ?? modelDeploymentSku` | **Safe access** (`.?`: null if missing) + **coalesce** (`??`: use the right side if null) | Per-model SKU override (added for D-042) |

### 2.3 The parameter file, `main.bicepparam`
```bicep
using './main.bicep'
param adminObjectId = readEnvironmentVariable('ADMIN_OBJECT_ID')
param platformGroupObjectId = readEnvironmentVariable('PLATFORM_GROUP_ID', '')
param modelDeployments = [
  { name: 'chat-small', model: 'gpt-4.1-mini', version: '2025-04-14', capacity: 30, sku: 'GlobalStandard' }
  …
]
```
- `using` binds it to one template, so the compiler checks every value against that template's parameters and decorators.
- `readEnvironmentVariable('X')` reads the shell variable at build time. The second argument is a default (empty means "skip this optional thing").
- **Why:** the file contains **no tenant-specific values**. An assessor sets their own four variables (`source infra/env.sh`) and deploys into their own tenant (§5.2).

> **Edge:** `.bicepparam` files replaced the older JSON parameter files. They're type-checked against the template and can compute values (like reading environment variables). JSON parameter files can't. If asked "how do you keep environment-specific values out of the template?", the answer is **parameters + a per-environment `.bicepparam` + environment variables or Key Vault references for anything sensitive**.

### 2.4 What-if, deployment modes, idempotency

- **What-if** (`az deployment group what-if`) asks ARM to compare the template with reality and list **Create / Modify / Delete / NoChange / Ignore** for every resource, without changing anything.
- **Incremental mode (the default):** Microsoft says ARM "leaves unchanged resources that exist in the resource group but aren't specified in the template". It **never deletes**. Removing something from the template doesn't remove it from Azure.
- **Complete mode:** deletes anything in the resource group not in the template. Microsoft calls it "not recommended" and points to **deployment stacks** instead.
- **Idempotent:** deploying the same template twice gives the same result. Deterministic names (`uniqueString`, `guid`) are what make this true: the second run finds the same names and updates rather than duplicates.

> **Gotcha:** because incremental mode never deletes, tightening permissions or removing a resource needs an **explicit delete step**. That's why the next handoff has stop points to delete the old storage account and the temporary Search roles (D-045). Many people assume "I removed it from Bicep, so it's gone".

> **Edge:** "Properties that aren't included in the template are reset to the default values" (Microsoft). If someone changes a setting in the portal that the template *does* declare, the next deploy silently puts it back. That's **drift correction**, and it's a reason to change things only through the template (CLAUDE.md rule 2).

---

## 3. Names, tags and regions

### 3.1 Names

**Pattern:** `<type>-permits-<env>-<suffix>` (D-035), e.g. `srch-permits-dev-umnsbntb7zmxm`.

| Part | Why |
|---|---|
| `<type>` prefix (`srch`, `kv`, `aif`, `sql`, `func`, `st`, `log`, `appi`, `id`, `di`, `cs`) | Microsoft's Cloud Adoption Framework abbreviations, so anyone reading the portal knows the type at a glance |
| `permits` | The workload |
| `<env>` | dev / test / prod: the same template makes separate environments (§3.10) |
| `<suffix>` | `uniqueString(subscription().id, resourceGroup().id, env)` → `umnsbntb7zmxm` |

**Why a suffix at all:** many names become **public DNS names** (`srch-….search.windows.net`, `kv-….vault.azure.net`, `sql-….database.windows.net`) and must be unique across all of Azure. Microsoft: `uniqueString` "isn't a random string, but rather the result of a hash function… 13 characters long. It isn't globally unique". It's *unlikely* to collide, and it's **deterministic**, so redeploys find the same names.

**Length and character rules force shortening:**

| Resource | Rule (summary) | Ours |
|---|---|---|
| Storage account | 3–24 characters, lowercase letters and digits only, globally unique | `stpermitsdevumnsbntb` (`replace` removes hyphens; `take(suffix, 8)`) |
| Key Vault | 3–24 characters, globally unique | `kv-permits-dev-umnsbn` (`take(suffix, 6)`) |
| Function App | Becomes `<name>.azurewebsites.net` | `func-tools-permits-dev-umnsbn` |
| Foundry / DI / Content Safety | `customSubDomainName` becomes `<name>.cognitiveservices.azure.com`, globally unique | full suffix |

> **Gotcha:** soft-deleted Key Vaults and Cognitive Services accounts **keep their names reserved** until purged. Delete and redeploy with the same name, and the deploy fails with a conflict. Hence the purge commands in `infra/README.md` and the handoff rule "a soft-deleted name conflict needs a purge, so ask first".

### 3.2 Tags

Every resource carries `project: tm-assessment`, `workload: permits`, `env: dev`, `managedBy: bicep`; the Function Apps also get `role: agent-tools` / `intake-api`.

**Why:**
- **Cost analysis** can group by tag.
- `managedBy: bicep` warns anyone in the portal not to hand-edit.
- **Azure Policy** can require tags.

### 3.3 Regions

| Parameter | Value | Used by | Why separate |
|---|---|---|---|
| `location` | `southindia` | Data and compute: SQL, Search, Key Vault, logs | One region for everything (D-030) |
| `aiLocation` | `southindia` | Foundry, Content Safety | Can move if models aren't available (D-039) |
| `docIntelLocation` | `centralindia` | Document Intelligence only | Not offered in South India (D-042) |
| `functionLocation` | `southindia` | Function Apps, identities, storage | Can move if Flex isn't offered (D-036) |

Model *processing* location is a separate question from resource location: chat deployments are **GlobalStandard** (D-042). See §4.7.

> **Edge:** "Residency" has two halves: **where data is stored** (resource region) and **where it's processed** (for models: the deployment type). A resource in South India with a GlobalStandard deployment stores in India but may process elsewhere. Separating these is exactly what the brief's "approved region and residency" question tests (A-08).

---

## 4. Every resource, one by one

Each subsection follows the same order: **in plain words → analogy → brief → our settings (and why) → alternatives we rejected → what goes wrong without it → edge → check it yourself.**

### 4.1 Log Analytics workspace: `log-permits-dev`

- **In plain words:** a database for logs and metrics, queried with **KQL** (Kusto Query Language). Everything else sends its telemetry here.
- **Analogy:** the control room's recorder: every camera feed and logbook ends up on its tapes.
- **Brief:** §3.12 monitoring dashboard and alerts; §5.1 item 8 operations pack; §2.6 audit.

| Setting | Value | Why |
|---|---|---|
| `sku` | `PerGB2018` | The standard pay-per-GB pricing model |
| `retentionInDays` | 30 | Enough for dev investigations; longer costs more |
| `workspaceCapping.dailyQuotaGb` | 1 | **Cost guard:** a runaway logging loop can't burn the credit |

- **What the cap really does:** when reached, Microsoft says it stops "collection of billable log data… for the rest of a 24-hour period". Since 2023 it caps **all** billable data types. Microsoft also says the cap "should not be used as a primary mechanism to filter or reduce data".
- **Alternatives:** no cap (risk of surprise bills); per-table ingestion transformations to drop noisy data (Microsoft's recommended way to *reduce* volume; worth adding when we know what's noisy).

> **Edge:** the daily cap is a trade-off, not a free safety net. If an incident floods the logs, the cap **stops collecting exactly when you need the data most**. In dev that's acceptable; in production you'd size the cap generously, alert *before* it's hit, and reduce volume with transformations instead.

> **Check it yourself:** portal → `log-permits-dev` → **Usage and estimated costs** → **Daily cap**; and **Logs** → run `AzureDiagnostics | take 10`.

### 4.2 Application Insights: `appi-permits-dev`

- **In plain words:** application performance monitoring: requests, dependencies, failures, traces, and (once connected) the Foundry agents' traces. It stores its data **in the Log Analytics workspace** (`WorkspaceResourceId: logs.id`).
- **Analogy:** a dedicated camera on each worker, recording what they did and how long it took.
- **Brief:** §3.12 (trace every agent step), §2.6 audit.

| Setting | Value | Why |
|---|---|---|
| `kind` / `Application_Type` | `web` | Standard type for services and APIs |
| `WorkspaceResourceId` | `log-permits-dev` | **Workspace-based** mode: one place to query app telemetry and service logs together (Microsoft retired the older "classic" mode) |

- **Auto-created extra:** the **"Application Insights Smart Detection"** action group (location `global`). Azure adds it so its built-in anomaly alerts have somewhere to send notifications. It's free, and it isn't in our template.
- **Manual follow-up (open):** connect this resource to the Foundry project (Foundry portal → project → **Tracing**). Bicep can't do that step today.
- **How apps find it:** the Function Apps get `APPLICATIONINSIGHTS_CONNECTION_STRING`. That string identifies *where* to send telemetry, not a password to read data.

> **Edge:** the connection string contains an *instrumentation key*, which lets anyone holding it **send** telemetry (they could pollute your data, though not read it). Application Insights can also be switched to **Entra ID–only ingestion** (local auth disabled), so only identities with the Monitoring Metrics Publisher role can send. We haven't done that yet. It's a hardening step consistent with D-037, and a good "what would you tighten?" answer.

### 4.3 Key Vault: `kv-permits-dev-umnsbn`

- **In plain words:** a managed safe for secrets, keys and certificates, with access logging.
- **Analogy:** the safe in the back office. Ideally it stays empty, because we designed secrets out (D-037).
- **Brief:** §2.5 and §2.6 security baseline.

| Setting | Value | Why |
|---|---|---|
| `sku` | `standard` | Software-protected keys; the premium tier adds HSM-backed keys, not needed |
| `enableRbacAuthorization` | `true` | Use **Azure RBAC** for data access (doc 02 §7.4), not the legacy "access policies" model |
| `enableSoftDelete` | `true` | Deleted vaults and secrets are recoverable. Microsoft: once enabled, soft delete "can't be disabled" (and it's on by default anyway) |
| `softDeleteRetentionInDays` | 7 | The minimum (range 7–90, default 90). **Fixed at creation; can't be changed later** |
| purge protection | off (not set) | In dev, lets us purge and reuse the name after teardown. **On in production**: then nothing can be purged until the retention period ends, even by an admin |
| `publicNetworkAccess` | `Enabled` | Private endpoint in hardening (D-031) |

- **Alternatives:** access policies (older per-vault permission lists, not visible in Azure RBAC and not scope-inheritable; Microsoft recommends RBAC for new vaults); no Key Vault (we'd still need one for the odd unavoidable secret, and the brief's baseline expects one).

> **Edge:** "Why have a Key Vault if you have no secrets?" Because some integrations will need one (third-party API keys, certificates for SAML, signing keys), and the design should have a *safe place* ready, with RBAC and audit logs, rather than letting a secret land in an app setting under deadline pressure. An empty vault is a sign the identity design worked.

> **Check it yourself:** portal → Key Vault → **Access configuration** shows "Azure role-based access control"; **Properties** shows the 7-day retention and purge protection off.

### 4.4 Storage account: `stpermitsdevumnsbntb` (to be replaced; see the planned change)

- **In plain words:** blob/queue/table/file storage. Here it only serves the Function Apps: the Functions **host's state** (leases, timers, diagnostic events) and each app's **deployment package** (containers `deploy-func-tools`, `deploy-func-intake`).
- **Analogy:** the locker room where on-call staff keep their kit and instruction sheets.
- **Brief:** a platform need of Functions (§2.5 tools layer), secured per §2.6.

| Setting | Value | Why |
|---|---|---|
| `kind` / `sku` | `StorageV2` / `Standard_LRS` | General-purpose v2; **locally redundant** (3 copies in one data centre), the cheapest. Fine for rebuildable state |
| `allowSharedKeyAccess` | `false` | **Identity-only:** account keys and key-signed SAS stop working (doc 02 §6) |
| `allowBlobPublicAccess` | `false` | No anonymous blob access, ever |
| `minimumTlsVersion` | `TLS1_2` | Reject old, weak TLS |
| `supportsHttpsTrafficOnly` | `true` | No plain HTTP |

- **Planned change (proposed D-043):** **one storage account per Function App**. Today both identities have Blob Data Owner on this shared account, so either app could overwrite the other's code package. Scoping roles to containers isn't an option, because the host uses its own containers in the same account. We'll also drop the Queue role (unused; doc 02 §7.1).
- **Alternatives:** ZRS/GRS redundancy (more copies, more cost, unnecessary for rebuildable state); keys enabled (simpler Functions setup, rejected under D-037).

> **Edge:** with `allowSharedKeyAccess: false`, a Function App can only start if it's configured for **identity-based host storage** (`AzureWebJobsStorage__accountName` + `__credential=managedidentity` + `__clientId`, §4.13) **and** its identity already has the roles. Many tutorials still use a connection string with a key. Knowing how to run Functions with keys off is a practical differentiator.

### 4.5 Foundry account: `aif-permits-dev-umnsbntb7zmxm`

- **In plain words:** the top-level Azure AI Foundry resource (resource type `Microsoft.CognitiveServices/accounts`, kind **`AIServices`**). It hosts model deployments and Foundry projects, and exposes the inference endpoint `https://aif-….cognitiveservices.azure.com/`.
- **Analogy:** the consultancy building: it houses the advisers (models) and the team offices (projects).
- **Brief:** §2.5 agent runtime and models; §3.8; §3.12 tracing and evaluations.

| Setting | Value | Why |
|---|---|---|
| `kind` | `AIServices` | The Foundry resource kind (multi-service: OpenAI models, other Foundry tools) |
| `sku` | `S0` | Standard, pay-per-use. There's no free tier for model hosting |
| `identity` | `SystemAssigned` | The account itself can authenticate to other services if needed |
| `customSubDomainName` | the resource name | Gives a unique endpoint. **Required for Entra ID (token) authentication** on Cognitive Services resources |
| `allowProjectManagement` | `true` | Enables **Foundry projects** as child resources (the newer project model) |
| `disableLocalAuth` | `true` | Keys rejected; tokens only (doc 02 §6) |
| `publicNetworkAccess` | `Enabled` | Private endpoints later |

- **API version:** `2025-04-01-preview`, because project support (`accounts/projects`) needed a recent version.
- **Alternatives:** the older **hub-based** Foundry projects (built on Azure Machine Learning workspaces, with their own storage and Key Vault dependencies), which are heavier; Azure OpenAI-only resource (kind `OpenAI`), which lacks Foundry projects and agents.

> **Edge:** "Why does `customSubDomainName` matter?" Cognitive Services accounts without a custom subdomain share a regional endpoint and **can't use Entra ID token authentication**. Since we disabled keys, forgetting the subdomain would make the account unusable. It's a small line that's easy to miss.

### 4.6 Foundry project: `proj-permits-dev`

- **In plain words:** a workspace inside the Foundry account for **one solution**: its agents, connections, tracing, evaluations. Projects let several teams share an account but keep work separate.
- **Analogy:** one team's office inside the consultancy building.
- **Brief:** §3.8 (agents), §3.12 (tracing), §2.6 model and prompt management (evaluations).

| Setting | Value | Why |
|---|---|---|
| `parent` | Foundry account | Projects live inside an account |
| `identity` | `SystemAssigned` | The **agent runtime identity** (D-011): when a hosted agent runs, it acts as this identity. Roles: Cognitive Services OpenAI User (Foundry) + Search Index Data Reader (doc 02 §7.3) |
| `displayName`, `description` | "Permits dev" … | Human-readable in the Foundry portal |

> **Edge:** giving the *project* its own identity, separate from the *account*, means the agent's permissions are scoped to what this solution needs. A second project on the same account (e.g. UC2) would get its own identity and its own roles. That's least privilege at the workload level.

### 4.7 Model deployments: `chat-small`, `chat-large`, `embedding`

- **In plain words:** a **deployment** makes one model version callable under a name you choose, with a capacity limit and a processing type. Code calls the *deployment name*, not the model name.
- **Analogy:** a named phone extension to one adviser. Swap the adviser behind "chat-large" and nobody needs a new directory.
- **Brief:** §3.14 cost (two tiers, D-014); §2.6 model management (pinned versions); §2.5 residency.

| Deployment | Model / version | SKU (processing) | Capacity (K tokens/min) | Quota available |
|---|---|---|---|---|
| `chat-small` | `gpt-4.1-mini` 2025-04-14 | GlobalStandard | 30 | 200 |
| `chat-large` | `gpt-5-mini` 2025-08-07 | GlobalStandard | 50 | 500 |
| `embedding` | `text-embedding-3-large` 1 | **Standard** | 50 | 350 |

| Setting | Value | Why |
|---|---|---|
| `sku.name` | per deployment (`d.?sku ?? modelDeploymentSku`) | Chat on GlobalStandard only because South India had no Standard quota (D-042); embedding stays regional |
| `sku.capacity` | 30 / 50 / 50 | A **rate limit** in thousands of tokens per minute, not a charge. Billing is per token used |
| `versionUpgradeOption` | `NoAutoUpgrade` | **Pinned versions:** evaluation scores stay comparable (§2.6) |
| `raiPolicyName` | `Microsoft.DefaultV2` | Microsoft's default content filters stay on |
| `@batchSize(1)` | one at a time | Concurrent deployment operations on one account fail |

**Deployment types (processing location):**

| Type | Where prompts are processed | Our use |
|---|---|---|
| **Standard** | In the resource's region | `embedding` |
| **DataZoneStandard** | Within a Microsoft-defined data zone (e.g. US or EU) | Not used; we couldn't confirm which zone, if any, South India maps to |
| **GlobalStandard** | Anywhere in Microsoft's global capacity; data at rest stays in the resource's region | `chat-small`, `chat-large` (residency exception D-042) |
| **Provisioned** (PTU) | Reserved throughput, billed hourly | Not used: always-on cost (D-031) |

**Why these models:** the region check (§5.1) found no chat model with both a Standard SKU and quota. `gpt-4.1-mini` and `gpt-5-mini` were the only GA chat models with GlobalStandard quota (`o4-mini` was already deprecated). `text-embedding-3-small` had no Standard SKU, while `-large` did.

> **Gotcha:** `NoAutoUpgrade` pins the version, so when that version **retires**, the deployment stops working; it won't silently upgrade. The catalogue shows retirement dates: `gpt-4.1-mini` 2025-04-14 retires **2027-04-14**, `gpt-5-mini` **2027-07-13**. Pinned models need a calendar reminder and a planned re-evaluation.

> **Edge:** **capacity isn't a cost, but it is a limit.** Too low, and the 20-concurrent load test (§3.11 Scale) will hit 429 "too many requests". Too high costs nothing extra but uses quota other deployments might need. And `gpt-5-mini` is a reasoning model, so it spends extra tokens thinking. That's why it got 50, not 30.

> **Check it yourself:** `az cognitiveservices account deployment list -g rg-permits-dev -n aif-permits-dev-umnsbntb7zmxm -o table`; or the Foundry portal → **Models + endpoints**.

### 4.8 Document Intelligence: `di-permits-dev-umnsbntb7zmxm` (Central India)

- **In plain words:** OCR plus layout and field extraction from PDFs and images, returning text, tables, key-value pairs and **bounding regions** (page and position).
- **Analogy:** the mailroom clerk who reads each form and notes exactly where each answer was written.
- **Brief:** §3.7 extraction and completeness targets; citations to evidence location.

| Setting | Value | Why |
|---|---|---|
| `kind` | `FormRecognizer` | The resource kind behind Document Intelligence (its old name) |
| `sku` | `S0` | **F0 reads only the first 2 pages** of a document (Microsoft: "The free tier limits analyze response to only the first two pages in a request"; also 4 MB max and 500 pages/month). Our packs reach 30 pages |
| `location` | `docIntelLocation` = `centralindia` | Not offered in South India; Central India keeps processing in India (D-042) |
| `customSubDomainName`, `disableLocalAuth` | set / `true` | Token auth only |

- **Alternatives:** use the Foundry (AIServices) account for Document Intelligence (rejected in D-038: the tools identity would then need rights on the account that hosts the models, and costs would mix); F0 (2-page limit); Central India for *all* AI services (no model quota there, and no Content Safety).

> **Edge:** a **separate resource per AI service** isn't just tidiness. RBAC scopes are per resource, so separation is what lets the tools identity use Document Intelligence **without** being able to call the language models (doc 02 §7.1). Resource boundaries are permission boundaries.

### 4.9 Content Safety: `cs-permits-dev-umnsbntb7zmxm`

- **In plain words:** text and image moderation plus **Prompt Shields**, which detects prompt-injection attacks in user prompts and in documents.
- **Analogy:** the security guard opening envelopes to look for forged instructions.
- **Brief:** §2.6 content and prompt safety; §3.11 prompt injection (our red-team packs, e.g. P1-028's hidden instruction).

| Setting | Value | Why |
|---|---|---|
| `kind` | `ContentSafety` | |
| `sku` | `contentSafetySku` = `F0` | Free; one per subscription. Enough for dev volumes (D-038) |
| `disableLocalAuth` | `true` | Proven in doc 02 Lab L4: listing the key is refused, a token call returns 200 |

- **Alternatives:** rely only on the model deployments' built-in content filters (they don't analyse *uploaded documents* before we hand them to the agent); S0 (paid; switch only if F0's rate limit throttles the load test, D-038).

### 4.10 Azure AI Search: `srch-permits-dev-umnsbntb7zmxm`

- **In plain words:** a search engine you load your own content into. It does **keyword** (BM25) search, **vector** (meaning) search, **hybrid** (both, merged), and optional **semantic ranking** (a re-ranker). Content lives in **indexes**; ours will be `rules-dev` and `precedents-dev` (next handoff).
- **Analogy:** the library's card catalogue, with a librarian who only hands out cards for rules in force on your date (D-012).
- **Brief:** §2.4 principle 2 (grounded answers), §3.9 (citations), §3.10 (separate index per environment).

| Setting | Value | Why |
|---|---|---|
| `sku` | `free` | D-031. Free tier: **3 indexes, 50 MB storage**, no SLA. Our 120 documents with 3072-dimension vectors are about 1.5 MB |
| `replicaCount` / `partitionCount` | 1 / 1 | The only option on Free |
| `hostingMode` | `default` | |
| `disableLocalAuth` | `true` | Role-based access only (deployed: `authOptions: null`, `disableLocalAuth: true`) |
| `semanticSearch` | `null` on Free | **Correction pending:** our comment says the semantic ranker needs Basic, but Microsoft's tier page says it "runs on the Free tier but not recommended for large workloads". The next handoff tries enabling it |

**Free-tier limitations to know:**
- **No managed identity for outbound calls**, so Search can't call Foundry to embed queries itself (integrated vectorization) with keys off. Runtime query embedding is a design question for the tools handoff (proposed R-10).
- **Microsoft says a free service might be deleted after extended periods of inactivity.** That's a real risk if the project pauses for long; the index can be rebuilt from the repo.
- **No SLA.** Fine for dev.

> **Edge:** "Why is Owner not enough to build an index?" Index *definitions* are managed through Search's data plane. Microsoft lists Owner as unable to "create search objects, load documents, query indexes". You need **Search Service Contributor** to create indexes and **Search Index Data Contributor** to load documents. We found this while planning the next handoff (proposed D-045).

### 4.11 Azure SQL: server `sql-permits-dev-…`, database `sqldb-permits-dev`

- **In plain words:** a managed SQL Server database. The **server** is a logical container (endpoint, admin, firewall); the **database** holds the data.
- **Analogy:** the records room (server: door, guest list, who's in charge) and its ledger cabinets (database).
- **Brief:** §3.10 applicant history via parameterised queries; §2.6 audit (append-only ledger, D-015).

**Server:**

| Setting | Value | Why |
|---|---|---|
| `administrators.administratorType` | `ActiveDirectory` | The server admin is an Entra identity |
| `azureADOnlyAuthentication` | `true` | **No SQL logins or passwords exist.** Entra tokens only |
| `login` / `sid` / `principalType` | your UPN / object ID / `User` | From `env.sh`; no tenant data in the repo |
| `minimalTlsVersion` | `1.2` | |
| `publicNetworkAccess` | `Enabled` | Private endpoint in hardening |

**Database:**

| Setting | Value | Why |
|---|---|---|
| `sku` | `GP_S_Gen5`, capacity 2 | General Purpose, **serverless** (`_S_`), Gen5 hardware, up to 2 vCores |
| `minCapacity` | 0.5 | Smallest size when active |
| `autoPauseDelay` | 60 (minutes) | Pauses after an hour idle; costs nothing while paused (deployed value: 60) |
| `useFreeLimit` | `true` | **Azure SQL free offer:** per database per month, "100,000 vCore seconds, 32 GB of data, and 32 GB of backup storage"; up to 10 free databases per subscription |
| `freeLimitExhaustionBehavior` | `AutoPause` | When the allowance runs out, the database pauses **until next month** rather than billing. The alternative, "continue with charges", can't be switched back |
| `maxSizeBytes` | 34359738368 (32 GB) | The free-offer limit |
| `zoneRedundant` | `false` | Not needed in dev |
| backup redundancy (deployed) | `Local` | Cheapest |

**Firewall rules:**

| Rule | Range | Why | Caveat |
|---|---|---|---|
| `AllowAzureServices` | 0.0.0.0–0.0.0.0 | Lets the Function Apps reach SQL until private endpoints exist | Admits **any** Azure-hosted caller to the *login prompt*, including other customers'. They still need an Entra identity with database rights, but it widens the network surface. Production uses private endpoints |
| `BuilderMachine` | your IP (`CLIENT_IP`) | Load schema and data from your laptop | Created only if `CLIENT_IP` is set; changes if your IP changes (redeploy updates it) |

- **Alternatives:** provisioned (always-on) compute (bills 24/7); SQL logins with passwords (rejected, D-037); Dataverse only (good for case records, D-016, but weaker for the bulk registry and the ledger table).

> **Edge:** "How can a database be free *and* safe from surprise bills?" `useFreeLimit` + `freeLimitExhaustionBehavior: AutoPause`. When the monthly allowance is used up, the database becomes **unavailable until the 1st of next month**, not billable. That's a deliberate trade-off: an outage risk in exchange for zero cost risk. For a demo week, keep an eye on usage so it doesn't pause mid-recording.

### 4.12 Managed identities: `id-func-tools-dev`, `id-func-intake-dev`

- Standalone **user-assigned** identities (`Microsoft.ManagedIdentity/userAssignedIdentities`), created *before* the Function Apps so their roles exist when the apps first start.
- Everything about them is in doc 02 §2.5–2.7 and §7.

### 4.13 Function Apps (the module): `func-tools-…`, `func-intake-…`

- **In plain words:** serverless hosting for small pieces of Python code that run on events (an HTTP call, a timer, a queue message). The **plan** decides how it scales and bills; the **app** holds the code and settings.
- **Analogy:** on-call staff who come in when the bell rings, and a staffing agreement (the plan) saying how many may come and how they're paid.
- **Brief:** §2.5 tools and workflow; §3.8 tool catalogue; D-017 (intake creates cases).

**The plan (`Microsoft.Web/serverfarms`):**

| Setting | Value | Why |
|---|---|---|
| `sku` | `FC1` / `FlexConsumption` | **Flex Consumption**, Microsoft's "recommended serverless hosting plan" (D-036) |
| `reserved` | `true` | Linux |
| one plan per app | `plan-func-tools-…`, `plan-func-intake-…` | Microsoft: "You can only have one app per Flex Consumption plan" |

**The app (`Microsoft.Web/sites`):**

| Setting | Value | Why |
|---|---|---|
| `kind` | `functionapp,linux` | |
| `identity` | `UserAssigned` (its own) | Runs as its own badge (doc 02 §2.7) |
| `httpsOnly` | `true` | |
| `functionAppConfig.runtime` | Python 3.11 | Matches the repo's Python version |
| `scaleAndConcurrency.instanceMemoryMB` | 2048 | Flex offers 512, 2048 or 4096 MB (0.25, 1 or 2 CPU). 2048 suits PDF and JSON handling |
| `scaleAndConcurrency.maximumInstanceCount` | 40 | **Cost guard.** Flex allows up to 1,000 |
| always-ready instances | 0 (default) | **Scale to zero:** no baseline charge |
| `functionAppConfig.deployment.storage` | blob container, `UserAssignedIdentity` auth | Code packages are fetched with the badge, not a key |
| `siteConfig.minTlsVersion` / `ftpsState` | `1.2` / `Disabled` | Close old protocols; nobody uploads code over FTP |
| `AzureWebJobsStorage__accountName` | storage account name | **Identity-based host storage**, no connection string |
| `AzureWebJobsStorage__credential` | `managedidentity` | |
| `AzureWebJobsStorage__clientId` | the app's identity client ID | Which of the app's identities to use |
| `AZURE_CLIENT_ID` | same | Tells `DefaultAzureCredential` in our code which identity to use (doc 02 §3.6) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | from App Insights | Telemetry target (§4.2) |
| common settings | `SEARCH_ENDPOINT`, `SEARCH_RULES_INDEX`, `SQL_SERVER`, `SQL_DATABASE`, `KEY_VAULT_URI`, `ENVIRONMENT`; tools also `DOCINTEL_ENDPOINT`, `CONTENT_SAFETY_ENDPOINT` | **Addresses only**: useless without a permitted identity |

**How Flex bills:** Microsoft: "billed only for the amount of time your function code is executing", charged as GB-seconds (memory × time) and executions, each "minus a free grant" per month. The minimum billable period is 1,000 ms. Always-ready instances add a baseline charge and get no free grant. (The grant amounts are on the pricing page; not re-checked here.)

**Why Flex and not the alternatives (D-036):**

| Option | Why not |
|---|---|
| Linux Consumption (Y1) | Older plan; Microsoft now recommends Flex for new apps (D-036 also records that Linux Consumption is being retired; check the current announcement before quoting a date) |
| Premium (EP) | Always-on minimum instances, so a constant bill (D-031) |
| App Service plan | Always-on; you pay for the VM even when idle |
| Container Apps | Viable (and the fallback for the Foundry hosted agent, D-011), but Functions gives triggers and bindings for free |

> **Gotcha:** the **regional core quota**. Flex instances count against a per-region quota (Microsoft: 250 cores by default; **15 for Free Trial and Students subscriptions**). Our `maximumInstanceCount: 40` × 1 CPU per 2048 MB instance could exceed a trial subscription's quota under load. If the load test stalls at a low instance count, check the subscription type and quota before blaming the code.

> **Check it yourself:** portal → `func-tools-…` → **Settings → Environment variables** (see the `AzureWebJobsStorage__*` and `AZURE_CLIENT_ID` settings: no secrets); **Scale and concurrency** shows 40 instances, 2048 MB.

### 4.14 Role assignments (20)

Covered one by one in doc 02 §7. In the template:
- Each is a `Microsoft.Authorization/roleAssignments` resource.
- Its name is `guid(scope, principal, role)` (deterministic, so idempotent).
- Its role is `subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '<role GUID>')`.
- It always sets `principalType`, which avoids replication-delay errors (doc 02 §5.8).

### 4.15 Diagnostic settings (5)

- **In plain words:** a per-resource setting that sends that resource's **platform logs and metrics** to a destination: our Log Analytics workspace.
- **Analogy:** cabling each room's camera to the control room.
- **Brief:** §3.12, §2.6 audit.

| On | Logs | Metrics |
|---|---|---|
| Foundry, Search, Document Intelligence, Content Safety | `categoryGroup: allLogs` | `AllMetrics` |
| Key Vault | `categoryGroup: audit` (every secret read or change) | `AllMetrics` |

- **Category groups** (`allLogs`, `audit`) instead of listing individual categories means new categories Microsoft adds are included automatically. That's also why what-if shows "Modify" on these: Azure expands the group into individual categories after deployment (§5.5).
- **Not configured** (on purpose for now): SQL auditing, storage logs, Function App logs (those go through Application Insights).

### 4.16 Outputs

17 outputs: names and endpoints of every main resource, the model deployment names, the identity names, and the project's principal ID.
- **No keys or connection strings.** Bicep's linter even warns if an output looks like a secret.
- They're saved to `infra/outputs-dev.json`, which later scripts read (SQL loader, index builder).

---

## 5. How we deployed it, step by step

### 5.1 Pre-deploy checks (all read-only)

| Command | What it told us | Decision it drove |
|---|---|---|
| `az account show` + Graph `organization` | Right tenant (PersonalProject447) and the only subscription | Safe to proceed |
| `az bicep build` | Template compiles | |
| `az cognitiveservices model list -l southindia` | Which models and SKUs South India offers | Chat models lacked Standard quota; `-3-small` lacked Standard |
| `az cognitiveservices usage list -l southindia` | Quota per model and SKU | Standard chat quota **0** → D-042 |
| `az functionapp list-flexconsumption-locations` | Flex available in South India | Keep `functionLocation` |
| `az cognitiveservices account list-skus --kind FormRecognizer -l southindia` | **Empty**: Document Intelligence not offered | `docIntelLocation = centralindia` |
| same for `ContentSafety` | F0/S0 available | Keep |
| `az resource list --resource-type Microsoft.Search/searchServices` | No existing free Search service (one per subscription) | Keep Free |
| `az sql server list` | No SQL servers, so the free offer is unused | Keep free offer |
| `az cognitiveservices account list-deleted` | No soft-deleted accounts, so no name conflicts | |
| Central India checks | Document Intelligence yes; Content Safety no; model quota 0 | Not usable for models |

> **Edge:** the handoff had a **STOP list**: conditions under which the builder must stop and give options instead of improvising. Three were hit (no Standard chat quota, no large model with quota, no Document Intelligence). Stopping turned a silent residency compromise into a **recorded decision** (D-042) with options and trade-offs. That's the governance story an assessor wants to hear.

### 5.2 Template changes from the checks
- `docIntelLocation` parameter (only Document Intelligence moves).
- Per-deployment `sku` (`d.?sku ?? modelDeploymentSku`), so only the chat deployments take the exception.
- New model list in `main.bicepparam`, with the quota evidence in comments.

### 5.3 What-if #1
**50 Create**, nothing else. Everything in South India except Document Intelligence.

### 5.4 Deploy #1: partial failure
`core-20261130-1203`: all resources and 16 of 20 role assignments succeeded; **4 failed** with `RoleDefinitionDoesNotExist`, because the Cognitive Services User role ID in `main.bicep` was wrong.
- **ARM doesn't roll back** what succeeded. Each resource deploys independently.
- `az deployment operation group list` showed exactly which operations failed.

### 5.5 Fix, what-if #2, deploy #2
- Corrected the ID (looked up live: `a97b65f3-24c7-4388-baec-2e87135dc908`).
- What-if: **4 Create** (the missing assignments), 27 Modify, 19 NoChange, 1 Ignore.
- **Reading the 27 Modify correctly:** all were values Azure fills in after creation (`currentCapacity`, endpoints, `defaultProject`), or values what-if can't know in advance (`principalId` of identities created in the same template), or platform defaults (Function App `siteConfig`, Search `networkRuleSet`), or expanded diagnostic categories. None changed a SKU, a location, an auth setting, or deleted anything.
- `core-20261130-1213` **succeeded**.

> **Edge:** "How do you read a what-if with dozens of Modify lines?" Look for changes to **SKU, location, identity, auth settings (`disableLocalAuth`, `allowSharedKeyAccess`), network access, and any Delete**. Treat runtime-populated properties as noise. Being able to triage what-if output quickly is a sign of real hands-on time.

### 5.6 Verify from Azure itself
- **Resources:** 18 plus Smart Detection, with regions as agreed.
- **Models:** 3 deployments, `NoAutoUpgrade`, Succeeded.
- **Access:** 20 role assignments matched to identities (by client ID, doc 02 §2.6).
- **Security settings:** `disableLocalAuth` true on Foundry, Document Intelligence, Content Safety and Search; storage shared key off; SQL Entra-only; Key Vault RBAC.
- **Cost settings:** SQL `useFreeLimit` + `AutoPause`.
- **Apps:** both Function Apps Running on Flex.

**Recorded in:** 02 Setup Log (checks, names, deployment history), 01 (D-039, D-042), 07 §5.7, 04, 05, 00, and the handoff's Result section.

---

## 6. What it costs, and why it's cheap

| Resource | Billing model | Idle cost | Notes |
|---|---|---|---|
| Model deployments | Per token (input + output) | **0** | Capacity is a rate limit, not a charge |
| Foundry account / project | No standing charge (dev use) | ~0 | |
| AI Search | Free tier | **0** | 3 indexes, 50 MB |
| Content Safety | F0 | **0** | One per subscription |
| Document Intelligence | S0, per page analysed | **0** | F0 would be 500 pages/month free but only 2 pages per document |
| Azure SQL | Free offer: 100,000 vCore-seconds + 32 GB per month | **0** | Auto-pauses when idle or out of allowance |
| Function Apps (Flex) | GB-seconds + executions, minus a monthly free grant | **0** (scale to zero) | Always-ready = 0 |
| Log Analytics | Per GB ingested | ~0 | Capped at 1 GB/day |
| Application Insights | Stored in Log Analytics | ~0 | |
| Key Vault | Per 10,000 operations | ~0 | |
| Storage | Per GB + operations | pennies | |
| Managed identities, role assignments, diagnostic settings | Free | 0 | |

> **Edge:** "What's your cost model?" Group the answer as: **fixed** (none: nothing always-on), **per use** (tokens, pages, executions, log GB), and **guards** (log cap, SQL auto-pause, Functions max instances, budget alert). Then name the one thing that could surprise you: model tokens under a load test or an agent loop, which is why the step budget (A-35) and the token-tracking audit columns exist.

---

## 7. Deferred on purpose, and what production adds

| Item | Status | Why deferred / what production does |
|---|---|---|
| **Private endpoints** + VNet integration for Functions | Deferred (D-031) | Cost and complexity in dev. Production: services reachable only from the VNet; Flex supports VNet integration (one reason for choosing it) |
| **API Management** in front of the intake API | Deferred (D-031) | Rate limiting, auth policies, a published API. Production: yes |
| **Container registry** | Deferred (D-035) | Needed when the Foundry hosted agent image is built (D-011) |
| **Alert rules and dashboard** | Deferred (D-035) | Operations pack (§3.12) |
| **Budget as code** | Manual (created before any resource) | Could be Bicep at subscription scope |
| **Key Vault purge protection** | Off in dev | On in production |
| **Zone redundancy, geo-redundant backups** | Off | Production resilience |
| **App Insights Entra-only ingestion** | Not set | Hardening (§4.2) |
| **Separate subscriptions per environment** | One subscription | Production: dev/test/prod isolation, policies at management-group level |
| **CI/CD with workload identity federation** | Not built | GitHub Actions signs in with OIDC, no stored secret (§5.1 item 3) |
| **Azure Policy** (keys off, allowed regions, required tags) | Not assigned | Organisation-wide guardrails |
| **Deployment stacks** | Not used | Lets a template *own* its resources, so removals delete (and deny unmanaged changes) |

---

## 8. Gotchas

| # | Gotcha | Where it bit or could bite us |
|---|---|---|
| 1 | Wrong role GUID → `RoleDefinitionDoesNotExist` | Deploy #1 (§5.4) |
| 2 | Incremental mode never deletes | Storage tightening and temporary roles need explicit deletes (next handoff) |
| 3 | Soft-deleted Key Vault / AI accounts keep names reserved | Teardown and redeploy need purges |
| 4 | Key Vault retention can't be changed after creation | Chose 7 days at creation |
| 5 | Missing `customSubDomainName` → no token auth on Cognitive Services | Set on all three accounts |
| 6 | Functions with keys off need identity-based `AzureWebJobsStorage__*` **and** roles before start | Handled with user-assigned identities + `dependsOn` |
| 7 | Owner can't create search indexes | Needs Search Service Contributor (next handoff) |
| 8 | Free Search can't use a managed identity outbound | Integrated vectorization unavailable with keys off (R-10, proposed) |
| 9 | Pinned models stop working at retirement | Retirement dates 2027-04-14 and 2027-07-13 |
| 10 | Flex regional core quota (15 on trial subscriptions) | Possible load-test limit |
| 11 | SQL free offer exhausted → database paused until next month | Watch usage near the demo |
| 12 | Free Search service may be deleted after long inactivity | Indexes are rebuildable from the repo |
| 13 | What-if "Modify" noise | Triage by SKU, location, auth, deletes (§5.5) |
| 14 | `CLIENT_IP` changes (home vs office) | Redeploy to update the SQL firewall rule |

---

## 9. Hands-on labs

All read-only. Run from the repo root after `az login` and `source infra/env.sh`.

**L1. Compile and inspect the generated ARM JSON**
```bash
az bicep build --file infra/main.bicep --stdout | jq '.resources | length'
```
Bicep becomes ARM JSON. Notice how much longer the JSON is.

**L2. Run a what-if and classify the output**
```bash
az deployment group what-if -g rg-permits-dev --template-file infra/main.bicep --parameters infra/main.bicepparam
```
For each "Modify", decide: real change or noise (§5.5)?

**L3. Look at the deployment history**
Portal → `rg-permits-dev` → **Settings → Deployments**. Open `core-20261130-1203` → **Operation details** to see the 4 failed role assignments; open the nested `func-tools` deployment (the module).

**L4. See the models and their retirement dates**
```bash
az cognitiveservices model list -l southindia \
  --query "[?model.name=='gpt-5-mini' || model.name=='gpt-4.1-mini'].{m:model.name,v:model.version,retires:model.deprecation.inference}" -o table
```

**L5. Read the SQL database's cost settings**
```bash
az sql db show -g rg-permits-dev -s <sql-server> -n sqldb-permits-dev \
  --query "{free:useFreeLimit, whenExhausted:freeLimitExhaustionBehavior, pauseAfterMin:autoPauseDelay, sku:currentSku.name}"
```

**L6. Read a Function App's settings (no secrets should appear)**
```bash
az functionapp config appsettings list -g rg-permits-dev -n <func-tools-…> --query "[].name" -o tsv
```
Notice `AzureWebJobsStorage__accountName/credential/clientId` and no `AzureWebJobsStorage` connection string.

**L7. Check the log cap**
```bash
az monitor log-analytics workspace show -g rg-permits-dev -n log-permits-dev --query "workspaceCapping"
```

---

## 10. Interview questions and answers

**Q1. What is Azure Resource Manager?**
The single control-plane API for Azure. Portal, CLI, PowerShell and templates all go through it. It authenticates, checks RBAC, applies policy, and hands requests to resource providers.

**Q2. What is Bicep, and how does it relate to ARM templates?**
A declarative language that compiles to ARM JSON templates. Same deployment engine, simpler syntax, modules, type checking. No state file: Azure is the state.

**Q3. Bicep or Terraform, and why?**
Bicep for an Azure-only solution: no state to manage, day-one support for new resource types, built-in what-if. Terraform for multi-cloud or where a team already standardises on it.

**Q4. What does what-if do, and how do you read it?**
Compares the template with reality and lists Create/Modify/Delete/NoChange/Ignore without changing anything. Focus on SKU, location, identity, auth and network settings and deletes; treat runtime-populated properties as noise.

**Q5. Incremental vs complete deployment mode?**
Incremental (default) creates and updates but never deletes. Complete deletes anything in the group not in the template; Microsoft discourages it in favour of deployment stacks. Removing something from an incremental template doesn't remove it from Azure.

**Q6. How do you make deployments idempotent?**
Deterministic names (`uniqueString`, `guid` of stable inputs), declarative properties, no "create-only" scripts. Running twice gives the same result. Our redeploy added only the 4 missing role assignments.

**Q7. Why `uniqueString` in names?**
Many names are global DNS names. `uniqueString` gives a deterministic 13-character hash of subscription, resource group and environment: very likely unique, and stable across redeploys. It isn't guaranteed globally unique.

**Q8. How do you keep tenant-specific values out of the repo?**
A `.bicepparam` file using `readEnvironmentVariable`, filled by a git-ignored local script that looks the values up live. Secrets would come from Key Vault references, but we have none.

**Q9. What happens if a deployment fails halfway?**
ARM doesn't roll back successful resources. Inspect `az deployment operation group list`, fix the template, and redeploy. Idempotency means only the missing parts are created.

**Q10. Why did you use `@batchSize(1)` on model deployments?**
Azure rejects concurrent deployment operations on the same Cognitive Services account; batch size 1 serialises them.

**Q11. Why are model versions pinned, and what's the risk?**
`NoAutoUpgrade` keeps evaluation results comparable over time. The risk is that a pinned version stops working at retirement, so retirement dates must be tracked and re-evaluation planned.

**Q12. What does a deployment's capacity mean?**
A rate limit in thousands of tokens per minute, drawn from regional quota. Billing is per token used. Too low gives 429 throttling under load.

**Q13. Standard vs GlobalStandard vs DataZoneStandard vs Provisioned?**
Processing in-region / anywhere globally (data at rest stays in region) / within a data zone / reserved throughput billed hourly. We used Standard for embeddings and GlobalStandard for chat as a recorded residency exception.

**Q14. Why is Document Intelligence in a different region?**
It isn't offered in South India. A dedicated `docIntelLocation` moved only that resource to Central India, keeping processing in India and leaving everything else in place (D-042).

**Q15. Why a separate Document Intelligence resource rather than the Foundry account?**
RBAC is per resource. Separation lets the tools identity use Document Intelligence without any right to call models, and keeps costs and metrics separate.

**Q16. Why Flex Consumption?**
Microsoft's recommended serverless plan: scales to zero, per-use billing, identity-based storage, VNet integration for hardening. Premium and App Service plans have always-on costs.

**Q17. How does a Function App run with storage keys disabled?**
Identity-based host storage (`AzureWebJobsStorage__accountName`, `__credential=managedidentity`, `__clientId`), with Storage Blob Data Owner + Table Data Contributor granted to its identity before it starts.

**Q18. Why one plan per Function App?**
Flex Consumption allows only one app per plan.

**Q19. Why does the SQL database never bill you?**
Free offer (`useFreeLimit`) with `freeLimitExhaustionBehavior: AutoPause`: when the monthly allowance runs out, it pauses until next month instead of charging. Trade-off: possible unavailability.

**Q20. What does `AllowAzureServices` (0.0.0.0) actually allow?**
Connections from any Azure-hosted source, not just our subscription, to reach the login step. Entra-only auth still blocks them without database rights, but production replaces it with private endpoints.

**Q21. Why `customSubDomainName` on AI accounts?**
Entra ID token authentication requires a custom subdomain endpoint. With keys disabled, the account would be unusable without it.

**Q22. What do the diagnostic settings do, and why category groups?**
They send each resource's logs and metrics to Log Analytics. Category groups (`allLogs`, `audit`) include new categories automatically.

**Q23. What's the risk of the Log Analytics daily cap?**
It stops collecting billable data for the rest of the day, possibly during an incident. Use it as a dev cost guard; in production alert before the cap and reduce volume with transformations.

**Q24. Why is Key Vault purge protection off?**
Dev teardown needs to purge and reuse names. In production it's on, so deleted secrets can't be destroyed before the retention period ends.

**Q25. What's on your "production hardening" list?**
Private endpoints and VNet integration, API Management, purge protection, App Insights Entra-only ingestion, Azure Policy (keys off, regions, tags), separate subscriptions per environment, CI/CD with workload identity federation, alerts and dashboards, deployment stacks.

**Q26. Why outputs without secrets?**
Outputs are stored in the deployment history, readable by anyone with read access to the resource group. Only names and endpoints, which are useless without a permitted identity.

**Q27. Your template has 18 resources but what-if said 50 creates. Why?**
Child resources (project, model deployments, database, firewall rules, blob service, containers), 20 role assignments and 5 diagnostic settings are all separate ARM resources.

**Q28. What's the one resource Azure created that you didn't declare?**
The "Application Insights Smart Detection" action group, created automatically with Application Insights for its built-in alerts.

**Q29. Which Free-tier limits could hurt this project?**
Search: 50 MB, 3 indexes, no outbound managed identity, possible deletion after long inactivity. Content Safety F0 rate limit under load. SQL monthly allowance. Flex core quota on trial subscriptions.

**Q30. How would an assessor rebuild your environment?**
Clone the repo, `az login` to their tenant, create the resource group, run `source infra/env.sh`, then `what-if` and `create` with the parameter file, as in `infra/README.md`. Then the data load and index scripts. No secrets needed.

---

## 11. Glossary

| Term | Meaning |
|---|---|
| ARM (Azure Resource Manager) | Azure's control-plane API; every change goes through it |
| ARM template | JSON description of resources; Bicep compiles to it |
| API version | Version of a resource provider's schema a template is written against |
| Bicep | Declarative Azure IaC language |
| `.bicepparam` | Type-checked parameter file bound to one template with `using` |
| Category group | A named set of diagnostic log categories (`allLogs`, `audit`) |
| Child resource | A resource that exists inside another (`parent:`) |
| Complete / incremental mode | Deployment that deletes / doesn't delete unlisted resources |
| Decorator | `@description`, `@allowed`, `@batchSize`: metadata and validation on a declaration |
| Deployment (model) | A named, sized, pinned model version you can call |
| Deployment stack | ARM feature that manages a set of resources as a unit, including deletion |
| Diagnostic setting | Per-resource routing of logs and metrics |
| Flex Consumption | Serverless Functions plan: scale to zero, per-use billing, VNet support |
| GlobalStandard / Standard | Model processing anywhere / in-region |
| HNSW | Approximate nearest-neighbour algorithm used for vector search (next handoff) |
| Idempotent | Same result no matter how many times you run it |
| Implicit / explicit dependency | Ordering inferred from references / declared with `dependsOn` |
| KQL | Kusto Query Language, used in Log Analytics |
| LRS / ZRS / GRS | Storage redundancy: one data centre / zones / another region |
| Module | Reusable Bicep file called from another |
| Resource provider | The service behind a resource type (`Microsoft.Search`) |
| Serverless (SQL) | Compute that scales and pauses automatically, billed per second |
| SKU | Size and pricing tier |
| Soft delete / purge | Recoverable deletion / permanent destruction |
| Symbolic name | How a template refers to a resource (`search.id`) |
| `uniqueString` | Deterministic 13-character hash for names |
| What-if | Dry-run preview of a deployment's changes |

---

## 12. Sources

Microsoft Learn pages used to verify this doc (read 2026-11-30):
- Azure AI Search limits: https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity
- Azure AI Search tiers and features (semantic ranker on Free; no outbound managed identity on Free): https://learn.microsoft.com/en-us/azure/search/search-sku-tier
- Azure AI Search RBAC: https://learn.microsoft.com/en-us/azure/search/search-security-rbac
- Flex Consumption plan: https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan
- Functions identity-based connections: https://learn.microsoft.com/en-us/azure/azure-functions/manage-connections?pivots=functions-auth-identity&tabs=host
- Azure SQL free offer: https://learn.microsoft.com/en-us/azure/azure-sql/database/free-tier
- Document Intelligence limits: https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/service-limits (monthly free pages from the pricing page)
- Deployment modes: https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deployment-modes
- Bicep string functions (`uniqueString`, `guid`): https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/bicep-functions-string
- Key Vault soft delete: https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview
- Log Analytics daily cap: https://learn.microsoft.com/en-us/azure/azure-monitor/logs/daily-cap
- Disable local auth (AI services): https://learn.microsoft.com/en-us/azure/ai-services/disable-local-auth

**From our own deployment (2026-11-30):** model catalogue and quota (South India, Central India), SKU lists, deployed SQL settings (`autoPauseDelay` 60, `Local` backup redundancy), Search auth settings, what-if outputs, deployment operations.

**Stated from general knowledge, not re-verified here:**
- `customSubDomainName` being required for Entra auth
- classic Application Insights retirement
- App Insights Entra-only ingestion
- hub-based vs Foundry projects
- the deployment-type descriptions (other than our use)
- Linux Consumption retirement date
- Flex free-grant amounts
- the Bicep linter's secret-output rule
- concurrency limits on Foundry deployments
