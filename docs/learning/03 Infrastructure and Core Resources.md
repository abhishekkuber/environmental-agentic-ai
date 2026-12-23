---
tags: [projects/tm-assessment, learning, azure/infrastructure]
aliases: [Infrastructure, Bicep, Core resources, IaC]
created: 2026-11-30
updated: 2026-12-23
---

# Infrastructure and Core Resources

> **TL;DR:** One Bicep file describes every Azure resource we rent, how big it is, where it sits and who may use it. Azure builds whatever the file describes. Running it again is safe, and `what-if` shows the changes first. Everything is tuned to cost nothing when idle and to work without keys.

Prerequisites: [[01 Microsoft Cloud Basics]], [[02 Identity and Access]].

---

## 1. What Bicep is and why we use it

**What it is:** Bicep is Microsoft's language for **infrastructure as code**. Instead of clicking resources together in the Azure portal, you write down the end result you want ("a search service called X, free tier, keys off"). Azure Resource Manager (**ARM**), Azure's deployment engine, works out the steps.

**Why we use it**
- **The brief requires it:** an assessor must be able to rebuild everything from the repo (§2.4 principle 8, §5.1 item 3, §5.2).
- **Same file, another environment:** with `env = test` you get an identical copy with its own indexes (§3.10).
- **Reviewable:** security settings are visible in code, not hidden in portal screens.
- **Easy cleanup:** delete one resource group.
- **Why not Terraform:** it would also work. Bicep is native to Azure and has no state file to look after (D-035).

### Three ideas to understand
- **Declarative:** you describe *what*, not *how*. Azure decides the order from the links between resources.
- **Idempotent:** deploying the same file twice gives the same result. The second run finds the existing resources (same names) and only adds or fixes what's missing.
- **what-if:** a dry run listing **Create / Modify / Delete / NoChange** for each resource. Nothing changes.

> [!warning] Removing something from Bicep does not delete it
> The default mode only adds and updates. To remove a resource or tighten a permission, you need an explicit delete step as well.

> [!warning] Change things only through the template
> If you change a setting in the portal that the template also declares, the next deploy puts it back. If the portal adds something the template doesn't know about, the two drift apart. Both happened to us (§5).

---

## 2. Our files

| File | What it does |
|---|---|
| `infra/main.bicep` | Declares all resources, identities, role assignments and log connections |
| `infra/modules/functionApp.bicep` | A reusable recipe for one Function App, used twice (tools, intake) and later for UC2 |
| `infra/main.bicepparam` | The values for `dev`: region, tiers, models. Your tenant-specific IDs come from environment variables, so the repo holds no tenant data |
| `infra/outputs-dev.json` | What the deployment created: names and endpoints only, no keys |

### Reading `main.bicep`: the building blocks

```bicep
param searchSku string = 'free'          // parameter: a value you can change per deployment

var names = { search: 'srch-${base}-${suffix}' }   // variable: computed once, reused

resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: names.search                     // resource: <symbolic name> '<type>@<API version>'
  location: location
  sku: { name: searchSku }
  properties: { disableLocalAuth: true } // keys off
}

module funcTools 'modules/functionApp.bicep' = { ... }  // module: reuse another file

output searchName string = search.name   // output: handed back after deployment
```

- **`parent:`** places a child inside a parent, e.g. a model deployment inside the Foundry account.
- **Links create order:** if resource B mentions `A.id`, Azure creates A first. `dependsOn` forces an order when there's no such link (e.g. roles before a Function App starts).
- **Names:** `<type>-permits-<env>-<suffix>`. The suffix comes from `uniqueString(...)`, which gives the same 13 characters every run, because many names become public web addresses and must be unique across Azure.

---

## 3. Region: the two halves of residency

