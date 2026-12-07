---
status: Done
created: 2026-11-30
updated: 2026-12-07 (all parts done; Phase 2 closed). Earlier, 2026-12-03 (Parts A and B done; Part E moved to handoff 2026-12-03-sharepoint-content-and-graph-access). Earlier, 2026-11-30 (amended: brief traceability, document ingestion from SharePoint, semantic ranker required, language filter, quote support, upsert and freshness fields, precedent baseline, library versioning, private-endpoint conflict flagged)
drafted_by: Claude Code (option b, at the user's request); to be reviewed in the planning chat before or during execution
decisions: [D-012, D-015, D-017, D-020, D-031, D-035, D-036, D-037, D-039, D-042, proposed D-043 to D-046]
brief: [§2.4, §2.5, §2.6, §3.7, §3.9, §3.10, FR-1.7, FR-1.8, FR-1.10, FR-1.11, FR-1.12, FR-1.18, FR-1.19, FR-1.20, §5.1 item 3, §5.2, §5.4 phase 2]
---

# Handoff: storage tightening, SharePoint content, rule ingestion, indexes, retrieval baselines (closes Phase 2)

## Goal
Finish Phase 2 of the brief's indicative phasing (§5.4: "Foundations: environment, identity, data and synthetic data, retrieval index", output "running infrastructure; loaded data; retrieval baseline"):

1. **Tighten storage:** one storage account per Function App; drop the unused Queue role.
2. **Load Azure SQL:** schema, registry, config; create database users for the service identities.
3. **Put the rule documents and templates in SharePoint,** in versioned libraries.
4. **Ingest the rule documents from SharePoint into AI Search:** parse clause-level chunks with their metadata from the documents themselves.
5. **Build the precedents index.**
6. **Run the retrieval baselines:** rules (150 questions, plus score calibration on the 30 unanswerable) and precedents (20 gold cases).
7. **Remove the temporary index-builder roles;** update the record.

**Not in this handoff:**
- The Document Intelligence baseline (own handoff; field mapping is a separate design task).
- Application packs in SharePoint: they arrive through the intake API (FR-1.1) in Phase 3.
- Private endpoints: brief vs decision conflict, see "Decision needed".

## Rule of precedence for this handoff
**Where the brief states a requirement unambiguously, the brief's wording is the rule** (CLAUDE.md: the brief is the highest authority). Our own decisions only fill gaps the brief leaves open, and each such choice is marked **(decision)** with its ID. If a step can't meet a brief requirement, **STOP** and report; don't substitute a weaker rule.

## Requirements traceability (what this handoff must satisfy)

| Ref | Brief requirement (summarised) | Acceptance (brief) | Where in this handoff | Status after this handoff |
|---|---|---|---|---|
| **FR-1.7** (Must) | Ingest rule documents into AI Search, clause-level chunks, metadata: document, article, version, effective date, language, permit type | Retrieval returns only versions in force on the application date | Parts E, C0, C1, D | Met (shown by the in-force sample query and 0 superseded with the filter) |
| **FR-1.8** (Must) | Hybrid retrieval (keyword + vector) **with semantic re-ranking** and metadata filters | **Recall@5 ≥ 0.90** on the retrieval test set | C1 (semantic config required), D1 (production mode = hybrid + semantic + filters) | Measured; a miss is reported, not hidden |
| **§3.9 rule corpus** | Stored in **SharePoint, indexed to AI Search**; chunk by clause; keep version and effective-date metadata; **exclude superseded versions by filter** | — | E (SharePoint), C0 (ingest from SharePoint), D1 filter | Met |
| **§3.9 RAG 1** | Keyword + vector + **semantic ranker** + metadata filters on **permit type, language, effective date** | — | C1, D1 | Met |
| **§3.9 RAG 2** | Every finding carries document, clause ID and a quoted passage; **verify the quote exists in the index** | (§3.7 groundedness: quotes exist) | C1: `text` stored verbatim, retrievable by key | Index ready; the check itself is built with the compliance tool (Phase 3) |
| **§3.9 RAG 3** | Handle **new, updated and superseded** documents; **show index freshness** | (FR-1.18: new version searchable within 15 min; old excluded) | C0: upsert per document; `source_*` and `indexed_at` fields; freshness report in C3 | Ingestion handles all three; the admin view (FR-1.18, Should) comes later |
| **§3.9 RAG 4** | Report retrieval quality (**recall@k, precision@k**) **separately from answer quality** | — | D1, D3 | Met |
| **§3.7 retrieval test** | Recall and precision on clause lookups, **including superseded versions** | **≥ 150 labelled questions** | D1: 150 questions incl. 25 superseded-version traps | Met |
| **FR-1.10** (Must) | Answer "cannot determine" when evidence is insufficient | ≥ 90% correct abstention | D1: score calibration on the 30 unanswerable only | Partial by design: abstention is an answer-step behaviour, measured in Phase 3/4 |
| **FR-1.12** (Should) | Precedents as supporting context, **not binding rules** | Top 3 judged relevant by reviewers in 80% | C2 (separate index), D4 (top-3 vs gold) | Baseline is a proxy: gold set by a written scoring rule (A-26), not reviewers |
| **§3.9 precedents** | In AI Search; context only; **never cited as a rule** | — | C2: separate `precedents-{env}` index, never queried by `search_rules` | Met |
| **§3.9 registry / FR-1.11** | Azure SQL; **read-only views for agents**; parameterised, managed identity | Lookups read-only, parameterised, managed identity | B1, B2 (`agent_reader` on views only) | Foundation met; tools in Phase 3 |
| **FR-1.19** (Must), **BR-1.5** | Immutable audit record of every agent step | Any decision replayable | B1: ledger table verified append-only | Foundation met |
| **§3.9 templates** | SharePoint, **versioned** | — | E: upload + versioning check | Met |
| **§3.10 AI Search** | SDK or indexer; **private endpoint**; **separate index per environment** | — | SDK; `rules-{env}`, `precedents-{env}` | **Private endpoint: conflict, see "Decision needed"** |
| **§3.10 SharePoint** | Microsoft Graph or connector; **site permissions by department; sensitivity labels honoured** | — | E/C0 via Graph; permissions exist (D-033) | Labels not in this handoff (planned in 07 §5.2); flagged |
| **§2.6 identity** | Managed identities for service calls; **no shared keys or secrets in code** | — | All parts (Entra tokens only) | Met |
| **§2.6 network** | **Private endpoints for data and AI services**; encryption at rest and in transit; data stays in agreed region | — | TLS 1.2 everywhere; region per D-042 | **Private endpoints: conflict, see "Decision needed"** |
| **§2.6 data governance** | Sensitivity labels; **logs free of personal identifiers** | — | D: results files contain question IDs and chunk IDs only | Labels flagged; logs met |
| **FR-1.20** (Should) | Secondary-language documents; quality reported separately | — | `language` field and filter in place | Deferred (D-020; Q-07) |
| **§2.4 principle 3** | Least privilege | — | A (per-app storage), F (temporary roles removed) | Met |
| **§5.2** | Rebuildable from the repo | — | All scripts and definitions in the repo; no tenant data | Met |

## Decision needed (brief vs Accepted decision): private endpoints
- **Brief:** §2.6 baseline "Private endpoints for data and AI services"; §3.10 AI Search "Private endpoint".
- **Our decision:** D-031 defers private endpoints to hardening (cost), shown in the roadmap.
- **What doing it now involves:**
  - a virtual network and private DNS zones
  - about 8 private endpoints (Foundry, Document Intelligence, Content Safety, Search, SQL, Key Vault, 2 storage accounts)
  - VNet integration for both Function Apps (Flex supports it)
  - **AI Search on Basic**, because Free doesn't support private endpoints
  - a way for the builder's machine to reach the services once public access is off (VPN gateway or a jump host)
- **Rough cost:** Search Basic (~USD 75/month) + endpoints (~USD 7/month each) + VPN/jump host. That's a significant share of the USD 200 credit.
- **Options:**
  - (a) Build them now (full brief compliance; cost and complexity; slows Phase 2).
  - (b) Keep D-031: state it as an explicit exception with reason (cost in a sandbox), add the full design to the roadmap and architecture document, and mitigate with identity-only access and keys off.
  - (c) Partial: private endpoints for the most sensitive stores only (SQL, Storage, Key Vault), keep AI on public with keys off.
- **This handoff doesn't build private endpoints.** Claude Code asks the user to choose before Part A, records the choice as **D-046**, and updates A-08/R-05 accordingly. If (a) or (c) is chosen, it becomes its own handoff.

## Proposed decisions (Claude Code records them as Accepted after the user's OK)

**D-043 One storage account per Function App; no Queue role** *(decision: fills a gap; supersedes the shared storage implied by D-036)*
- **Why:** with one shared account, each app's identity has Storage Blob Data Owner over the other's deployment container.
- **Container-scoped roles don't work:** the Functions host uses its own containers in its `AzureWebJobsStorage` account.
- **Microsoft's minimum for the host** is Storage Blob Data Owner + Storage Table Data Contributor. The Queue role is only for queue or blob triggers, not used yet.
- **Cost:** pennies.

**D-044 Index design** *(brief-mandated items marked [brief]; the rest are decisions)*
- **[brief FR-1.7]** Clause-level documents with `doc_id` and `doc_title` (document), `article` and `clause_id`, `version`, `effective_from` and `effective_to` (effective date), `language`, `permit_types`. Also `status`, `title`, `clause_ref`.
- **[brief FR-1.8, §3.9]** Hybrid search (searchable `text` + `text_vector`) **plus a semantic configuration**. Filterable `permit_types`, `language`, `effective_from`, `effective_to`.
- **[brief §3.9]** Superseded versions excluded **by filter**, not by deleting them: both versions stay in the index.
- **[brief §3.9 RAG 2]** `text` stored **verbatim** (retrievable), so quotes can be verified against the index.
- **[brief §3.9 RAG 3]** Freshness and updates: `source_file`, `source_item_id`, `source_modified` (SharePoint last-modified), `source_hash` (SHA-256 of the file), `indexed_at`. Ingestion **upserts per document**: an updated file replaces its own chunks; a new version adds its chunks and the superseded version's `effective_to`/`status` come from its own document.
- **[brief §3.10]** `rules-{env}`, `precedents-{env}`.
- **(decision)** English analyzer `en.microsoft` (English only, D-020).
- **(decision)** `text_vector` 3072 dimensions (`text-embedding-3-large`, D-042), HNSW, cosine.
- **(decision)** Embedded text `"{doc_title}. {title}. {text}"` for rules; `summary` for precedents.
- **(decision)** Semantic configuration: title `title`; content `text`; keywords `doc_title`, `article`.
- **(decision)** Embeddings computed client-side for loading and the baseline. Runtime query vectorisation is deferred to the tools handoff: Free-tier Search can't use a managed identity for outbound calls, so its built-in vectorizer can't call Foundry with keys off (new risk R-10).

**D-045 Temporary admin roles switched by a Bicep parameter and removed explicitly** *(decision)*
- Parameter `indexBuilderAccess` (bool). When true, the admin gets **Search Service Contributor** (create index definitions; Owner can't, per Microsoft's Search RBAC page) and **Search Index Data Contributor** (load documents).
- **Bicep's incremental mode never deletes,** so after loading: set the parameter to false **and** delete both assignments with `az role assignment delete`, with approval (a recorded exception to CLAUDE.md rule 2).

**D-046 Private endpoints:** chosen by the user before Part A (see "Decision needed").

## Before you start
- `az account show`: PersonalProject447 tenant, "Azure subscription 1". `source infra/env.sh`.
- `az bicep build --file infra/main.bicep` compiles.
- `make venv` works; ODBC Driver 18 for SQL Server installed.
- `data/output/` exists (`make all` if not; byte-identical rebuild, seed 20261125).
- **STOP: ask the user for the D-046 choice** (private endpoints) and record it.

## Steps

### Part A: storage tightening (D-043) and temporary roles (D-045)

**A1. Bicep changes**
- `infra/modules/functionApp.bicep`:
  - Create the app's **own** storage account (Standard_LRS, `allowSharedKeyAccess: false`, no public blob access, TLS 1.2) and its deployment container.
  - Grant the app's identity Storage Blob Data Owner + Storage Table Data Contributor on it (`principalType: 'ServicePrincipal'`).
  - Make the app depend on those assignments.
  - Account names fit 3–24 lowercase alphanumerics, e.g. `stfntools<suffix13>`, `stfnintake<suffix13>`.
- `infra/main.bicep`:
  - Remove the shared `storage`, `blobService`, `deployTools`, `deployIntake` resources and both storage-role loops; remove `storageQueueDataContributor` if unused.
  - Add `indexBuilderAccess bool = true`; make `adminSearchContributor` conditional; add a conditional admin **Search Service Contributor** assignment (confirm the ID with `az role definition list --name "Search Service Contributor" --query "[0].name"`).
  - **Search: enable the semantic ranker** (`semanticSearch: 'free'`). **[brief FR-1.8]** Microsoft's tier page says it runs on Free. **If what-if or the deploy rejects it on Free, STOP**: the options are Search Basic (cost) or a recorded exception. Don't silently continue without semantic ranking.
  - Fix the comment that says semantic needs Basic.
  - **Tracing with managed identity [brief §2.6, §3.12; D-037]:**
    - **Why:** the Foundry project's Tracing connection to `appi-permits-dev` was created in the portal (2026-11-30) with auth type **Project managed identity**, not API key. So the project's system identity needs a role to send telemetry to Application Insights.
    - **What:** add a role assignment for the project identity on `appInsights`: **Monitoring Metrics Publisher** (confirmed 2026-11-30: the portal granted exactly this role when the connection was created). Look up the ID with `az role definition list --name "Monitoring Metrics Publisher" --query "[0].name"`.
    - **Bring it under Bicep:** the portal-created assignment has a random name, so Bicep's `guid()`-named one would fail with `RoleAssignmentExists`. **STOP: ask, then delete the portal-created assignment** (`az role assignment delete --assignee 8d2ce088-d96f-405c-aa1a-77f7c67e3ae6 --role "Monitoring Metrics Publisher" --scope <appi id>`) **immediately before** the A3 deploy, so Bicep recreates it. No traces flow yet, so the gap is harmless. Record it in 07.
    - The **connection itself** (`appi-permits-dev-4813`, category `AppInsights`, auth `ProjectManagedIdentity`, default) stays portal-created for now. Check whether `Microsoft.CognitiveServices/accounts/projects/connections` can declare it in Bicep; if so, propose adding it (and handle the existing one the same way).
- `infra/main.bicepparam`: `param indexBuilderAccess = true`.

**A2. What-if.** Expect:
- **Create:** 2 storage accounts (+ blob services, containers), 4 storage role assignments, 1 Search Service Contributor assignment, 1 Monitoring Metrics Publisher assignment (project identity on App Insights; recreating the portal-made one).
- **Modify:** both Function Apps; the search service (`semanticSearch`).
- **The old shared account is not deleted** (incremental mode).

**STOP: show the summary and wait for the user's yes.**

**A3. Deploy** (`core-<timestamp>`; outputs to `infra/outputs-dev.json`). If a Function App rejects the change of deployment storage in place, **STOP** and propose recreating both apps (no code is deployed yet).

**A4. Verify:**
- Both apps Running; each `AzureWebJobsStorage__accountName` points at its own account.
- Each identity has Blob Data Owner + Table Data Contributor on its **own** account only.
- `az search service show … --query semanticSearch` shows `free`.

**A5. Remove the old shared account. STOP: ask first.**
- Show its contents and the 6 role assignments scoped to it.
- After the user's yes, delete it.
- Then list any role assignments left at the deleted scope and **ask** before deleting them.

### Part B: Azure SQL (07 §5.8; brief §3.9 registry, FR-1.11, FR-1.19)

**B1. `data/loaders/load_sql_azure.py`.** Reuse the parsing and load order from `load_sql_local.py`; move shared code into a common module.
- **Entra token auth, no password:** `DefaultAzureCredential().get_token("https://database.windows.net/.default")` → pyodbc `SQL_COPT_SS_ACCESS_TOKEN` (1256). Server and database from `infra/outputs-dev.json`.
- **Retry** the first connection for up to about 2 minutes (the database may be auto-paused).
- **Never drop the database** (it's free-offer configured). If any user table exists, **STOP**.
- Apply `docs/schema.sql` (split on `GO`), load the six registry CSVs in FK order, apply `data/output/rules/config_seed.sql`.
- **Verify:**
  - row counts = CSV counts (300 / 12 / 500 / 540 / 150 / 40)
  - every `registry.v_*` view returns rows
  - masking: create `mask_probe` WITHOUT LOGIN, grant it SELECT on the table, `EXECUTE AS USER`, select `email`; expect masked. Drop the probe afterwards
  - `audit.agent_steps` is an append-only ledger (`sys.tables.ledger_type_desc`)
- Add `azure-identity` to `requirements.in` / `requirements.txt`; add `make sql-load-azure`.

**B2. `infra/sql/identities.sql`** (idempotent, in the repo):
```sql
CREATE USER [id-func-tools-dev]  FROM EXTERNAL PROVIDER;  ALTER ROLE agent_reader ADD MEMBER [id-func-tools-dev];
CREATE USER [id-func-intake-dev] FROM EXTERNAL PROVIDER;  ALTER ROLE intake_api   ADD MEMBER [id-func-intake-dev];
CREATE USER [<Foundry project identity display name>] FROM EXTERNAL PROVIDER; ALTER ROLE agent_writer ADD MEMBER [...];
CREATE USER [grp-role-platform]  FROM EXTERNAL PROVIDER;  ALTER ROLE auditor      ADD MEMBER [grp-role-platform];
```
- Get the project identity's name: `az ad sp show --id $(jq -r .projectPrincipalId.value infra/outputs-dev.json) --query displayName -o tsv`.
- Wrap each statement in `IF NOT EXISTS`.
- Verify with `sys.database_principals` and `sys.database_role_members`.
- Fix the stale example names in `docs/schema.sql`'s closing comment.
- **Gotcha:** if `FROM EXTERNAL PROVIDER` fails with a Microsoft Graph permission error, **STOP**. The fix (SQL server managed identity + Directory Readers or equivalent Graph permissions) is a Bicep change plus an Entra grant, and needs a decision.

### Part E: SharePoint content (brief §3.9: rules and templates live in SharePoint; §3.10: via Microsoft Graph or connector). **Runs before Part C.**

> **Moved (2026-12-03):** Part E, with the app registration it needs, is now its own handoff: `docs/handoffs/2026-12-03-sharepoint-content-and-graph-access.md` (proposed D-048). The text below is kept for the record; follow the new handoff.

**E1. What goes where:**
- `data/output/rules/docx/*.docx` (8) **and** `data/output/rules/pdf/*.pdf` (8) → **Rules** library (`Rules/RD-01_v1.docx`, `Rules/RD-01_v1.pdf`, … matching `source_path`).
- `data/output/templates/examples/*` (9) → **Templates** library.

**E2. STOP: ask the user to choose the method.** This choice also decides how Part C0 reads SharePoint.
- **(a) Script via Microsoft Graph with an app registration** (recommended: brief §3.10 names Graph; rebuildable, §5.2). One app registration `app-permits-ingest-dev`, **delegated** permissions `Sites.ReadWrite.All` (upload, as the admin) or, tighter, **application** permission `Sites.Selected` granted to the `Permits` site only; device-code sign-in for the builder. No client secret stored (device code or certificate in Key Vault). Recorded in 07 §5.1/§5.7.
- **(b) Manual browser upload** by the admin, with a checklist generated from the files; Part C0 then still needs (a) to *read* the files.
- **(c) Microsoft 365 / PnP CLI**: these now also need an app registration, so they're no simpler than (a).

**E3. Versioning [brief §3.9 "Templates: versioned"; FR-1.18 "version, supersede"]:** confirm library versioning is on for Rules and Templates (major versions), via Graph or library settings. If off, turn it on (SharePoint configuration, recorded in 02).

**E4. Verify:**
- The file list in each library matches the source folders (names and SHA-256 of downloaded copies).
- A rule PDF carries the footer "Exercise content: fictional data."
- Department permissions are unchanged (D-033).

### Part C: AI Search: ingestion and indexes (FR-1.7, FR-1.8, §3.9, §3.10; D-044)

**C0. Rule ingestion from the documents (FR-1.7).** `src/ingest/rules_ingest.py`:
- **Source = the SharePoint Rules library [brief §3.9]**, read through Microsoft Graph with the identity from E2. A `--source local` option for tests reads `data/output/rules/docx/` with the same code path after download.
- **Parse each DOCX:**
  - **document:** `doc_id` and `doc_title` from the Title paragraph (`RD-01: Environmental NOC Regulation`)
  - **document metadata table:** `Version` → `version`; `In force from` → `effective_from`; `In force until` → `effective_to` (`until replaced` → null); `Status` → `status`
  - **each `Heading 2` "Article N. Title"** starts a clause: `article`, `title`, `clause_id = "{doc_id} Art.{N}"`, `clause_ref = "{clause_id} {version}"`
  - **"Applies to: …" line** → `permit_types` (map "PT-1 Environmental NOC" → `PT-1`, "PT-2 Groundwater well permit" → `PT-2`)
  - **the following paragraph(s)** → `text`, verbatim
  - **language** → `en` from the document (English only, D-020; Q-07)
  - **`id`** = `{doc_id}-{version}-Art{N}`, the same key scheme as `chunks.jsonl`
  - `page` from the PDF twin if needed, otherwise omit; `source_file`, `source_item_id`, `source_modified`, `source_hash` from SharePoint
- **Test against the answer key** (`tests/test_rules_ingest.py`): the parser's output must match `data/output/rules/chunks.jsonl` **on every field FR-1.7 lists**, for all 60 clause versions. If it doesn't, fix the parser. Never "fix" the expected data.
- **Upsert semantics [§3.9 RAG 3]:**
  - re-ingesting an unchanged file (same `source_hash`) is a no-op
  - a changed file replaces that document version's chunks (delete by `source_item_id`, then upload)
  - a new version file adds its chunks; the old version stays and is excluded by date filter

**C1. Index definitions as code:** `src/search/indexes/rules.json`, `src/search/indexes/precedents.json`, named `rules-{env}` / `precedents-{env}` at build time.
- **Rules fields:**
  - `id` (key)
  - `doc_id`, `doc_title`, `article`, `clause_id`, `clause_ref`, `title`, `version`, `status`, `language`: filterable, retrievable; `title`, `doc_title` searchable
  - `effective_from`, `effective_to`: `Edm.DateTimeOffset`, filterable, sortable
  - `permit_types`: `Collection(Edm.String)`, filterable
  - `text`: searchable, `en.microsoft`, **retrievable verbatim**
  - `text_vector`: 3072, HNSW, cosine
  - `source_file`, `source_item_id`, `source_modified`, `source_hash`, `indexed_at`, `page`
- **Semantic configuration** (required): title `title`; content `text`; keywords `doc_title`, `article`.

**C2. Precedents (§3.9, FR-1.12):** `src/search/build_precedents.py` loads `data/output/precedents/precedents.jsonl` (precedents are generated decision summaries, not SharePoint documents; §3.9 stores them in AI Search).
- **Fields:**
  - `id`, `decision_id`, `permit_type`, `outcome`, `activity`, `decision_date`, `language`, `usage`, `cites_superseded`, `district`
  - `clauses_cited`, `key_factors`: collections; `key_factors` searchable
  - `summary`: searchable + `summary_vector` (3072); semantic configuration on `summary`
- **Never queried by `search_rules`** (context only).

**C3. Build and verify** (`src/search/build_indexes.py`, runs as the admin via `DefaultAzureCredential`):
- Create or update both indexes; ingest rules (C0) and precedents (C2); embed with the Foundry `embedding` deployment (Entra token; batches); dates as `YYYY-MM-DDT00:00:00Z`.
- **Verify:**
  - counts 60 / 60
  - storage within Free's 50 MB
  - **in-force sample:** a PT-1 query on buffers dated 2026-06-30 returns RD-01 Art.6 **v1** (300 m); dated 2026-07-01 returns **v2** (500 m) **[FR-1.7 acceptance]**
  - **quote support:** fetching a document by `id` returns `text` identical to the source
- **Freshness report [§3.9 RAG 3]:** for each rule document, the SharePoint `source_modified` and `source_hash` vs the indexed values → "fresh" or "stale". Print it and save it with the baseline results (the FR-1.18 admin view later reuses it).
- **Update test [§3.9 RAG 3]:** re-run ingestion with no changes and confirm 0 uploads (no-op).

### Part D: retrieval baselines (§3.7 retrieval test, §3.9 RAG 4, FR-1.8, FR-1.10, FR-1.12; 06 Evaluation Log)

**D1. Rules: `eval/retrieval_baseline.py`** (read-only on the index):
- **Modes:** keyword, vector, hybrid, **hybrid + semantic (production mode [brief FR-1.8])**.
- **Each mode with and without the filter [brief §3.9: permit type, language, effective date]:**
  `permit_types/any(p: p eq '<type>') and language eq '<lang>' and effective_from le <date> and (effective_to eq null or effective_to gt <date>)`
- **k = 5. Metrics:**
  - **recall@5** and **precision@5** [brief §3.9 RAG 4, §3.7]
  - hit@5, MRR
  - **superseded rate:** questions with any chunk not in force on the question's date in the top 5
  - **trap rate:** the 25 superseded-version trap questions with a `superseded_trap_ids` chunk in the top 5 [§3.7 "including superseded versions"]
- **Unanswerable (30):** top-1 score distribution vs answerable, for an abstention threshold later. **FR-1.10's 90% abstention is measured on the answer step (Phase 3/4), not here.**
- **Output:** `eval/results/retrieval-baseline-<date>.json` (question IDs, chunk IDs, scores, metrics; **no personal data** [§2.6]) + Markdown summary.

**D2. Targets come from the brief:**
- **Recall@5 ≥ 0.90** on the production mode (hybrid + semantic + filters) [FR-1.8].
- **No superseded version returned with the filter on** [FR-1.7 acceptance: "only versions in force on the application date"].
- precision@5 reported (no numeric target in the brief).
- **If either target is missed:** STOP, report failing questions grouped by cause, and propose changes as a decision. Never lower a target or drop questions.

**D3. Record in 06:**
- data version (seed, `chunks.jsonl` SHA-256, SharePoint file hashes)
- index definition hashes
- embedding model and version
- embedded-text template
- semantic configuration
- modes, k
- results for every mode, including misses [§5.2]

**D4. Precedents (FR-1.12): `eval/precedent_baseline.py`.**
- For the 20 cases in `data/output/eval/precedents_gold.jsonl`, query `precedents-dev` (hybrid + semantic, filtered by permit type) and compare the top 3 with the gold top 3: share of cases with ≥ 2 of 3 relevant, plus mean overlap.
- **Report it as a proxy:** the brief's acceptance is "judged relevant by reviewers in 80% of cases"; our gold comes from a written scoring rule (A-26). Reviewer judgement is part of user acceptance later.
- Record in 06.

### Part F: remove the temporary roles (D-045)
- Set `indexBuilderAccess = false`; what-if shows **no deletes** (incremental mode).
- **STOP: ask, then delete** the two admin Search assignments (`az role assignment delete --assignee <admin object id> --role "<role>" --scope <search id>`).
- **Verify:** they're gone. Querying the index as the admin now returns **403**, which is expected (IAM deep dive Lab L6; record it there). Re-enable through the parameter for future re-indexing.

## Stop points (summary)
1. **D-046** private-endpoint choice (before Part A).
2. **What-if before every deploy** (A2, F).
3. **Semantic ranker** rejected on Free (A1).
4. **Before deleting** the old storage account and leftover role assignments (A5), and the temporary Search roles (F).
5. **SQL database not empty** (B1); `FROM EXTERNAL PROVIDER` Graph error (B2).
6. **SharePoint method and app registration** (E2).
7. **Parser doesn't match the answer key** after reasonable fixes (C0): report, don't weaken the test.
8. **A brief target missed** (D2).
9. **Anything that costs more than pennies** (CLAUDE.md rule 3).

## Done when
- D-046 is recorded.
- Both Function Apps use their own storage accounts; the old account and the Queue roles are gone.
- Azure SQL: schema, registry and config loaded; counts, views, masking and ledger verified; 4 identity users in their roles.
- Rules and templates are in versioned SharePoint libraries.
- `rules-dev` is built **from the SharePoint documents** by the parser, which matches the answer key 60/60; `precedents-dev` has 60 documents; semantic configuration present; in-force sample passes; freshness report produced; the re-ingest no-op is shown.
- Rules baseline (all modes) and precedent baseline are in 06, against the brief's targets.
- The temporary Search roles are removed and the parameter is set to false.

## Record
- **01:**
  - D-043, D-044, D-045, D-046 Accepted (or as amended)
  - correct D-031's semantic-ranker note
  - if D-046 = (b), record the private-endpoint exception explicitly (brief §2.6 / §3.10 vs sandbox cost)
- **02:**
  - deployment history
  - storage change
  - SQL load
  - SharePoint uploads and versioning
  - the app registration (if created)
  - indexes
- **03 Data Record:** what was loaded where, from which data version and file hashes.
- **06:** rules and precedent baseline runs.
- **07:**
  - §5.7: per-app storage roles; Queue roles removed; Search Service Contributor added then removed
  - §5.8: the four SQL users Implemented
  - §5.1/§5.2: the app registration and its Graph permission
  - change history
- **05:**
  - new R-10 (runtime query vectorisation on Free Search)
  - R-05 if costs change (D-046)
  - sensitivity labels still open (§3.10, §2.6)
- **A-08:** network part of residency/exception, if D-046 = (b).
- **04:** one line. **00:** Phase 2 status; next is the Document Intelligence baseline handoff.
- **Learning docs:**
  - IAM deep dive §7 (storage, Search roles, the app registration), Lab L6 result
  - Concepts doc: index, chunk, vector, HNSW, hybrid, semantic ranker, Graph, app registration permissions, contained SQL users
  - Doc 03 §4.4, §4.10
  - New deep dive: "SQL, SharePoint ingestion and AI Search"
- `infra/README.md`: per-app storage; `indexBuilderAccess`; the SQL identities script; how to run ingestion and the baselines.

## Result (filled in by Claude Code)

**Status:** In progress (2026-12-03). Parts **A** and **B** done. Part **E** moved to handoff `2026-12-03-sharepoint-content-and-graph-access` (Open). Parts **C**, **D**, **F** wait for it, because rule ingestion (C0) reads the documents from SharePoint.

### Decisions (01 Decision Log, all Accepted 2026-12-03)
| ID | What | Why |
|---|---|---|
| D-043 | One storage account per Function App; no Queue role | The two apps can't touch each other's code (§2.4 principle 3; keeps D-036's separation) |
| D-044 | AI Search index design (fields, filters, semantic configuration, 3072-dim vectors, freshness fields) | FR-1.7, FR-1.8, §3.9 RAG requirements |
| D-045 | Temporary admin Search roles switched by Bicep parameter `indexBuilderAccess`, then deleted explicitly | Nobody keeps write access to "the law" (BR-1.7, §2.4 principle 3); Bicep never deletes |
| D-046 | No private endpoints in the sandbox: stated exception, design in the roadmap (closes Q-12) | Cost (D-031); risk reduced by identity-only access (D-037) |
| D-047 | AI Search moved to Central India | Semantic ranker (FR-1.8, Must) isn't offered in South India |

Also: new risk **R-10** (05; Free Search can't call the embedding model with a managed identity, so our code embeds queries). R-09 materialised again and closed. A-08 now lists all residency and network exceptions. D-031 has a correction note (the semantic ranker didn't need Basic; it needed a supported region).

### Part A: what changed in Azure, in order
1. **Microsoft Learn checks before editing Bicep:**
   - Functions host storage minimum: Blob Data Owner + Table Data Contributor; Queue only for blob triggers ("Manage connections in Azure Functions").
   - Semantic ranker free plan "available on all pricing tiers" ("Enable or disable semantic ranker").
   - Search Service Contributor is needed to create indexes; Owner "can't create search objects" ("Connect using Azure roles").
2. **Bicep changes:**
   - `modules/functionApp.bicep` now creates each app's own storage account, `deploy` container and two roles, and the app waits for them.
   - `main.bicep`: removed the shared storage account and its 6 roles; added `indexBuilderAccess` (two conditional admin Search roles); `semanticSearch: 'free'`; the Foundry project's **Monitoring Metrics Publisher** on App Insights (tracing role, previously made by the portal); later `searchLocation`.
   - `main.bicepparam`: `indexBuilderAccess = true`, `searchLocation = 'centralindia'`.
3. **Deleted with approval:** the portal-made tracing role (so Bicep could own it).
4. **`core-20261203-1820`: failed (partial).** Search: "Semantic Search is not available in 'southindia' region". Everything not depending on Search succeeded (incl. the tracing role). My deploy command then blanked `infra/outputs-dev.json`; restored from `core-20261130-1213`, and the README's command now saves outputs only on success.
5. **D-047 recorded; the empty South India search service deleted with approval** (0 indexes, 0 documents checked first). A resource can't change region, and one Free service per subscription.
6. **`core-20261203-1834`: succeeded.** What-if: 16 Create, 2 real Modify (Function App storage), 17 server-populated Modify, 3 Ignore.
7. **Verified:**
   - Search in Central India, Free, `semanticSearch: free`, keys off, running.
   - Both Function Apps Running, each on its own account (`deploy` URL and `AzureWebJobsStorage__accountName`).
   - Each identity has Blob Data Owner + Table Data Contributor on its own account only; shared keys off, no public blob access, TLS 1.2.
   - Search roles: Index Data Reader for the tools identity and the Foundry project; admin Index Data Contributor + Service Contributor (temporary).
8. **A5: the old shared account `stpermitsdevumnsbntb` deleted with approval** (held only the two empty deploy containers); no orphaned role assignments.

### Part B: Azure SQL
- **Code:**
  - `data/loaders/sql_common.py`: shared schema, load and check steps (the local loader now uses it too).
  - `data/loaders/load_sql_azure.py`: Entra token auth, retries while the database resumes, never drops the database, refuses if user tables exist; `--verify-only`, `--identities`.
  - `infra/sql/identities.sql`: idempotent, placeholders filled from `outputs-dev.json` and Entra.
  - Makefile: `sql-allow-my-ip`, `sql-load-azure`, `sql-verify-azure`, `sql-identities`.
  - `azure-identity` added to requirements; no existing pin changed; 13 tests pass.
- **`make sql-allow-my-ip`** (approved exception to CLAUDE.md rule 2, for travel): `BuilderMachine` = current IP.
- **`make sql-load-azure`: 22/22 checks pass.**
  - Rows: 300 applicants, 12 protected areas, 500 sites, 540 licences, 150 prior decisions, 40 open cases.
  - The 4 views return rows (30 applicants with a refusal, 12 with open enforcement).
  - Config 11 / 7 / 3 / 14.
  - Email, national ID and phone masked for a user without UNMASK.
  - `audit.agent_steps` = `APPEND_ONLY_LEDGER_TABLE`.
- **`make sql-identities`: 4/4.** `id-func-tools-dev` → `agent_reader`; `id-func-intake-dev` → `intake_api`; Foundry project identity → `agent_writer`; `grp-role-platform` (group) → `auditor`. `FROM EXTERNAL PROVIDER` worked without extra Graph permissions; a re-run is a no-op.
- `docs/schema.sql`: closing comment now lists the real identity names (comment only).

### Azure as of 2026-12-03 (resource group `rg-permits-dev`)
| Resource | Region | State |
|---|---|---|
| Foundry `aif-permits-dev-…` + project `proj-permits-dev`; `chat-small`, `chat-large` (GlobalStandard, D-042), `embedding` (Standard) | South India | Unchanged since 2026-11-30; tracing role now Bicep-managed |
| Document Intelligence `di-permits-dev-…` | Central India (D-042) | Unchanged |
| Content Safety `cs-permits-dev-…` | South India | Unchanged |
| **AI Search `srch-permits-dev-…`** | **Central India (D-047)** | **New** service: Free, semantic ranker on, **no indexes yet** |
| Azure SQL `sql-permits-dev-…` / `sqldb-permits-dev` | South India | **Loaded**; 4 identity users |
| Function Apps `func-tools-…`, `func-intake-…` (Flex) | South India | Running, **no code yet**; each on its **own** storage (`stfntools…`, `stfnintake…`) |
| Managed identities `id-func-tools-dev`, `id-func-intake-dev` | South India | Unchanged |
| Key Vault, Log Analytics, App Insights | South India | Unchanged (no secrets stored) |

**Role assignments:** 20 while `indexBuilderAccess = true`: tools 6, intake 2, Foundry project 3, admin 6, `grp-role-platform` 3. Details in 07 §5.7.

### Part C: done (2026-12-06)
- C0: `src/ingest/rules_ingest.py` parses the DOCX (+ PDF twin for `page`) from SharePoint `Rules` through `app-permits-ingest-dev`; `tests/test_rules_ingest.py` 18/18; SharePoint source also 60/60 on all 16 fields (SharePoint's .docx metadata changes don't touch `word/document.xml`).
- `effective_to` = first day no longer in force (document's "until 30 June 2026" → `2026-07-01`), as in the answer key.
- C1: `src/search/indexes/rules.json`, `precedents.json`. One field beyond the C1 list: `source_path` (the PDF a citation links to, for `page`).
- C2/C3: `src/search/build_precedents.py`, `src/search/build_indexes.py`, `src/common/azure_ai.py` (REST + Entra tokens, no SDK).
- **Build (2026-12-06):** both indexes created; rules 8 files → 60 chunks, precedents 60; 4.8 MB of 50 MB; verbatim text 60/60; freshness 8/8 fresh (`eval/results/freshness-rules-dev.json`).
- **In-force check, first run failed, then corrected:** the first version took the top hit of a *hybrid* query and got `RD-06-v1-Art2` ("Measuring the distance", which also talks about the buffer and points to RD-01 Art. 6) on both dates. The date filter itself was right: only the in-force version of RD-01 Art.6 ever appeared. Corrected check, not weakened: it uses the configured query (hybrid + semantic, FR-1.8) and adds a stronger test, that the out-of-force version is absent from the top 5. Result: 2026-06-30 → `RD-01-v1-Art6` top, v2 absent; 2026-07-01 → `RD-01-v2-Art6` top, v1 absent. Ranking quality across all questions is measured in Part D.
- **Update test:** second run: 8 files unchanged, 0 chunks and 0 precedents uploaded (no embedding cost).

### Part D: results (2026-12-07)
- `eval/retrieval_baseline.py`: 150 questions × 4 modes × filter on/off. **Production mode (hybrid + semantic, filtered): recall@5 0.957 ✅ (≥ 0.90, FR-1.8), superseded 0 ✅ (FR-1.7), traps 0.** Without the filter, 96–100% of the 25 traps pull in the old 300 m clause: the filter is what keeps superseded versions out. 06 RB-001, RB-002.
- Fixed before the run: 30 cross-cutting questions have `permit_type: "any"`; the filter then leaves out the permit-type condition (the first draft would have searched for a permit type named "any").
- 9 misses in production mode, grouped in 06 RB-001. Targets met, so no stop; the buffer misses are worth fixing in the tools handoff (the most common finding).
- `eval/precedent_baseline.py`: **≥ 2 of 3 expected: 0.30**, well below the 80% the brief's reviewer-judged acceptance implies (proxy). Not tuned to the gold (that would overfit 20 cases); causes and options recorded as **Q-16** for a decision. 06 PB-001.
- Semantic queries used this month: about 360 of the free 1,000 (330 in this baseline, 20 precedents, ~10 in Part C). One more full retrieval run fits; plan re-runs with that in mind.

### Part F: results (2026-12-07)
- **D-051 (new, accepted):** the admin keeps read-only **Search Index Data Reader** in dev (parameter `builderReadAccess`), so the tools can be run locally and evaluations re-run from the laptop. The write roles stay temporary (D-045).
- `core-20261207-1245`: what-if 1 Create (the reader role), 0 Delete; succeeded. The reader was added **before** the write roles were removed, so read access had no gap.
- `indexBuilderAccess = false`; both admin write roles deleted with `az role assignment delete` (approved). The user ran the two commands in their own terminal because the command-approval check kept failing with a technical error.
- Verified: Search role list = 3 × Search Index Data Reader (tools, Foundry project, admin); no writers. Access probe: query **200** ✅, document write **403** ✅.
- **Finding:** re-sending `rules-dev`'s own definition (a no-op PUT) was **allowed**. Index definitions are a management permission (`Microsoft.Search/searchServices/*`) and the admin is subscription **Owner** (`*`), so Search Service Contributor was never needed for the admin; D-045's premise "Owner can't" was wrong (corrected in D-045, 07, notes 02, 03, 05, 02b, `main.bicep` comment). The protection that matters holds: the admin can't write documents.
- Differs from the original F text ("querying as the admin returns 403"): with D-051, queries still work; writes return 403.

### Still to do
1. ~~SharePoint handoff~~ done 2026-12-06 · ~~Part C~~ done 2026-12-06 · ~~Part D~~ done 2026-12-07 · Part F done 2026-12-07.
2. **Before any SQL session while travelling:** `make sql-allow-my-ip`.
3. ~~Close-out~~ done 2026-12-07: learning note 05 (AI Search, §9), `eval/README.md`, Learning Path, 7 Q&A entries, Project Index (Phase 2 done), STATUS.md.
