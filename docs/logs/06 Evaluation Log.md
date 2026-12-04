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
| | | | | | | | | |

## Planned first runs (baselines, before any agent exists)
| Baseline | Set | Metric | Target |
|---|---|---|---|
| Retrieval | `retrieval.jsonl` (150) | recall@5, precision@k, superseded-trap rate | ≥ 0.90 recall@5; 0 superseded citations |
| Abstention | `unanswerable.jsonl` (30) | correct abstention | ≥ 90% |
| Classification | labels (60 core packs) | accuracy | ≥ 95% |
| Extraction | labels (60 core packs) | field F1 | ≥ 0.92 |
| Completeness | labels (60 core packs) | agreement | ≥ 95% |
