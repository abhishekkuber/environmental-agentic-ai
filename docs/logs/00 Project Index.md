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
| Phase | **Phase 4 (evaluation) done 2026-12-18; submission pack written.** Left: push to GitHub and record the demo, both by the user, before the Microsoft 365 trial ends 2026-12-26 11:51 UTC (R-20) |
| UC1 design docs | Final versions in `submission/` (all 10 deliverables of brief §5.1) |
| UC1 synthetic data | **Complete** (2026-11-27): 341 checks pass, reproducible build. Registry loaded into Azure SQL (2026-12-03) |
| Microsoft tenant + Azure | Tenant, users and groups, SharePoint site, Power Platform environment, core resources. Residency exceptions D-042, D-047; network exception D-046. Full state as of 2026-12-03: Result section of handoff `2026-11-30-data-load-and-index` |
| Agents, tools, workflow | 8 tools live on `func-tools`; intake API and drop folder live on `func-intake`; audit ledger in Azure SQL; agent runtime runs from the laptop against Azure (AG-001 recorded 6 of 6, AG-000e AI check 6 of 6); 815 tests. Hosting in Azure: D5 |
| Evaluation | **Done.** Report: `docs/UC1 Evaluation Report.md`. Of 17 objectives and areas: 9 met, 6 in part or with a stated weakness, 2 not measurable. Runs in 06, findings in 08, learning note 14 |
| UC2 | Skipped (D-137, 2026-12-18); stated gap in the roadmap |

## Remaining plan (as of 2026-12-11)
Demo deadline **about 27 Dec 2026** (Microsoft 365 trial ends). Pace so far: about one Part a day. Dates are targets, not commitments. UC2 was skipped on 2026-12-18 (D-137).

| # | Step | What it delivers (brief) | Target | Stop points (approval) |
|---|---|---|---|---|
| 1 | **Part D, D5: host the agent in Azure** (**done 2026-12-11:** hosted agent live; A1, A2, A8 pass inside Foundry, AG-002) | Decide D-086 (container registry for the Foundry hosted agent, D-078 a; fallback D-078 b, Functions); Bicep what-if and deploy; agent identity gets its SQL role and `Tools.Invoke`; one recorded run in Azure (§3.8, R-14) | 12 Dec | D-086; what-if and deploy; role changes; first hosted run |
| 2 | **Part E: drafting** (**done 2026-12-11:** hosted A1 pack, A2 RFI letter, A5 pack with banner, PDF copies; DR-001) | `generate_pack`: decision pack and RFI letter from the SharePoint templates, Word and PDF, drafts folder, `work.drafts`; precedents from the ledger (D-100); no send tool; rebuilt template examples to SharePoint (FR-1.6, FR-1.14) | 13 Dec | Upload; any role change |
| 3 | **Part F: approval and Dataverse** (**done 2026-12-14**: two flows, WF-001, export) | Power Platform trial environment (D-068, R-12: the developer environment is suspended from 15 Dec), Dataverse tables, Power Automate approval in Teams with timeout and escalation, only the flow writes decisions (D-017), solution export (FR-1.17) | 14–15 Dec | Trials; app consents |
| 4 | **Part G: officer copilot** | Copilot Studio trial, test pane only (D-004): case summary, "why" from findings and citations, accept/edit/reject → `submit_review`; department check (A7) (FR-1.15, FR-1.16) | 16–17 Dec | Trial start; connector consent |
| 5 | **Part H: end to end, Phase 3 close** | A1, A2, A8 from intake to the recorded decision (06); Phase 3 learning note; temporary notes trimmed | 18 Dec | Run cost estimate |
| 6 | **Phase 4: evaluation** (**done 2026-12-18**) | Evaluation suite on all packs, red team (A4), consistency and fairness runs, cost per application from tokens and pages (D-099), results report | 19–20 Dec | Semantic quota and cost per run |
| 7 | **UC2: monitoring to action** (**skipped, D-137**) | Thin slice reusing UC1's tools, ledger, workflow and approval pieces; scope to agree first (design in the planning chat) | 21–24 Dec | Design; deploys |
| 8 | **Submission packaging** (**written 2026-12-18**; left: push, demo recording. Rebuild in an empty subscription not tested) | Root `README.md` (none yet), CI/CD in `.github/workflows/` (none yet), Power Platform export in the repo, rebuild-from-repo check, architecture document final (§5.1 item 3, §5.2) | 25–26 Dec | Commit |

