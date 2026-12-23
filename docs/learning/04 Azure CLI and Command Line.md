---
tags: [projects/tm-assessment, learning, azure/cli]
aliases: [Azure CLI, az commands, Command line]
created: 2026-12-04
updated: 2026-12-23
---

# Azure CLI and the Command Line

> **TL;DR:** The Azure CLI (`az`) is a typed way of doing what the portal does by clicking. We use it for four jobs: check what a region offers, deploy the Bicep, verify what exists, and (rarely, with approval) delete. Every command is either **read-only** or **a change**; changes cost money or are hard to undo, so they're always shown and approved first.

Prerequisites: [[01 Microsoft Cloud Basics]], [[02 Identity and Access]], [[03 Infrastructure and Core Resources]].

---

## 1. What the CLI is, and where it fits

- The portal, Bicep, the CLI and our Python code all talk to the **same Azure API** (Azure Resource Manager, ARM). They're four doors into the same building.
- In the building analogy: the portal is walking around the offices; the CLI is phoning the front desk with exact requests; Bicep is handing over a floor plan and saying "make it look like this".

| Door | Good for | In our project |
|---|---|---|
| **Portal** | Looking around, one-off clicks | Users and groups, SharePoint, the Foundry tracing link (which caused drift, note 03 §5) |
| **Bicep** | Creating and changing resources, repeatably | Everything in `rg-permits-dev` (D-035, CLAUDE.md rule 2) |
| **CLI (`az`)** | Checking, deploying the Bicep, verifying, deleting | Every command in §6 |
| **SDK in Python** | Our own code using the services | Loaders, the tools and the agent (`DefaultAzureCredential`) |

- **Rule of thumb:** create and change through Bicep; use the CLI to *run* Bicep and to *look*. The CLI makes direct changes only where Bicep can't: deletions (Bicep never deletes, note 03 §1) and the SQL firewall rule when your IP changes.

---

## 2. Signing in and "where am I?"

- `az login --tenant PersonalProject447.onmicrosoft.com` opens a browser, you sign in as the admin, and the CLI stores a **token** in `~/.azure/` on your laptop.
- That token is reused by everything on the laptop: every `az` command, **and** our Python code. `DefaultAzureCredential` tries several sign-in methods in turn; on the laptop it finds your CLI login, in Azure it finds the managed identity. That's why the loaders need no password.
- Every command acts on **one tenant and one subscription** (note 01). Check before anything important:

```bash
az account show --query "{tenant:tenantId, subscription:name, user:user.name}" -o table
```

> [!warning] The CLI acts as you
> Your commands run with **your** roles: Owner plus the data roles in [[02b Access Reference]]. A wrong command can delete real resources. This is why CLAUDE.md rule 3 says: show the command, wait for a yes.

- **Defaults:** the CLI can remember a default resource group and region (`az config set defaults.group=…`). None are set on this machine (checked 2026-12-04), so our commands always pass `-g rg-permits-dev`. Explicit is safer anyway.

---

## 3. How a command is built

```text
az   role assignment   list   --all   --query "[].roleDefinitionName"   -o tsv
│    └─ group, subgroup  └verb  └─ parameters ──────────────────────────────────┘
```

| Part | Meaning | Examples |
|---|---|---|
| **Group** | Which service | `deployment`, `role`, `cognitiveservices`, `search`, `sql`, `ad` (Entra ID), `keyvault` |
| **Subgroup** | Which kind of thing in it | `role assignment`, `role definition`, `sql server firewall-rule` |
| **Verb** | What to do | `list`, `show` (read) · `create`, `update`, `delete`, `purge` (change) |
| **Common parameters** | Where | `-g` resource group · `-n` name · `-l` location (region) |

- `az <anything> --help` lists the verbs and parameters. It's the quickest way to learn a command.
- The verb tells you the risk: **`list`/`show` only read**. `what-if` also only reads, even though it sits next to `create`.

---

## 4. Getting just the answer: `--query` and `-o`

Every command returns JSON. Two flags turn that into something readable:

