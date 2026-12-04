---
tags: [projects/tm-assessment, project-record]
aliases: [Change log, Project timeline]
created: 2026-11-30
---

# Change Log

> Dated timeline of the project, newest last. One line per major step, with the files touched and the decisions involved.

Related: [[00 Project Index]] · [[01 Decision Log]]

| Date | What happened | Files / decisions |
|---|---|---|
| 2026-11-20 | Microsoft agent-platform training notes taken (build approaches, channels, publishing) | Vault notes |
| 2026-11-24 | Assessment brief received; decided to build both use cases | D-001 |
| 2026-11-24 | Requirements consolidated per use case (requirements, data, numbers, build order, learning list) | UC1 / UC2 requirements notes |
| 2026-11-25 | Account and licensing research; decided on a self-provisioned tenant | D-002 |
| 2026-11-25 | UC1 design phase: assumption log, architecture draft, security and responsible AI pack skeleton | UC1 Assumption Log, UC1 Solution Architecture (Draft); D-010 to D-018 |
| 2026-11-25 | Synthetic data specification and Azure SQL schema written | UC1 Synthetic Data Specification, schema.sql; D-021 |
| 2026-11-25 | Secondary language deferred; Claude Code brief (`CLAUDE.md`) written for data generation | D-020 |
| 2026-11-25 | Leftover licence seeds remapped; holder-name normalisation rule | D-022, A-27, A-28 |
| 2026-11-25 | Stage 8 (evaluation sets) plan written | plans/stage-8-plan.md |
| 2026-11-27 | Stage 8 plan approved; synthetic data complete (341 checks, reproducible build); data preparation document written | UC1 Data Preparation; A-29 to A-35; D-023 |
| 2026-11-27 | Setup plan revised: no Copilot Studio publishing; trial sequencing; Business Premium; cost-conscious tiers | D-003, D-004, D-005, D-031 |
| 2026-11-27 | M365 tenant created; test users and groups started | D-032 |
| 2026-11-30 | SharePoint site structure and permission scheme decided; site creation in progress | D-033 |
| 2026-11-30 | Project record started in `docs/logs/`; A-02 and A-06 updated, A-36 added | D-034 |
| 2026-11-30 | Identity and access record created: personas, groups, per-app permissions (SharePoint, Teams, Dataverse, Power Automate, Copilot Studio, Azure RBAC, SQL, tools) and access tests | 07 Identity and Access Record |
| 2026-11-30 | SharePoint site `Permits` configured: libraries, department folders, Rules/Templates permissions (Contribute for policy owners) | 02 Setup Log, 07 Identity and Access Record; D-033 |
| 2026-11-30 | SharePoint access verified; Teams and mail checked; Azure subscription, budget alert, region, `rg-permits-dev` and Power Platform developer environment created; Azure CLI setup started | 02 Setup Log, 07 Identity and Access Record |
| 2026-11-30 | Local tools installed (Azure CLI, Functions Core Tools, Bicep, VS Code extensions); signed in to the tenant; CLI defaults set; resource providers registered. **Phase 2 environment setup complete**; next: core resources as Bicep | 02 Setup Log |
| 2026-11-30 | Setup values recorded (tenant domain, Business Premium, billing off, South India, subscription start, Power Platform environment). Core-resource Bicep written and compiled (not deployed): Foundry + project + 3 model deployments, AI Search, Document Intelligence, Content Safety, Azure SQL free, 2 Flex Function Apps, Key Vault, storage, Log Analytics, App Insights, identities, RBAC, diagnostics | `infra/main.bicep`, `infra/modules/functionApp.bicep`, `infra/main.bicepparam`, `infra/README.md`; 02, 07; D-035 to D-039 |
| 2026-11-30 | Ways of working set up: repo connected to the planning chat; Bicep moved into `infra/`; root `CLAUDE.md` rewritten for the whole project (data-build rules moved to `data/CLAUDE.md`); `docs/handoffs/` created with the first handoff (pre-deploy checks and core deploy) | `CLAUDE.md`, `data/CLAUDE.md`, `docs/handoffs/`, `.gitignore`; D-040 |
| 2026-11-30 | Repo confirmed as the single submission repo; "explain what and why" rule added to `CLAUDE.md`; what-and-why tables added to `infra/README.md` | `CLAUDE.md`, `infra/README.md`; D-041 |
| 2026-11-30 | Project Q&A written (15 sections, design and how-to questions up to phase 2); outdated `interview-prep-microsoft-stack.md` removed and its still-valid stack questions merged in | `docs/Project Q&A.md`; 00 |
| 2026-11-30 | **Core Azure resources deployed** (`core-20261130-1213`, after a partial first run fixed for a wrong role ID). South India checks: no Standard chat quota, Document Intelligence not offered, so chat on GlobalStandard and Document Intelligence in Central India (D-042). Models `gpt-4.1-mini`, `gpt-5-mini`, `text-embedding-3-large`; 20 role assignments verified; `docs/learning/01 Microsoft Stack Concepts Explained.md` started | `infra/main.bicep`, `infra/main.bicepparam`, `infra/outputs-dev.json`, `infra/README.md`; 01, 02, 05, 07, A-08; D-039, D-042; handoff 2026-11-30-core-infra-deploy |
| 2026-11-30 | Learning track started in `docs/learning/`: Learning Path, Concepts (moved from `docs/`), **Identity and Access Deep Dive** (Entra ID, tokens, four permission systems, RBAC, keys-off with live proof, all 20 role assignments, labs, 36 interview Q&As; checked against Microsoft Learn) | `docs/learning/00–02`; 00, Project Q&A |
| 2026-11-30 | Handoff drafted by Claude Code (planning-chat review pending): storage tightening (proposed D-043), SQL load + identity users, AI Search indexes (proposed D-044), retrieval baseline, SharePoint content, temporary index-builder roles (proposed D-045). Learning doc 03 Core Infrastructure Walkthrough written (checked against Microsoft Learn) | `docs/handoffs/2026-11-30-data-load-and-index.md`, `docs/learning/03`, `00 Learning Path` |
| 2026-11-30 | Foundry Tracing connected to Application Insights with managed-identity auth; verified (connection API, role on App Insights). Data-load handoff amended: brief traceability, ingestion from SharePoint, semantic required, precedent baseline; private-endpoint conflict raised (Q-12, D-046 pending) | 02, 07, 05; handoff 2026-11-30-data-load-and-index |
| 2026-11-30 | Learning docs rewritten for a beginner, one note per area (00 path, 01 cloud basics, 02 identity and access, 03 infrastructure); long versions moved to `docs/learning/archive/`; Q&A links and the semantic-ranker answer corrected | `docs/learning/`, `docs/Project Q&A.md`, 00 |
| 2026-12-01 | Writing guide for learning notes added; `CLAUDE.md` now points Claude Code to it; Microsoft Learn courses and a Function Apps section added to the learning notes | `docs/learning/WRITING-GUIDE.md`, `CLAUDE.md`, `docs/learning/00`, `03` |
| 2026-12-03 | Decisions accepted for the data-load handoff: D-043 (one storage account per Function App), D-044 (index design), D-045 (temporary index-builder roles by parameter), D-046 (private endpoints: stated exception, closes Q-12). New risk R-10. Handoff set to In progress. Learning note 02 got a "what we've granted so far" section | 01, 05, `UC1 Assumption Log` A-08, handoff 2026-11-30-data-load-and-index, `docs/learning/02` |
| 2026-12-03 | Data-load handoff Part A: per-app storage accounts (D-043), temporary index-builder roles by parameter (D-045), tracing role under Bicep, semantic ranker on. First deploy `core-20261203-1820` failed (semantic ranker not in South India); D-047 moves AI Search to Central India; empty search service deleted (approved); `core-20261203-1834` succeeded and verified | `infra/main.bicep`, `infra/modules/functionApp.bicep`, `infra/main.bicepparam`, `infra/README.md`; 01 (D-047, D-031 note), 02, 05 (R-09), 07, A-08 |
| 2026-12-03 | Data-load handoff A5 + Part B: old shared storage deleted; Azure SQL loaded (schema, registry, config; 22/22 checks) and 4 identity users created. Shared loader module; `make sql-allow-my-ip`, `sql-load-azure`, `sql-verify-azure`, `sql-identities`; `azure-identity` added (no existing pins changed) | `data/loaders/sql_common.py`, `load_sql_azure.py`, `load_sql_local.py`, `infra/sql/identities.sql`, `Makefile`, `requirements.*`, `docs/schema.sql` (comment); 02, 03, 07 |
| 2026-12-03 | SharePoint step split into its own handoff with background (why SharePoint, why an app registration) and proposed D-048; data-load handoff Result written (state of Azure); Project Index next steps and STATUS.md updated | `docs/handoffs/2026-12-03-sharepoint-content-and-graph-access.md`, `docs/handoffs/2026-11-30-data-load-and-index.md`, 00, `STATUS.md` |
| 2026-12-04 | Learning notes: note 02 §10 now explains *why* each role was chosen (method + options ladders for Entra, Azure, SharePoint, SQL); the "who has what" table moved to new note 02b and refreshed against live Azure (`az role assignment list`, 20 assignments + Owner); §7, §8, §11 brought up to date; new open point on the platform owner and "access control" (§3.3); 4 Q&A entries | `docs/learning/02 Identity and Access.md`, `docs/learning/02b Access Reference.md`, `docs/learning/00 Learning Path.md`, `docs/Project Q&A.md` |
| 2026-12-04 | Learning notes: new note 04 (Azure CLI: how commands work, read vs change, every command used and why, soft delete and purge); note 02b §1 traces each UC1 access statement in the brief to the permission that enforces it, with status. New Q-13 (platform owner and "access control") and Q-14 (no identity reads application packs from SharePoint) | `docs/learning/04 Azure CLI and Command Line.md`, `docs/learning/02b Access Reference.md`, `docs/learning/00 Learning Path.md`; 05 |
| 2026-12-04 | D-048 accepted: build-script app reaches the `Permits` site only (delegated `Sites.Selected`); SharePoint handoff unblocked | 01, `docs/handoffs/2026-12-03-sharepoint-content-and-graph-access.md` |
| 2026-12-04 | D-049 accepted: platform owner stays read-only, access changes through Bicep (closes Q-13). Q-14 leaning (a), tools app reads `Permits` via `Sites.Selected`; decided in Phase 3 | 01, 05, `docs/learning/02`, `02b` |