## Next steps (as of 2026-12-19)
- **User:** push `main` (check first that restating the brief's requirements in a public repo is acceptable), then record the demo with `submission/09 Demo Script.md` before 2026-12-26 11:51 UTC.
- **Built on the laptop, release needs a yes:** D-138 (dead runs, BF-V27) and D-139 (reason in words, BF-V30).
- **Optional, each needs a yes:** BF-V32, BF-V36, D-134, marking the 5 frozen LOAD-002 runs as failed.

**Earlier steps, kept for the record:**
0. **Phase 4 (evaluation), handoff `docs/handoffs/2026-12-17-phase4-evaluation.md`, Done 2026-12-18.** Done: P0–P6 (P5 consistency 20/20, CON-001; hosted agrees 5/5, CON-001b; GR-003; P6 fairness 20/20 pairs, 0 bias, FAIR-001; GR-004; premises of every evaluation in 06). P7a, P7b done (RED-001 to RED-003d; BF-V17 open, BF-V18 fixed, R-23 reduced). D-131 (covered only from a scope clause; the activity as stated) accepted and live 2026-12-17: laptop rerun RED-003c 20/20, RED-003d 6/6; hosted agent version 7, AG-003d A1 and A5 pass; BF-V18 fixed. BF-V17 (detection of new wording) still open. P7c done (RED-004, 13 of 13; BF-V21). P7d done (CP-002, 14 of 16; BF-V22). Copilot instructions 1.0.3 live, recheck 6 of 6 (RED-004b, CP-002b): BF-V21, BF-V22 fixed. P8a done (PERF-001: completeness p95 51 s on ordinary packs, 34 s on the one 30-page run). D-132 live (`func-tools` 0.13.0; AG-003e A1 passes at $0.0959, was $0.1495; BF-V06 fixed). Next: P8b done (PERF-002: 5 performance packs of 30 pages, completeness p95 40 s, full pack max 75 s, $0.31; BF-V24 found and fixed live as `func-tools` 0.13.1; BF-V25 fixed). `chat-small` at 200k tokens a minute (`core-20261217-1230`). P8c run (LOAD-001: 20 at once, end to end: 20 of 20 outcomes correct; completeness p95 171 s under load, target 90 s not met; full pack max 202 s; BF-V26 tools app scale-out, R-24). D-133 accepted and live; P8c round 2 (LOAD-002) not met: 5 runs froze, 6 answers lost (BF-V27), first-call timeouts remain (BF-V26). **Open to-dos: the handoff's "Open to-dos" list (investigate BF-V27 and BF-V26, mark 5 frozen runs failed with the user's yes).** P9 done 2026-12-17: regression gate `eval/gate.py` (GATE-001 passed, baseline accepted, in CI), `docs/UC1 Release and Rollback.md`, monitoring live (`core-20261217-1414`: workbook, 4 alerts, action group). P10 walkthrough run 2026-12-17 (fresh cases ACC-001 prep 7 of 7; A1–A8 all pass in the test pane, A4/A8 with BF-V30; inbox: only the 2 approved letters, the officer's Word edit in A6's; overdue path failed first (BF-V31), fixed, **rerun on A3 passed**; trails complete, ACC-001; open BF-V29, BF-V30, BF-V32). **P10 done 2026-12-18. Next: P11 report.** Then: (14 copilot red-team cases, about 15 D-127 questions), P8 performance and cost, P9 gate and monitoring, P10 walkthrough, P11 report. Waiting on the user: BF-V17 detection fix (note 14 §9), a proposed decision to stop retrying a dependency's 400 (BF-V24), BF-V11 (survey-age citation check), BF-V09, BF-V12.
   - **Open for the user:** recheck the bill once 16 Dec is posted (COST-003, Q-20); repo visibility (tenant domain and resource suffix are public); R-20 (Business Premium trial ends 26 Dec) and R-22 (Azure trial ends about 27 Dec).
   - **Before any hosted run:** wake the database first (BF-V08). Case ready stays off.
