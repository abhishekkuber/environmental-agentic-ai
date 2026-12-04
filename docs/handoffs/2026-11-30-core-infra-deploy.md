---
status: Done
created: 2026-11-30
decisions: [D-030, D-031, D-035, D-036, D-037, D-038, D-039]
brief: [§2.4, §2.5, §2.6, §3.8, §3.10, §3.12, §5.1 item 3, §5.2]
---

# Handoff: check South India and deploy the core Azure resources

## Goal
Deploy `infra/main.bicep` into `rg-permits-dev` (South India) after confirming that the region offers the models and services it needs. This creates Foundry + project + 3 model deployments, AI Search (Free), Document Intelligence (S0), Content Safety (F0), Azure SQL (free offer), two Flex Function Apps, Key Vault, storage, Log Analytics, App Insights, managed identities, role assignments and diagnostic settings. What each component does is in `docs/logs/01 Decision Log.md` (D-035 to D-039) and `docs/logs/02 Environment and Setup Log.md` ("Core Azure resources").

## Before you start
- `az account show` shows the PersonalProject447 tenant and the right subscription. If not, ask me to run `az login --tenant PersonalProject447.onmicrosoft.com`.
- `az bicep build --file infra/main.bicep` compiles.

## Steps

1. **Identity variables** (needed by `main.bicepparam`; nothing is written to disk):
   ```bash
   export ADMIN_OBJECT_ID=$(az ad signed-in-user show --query id -o tsv)
   export ADMIN_UPN=$(az ad signed-in-user show --query userPrincipalName -o tsv)
   export PLATFORM_GROUP_ID=$(az ad group show --group grp-role-platform --query id -o tsv)
   export CLIENT_IP=$(curl -s https://api.ipify.org)
   ```
   Each shell call is separate, so either chain these with the later commands or write a small `infra/env.sh` that exports them (git-ignore it).

2. **Pre-deploy checks in `southindia`**:
   ```bash
   az cognitiveservices model list -l southindia \
     --query "[?model.format=='OpenAI'].{name:model.name, version:model.version, skus:join(',', model.skus[].name)}" -o table
   az cognitiveservices usage list -l southindia -o table
   az functionapp list-flexconsumption-locations -o table
   az cognitiveservices account list-skus --kind FormRecognizer -l southindia -o table
   az cognitiveservices account list-skus --kind ContentSafety -l southindia -o table
   az search service list --query "[?sku.name=='free'].name" -o tsv
   az cognitiveservices account list --query "[?kind=='ContentSafety' && sku.name=='F0'].name" -o tsv
   ```

