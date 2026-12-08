---
tags: [projects/tm-assessment, project-record]
aliases: [Evaluation log]
created: 2026-11-30
---

# Evaluation Log

> Every evaluation run, so results can be traced to exact versions. Missed targets are recorded too (brief §5.2: results for every target, including misses).

Related: [[00 Project Index]] · [[03 Data Record]] · `plans/stage-8-plan.md`

## Run log
| Run ID | Date | What was evaluated | Data version | Prompt / model version | Metric | Result | Target | Notes |
|---|---|---|---|---|---|---|---|---|
| RB-001 | 2026-12-07 | Rules retrieval, `rules-dev`, 150 questions, 4 modes × filter on/off, k = 5 (`eval/retrieval_baseline.py`) | Data v1.0, seed 20261125; index built from SharePoint 2026-12-06 (freshness 8/8); hashes in the results JSON | No prompt. Embeddings `text-embedding-3-large` v1, 3072, text "{doc_title}. {title}. {text}"; semantic config `rules-semantic` | recall@5, precision@5, hit@5, MRR, superseded rate, trap rate | **Production (hybrid + semantic, filtered): recall@5 0.957, precision@5 0.212, hit@5 0.973, MRR 0.905, superseded 0.000, traps 0.000.** Other filtered modes: keyword 0.930, vector 0.960, hybrid 0.953 (recall@5). Unfiltered: superseded 0.47–0.71, traps 0.96–1.00 | recall@5 ≥ 0.90 (FR-1.8) ✅; no superseded version with filter (FR-1.7) ✅ | 9 misses in production mode (6 full, 3 partial of 2-clause questions): buffer questions where RD-06 Art.1/2 outrank RD-01 Art.6 (RQ-034, 095, 103, 104); document-consistency questions without the word "consistency" (RQ-050, 110 → RD-07 Art.5); second clause of 2-clause questions (RQ-046, 092, 094). Results: `eval/results/retrieval-baseline-2026-12-07.{json,md}` |
| RB-002 | 2026-12-07 | Unanswerable vs answerable top-1 reranker score (production mode), 30 + 150 questions | as RB-001 | as RB-001 | top-1 `@search.rerankerScore` (0–4) distribution | Answerable: min 1.60, p10 2.12, median 2.79. Unanswerable: median 1.75, p90 2.05, max 2.28. Overlap between 1.60 and 2.28 | None here: FR-1.10 (≥ 90% abstention) is measured on answers (Phase 3/4) | A threshold near 2.0–2.1 would separate most cases but not all; the answer step must also check that the clause actually covers the question |
| TC-001 | 2026-12-07 | `check_completeness` vs the labels: status and reason per checklist item, verdict, RFI lines (`tests/tools/test_check_completeness.py::test_agreement_with_every_label`) | Data v1.0, seed 20261125; 105 labelled packs (577 items); fields from the labels at confidence 1.0; config from `config_seed.sql` | No model (rules only, D-013); tool contract 0.4.0 | Agreement per item (status and exact reason text) | **100% for every item** (C1 105/105, C2 105/105, C3 105/105, C4 105/105, P1-1 53/53, P2-1 52/52, P2-2 52/52); verdict and RFI lines 105/105 | ≥ 95% per item (FR-1.5) ✅ | Fields come from the labels, so this measures the rules alone; extraction errors are measured separately in A5. The labels were made by the same rules (labeller), so 100% is the expected ceiling, not proof the rules are right: the rules themselves are checked against the brief's RD-07 |
| PB-002 | 2026-12-08 | `find_precedents` (D-057) on the 20 gold cases, live `precedents-dev` with the typed fields; design half (10) and test half (10) reported separately (`eval/precedent_tool.py`) | Data v1.0, seed 20261125; index updated 2026-12-08 (60 merged, 0 re-embedded) | No prompt. Embeddings `text-embedding-3-large`; keyword + vector, no semantic ranker; re-ranked in code (A-26 weights, ties on same reason); contract 0.5.0 | Share with ≥ 2 of 3 expected; mean overlap; close match in top 3; decoys in top 3 | **All 20: 1.00; mean overlap 2.45; close match 1.00; decoys 0.** Design: 1.00 / 2.5 / 1.00. Test: 1.00 / 2.4 / 1.00. First run with 20 candidates: close match 0.95 (P1-011, design half, missed PREC-0100: #1 on keywords, 21st after the RRF merge); candidates widened to 50, test half unchanged | Proxy above PB-001 (0.30) ✅; FR-1.12 (80% judged relevant by reviewers) in Phase 4 | **Optimistic by construction:** the re-ranker uses the gold rule's criteria (A-26), so this shows the tool applies them, not that reviewers agree. Weights not tuned. Results: `eval/results/precedent-tool-2026-12-08.json` |
| PB-001 | 2026-12-07 | Precedent retrieval, `precedents-dev`, 20 gold cases, hybrid + semantic, filtered (permit type, decided before the application), top 3 (`eval/precedent_baseline.py`) | as RB-001; gold `precedents_gold.jsonl` (A-26 scoring rule) | Query text from pack facts only: activity, main quantity, land use, district, distance (no outcome); embeddings as RB-001; semantic config `precedents-semantic` | share of cases with ≥ 2 of 3 expected; mean overlap; close match in top 3; decoys in top 3 | **≥ 2 of 3: 0.30; mean overlap 1.2/3; close match in top 3: 0.55; decoys in top 3: 2 cases** | Proxy for FR-1.12 (reviewers judge relevant in 80%) ❌ well below | Causes: search matches the **district** (in the query and the summaries) though the gold rule ignores it; the gold rule rewards the same **outcome driver** (+3), which a facts-only query can't express; **numeric closeness** (distance band, quantity within 25%) isn't what text or vector search measures. Open as Q-16. Results: `eval/results/precedent-baseline-2026-12-07.json` |

## Planned first runs (baselines, before any agent exists)
| Baseline | Set | Metric | Target |
|---|---|---|---|
| Retrieval | `retrieval.jsonl` (150) | recall@5, precision@k, superseded-trap rate | ≥ 0.90 recall@5; 0 superseded citations |
| Abstention | `unanswerable.jsonl` (30) | correct abstention | ≥ 90% |
| Classification | labels (60 core packs) | accuracy | ≥ 95% |
| Extraction | labels (60 core packs) | field F1 | ≥ 0.92 |
| Completeness | labels (60 core packs) | agreement | ≥ 95% |