0. **Phase 3 Part D (agents), handoff `docs/handoffs/2026-12-10-phase3d-agents.md`, In progress.** Parts B (intake) and C (audit ledger) done. D0 checks done (D-078–D-084 accepted, R-14). **D1 (A6) done 2026-12-10:** `app-permits-tools-api-dev` (`Tools.Invoke`), role check in code, Easy Auth + Foundry role + data settings on `func-tools` (`core-20261210-1333`), code published, TS-001 passed (8 × 200, 401 without a token). **D2 done 2026-12-10:** requirement catalogue `config.requirements` (D-081, D-085) in the local database and Azure SQL. **D3 done 2026-12-10:** the runtime on the laptop (Intake, Records, Compliance, Risk; Agent Framework workflow; D-087 to D-092), 790 tests with stand-ins for the document reader, the AI and search. **D4 so far (2026-12-11):** D4a Azure SQL changes; D4b real set-ups (`src/agents/azure.py`, `eval/agent_runs.py`); **D4c AI check done: 6 of 6** (AG-000d) after D-093 (no score cut-off on the activity question) and D-094 (scope clauses list the activities they cover; rules v1.1 in SharePoint and `rules-dev`; `compliance.coverage` 1.1.0); chat-large compared on A1 (AG-000c, same result). Q-18 closed, R-15 opened. **D4d done: recorded runs AG-001, 6 of 6** through the deployed tools, Document Intelligence, Foundry and Azure SQL, written to `work.*` and the ledger (172 rows, trail complete). **D4 done.** **D4e (laptop, 2026-12-11):** D-095 to D-100 accepted and built (an activity no rule covers → officer, no recommendation; `workflow.run_ended` ledger row; `activity_coverage` finding; cost NULL; labels v1.1; 815 tests); Azure SQL updated and AI check AG-000e **6 of 6** (approved); template examples go to SharePoint in Part E. **D5 (2026-12-11):** D-086 accepted (option a); Foundry hosted agent `uc1-agent` live with its own agent identity; hosted A1, A2, A8 passed (AG-002). **D5 done.** **Part D closed 2026-12-11** (learning note 09). Next: **Part E** (drafting), handoff `docs/handoffs/2026-12-11-phase3e-drafting.md`.
1. **Handoff `docs/handoffs/2026-12-03-sharepoint-content-and-graph-access.md`: Done (2026-12-06).** App `app-permits-ingest-dev` (write on `Permits` only, D-048, D-050); 25 files uploaded and verified; versioning on; E4 passed.
2. **Handoff `docs/handoffs/2026-11-30-data-load-and-index.md`: all parts done (A, B 2026-12-03; C 2026-12-06; D, F 2026-12-07).** `rules-dev` (60, built from SharePoint) and `precedents-dev` (60); rules recall@5 0.957, superseded 0 (targets met); precedents proxy 0.30 (Q-16). Part F: admin write roles on Search removed, read-only kept (D-051). Part F verified (query 200, document write 403; Owner can still manage index definitions, D-045 corrected). Phase 2 close-out done (2026-12-07).
   - **Next (Phase 3 Part A, handoff `docs/handoffs/2026-12-07-phase3a-tools.md`, In progress):** A0–A3 done 2026-12-07 (`get_case_context`, `search_rules`, `get_applicant_history`, `buffer_check`, `check_completeness`; TC-001 100%); **A4** `find_precedents` done 2026-12-08 (D-057, PB-002). **A5** `list_case_documents` + `extract_document` done 2026-12-08 (D-058; DI-001 on 3 packs: 16/16 types, all labelled fields). Paid and quota runs are deferred to save credits for the end-to-end runs; they're listed in `06 Evaluation Log.md`, "Deferred runs" (RB-003, extraction on all packs, completeness from extraction). **A6** deploy moved to the start of Part D (D-059). Also deferred: RB-003 run (semantic quota), `make sql-case-context` (needed from Part B). Then Parts B–H of `docs/handoffs/2026-12-07-phase3-agents-and-tools.md`. **Part B (intake API) handoff drafted 2026-12-08:** `docs/handoffs/2026-12-08-phase3b-intake.md`, status Open (draft); Decisions D-060 to D-068 accepted 2026-12-09 (drop folder by SharePoint columns + timer Function; Power Platform trial environment at Part F, because the developer environment is suspended from 15 Dec, R-12). **Demo deadline: ~27 Dec 2026** (M365 trial end). B0 (Learn checks), B1 (SQL applied) and B2 (code, 45 tests, all 105 packs replayed locally) done 2026-12-09. B3 (intake API app registration; Graph list role for both function identities; `Applications` grants: intake write, tools read) done 2026-12-09. B4 (`func-intake` in Azure: Easy Auth, intake settings, role check in code, checklist grant; D-069; `core-20261209-1836`) done 2026-12-09. B5 smoke test passed 2026-12-09 (IN-000: first two cases in Azure, R-13 closed, A7 at storage level). B6 drop folder live 2026-12-09 (`UC1-PT1-000002` dropped by `intake.air`; officers use grid view; sleeping-DB fix). B7 replay done 2026-12-09 (IN-001: 105 packs, 0 problems; 106 cases in Azure). **Part B complete.** Next: **Part C (audit ledger, FR-1.19)**: the umbrella handoff's order is A and C before D (D depends on both); then Part D, starting with A6. **Part C handoff drafted 2026-12-09:** `docs/handoffs/2026-12-09-phase3c-audit-ledger.md`, In progress: D-070 to D-076 accepted 2026-12-10 (row kinds with `call_id`, hashes and pointers only, prompt registry, refusal proof without test rows in Azure, digest by hand, case trail view and script, refusals to Application Insights); C0 Learn checks and C1 (audit writer `src/common/audit_trail.py`, prompt register `src/prompts/`, 17 tests, 247 total) done 2026-12-10. C2 local ledger check done 2026-12-10 (AU-000: every UPDATE/DELETE/TRUNCATE refused, 37359 for admin and all roles; digest verified). C3 Azure refusal proof done 2026-12-10 (AU-001: admin and the three service identities refused 37359 on UPDATE/DELETE, INSERT as tools identity 229, row and count unchanged; snapshot isolation ON). C4a done 2026-12-10 (D-077: auditor gets VIEW LEDGER CONTENT; view `audit.v_case_trail`, `eval/case_trail.py`, `eval/ledger_digest.py`, all checked locally). C4b done 2026-12-10 (view and grant in Azure; digest block 2 verified; intake rows committed by `id-func-intake-dev`). C4c done 2026-12-10 (AU-002: platform.ops reads trails, verifies the ledger, refused case data 229). **Part C complete** (learning note 08). Next: **Part D (agents)**, starting with A6 (deploy `func-tools`). **Part D handoff drafted 2026-12-10:** `docs/handoffs/2026-12-10-phase3d-agents.md`, Open (draft); D-078 to D-084 accepted 2026-12-10; D0 done (hosted agents in South India: D-078 → Foundry hosted agent; R-03 closed; R-14 new). Next: D1 (A6 deploy of `func-tools`).
   - Re-indexing from the laptop now needs `indexBuilderAccess = true` + deploy, then removing the roles again (until Q-15). Q-15 and Q-16 wait for the Phase 3 tools handoff.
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
| [[08 Build Findings]] | Problems found while building (design, integration, tooling, process): how found, why, fix, evidence. Feeds the submission pack's lessons |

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
| `docs/operations/` | Operations notes for whoever takes over UC1: runbook, alerts, troubleshooting, cost, known gaps (brief §5.1 item 8) |
| [[UC1 Evaluation Report]] | Deliverable 6: results against every target, error analysis, load test and path to 10× (Phase 4) |
| Repo root `README.md` | Start page for assessors: what the solution is, how to run it offline, how to rebuild it (§5.1 item 3, §5.2) |
| `submission/` | The §5.1 deliverables: index with status; new documents (architecture, prompt and model design, security and RAI, demo script, roadmap) are written here |
| Repo root `CLAUDE.md`, `data/CLAUDE.md` | Rules for Claude Code: project-wide, and the data build |
| `plans/stage-8-plan.md` | Evaluation-set plan |
| [[Project Q&A]] | Model questions and short answers on every design decision and how-to, by area; updated each phase |
| Repo root `STATUS.md`, `data/README.md` | Build log and rebuild guide (outside this folder) |

The finished Security and Responsible AI pack is `submission/07 Security and Responsible AI.md`.

## How this record is maintained
- **Decisions** get the next `D-0nn` number and are never deleted. A changed decision gets a **new** entry with `Supersedes: D-0xx`, and the old one is marked `Superseded by D-0yy`.
- **Assumptions** stay in [[UC1 Assumption Log]]; decisions link to them by ID.
- **Every major step** gets a line in [[04 Change Log]], with the date and the files it touched.
- **Access changes** (users, groups, roles, permissions) go in [[07 Identity and Access Record]]: update the status column and add a change-history line.
- **Problems found while building** (a read-back, a path trace, a test or a run shows something wrong) go in [[08 Build Findings]], in the same step as the fix.
- **No secrets:** no passwords, keys, card or tax details.
