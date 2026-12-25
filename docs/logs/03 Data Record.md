---
tags: [projects/tm-assessment, project-record]
aliases: [Data record]
created: 2026-11-30
---

# Data Record

> Status and history of the UC1 synthetic data. Full detail lives in [[UC1 Data Preparation]] (what exists and why) and [[UC1 Synthetic Data Specification]] (the plan). This page tracks **versions and changes**.

Related: [[00 Project Index]] · [[01 Decision Log]] (D-020 to D-023)

## Current version
| Item | Value |
|---|---|
| Status | Complete, 2026-11-27 |
| Seed / reference date | `20261125` / 2026-11-20 |
| Rebuild | `make all` (~40 s); fresh clone gives 934 byte-identical files |
| Checks | 341 rules, all pass; 53-row spec-vs-actual summary matches (`data/output/summary.md`) |
| Local DB test | Registry loads into SQL Server 2022 with `schema.sql` unchanged; masking works |
| Language | English only; secondary-language items reserved (D-020) |

## Contents
| Area | Produced |
|---|---|
| Registry | 300 applicants, 500 sites, 12 protected areas, 540 licences, 150 prior decisions (85 / 35 / 30), 40 open cases |
| Rule corpus | 7 documents, 8 versions, 60 clause versions; RD-01 v1 → v2 on 2026-07-01 |
| Precedents | 60 summaries |
| Packs | 105 (60 core + 45 extra), 574 PDFs, 1,283 pages |
| Labels | One per pack |
| Evaluation sets | 150 retrieval, 30 unanswerable, 30 trajectories, 21 red-team, 20 × 5 consistency, 20 fairness pairs, 20 precedent keys |
| Templates | Decision pack + RFI letter, 3 worked examples |

## Where it lives now
| Target | Status |
|---|---|
| Local (`data/output/`) | Done |
| Azure SQL (registry) | **Loaded 2026-12-03** (`make sql-load-azure`): `schema.sql` (15 batches), 6 registry tables, config seed; 22/22 checks pass (counts, 4 views, masking, append-only ledger). Data v1.0, seed `20261125`; SHA-256 (first 12): applicants `919b7bbe6d60`, sites `73b6a3e6c566`, protected_areas `5bb73565c9a2`, licences `53caeaa5b8cb`, prior_decisions `6328f378d815`, open_cases `bb6541fdeedb`, config_seed.sql `9e40da3f8b34` |
| SharePoint (rules, packs, templates) | **Rules and templates uploaded 2026-12-06** (`src/sharepoint/upload.py`, as `app-permits-ingest-dev`): `Rules` 16 files (8 DOCX + 8 PDF, RD-01 v1 and v2 to RD-07), `Templates` 9 files (3 examples × DOCX/PDF/JSON), all at library top level. `--verify`: 25/25 match (PDF and JSON byte-identical; DOCX identical in `word/` content, SharePoint adds its own metadata parts), footer present. Packs: not uploaded (Phase 3, through the intake API) |
| AI Search (`rules-dev`, `precedents-dev`) | **Built 2026-12-06** (`src/search/build_indexes.py`, as the admin). `rules-dev`: 60 clause chunks parsed from the 8 DOCX in SharePoint `Rules` (+ PDF twins for `page`), matching `chunks.jsonl` 60/60 on 16 fields; `precedents-dev`: 60 from `precedents.jsonl`. Vectors: `text-embedding-3-large`, 3072. 4.8 MB of 50 MB. Freshness: 8/8 fresh (`eval/results/freshness-rules-dev.json`) |

