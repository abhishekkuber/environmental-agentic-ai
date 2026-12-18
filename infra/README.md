# infra/

Bicep for the core Azure resources of the permits solution (UC1, reused by UC2). One resource group, one region, identity-only access, no secrets.

## What this is and why

**What:** Bicep is infrastructure as code. Instead of clicking resources together in the Azure portal, the files below *declare* every resource, setting, identity and permission, and Azure creates or updates them to match.

**Why:**
- The brief requires it (§2.4 principle 8, §5.1 item 3, §5.2): an assessor must be able to rebuild the whole environment from this repo by following the README.
- The same template with `env = test` or `prod` gives a separate, identical environment, with a separate index per environment (§3.10).
- `what-if` shows every change before it happens. Teardown is deleting one resource group (D-031).
- Security choices are visible and reviewable in code, not hidden in portal settings: keys off, managed identities, least-privilege roles (§2.6).

| File | What it does | Why |
|---|---|---|
| `main.bicep` | Declares all core resources, identities, role assignments and diagnostic logs | One reviewable description of the platform (D-035) |
| `modules/functionApp.bicep` | Reusable definition of one Function App running as its own identity | The same pattern is used for the tools app and the intake app, and later for UC2's ingestion app (D-036) |
| `modules/monitoring.bicep` + `monitoring/uc1-workbook.json` | The operations workbook (dashboard) and 4 log alerts on Application Insights, emailing an action group (Phase 4 P9) | The brief asks for a monitoring dashboard and alerts (§3.12) and an operations pack (§5.1 item 8); in Bicep so the assessors rebuild them with everything else |
| `main.bicepparam` | Values for `dev`: region, tiers, models; reads tenant-specific IDs from environment variables | Keeps the template generic and the repo free of tenant data (§5.2) |