3. **Choose the models** and set `modelDeployments` in `infra/main.bicepparam`: one small chat model, one large chat model and one embedding model that the region lists with the **Standard** SKU, using the newest generally available versions. Keep `capacity` within the quota from the usage list. Keep the deployment names `chat-small`, `chat-large`, `embedding`.

   **STOP and report to me (don't deploy)** if any of these is true:
   - a needed model has no `Standard` SKU in South India (residency exception, D-039)
   - Flex Consumption, Document Intelligence or Content Safety isn't offered in South India (D-036, R-09)
   - a free AI Search or Content Safety F0 already exists in the subscription
   - quota is zero for the chosen models

   Give me the options with their trade-offs.

4. **What-if**:
   ```bash
   az deployment group what-if -g rg-permits-dev \
     --template-file infra/main.bicep --parameters infra/main.bicepparam
   ```
   Show me a summary: count by change type, and anything that isn't Create.

5. **STOP: ask me before deploying.** After my yes:
   ```bash
   az deployment group create -g rg-permits-dev \
     --template-file infra/main.bicep --parameters infra/main.bicepparam \
     --name core-$(date +%Y%m%d-%H%M) --query properties.outputs -o json > infra/outputs-dev.json
   ```
   If it fails, show me the error and the fix you propose. These are safe to fix and rerun without asking: `PrincipalNotFound` (replication lag), and a lower `capacity` after `InsufficientQuota`. A soft-deleted name conflict needs a purge, so **ask first**.

6. **Verify**:
   ```bash
   az resource list -g rg-permits-dev --query "[].{name:name,type:type,loc:location}" -o table
   az cognitiveservices account deployment list -g rg-permits-dev -n $(jq -r .foundryName.value infra/outputs-dev.json) -o table
   az role assignment list -g rg-permits-dev --all --query "[].{who:principalName,role:roleDefinitionName,scope:scope}" -o table
   ```
   Every resource should be in `southindia` (or in the region we agreed at step 3), and there should be 3 model deployments.

## Done when
- The deployment succeeded and `infra/outputs-dev.json` exists (names and endpoints only).
- The verify commands match the expectations above.
- The record is updated (below).

## Record
- **02 Setup Log, "Core Azure resources":** fill in the pre-deploy check results; set each resource's status to Deployed with its real name; add a line to the deployment history (name, date, what-if summary, result).
- **01:** set D-039 to Accepted with the chosen models and versions. If a region exception was agreed, add a new decision for it and update A-08.
- **07 §5.7:** set the deployed role assignments to Implemented (2026-MM-DD) and add a line to the change history.
- **04:** one line. **05:** close or update R-03, R-04 and R-09. **00:** status and next steps.
- Remind me of the manual step: connect App Insights in the Foundry project (Tracing).

## Result (filled in by Claude Code)
**Status:** Done (2026-11-30). Deployment `core-20261130-1213` succeeded and was verified.

**Check results (South India):** tenant and subscription correct; Bicep compiles; Flex Consumption, Content Safety F0/S0 and AI Search Free available and unused; SQL free offer unused; no soft-deleted accounts. **STOP conditions hit:**
- no chat model with both the Standard SKU and quota (`gpt-4.1-mini` and `gpt-4o` Standard quota 0; `gpt-4.1` has no Standard SKU)
- no large chat model with any quota
- Document Intelligence not offered in South India

Options were presented, and the user chose them (D-042). Full results are in 02 Setup Log.

**Chosen models (D-039, D-042):**
- `chat-small` = `gpt-4.1-mini` 2025-04-14, GlobalStandard, 30K TPM
- `chat-large` = `gpt-5-mini` 2025-08-07, GlobalStandard, 50K TPM
- `embedding` = `text-embedding-3-large` 1, Standard, 50K TPM

All are `NoAutoUpgrade`. Document Intelligence is in `centralindia`; everything else is in `southindia`.

**Template changes:**
- `docIntelLocation` parameter
- per-deployment `sku` in `modelDeployments`
- Cognitive Services User role ID corrected (`…-2e87135dc908`)

`infra/env.sh` (git-ignored) exports the identity variables and falls back to `ifconfig.me` for the IP, since `api.ipify.org` is unreachable from this machine.

**Issues and fixes:**
1. `core-20261130-1203` failed partway: all resources and 16 of 20 role assignments were created, and 4 hit `RoleDefinitionDoesNotExist` (wrong role ID). Fixed the ID, ran what-if (4 Create; the 27 Modify were server-populated values only), then redeployed with approval.
2. The handoff's `az role assignment list -g … --all` is rejected by the CLI (`--all` excludes `-g`). Used `--all` plus a case-insensitive filter on the scope instead (`infra/README.md` updated).
3. "Azure AI User" now displays as "Foundry User" (same ID).

**Verification:**
- 18 resources plus the auto-created "Application Insights Smart Detection" action group (global)
- 3 model deployments, Succeeded
- 20 role assignments, matching 07 §5.7 by client ID
- `disableLocalAuth` true on Foundry, Document Intelligence, Content Safety and Search; storage shared key off; SQL Entra-only; SQL `useFreeLimit` with `AutoPause`; Key Vault RBAC; both Function Apps Running on Flex

**Record updated:** 01 (D-030 and D-038 notes, D-039 Accepted, new D-042), A-08, 02, 04, 05 (Q-08, R-03, R-04, R-09), 07 §5.7 and history, 00, `infra/README.md`, `docs/learning/01 Microsoft Stack Concepts Explained.md`.

**Left open (manual, admin):**
1. Connect Application Insights to the Foundry project (Foundry portal → project → Tracing).
2. File the Standard quota request for `gpt-4.1-mini` and `gpt-4o` in South India.
3. The architecture document's residency section must state the D-042 exceptions.
4. R-03 (hosted agents in South India) is not checked yet.