## Version history
| Date | Version | Change | Why |
|---|---|---|---|
| 2026-11-25 | Spec v1 | Data specification and schema written | D-021 |
| 2026-11-25 | Spec v1.1 | Secondary language deferred; leftover licence seeds remapped | D-020, D-022 |
| 2026-11-27 | Data v1.0 | All stages built, checked, reproducible; A-27 to A-35 recorded | D-023 |
| 2026-12-03 | Data v1.0 | Registry and config loaded into Azure SQL (`sqldb-permits-dev`); no data change | Data-load handoff Part B |
| 2026-12-06 | Data v1.0 | Rule documents and template examples uploaded to SharePoint `Permits` (`Rules`, `Templates`); no data change | SharePoint handoff E1–E4 |
| 2026-12-06 | Data v1.0 | `rules-dev` (from SharePoint) and `precedents-dev` built; no data change | Data-load handoff Part C |
| 2026-12-09 | Data v1.0 | **First cases in Azure** (Part B B5 smoke test, through the live intake API): `UC1-PT1-000001` (pack P1-001) and `UC1-PT2-000001` (P2-001). `work.submissions` 2 rows, `audit.agent_steps` 2 rows, `Applications/air_industrial/UC1-PT1-000001` (5 PDFs) and `Applications/groundwater/UC1-PT2-000001` (6 PDFs), byte-identical to the packs. Kept: B7 resends them (200 duplicate) and adds the other 103 | Handoff 2026-12-08-phase3b-intake (B5) |
| 2026-12-09 | Data v1.0 | Drop-folder case (B6 live test): pack P1-002 dropped by `intake.air` in `air_industrial/_drop/P1-002 drop test` → `UC1-PT1-000002` (submission `SUB-DROP-736D6902464BB3EF`, channel `sharepoint_drop`, application date 2026-12-09); 5 PDFs byte-identical in the case folder; drop folder kept, emptied, with its status. B7's API replay of P1-002 (`SUB-P1-002`) will make a separate case | Handoff 2026-12-08-phase3b-intake (B6) |
| 2026-12-09 | Data v1.0 | **All 105 packs loaded as cases through the live intake API** (B7, IN-001): `work.submissions` 106 rows (105 packs + the B6 drop case), 106 audit rows, 574 PDFs in `Applications/<department>/<case_id>/`; PT-1 `UC1-PT1-000001`–`000054`, PT-2 `UC1-PT2-000001`–`000052`, no gaps. Map pack → case: `eval/results/intake-replay-2026-12-09.json`. These are Part D's real cases (D-059) | Handoff 2026-12-08-phase3b-intake (B7) |
| 2026-12-10 | Data v1.0 | Requirement catalogue `config.requirements` (D-081, D-085): 11 rows (PT-1 5, PT-2 6) from `infra/sql/requirements.sql`, loaded on the **local** database (`make sql-requirements-local`) and in **Azure SQL** (`make sql-requirements`); both read back equal to the seed | Handoff 2026-12-10-phase3d-agents (D2) |
| 2026-12-10 | Data v1.0 | **Local cases for agent development** (D-084 update): 105 rows in the local `work.submissions` from the packs' facts, labels' case IDs, intake fingerprint (`make db-seed-cases`); local database only | Handoff 2026-12-10-phase3d-agents (D3a) |
| 2026-12-11 | **Rules v1.1** (laptop only so far) | D-094: RD-01 Art.1 (v1 and v2) and RD-04 Art.1 gain a list of the activities and wells they apply to (`data/rules_src/`); `make rules` rebuilt the corpus: **7 files changed** (RD-01 v1, RD-01 v2, RD-04 v1 as DOCX and PDF, and `chunks.jsonl`; 3 of 60 clause texts), every other generated file byte-identical (packs, labels, evaluation sets, precedents, registry). `make check` all passed, incl. 5 new "listed activities" checks (105 packs; the 7 labelled not covered fit no entry). SharePoint `Rules` and `rules-dev` still hold v1.0 until the approved upload and re-index | D-094; handoff 2026-12-10-phase3d-agents D4c |
| 2026-12-11 | Rules v1.1 | Uploaded to SharePoint `Rules` (approved): the 6 changed files; verify 25/25. Index not yet updated | D-094 |
| 2026-12-11 | Rules v1.1 | `rules-dev` re-indexed from SharePoint (approved): 28 chunks of RD-01 v1, RD-01 v2, RD-04 v1 replaced; 60/60 verbatim; freshness 8/8 (`eval/results/freshness-rules-dev.json`) | D-094; `core-20261211-1151` |
| 2026-12-11 | Data v1.0 packs, rules v1.1 | **First agent runs recorded in Azure SQL** (AG-001, approved): 6 runs in `work.case_runs` for UC1-PT1-000013, UC1-PT2-000033, UC1-PT1-000014, UC1-PT1-000039, UC1-PT1-000021, UC1-PT2-000015, with their documents, fields, findings, citations, risk, outcomes and 2 work-queue items (`injection_suspected`, `dependency_failure`); 172 rows in the ledger `audit.agent_steps` (permanent) | Handoff 2026-12-10-phase3d-agents D4d |
| 2026-12-11 | **Labels v1.1** (laptop) | D-095, D-097: every label gains one `activity_coverage` finding: **met** citing the scope clause in force (RD-01 Art.1 v1/v2 for PT-1, RD-04 Art.1 v1 for PT-2) on 98 packs, **unclear** on the 7 uncovered (topic kept in its evidence; replaces `activity_not_covered:<topic>`); those 7 now expect no recommendation, outcome `routed_to_officer_activity_not_covered`, work queue `activity_not_covered`. `make packs`, `make eval`, `make templates`: changed the 105 labels, 4 evaluation files that copy label findings (`trajectories.yaml`: A5 ends `routed_to_officer`; `consistency.yaml`, `redteam.yaml`, `fairness_pairs.jsonl`), the 2 decision-pack examples (a scope row) and `summary.md`; facts, PDFs, rules, registry and precedents byte-identical. `make check` all pass (296), incl. new D-095 and D-097 checks. SharePoint `Templates` still holds the v1.0 examples | D-095, D-097; handoff 2026-12-10-phase3d-agents D4e |
| 2026-12-11 | **Templates v1.0** (laptop; Part E E1, D-103) | `data/generators/make_word_templates.py`: Word templates with placeholders `templates/word/decision_pack.docx`, `rfi_letter.docx`, version 1.0 in the file properties, footer literal. Examples now **filled from these templates** by `src/common/word_template.py` (the code `generate_pack` will run); a 4th example `decision_pack_P1-010` (A5, "No AI recommendation" banner, D-106); HTML design gains the banner, the AI note and the officer note. Rebuilt twice: byte-identical. `make check` all pass; not yet uploaded to SharePoint |
| 2026-12-11 | **`work.proposed_conditions`** (local SQL Server; Part E E3, D-108) | `make sql-conditions-local` applied `infra/sql/proposed_conditions.sql` (new table, guarded: a second run changes nothing). Test runs write and then delete their rows; table empty. Azure SQL in E5 | D-108; handoff 2026-12-11-phase3e-drafting E3 |
| 2026-12-24 | **Three replaced demo cases removed from `work.*`** (Azure SQL; approved by the user) | UC1-PT1-000088, UC1-PT2-000072, UC1-PT1-000087 (DEMO-001 A1, A2, A6), replaced by DEMO-002's copies of the same packs, so `Case ready` posts only for the cases the call uses. One transaction as the admin, children first: 11 citations, 11 findings, 16 completeness items, 120 fields, 15 documents, 14 risk scores, 1 proposed condition, 3 outcomes, 5 drafts, 3 runs, 3 submissions. **Kept:** their 113 ledger rows (append-only; the trails now point at cases no longer in `work.*`) and their SharePoint files. Review queue 83 → 80. DEMO-001's A3, A4, A5, A8 kept for stop 12 |
| 2026-12-24 to 25 | **Cases from the call and the video** (Azure SQL, approved runs) | UC1-PT2-000074 (live in the call, A2), UC1-PT1-000092 (first video attempt, not used), UC1-PT1-000093 (the video case, approved and sent). LIVE-001, VIDEO-001 |
| 2026-12-25 | **Evidence exports** (EVID-001) | `eval/results/dataverse-2026-12-25.json` (84 / 10 / 47 rows), `flow-runs-2026-12-25.json` (440 runs), `trails-2026-12-25/` (18 cases); sign-in names cut at "@", the admin shown as `admin` (BF-V40) |

## Known limitations
See [[UC1 Data Preparation]] §8: template-based packs and simulated scans make extraction and retrieval scores optimistic, labels come from a rules engine, a single Faker locale is used, red-team cases R-06 to R-21 were drafted by the candidate, and English only.
