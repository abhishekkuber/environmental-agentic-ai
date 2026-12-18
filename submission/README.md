# Submission pack (brief §5.1)

One row per deliverable. Documents written for the submission live in this folder. Deliverables that already existed elsewhere in the repo are linked, not copied, so there is one version of each.

| # | Deliverable | What it must contain (§5.1) | Where | Status |
|---|---|---|---|---|
| 1 | Solution architecture document | Context, layers, data flows, agent design and orchestration choice, tool catalogue, security architecture, deployment view, reasons | `01 Solution Architecture.md` (from the draft in `docs/`) | To write |
| 2 | Working solution | Copilot Studio agent, Foundry agents, tools, flows and data stores, running in a sandbox | Live in Azure and the Power Platform trial environment; shown in deliverable 9 | Running |
| 3 | Source and infrastructure as code | README, setup steps, Bicep, CI/CD, Power Platform export | [Root README](../README.md), [`infra/`](../infra/README.md), [`.github/workflows/tests.yml`](../.github/workflows/tests.yml), [`powerplatform/`](../powerplatform/README.md) | Done. The solution export will be refreshed before the trial ends on 26 Dec |
| 4 | Synthetic data and pipelines | Generators and loaders, seeded cases documented | [`data/README.md`](../data/README.md), [`docs/UC1 Synthetic Data Specification.md`](../docs/UC1%20Synthetic%20Data%20Specification.md), [`docs/UC1 Data Preparation.md`](../docs/UC1%20Data%20Preparation.md) | Done |
| 5 | Prompt and model design | Prompts, versioning, model selection and tiering, token and cost management | `05 Prompt and Model Design.md` | To write |
| 6 | Evaluation report | Datasets, metrics, results against targets, error analysis, improvements | [`docs/UC1 Evaluation Report.md`](../docs/UC1%20Evaluation%20Report.md) | Done |
| 7 | Security and responsible AI pack | Threat model, red-team results, impact assessment, access matrix, privacy controls | `07 Security and Responsible AI.md` | To write, from the existing draft |
| 8 | Operations pack | Dashboard, alert rules, runbook, troubleshooting, cost model | [`docs/operations/`](../docs/operations/README.md) | Done |
| 9 | Live demonstration | Scripted walkthrough of the acceptance scenarios, with one failure and recovery | `09 Demo Script.md` | To write |
| 10 | Production roadmap | What changes from sandbox to production; prioritised backlog | `10 Production Roadmap.md` | To write. It includes UC2 as a stated gap |

## Definition of done (§5.2)

| Condition | Where it is shown |
|---|---|
| Every Must requirement demonstrated, or its gap stated with a reason | Evaluation report §3; gaps in its §7 and in [`docs/operations/05 Known Gaps.md`](../docs/operations/05%20Known%20Gaps.md) |
| R1 to R11 each evidenced at least once | To be mapped in `01 Solution Architecture.md` |
| Evaluation results for every target, including misses | Evaluation report §3 and §6 |
| No secret, key or real personal data | Identity-only access (D-037); `.env` and `infra/env.sh` git-ignored; all data synthetic |
| Rebuildable from the README | [Root README](../README.md), "Rebuild" |

*Exercise content: fictional data.*
