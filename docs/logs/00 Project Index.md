---
tags: [projects/tm-assessment, project-record]
aliases: [Project record, Project index, TM assessment index]
created: 2026-11-30
---

# Project Record: Index

> Running record of the Tech Mahindra end-to-end assessment: an agentic permit/NOC processing solution (UC1) and an environmental monitoring-to-action solution (UC2) on Microsoft's agent stack. It records **what** was done, **when**, **why** (including rejected options) and **what changed**, so the whole lifecycle can be traced.

## Current status (update at each phase change)
| Item | Status |
|---|---|
| Phase | 2. Foundations, **in progress**. Core Azure resources deployed (2026-11-30); storage split per app, AI Search moved to Central India with semantic ranker, **Azure SQL loaded** (2026-12-03). SharePoint content, indexes and baselines next |
| UC1 design docs | Drafted (architecture, assumptions, security pack) |
| UC1 synthetic data | **Complete** (2026-11-27): 341 checks pass, reproducible build. Registry loaded into Azure SQL (2026-12-03) |
| Microsoft tenant + Azure | Tenant, users and groups, SharePoint site, Power Platform environment, core resources. Residency exceptions D-042, D-047; network exception D-046. Full state as of 2026-12-03: Result section of handoff `2026-11-30-data-load-and-index` |
| Agents, tools, workflow | Not started |
| Evaluation | Not started (sets ready) |
| UC2 | Not started (requirements summarised) |

## Next steps (as of 2026-12-06)
1. **Handoff `docs/handoffs/2026-12-03-sharepoint-content-and-graph-access.md` (Done 2026-12-06).** App `app-permits-ingest-dev` (write on `Permits` only, D-048, D-050), 25 files uploaded and verified, versioning on (major, 500). E4 passed: `reviewer.gw` reads `Rules`, is refused `Applications/air_industrial`. **Next: Part C of the data-load handoff.**
   - **Part C done (2026-12-06):** `rules-dev` (60, from SharePoint) and `precedents-dev` (60) built and checked; re-run no-op. Part D done (2026-12-07): rules recall@5 0.957, superseded 0 (targets met); precedents proxy 0.30 (Q-16). **Next: Part F** (remove temporary Search roles, approval needed), then Phase 2 close-out. Q-15 (automatic re-index on rule change) waits for Phase 3. Earlier status, kept for the record: code written and tested locally first. Parser `src/ingest/rules_ingest.py` matches the answer key 60/60 on 16 fields (local and SharePoint source; `tests/test_rules_ingest.py` 18/18). Index definitions `src/search/indexes/*.json`, helpers `src/common/azure_ai.py`, `src/search/build_precedents.py`, `src/search/build_indexes.py`. **Next action:** user approves the build (`.venv/bin/python -m src.search.build_indexes`; Free tier, embeddings < €0.01), then the re-run no-op, then record. Nothing committed yet. Recap for the user: `docs/learning/_Today 2026-12-06 (temporary).md`.
2. **Handoff `docs/handoffs/2026-11-30-data-load-and-index.md` (In progress):** Parts A and B done; **C** (ingest rules from SharePoint, build `rules-dev` and `precedents-dev`), **D** (retrieval and precedent baselines, recall@5 ≥ 0.90), **F** (remove temporary Search roles) wait for step 1.
3. Manual (admin, portal): file the Standard quota request for `gpt-4.1-mini` and `gpt-4o` in South India (D-042).
4. While travelling: run `make sql-allow-my-ip` before any Azure SQL work (your public IP changes).
5. Then: Document Intelligence baseline (own handoff); quality check of `gpt-5-mini` as the large tier (D-042); architecture document residency and network section (D-042, D-046, D-047).
6. Housekeeping: mark users, groups and MFA as Implemented in [[07 Identity and Access Record]]; fill the Power Apps Developer Plan start date in [[02 Environment and Setup Log]]; commit the work so far (nothing under `infra/`, `docs/logs/`, `docs/handoffs/` is committed yet).

## Record documents (this folder)
| File | Holds |
|---|---|
| [[01 Decision Log]] | Every significant choice: context, options, decision, reasons, consequences |
| [[02 Environment and Setup Log]] | What was created in M365, Azure and Power Platform, when, and how |
| [[03 Data Record]] | Status and history of the synthetic data (points to the full data docs) |
| [[04 Change Log]] | Dated timeline of the project |
| [[05 Open Questions and Risks]] | Questions for the assessment owner; live risks |
| [[06 Evaluation Log]] | Every evaluation run, with data, prompt and model versions |
| [[07 Identity and Access Record]] | Users, groups, roles and permissions in every app, with status and access tests |

## Project documents (`docs/`)
| File | Holds |
|---|---|
| [[UC1 Solution Architecture (Draft)]] | Deliverable 1 (draft) |
| [[UC1 Assumption Log]] | All assumptions A-01 onward |
| [[UC1 Synthetic Data Specification]] | The data plan |
| [[UC1 Data Preparation]] | Deliverable 4: what data exists and why |
| `schema.sql` | Azure SQL schema |
| `docs/learning/` → start at [[00 Learning Path]] | Beginner learning notes, one per area: [[01 Microsoft Cloud Basics]], [[02 Identity and Access]], [[03 Infrastructure and Core Resources]]. Older long versions in `learning/archive/` |
| Repo root `infra/` | Bicep for the core Azure resources (D-035) |
| `docs/handoffs/` | Build tasks from the planning chat for Claude Code (D-040) |
| Repo root `CLAUDE.md`, `data/CLAUDE.md` | Rules for Claude Code: project-wide, and the data build |
| `plans/stage-8-plan.md` | Evaluation-set plan |
| [[Project Q&A]] | Model questions and short answers on every design decision and how-to, by area; updated each phase |
| Repo root `STATUS.md`, `data/README.md` | Build log and rebuild guide (outside this folder) |

Not yet in `docs/`: UC1 Security and Responsible AI Pack (Draft), UC1/UC2 requirements notes. Add them when they're copied in.

## How this record is maintained
- **Decisions** get the next `D-0nn` number and are never deleted. A changed decision gets a **new** entry with `Supersedes: D-0xx`, and the old one is marked `Superseded by D-0yy`.
- **Assumptions** stay in [[UC1 Assumption Log]]; decisions link to them by ID.
- **Every major step** gets a line in [[04 Change Log]], with the date and the files it touched.
- **Access changes** (users, groups, roles, permissions) go in [[07 Identity and Access Record]]: update the status column and add a change-history line.
- **No secrets:** no passwords, keys, card or tax details.