| Flag | What it does | Example |
|---|---|---|
| `-o table` | A table for your eyes | `az resource list -g rg-permits-dev -o table` |
| `-o tsv` | Plain values, for feeding into another command | `az ad signed-in-user show --query id -o tsv` → just the object ID |
| `-o json` | Everything (the default) | Saving deployment outputs to `infra/outputs-dev.json` |
| `--query` | Picks fields or filters rows, using a small language called **JMESPath** | See below |

```bash
--query id                                   # one field
--query "[].name"                            # the name of every item in a list
--query "[?sku.name=='free'].name"           # filter: only items whose SKU is free
--query "[].{who:principalName, role:roleDefinitionName}"   # build a small table
```

**Chaining commands.** `$( … )` runs a command and pastes its output into another one. `infra/env.sh` does exactly this:

```bash
export ADMIN_OBJECT_ID=$(az ad signed-in-user show --query id -o tsv)
```

- Here the CLI looks up your object ID live, so the repo never stores it (D-035).
- `jq` does the same job as `--query`, but for JSON **files**: `jq -r .searchName.value infra/outputs-dev.json`.

---

## 5. Read-only vs change: the safety line

| Kind | Verbs | Costs money? | Undo? | Our rule |
|---|---|---|---|---|
| **Read** | `list`, `show`, `what-if`, `list-skus`, `usage list` | No | Nothing to undo | Run freely |
| **Create / update** | `deployment group create`, `firewall-rule update` | Can | Partly; delete or redeploy | Show what-if, then ask (rule 3) |
| **Delete** | `delete`, `group delete` | Stops cost | Often **no**, or only for a few days (§7) | Ask, every time |
| **Purge** | `purge` | — | **Never** | Ask, every time |

---

## 6. Every command we've used, by job

"Who ran it" is either recorded in the logs or in a handoff. ⚠️ marks a change that needed your approval.

### 6.1 Sign-in and identity look-ups

| Command | What it does | Why we used it |
|---|---|---|
| `az login --tenant <domain>` | Signs you in to the right tenant | One tenant for everything (D-002) |
| `az account show` | Shows the tenant and subscription you're acting on | First check of every handoff |
| `az ad signed-in-user show --query id -o tsv` | Your object ID in Entra ID | Bicep grants your data roles to this ID (`infra/env.sh`) |
| `az ad group show --group grp-role-platform --query id -o tsv` | A group's object ID | Bicep grants the platform roles to the group, not a person (note 02 §2) |
| `az ad sp show --id <id> --query displayName` | Looks up a software identity (service principal) by ID | Finding the Foundry project identity's name to create its SQL user |
| `az identity show -g rg-permits-dev -n id-func-tools-dev` | A managed identity's client ID and object ID | Matching role assignments to identities (note 02 §3: two IDs) |

### 6.2 Before deploying: "does this region offer it?"

Done on 30 Nov in South India; the results led to **D-042** and later **D-047** (note 03 §3, §5).

| Command | What it does | What it told us |
|---|---|---|
| `az cognitiveservices model list -l southindia` | Which model versions the region offers, per deployment type | Which chat and embedding models exist there |
| `az cognitiveservices usage list -l southindia` | Your **quota**: how much model capacity you're allowed, and how much is used | No Standard chat quota → GlobalStandard for chat (D-042) |
| `az cognitiveservices account list-skus --kind FormRecognizer -l southindia` | Whether Document Intelligence exists in that region (`FormRecognizer` is its old name, still used by the API) | Empty → Central India (D-042) |
| `… list-skus --kind ContentSafety -l southindia` | Same for Content Safety | Available |
| `az functionapp list-flexconsumption-locations` | Regions offering the Flex Consumption plan | South India offered (D-036) |
| `az search service list --query "[?sku.name=='free']"` | Any free search service already in the subscription (only one allowed) | None, so ours could be free |
| `az cognitiveservices account list --query "[?kind=='ContentSafety' && sku.name=='F0']"` | Same check for the free Content Safety tier | None |
| `az search service show … --query semanticSearch` | Whether the semantic ranker is on | Off in South India → service moved (D-047) |