| Resource | What it does in the solution | Why (brief / decision) |
|---|---|---|
| Foundry resource + project | Home of the agents, model deployments, tracing and evaluations | Target platform for the agent runtime (§2.5, §3.8, §3.12); project identity runs the agents (D-011) |
| Model deployments `chat-small`, `chat-large`, `embedding` | Small model for intake checks, large model for compliance and drafting, embeddings for search | Model tiering for cost (§3.14, D-014); pinned versions for repeatable evaluations (§2.6) |
| AI Search (Free, semantic ranker on, Central India) | Searchable rule corpus and precedents (`rules-dev`, `precedents-dev`) | Grounded, cited answers with an in-force filter (§2.4 principle 2, §3.9, §3.10); semantic re-ranking is a Must (FR-1.8) and isn't offered in South India (D-047) |
| Document Intelligence | Reads application packs and extracts fields with page and region references | Completeness and extraction targets (§2.5 Retrieval, §3.7) |
| Content Safety | Prompt Shields on documents and questions | Resist prompt injection hidden in uploads (§2.6, §3.11) |
| Azure SQL | Registry (applicants, sites, licences), working store, append-only audit ledger | Applicant history via parameterised queries (§3.10); replayable audit (§2.6 Audit, D-015) |
| Function Apps (tools, intake) | Host the agents' tools and the submission API | Tools layer (§2.5, §3.8); separate identities so intake can write cases and tools can only read (§2.4 principle 3) |
| Managed identities + role assignments | Give each service exactly the access it needs, with no keys | Least privilege and no secrets in code (§2.6 Identity, §3.11 Access, D-037) |
| Key Vault | Stores any secret that can't be avoided | Security baseline (§2.5, §2.6) |
| Log Analytics, App Insights, diagnostic logs | Collect telemetry, traces and service logs | Monitoring dashboard and alerts (§3.12), operations pack (§5.1 item 8) |
| Workbook "UC1 operations (permits)" | One page: agent runs per hour and p95 time, tool calls by outcome, time inside the tools, tokens per hour, model calls by result, intake by status; and (D-135) case figures for 7 days from the agent's and copilot's log lines: RFI rate, retrieval hit rate, groundedness, cost drivers, officer override rate | What an operator checks first (§3.12 dashboard); free |
| Alerts `alert-permits-dev-*` + action group `ag-permits-dev-platform` | Every 15 min: tool server errors (5+), an agent run failed or over 5 min, the model refusing a request (HTTP 400), tokens over 300k in an hour. Each emails the platform owner (address from `ALERT_EMAIL` in `env.sh`, not in the repo) | §3.12 alerts; about $0.50 a month per rule, so 4 cover failures, slowness, safety refusals and cost without more spend (D-031) |
| Storage accounts, one per Function App (created by the module) | Each app's host state and code package | Needed by Functions; one account each so neither app can overwrite the other's code (§2.4 principle 3, D-043); identity-only access, only Blob Data Owner + Table Data Contributor (Microsoft's host minimum) |

| File | What it is |
|---|---|
| `main.bicep` | All core resources, managed identities, role assignments and diagnostic settings |
| `modules/functionApp.bicep` | One Flex Consumption Function App running as a user-assigned managed identity |
| `main.bicepparam` | Parameters for `dev`; identity values come from environment variables |
| `env.sh` (git-ignored, local) | Exports those environment variables by looking them up live (`source infra/env.sh`). Since B4 also `INTAKE_API_CLIENT_ID` (`az ad app list --display-name app-permits-intake-api-dev`) and `APPLICATIONS_DRIVE_ID` (`python -m src.sharepoint.drive_id`); both required, so a deploy can't leave the intake API without sign-in. Since Part E (E5) also `TEMPLATES_DRIVE_ID`, `DRAFTS_DRIVE_ID`, `RULES_WEB_URL`, `APPLICATIONS_WEB_URL` for `generate_pack`: add `eval "$(.venv/bin/python -m src.sharepoint.drive_id Templates)"` and the same for `Drafts` and `Rules` (each prints `<NAME>_DRIVE_ID` and `<NAME>_WEB_URL`); all required |
| `outputs-dev.json` | Names and endpoints from the last deploy (no keys); later scripts read it |

## Regions and models (dev, as deployed 2026-12-03)

| Setting | Value | Why |
|---|---|---|
| `location`, `aiLocation`, `functionLocation` | `southindia` | One region for data and compute (D-030) |
| `docIntelLocation` | `centralindia` | Document Intelligence is not offered in South India; Central India keeps it in India (D-042) |
| `searchLocation` | `centralindia` | The semantic ranker (FR-1.8) is not offered in South India; Central India keeps it in India (D-047) |
| `chat-small` | `gpt-4.1-mini` 2025-04-14, **GlobalStandard**, 30K TPM | No Standard chat quota in South India; residency exception until quota is granted (D-042) |
| `chat-large` | `gpt-5-mini` 2025-08-07, **GlobalStandard**, 50K TPM | Only larger chat model with quota in South India (D-042) |
| `embedding` | `text-embedding-3-large` 1, **Standard**, 50K TPM | Regional processing; 3-small has no Standard SKU there (D-042) |

Each item in `modelDeployments` may set its own `sku`; otherwise `modelDeploymentSku` (Standard) applies. Code always uses the deployment names, so changing a model or SKU is a parameter change only (D-039).

## Hosted agent (Part D D5; D-078 (a), D-086)

| Piece | What it does | Why |
|---|---|---|
| Container registry `crpermits…` (Bicep) | Holds the agent's image | Foundry runs hosted agents from an image in Azure Container Registry |
| AcrPull for the Foundry project identity (Bicep) | Foundry pulls the image | The project identity is for infrastructure only |
| Foundry Project Manager for the builder (Bicep) | Lets you create the agent and its versions | Owner has no data-plane rights |
| `infra/agent/Dockerfile` | Python 3.11, SQL driver, the runtime code and prompts | The agent runs the same workflow as the tests (D-083) |
| `infra/agent/deploy_agent.py push / deploy / grant / status / disable` | Builds and pushes the image; creates an agent version (0.5 vCPU, 1 GiB, idle 2 min); gives the agent identity SQL `agent_writer` and the tools API's `Tools.Invoke` | The agent is deployed like code (as `func publish`); its identity only exists after the first deploy |
| `agentPrincipalId` (Bicep parameter, from `infra/agent/outputs-agent.json` via `infra/env.sh`) | The agent identity's Azure roles: Cognitive Services OpenAI User (models), Monitoring Metrics Publisher (traces) | Second deploy after the agent exists; keeps Azure roles in Bicep (rule 2) |

```bash
.venv/bin/python infra/agent/deploy_agent.py push            # build for linux/amd64, push (az acr login)
.venv/bin/python infra/agent/deploy_agent.py deploy          # new version; waits until active; writes outputs-agent.json
DYLD_LIBRARY_PATH=/opt/homebrew/opt/openssl@3/lib .venv/bin/python infra/agent/deploy_agent.py grant
source infra/env.sh   # then the Bicep deploy above, to give the agent identity its Azure roles
DYLD_LIBRARY_PATH=/opt/homebrew/opt/openssl@3/lib .venv/bin/python -m eval.agent_runs hosted --scenarios A1
```
Settings named `FOUNDRY_*` or `AGENT_*` are reserved by Foundry: the agent gets only `SQL_SERVER` and `SQL_DATABASE`.

## Deploy

```bash
az login --tenant <tenant-domain>
# Exports ADMIN_OBJECT_ID, ADMIN_UPN, PLATFORM_GROUP_ID, CLIENT_IP (looked up live, nothing stored).
# If you don't have infra/env.sh, create it with the four exports shown in the handoff docs/handoffs/2026-11-30-core-infra-deploy.md.
source infra/env.sh

az deployment group what-if  -g rg-permits-dev --template-file infra/main.bicep --parameters infra/main.bicepparam
NAME=core-$(date +%Y%m%d-%H%M)
az deployment group create   -g rg-permits-dev --template-file infra/main.bicep --parameters infra/main.bicepparam --name $NAME \
  && az deployment group show -g rg-permits-dev -n $NAME --query properties.outputs -o json > infra/outputs-dev.json
```
Outputs are saved only when the deploy succeeds (a failed deploy would otherwise blank the file).

**Moving a resource to another region** (e.g. `searchLocation`): Azure can't change a resource's region in place, so the old one must be deleted first (with approval), then redeployed. what-if fails with `InvalidResourceLocation` until then.

### Temporary index-builder roles (D-045)
`indexBuilderAccess = true` in `main.bicepparam` gives the admin **Search Service Contributor** (create index definitions; Owner can't) and **Search Index Data Contributor** (load documents). They exist only while the indexes are built. To remove them: set the parameter to `false`, redeploy, **and** delete both assignments, because Bicep's incremental mode never deletes:
```bash
SRCH=$(az search service show -n $(jq -r .searchName.value infra/outputs-dev.json) -g rg-permits-dev --query id -o tsv)
az role assignment delete --assignee $ADMIN_OBJECT_ID --role "Search Service Contributor"   --scope $SRCH
az role assignment delete --assignee $ADMIN_OBJECT_ID --role "Search Index Data Contributor" --scope $SRCH
```
To re-index later, set it back to `true` and redeploy.

Before the first deploy in a new subscription or region, check that the region offers the model versions **and quota** in `main.bicepparam`, Flex Consumption, Document Intelligence, Content Safety, and that the free tiers are unused (commands and the 2026-11-30 results are in `docs/logs/02 Environment and Setup Log.md`).

**Reading what-if on a redeploy:** "Modify" lines for `currentCapacity`, `endpoints`, `principalId`, diagnostic log lists or Function App `siteConfig` defaults are values Azure fills in itself, not real changes. Look for changes to SKUs, locations, `disableLocalAuth` or deletions.

## Load Azure SQL (after the deploy)

| Command | What it does | Why |
|---|---|---|
| `make sql-allow-my-ip` | Points the SQL firewall rule `BuilderMachine` at this machine's current public IP | Only your machine may reach SQL from outside Azure; needed again whenever your IP changes. A recorded exception to "Bicep only": the next deploy sets the same rule |
| `make sql-load-azure` | Applies `docs/schema.sql`, loads the 6 registry CSVs and the config seed, then runs 22 checks (counts, views, masking, append-only ledger). Signs in with your Entra token; refuses if tables already exist | Registry with read-only views for agents (brief §3.9, FR-1.11); immutable audit (FR-1.19) |
| `make sql-identities` | Runs `infra/sql/identities.sql`: one contained Entra user per identity, each in its database role. Safe to re-run | Lock 2 inside SQL: tools read views only, intake inserts submissions, agents append audit lines, the platform group reads audit only (§2.4 principle 3; 07 §5.8) |
| `make sql-verify-azure` | Re-runs the checks only | Evidence after any change |
| `make sql-case-context` | Runs `infra/sql/case_context_view.sql`: the view `work.v_case_context` (7 columns) and read for `agent_reader`. Safe to re-run | Tools read a case's date, permit type and department from SQL, never from the model (D-052; §3.11) |
| `make sql-intake` | Runs `infra/sql/intake.sql`: adds `pack_sha256` to `work.submissions`, creates the two case-number sequences and lets `intake_api` take the next number. Safe to re-run | Intake allocates case IDs itself (D-061) and tells a retry from a changed pack (FR-1.1) |

> **If a SQL script fails with "SSL Provider" on macOS:** the SQL driver needs `DYLD_LIBRARY_PATH` pointing at Homebrew's OpenSSL (the `make` targets set it). macOS removes that variable when it starts a system program such as `/usr/bin/timeout`, so `timeout … python …` loses it; use `timeout … env DYLD_LIBRARY_PATH=… python …` or the `make` target.


## Verify

```bash
az resource list -g rg-permits-dev --query "[].{name:name,type:type,loc:location}" -o table
az cognitiveservices account deployment list -g rg-permits-dev -n $(jq -r .foundryName.value infra/outputs-dev.json) -o table
# Role assignments sit on individual resources, so list all and filter (managed identities show their client ID):
az role assignment list --all --query "[].{who:principalName,role:roleDefinitionName,scope:scope}" -o tsv | grep -i /resourcegroups/rg-permits-dev
```

Expected: everything in `southindia` except Document Intelligence and AI Search (`centralindia`); 3 model deployments; 20 role assignments while `indexBuilderAccess = true` (tools 6, intake 2, Foundry project 3, admin 6, `grp-role-platform` 3), 18 after the two temporary Search roles are removed.

## Teardown

```bash
az group delete -n rg-permits-dev --yes
az cognitiveservices account list-deleted -o table   # soft-deleted AI accounts
az cognitiveservices account purge -l <region> -g rg-permits-dev -n <name>
az keyvault purge -n <kv-name>
```
