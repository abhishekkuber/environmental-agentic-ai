# Submission pack (brief §5.1)

One row per deliverable. Everything an assessor reads is in this folder. Documents that started elsewhere in the repo were copied here with their links repointed; the working copies in `docs/` are the project's own notes.

| # | Deliverable | What it must contain (§5.1) | Where | Status |
|---|---|---|---|---|
| 1 | Solution architecture document | Context, layers, data flows, agent design and orchestration choice, tool catalogue, security architecture, deployment view, reasons | [`01 Solution Architecture.md`](01%20Solution%20Architecture.md) | Done |
| 2 | Working solution | Copilot Studio agent, Foundry agents, tools, flows and data stores, running in a sandbox | Live in Azure and the Power Platform trial environment; shown in deliverable 9 | Running |
| 3 | Source and infrastructure as code | README, setup steps, Bicep, CI/CD, Power Platform export | [Root README](../README.md), [`infra/`](../infra/README.md), [`.github/workflows/tests.yml`](../.github/workflows/tests.yml), [`powerplatform/`](../powerplatform/README.md) | Done. Power Platform export refreshed 2026-12-19 (includes the BF-V31 fix and copilot instructions 1.0.4) |
| 4 | Synthetic data and pipelines | Generators and loaders, seeded cases documented | [`04 Synthetic Data/`](04%20Synthetic%20Data/UC1%20Data%20Preparation.md) (data preparation, specification); generators and rebuild in [`data/`](../data/README.md) | Done |
| 5 | Prompt and model design | Prompts, versioning, model selection and tiering, token and cost management | [`05 Prompt and Model Design.md`](05%20Prompt%20and%20Model%20Design.md) | Done |
| 6 | Evaluation report | Datasets, metrics, results against targets, error analysis, improvements | [`06 Evaluation Report.md`](06%20Evaluation%20Report.md) | Done |
| 7 | Security and responsible AI pack | Threat model, red-team results, impact assessment, access matrix, privacy controls | [`07 Security and Responsible AI.md`](07%20Security%20and%20Responsible%20AI.md) | Done |
| 8 | Operations pack | Dashboard, alert rules, runbook, troubleshooting, cost model | [`08 Operations Pack/`](08%20Operations%20Pack/README.md) (runbook, monitoring and alerts, troubleshooting, cost model, known gaps, release and rollback) | Done |
| 9 | Live demonstration | Scripted walkthrough of the acceptance scenarios, with one failure and recovery | [`09 Demo Script.md`](09%20Demo%20Script.md) | Done (script). Run or record before the trials end on 26 Dec |
| 10 | Production roadmap | What changes from sandbox to production; prioritised backlog | [`10 Production Roadmap.md`](10%20Production%20Roadmap.md) | Done. Includes UC2 as a stated gap |

## Appendix

[`Appendix/Power Platform.md`](Appendix/Power%20Platform.md): the three flows, the Dataverse tables and the officer copilot, step by step, with how to rebuild them and the evidence kept after the trial tenant ends (Microsoft 365 on 2026-12-26, Azure about 2026-12-27, the Power Platform environment about 2027-01-09; R-20, R-22). Recorded walkthrough: one case from live submission to the applicant's letter (VIDEO-001, `docs/Video Script.md`).

[`Appendix/01 Decision Log.md`](Appendix/01%20Decision%20Log.md): every decision (D-001 onwards) with its context, options, choice and reason. The submission documents cite decisions by these IDs.

## Definition of done (§5.2)

| Condition | Where it is shown |
|---|---|
| Every Must requirement demonstrated, or its gap stated with a reason | Evaluation report §3; gaps in its §7, in the architecture §10 and in [`08 Operations Pack/05 Known Gaps.md`](08%20Operations%20Pack/05%20Known%20Gaps.md) |
| R1 to R11 each evidenced at least once | [`01 Solution Architecture.md`](01%20Solution%20Architecture.md) §11 |
| Evaluation results for every target, including misses | Evaluation report §3 and §6 |
| No secret, key or real personal data | Identity-only access (D-037); `.env` and `infra/env.sh` git-ignored; all data synthetic |
| Rebuildable from the README | [Root README](../README.md), "Rebuild" |

*Exercise content: fictional data.*