| Question | Answer for us |
|---|---|
| Where is data **stored**? (the resource's region) | South India for everything, except Document Intelligence in Central India: South India doesn't offer it (D-042) |
| Where are prompts **processed**? (the model deployment type) | Embedding: **Standard** = in-region. Chat: **GlobalStandard** = may be processed in any Microsoft region, because South India had no Standard chat quota (D-042) |

- The brief asks for data in the approved region and any exception stated with a reason (§2.5). These two are our stated exceptions.

---

## 4. The resources, by layer

```mermaid
flowchart LR
  subgraph Brains
    F["Foundry account + project"] --> M["chat-small, chat-large, embedding"]
  end
  subgraph Senses
    D["Document Intelligence"]
    C["Content Safety"]
  end
  subgraph Memory
    S["AI Search"]
    Q["Azure SQL"]
  end
  subgraph Hands
    T["func-tools"]
    I["func-intake"]
  end
  subgraph "Security and monitoring"
    K["Key Vault"]
    L["Log Analytics + App Insights"]
  end
```

| Resource | Plain words | Why (brief / decision) | Key settings |
|---|---|---|---|
| **Foundry account** `aif-…` | The AI resource that hosts models and projects | §2.5 agent runtime and models | `AIServices`, S0, keys off, custom subdomain (needed for token sign-in) |
| **Foundry project** `proj-permits-dev` | The workspace for this solution: agents, tracing, evaluations | §3.8, §3.12; hosts the agent `uc1-agent`, which runs as its own agent identity (D-086) | System-assigned identity (pulls the agent's image) |
| **Model deployments** | Make a model callable under a fixed name | Two sizes for cost (D-014); pinned versions (§2.6) | See below |
| **Document Intelligence** `di-…` | Reads PDFs: text, fields, and *where on the page* | §3.7 extraction | S0 (free tier reads only 2 pages per document); Central India |
| **Content Safety** `cs-…` | Prompt Shields: spots hidden instructions in documents | §2.6, §3.11 prompt injection | F0 (free) |
| **AI Search** `srch-…` | Search engine for our rules and precedents | §3.9 grounded, cited answers; §3.10 index per environment | Free tier (3 indexes, 50 MB), keys off |
| **Azure SQL** `sql-…` / `sqldb-permits-dev` | Registry, working data, append-only audit log | §3.10 applicant history; §2.6 audit (D-015) | Serverless, free offer, pauses when idle or out of allowance; Entra-only sign-in |
| **Function Apps** `func-tools-…`, `func-intake-…` | Run our Python code on demand | §2.5 tools; separate read and write identities (§2.4 principle 3) | Flex Consumption, Python 3.11, scale to zero, max 40 instances; `func-tools` 16 calls per instance (D-133) |
| **Managed identities** | The two Function Apps' badges | §2.6 no secrets (D-037) | User-assigned, created before the apps |
| **Storage account** `st…` | Function Apps' code packages and internal state | Needed by Functions | Keys off, no public access |
| **Key Vault** `kv-…` | Safe for any unavoidable secret | §2.5 baseline | RBAC permissions; 7-day soft delete; no purge protection in dev |
| **Log Analytics** `log-permits-dev` | Database of logs and metrics | §3.12 monitoring | 30-day retention, 1 GB/day cap |
| **App Insights** `appi-permits-dev` | Traces requests and agent steps | §3.12 | Stores its data in Log Analytics; connected to the Foundry project for tracing |
| **Diagnostic settings** (5) | Send each service's logs to Log Analytics | §3.12, §2.6 audit | All logs + metrics; Key Vault: audit logs |
| **Role assignments** (20) | Who may do what | §2.6, §3.11 | See [[02 Identity and Access]] §7 |

### Model deployments
- A **deployment** = one model version, callable under a name you choose. Code calls the *name*, so swapping the model later is one parameter change.

| Deployment | Model | Processing | Capacity |
|---|---|---|---|
| `chat-small` | `gpt-4.1-mini` | GlobalStandard | 200K tokens/min (raised from 30K on 2026-12-17 for 20 applications at once, §3.12; `core-20261217-1230`) |
| `chat-large` | `gpt-5-mini` | GlobalStandard | 50K tokens/min |
| `embedding` | `text-embedding-3-large` | Standard (in-region) | 50K tokens/min |

- **Capacity is a speed limit, not a price.** You pay per token used. Too low a capacity → "429 too many requests" under load.
- **Pinned** (`NoAutoUpgrade`): evaluation results stay comparable. The catch: a pinned version stops working when it retires (`gpt-4.1-mini` 2027-04-14, `gpt-5-mini` 2027-07-13).

### What a Function App is, and what's in ours

**In plain words:** Azure Functions runs small pieces of your code in the cloud **only when something triggers them**, such as a web request, a timer or a new file. You don't manage a server: Azure starts the code when it's needed and stops it after. A **Function App** is the container that holds a group of these functions, sharing one identity, one set of settings and one deployment.

| Part | What it is | Ours |
|---|---|---|
| **Function** | One Python function that does one job | e.g. `search_rules` |
| **Trigger** | What starts it: an HTTP call, a timer, a queue message, a new blob | HTTP: the agent or the portal calls a web address |
| **Function App** | The container for related functions: shared identity, settings, code package | `func-tools-…`, `func-intake-…` |
| **Plan** | How it scales and how you pay | Flex Consumption: pay only while code runs, scale to zero (D-036) |
| **Host storage** | Where the Functions runtime keeps its own state and your code package | The storage account, accessed by identity |

*Analogy:* on-call staff. Nobody sits at the desk all day; when the bell rings (trigger), someone comes in, does the job and leaves. You pay for the time worked.

**What a function looks like** (Python, for illustration):

```python
import azure.functions as func

app = func.FunctionApp()

@app.route(route="search_rules", methods=["POST"])   # HTTP trigger: POST /api/search_rules
def search_rules(req: func.HttpRequest) -> func.HttpResponse:
    body = req.get_json()                  # e.g. {"query": "...", "permit_type": "PT-1", "application_date": "2026-08-01"}
    # query AI Search with the in-force date filter, as id-func-tools-dev
    return func.HttpResponse('{"clauses": [...]}', mimetype="application/json")
```

**What is in each (built; first deployed 2026-12-10, `func-tools` now at version 0.13.3)**

| App | Functions | Called by |
|---|---|---|
| `func-tools` | One HTTP route per tool: 9 for the agents (`get_case_context`, `search_rules`, `get_applicant_history`, `buffer_check`, `check_completeness`, `find_precedents`, `list_case_documents`, `extract_document`, `generate_pack`) and 3 for the copilot (`get_case_summary`, `get_finding_evidence`, `submit_review`), plus `openapi.json` | The hosted agent (`Tools.Invoke`); Copilot Studio through its connector, as the officer (`Review.Act`) |
| `func-intake` | `submissions` (HTTP): receives a pack, creates the case, stores the files. A timer every 10 minutes picks up packs from the SharePoint drop folders (D-067) | The simulated applicant portal (the admin stands in, D-062); intake officers' drop folders |

- **The agent run is not started by intake** (D-065): the hosted agent starts the run and creates it.
- **How code gets there:** published from the repo (`func azure functionapp publish <app name>`); the package lands in the app's storage container.
- **How callers sign in:** Entra ID tokens checked by the app's built-in sign-in (Easy Auth) against `app-permits-tools-api-dev` and `app-permits-intake-api-dev`; no function keys (D-037).
- **One instance takes 16 calls at once** (D-133, 2026-12-17): the tools mostly wait on other services, so one warm instance serves a whole run instead of starting new ones.
- **Why Functions for tools at all:** see [[02 Identity and Access]] §7 ("Why tools live in a Function App at all").

### Function Apps without keys
- Functions normally use a storage **connection string with a key**. With keys off, the app instead gets settings saying "use storage account X, with managed identity Y" (`AzureWebJobsStorage__accountName`, `__credential`, `__clientId`).
- Its identity must already have the storage roles when it starts. That's why the identities are user-assigned and created first ([[02 Identity and Access]] §3).
- **Flex Consumption:** you pay only while code runs; it scales to zero. Microsoft's recommended plan for new apps (D-036). One app per plan.

---

## 5. How the deployment went (30 Nov)

1. **Read-only checks** in South India: models, quota, Flex availability, Document Intelligence, free tiers already used.
2. **STOP:** no Standard chat quota, and no Document Intelligence in South India. Options were weighed and recorded as **D-042**: GlobalStandard for chat, Document Intelligence in Central India.
3. **what-if:** 50 creates, nothing else.
4. **Deploy 1, partial failure:** everything was created except 4 role assignments, because one role ID in the file was wrong (`RoleDefinitionDoesNotExist`). Azure does **not** undo what already succeeded.
5. **Fixed the ID**, ran what-if again (4 creates, plus 27 harmless "Modify" lines for values Azure fills in itself), **deploy 2 succeeded**.
6. **Verified from Azure:** 18 resources, 3 model deployments, 20 role assignments, keys off everywhere, SQL free offer on.
7. **Manual step:** connected App Insights to the Foundry project for tracing. The portal **silently added a role assignment** for it (drift), which still needs moving into Bicep.

> [!tip] Reading a what-if with many "Modify" lines
> Only worry about changes to size (SKU), region, identity, key or auth settings, network access, and any **Delete**. Values Azure fills in after creation (endpoints, current capacity) are noise.

---

## 6. Cost

| Charged when used | Free or capped |
|---|---|
| Model tokens | AI Search Free, Content Safety F0 |
| Document Intelligence pages | SQL free offer (pauses instead of billing) |
| Function executions (beyond a monthly free grant) | Functions scale to zero |
| Log data (capped at 1 GB/day) | Managed identities, role assignments |

- **Nothing is always on** (D-031). The real risk is model tokens in a load test or a looping agent, hence the step budget (A-35) and token tracking in the audit log.
- **The SQL trade-off:** when the monthly free allowance runs out, the database **pauses until next month** rather than billing. Watch it before recording the demo.

---

## 7. Added later, and left out on purpose

**Added since this note was first written:**
- **Container registry** `crpermitsdevumnsbn` (2026-12-11, D-086): holds the hosted agent's image; the project identity pulls it (AcrPull).
- **Alerts and a workbook** (2026-12-17, Phase 4 P9; `modules/monitoring.bicep`): 4 alert rules (tool errors, agent failed or slow, model refused, token spike) emailed to the platform owner, and the workbook "UC1 operations (permits)", which gained the case figures in D-135 (2026-12-18).
- **CI** (`.github/workflows/tests.yml`): runs the tests and the evaluation gate on every push. No deployment.

**Still left out:**

| Item | Why later | Production would… |
|---|---|---|
| Private endpoints | Cost and complexity in dev | Make services reachable only from a private network |
| API Management | Not needed to demo | Sit in front of the intake API (rate limits, auth) |
| Key Vault purge protection | Blocks name reuse after teardown | Be on |
| CD (automatic deployment) | Every deployment is run by hand after a what-if and a yes (CLAUDE.md rule 3) | GitHub Actions deploying, signing in without a stored secret |

---

## 8. Common confusions

- **"Is a resource the same as a service?"** A service is the catalogue item; a resource is the one you rented.
- **"Does deleting a line from Bicep delete the resource?"** No; you also need an explicit delete.
- **"Does capacity cost money?"** No; tokens do. Capacity is a rate limit.
- **"If Owner can create the search service, can it build the index?"** Half. Owner can create the index *definition* (a management action), but loading and reading documents is data-plane work that needs Search data roles ([[02 Identity and Access]] §10.3).
- **"Why a separate resource for Document Intelligence and Content Safety?"** Permissions are given per resource. Separate resources let the tools use them **without** being able to call the models (D-038).

## Related
- [[01 Microsoft Cloud Basics]] · [[02 Identity and Access]]
- Evidence: `infra/README.md`, [[02 Environment and Setup Log]], [[01 Decision Log]] (D-030 to D-039, D-042)
- Revision: [[Project Q&A]] §9–§11