**Three words from this table**
- **SKU:** a size or tier of a service (Free, S0, F0). Not every SKU exists in every region.
- **Quota:** your subscription's allowance, e.g. tokens per minute of a model type in a region. Zero quota means you can't deploy, even if the model exists there.
- **Resource provider:** the part of Azure that runs one service type (`Microsoft.Search`, `Microsoft.Sql`). A subscription must **register** a provider before using it (`az provider register --namespace Microsoft.Search`). This was done once on 30 Nov for ten providers (setup log).

### 6.3 Deploying the Bicep

| Command | What it does | Why |
|---|---|---|
| `az bicep build --file infra/main.bicep` | Compiles the template, catching typos. Changes nothing | First check of every infra handoff |
| `source infra/env.sh` | Fills in your object ID, the platform group ID and your public IP (for the SQL firewall) | The parameter file reads them; the repo stores none (D-035) |
| `az deployment group what-if -g rg-permits-dev --template-file … --parameters …` | **Dry run**: Create / Modify / Delete / NoChange per resource | CLAUDE.md rule 2: always first, summary shown to you |
| ⚠️ `az deployment group create … --name core-<date-time>` | Applies the template | Rule 3: only after your yes |
| `az deployment group show -n <name> --query properties.outputs` | Reads what a deployment produced: names and endpoints, no keys | Saved to `infra/outputs-dev.json`, which scripts read |

**Deployment history.** Every `create` is kept in the resource group under its name (`core-20261130-1213`, `core-20261203-1820`, `core-20261203-1834`). Naming them by date and time lets you find each one later and match it to the setup log.

> [!example] A failed deploy, read from the CLI
> `core-20261203-1820` failed: Search's semantic ranker wasn't available in South India. Azure did **not** undo the parts that had succeeded (the tracing role was created). The `create` command prints the error. `az deployment operation group list -g rg-permits-dev -n <name>` lists every step of a deployment and which one failed. Fix, what-if again, redeploy.

### 6.4 Verifying what exists

| Command | What it does | Why |
|---|---|---|
| `az resource list -g rg-permits-dev --query "[].{name:name,type:type,loc:location}" -o table` | Every resource, with its region | Proves the residency setup (D-030, D-042, D-047) |
| `az cognitiveservices account deployment list -n <foundry> -g rg-permits-dev` | The model deployments | Expect `chat-small`, `chat-large`, `embedding` |
| `az role assignment list --all --query "…"` | Every role assignment you can see | Expect 20 (note 02b) |
| `az role definition list --name "Search Index Data Reader"` | What a role contains, and its ID | Bicep needs the ID; the ladders in note 02 §10 rest on these |

Two traps with `role assignment list`:
- **`--all` and `-g` can't be combined** (the CLI rejects it). List `--all`, then filter by scope.
- **Managed identities show their client ID** in `principalName`, while Bicep used their object ID. Same identity, two numbers (note 02 §3).

### 6.5 Changing access by hand (only where Bicep can't)

| Command | What it does | Why by hand |
|---|---|---|
| ⚠️ `az role assignment delete --assignee <id> --role "<role>" --scope <resource id>` | Removes one permission | Bicep never deletes. Used on 3 Dec to remove the portal-made tracing role so Bicep could own it. Planned: the admin's two temporary Search roles (D-045) |
| ⚠️ `az sql server firewall-rule update … -n BuilderMachine --start-ip-address <ip> --end-ip-address <ip>` (`make sql-allow-my-ip`) | Lets your current IP reach Azure SQL | Your IP changes when you travel; a recorded exception to rule 2, and the next deploy sets the same rule |

### 6.6 Deleting and cleaning up

| Command | What it does | When |
|---|---|---|
| ⚠️ `az <service> delete` (e.g. `az search service delete`, `az storage account delete`) | Deletes one resource | 3 Dec, with approval: the empty South India search service (a resource can't change region) and the old shared storage account (D-043) |
| ⚠️ `az group delete -n rg-permits-dev --yes` | Deletes the resource group and **everything** in it | End of project only (teardown in `infra/README.md`) |
| `az cognitiveservices account list-deleted` | Lists AI resources that are deleted but still held (§7) | Teardown |
| ⚠️ `az cognitiveservices account purge …` / `az keyvault purge -n …` | Erases them for good, freeing the name | Teardown |

### 6.7 Added after this note was first written (all run since)

| Command | What it does | Where and when |
|---|---|---|
| `az ad app create …`, `az ad app permission admin-consent` | Create an app registration; an admin approves the permissions it asks for | `infra/entra/*.sh`: ingest app (2026-12-06, D-048), intake API, tools API, copilot connector (2026-12-14, D-122) |
| `func azure functionapp publish <app> --build remote --python` | Upload our function code to a Function App, from a build folder | `func-tools/README.md`, `func-intake/README.md`; the tools are at 0.13.3 (2026-12-19) |
| `python infra/agent/deploy_agent.py push / deploy / grant` | Build and push the agent's image, create an agent version, give its identity SQL and tools access | `infra/README.md`; version 10 live since 2026-12-19 (D-086) |
| `pac solution export` (through `powerplatform/solution.py unpack`) | Power Platform CLI: export the solution into the repo, with tenant values swapped for placeholders (brief §5.1 item 3) | Last re-export 2026-12-19 |

---

## 7. Soft delete and purge

- Some resources aren't really gone when you delete them. Azure keeps them in a **soft-deleted** state so a mistake can be undone.
- **Ours:** Key Vault (we set 7 days, note 03 §4) and the AI resources: Foundry, Document Intelligence, Content Safety (about 48 hours, Microsoft's default).
- **The catch:** while soft-deleted, the **name stays taken**. Redeploying with the same name fails until you **purge** (erase permanently) or wait.
- That's why teardown is `group delete` → `list-deleted` → `purge`, and why Key Vault purge protection is off in dev (it would block purging, note 03 §7).
- Most other resources (Search, SQL server, storage, Function Apps) are gone immediately. There's no recycle bin.

---

## 8. The other command-line tools in this repo

| Tool | What it is | How we use it |
|---|---|---|
| **`make`** | Runs named recipes from the `Makefile` | `make sql-load-azure`, `make check`, `make help` lists them all |
| **`jq`** | Reads JSON files | Pull names out of `infra/outputs-dev.json` |
| **`uv`** | Fast Python package installer | `make venv` |
| **`docker compose`** | Runs containers locally | `make db-up`: a local SQL Server for testing loaders without Azure |
| **`func`** (Functions Core Tools) | Run and publish Azure Functions | Installed; used when the tools are built |
| **`pac`** (Power Platform CLI) | Manage Power Platform environments and solutions | Installed; used later |

**`make` targets that call Azure**
- `make sql-allow-my-ip`: the firewall update in §6.5.
- `make sql-load-azure`: creates the tables and loads the registry, then runs 22 checks. It signs in with your CLI token (§2). It refuses to run if the tables already exist.
- `make sql-identities`: creates the four SQL users for our identities (note 02 §8).
- `make sql-verify-azure`: re-runs the 22 checks.

---

## 9. Common confusions

- **"Does `az login` give my Python code access too?"** Yes, on the laptop: `DefaultAzureCredential` reuses the CLI login. In Azure, the code uses its managed identity instead.
- **"Is `what-if` safe?"** Yes, it changes nothing. `create` is the one that acts.
- **"Why not just create things with `az … create`?"** Then the repo wouldn't record them, and the assessor couldn't rebuild (brief §5.2, rule 2). The CLI runs the Bicep; it doesn't replace it.
- **"`-o table` showed fewer fields than the portal."** The table view hides nested fields. Use `-o json` to see everything, then pick fields with `--query`.
- **"I deleted it, so why does redeploying say the name is taken?"** Soft delete (§7). Purge, or wait.
- **"Why does the role list show a different ID from Bicep?"** Client ID vs object ID (note 02 §3).

## Related
- [[03 Infrastructure and Core Resources]] §1 (Bicep, what-if), §5 (how the deployment went)
- [[02b Access Reference]] (what `role assignment list` should show)
- Exact commands with today's values: `infra/README.md`; results: [[02 Environment and Setup Log]]
