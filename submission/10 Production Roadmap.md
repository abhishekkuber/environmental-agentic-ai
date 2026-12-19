# UC1 Production Roadmap

**Deliverable 10 (brief §5.1):** what would change to move UC1 from this sandbox to production, and a prioritised backlog. It also covers what was not built: UC2, the secondary language and publishing the copilot.

**Sources for each item** (IDs in brackets):
- known gaps: [`08 Operations Pack/05 Known Gaps.md`](08%20Operations%20Pack/05%20Known%20Gaps.md);
- risks and questions: `docs/logs/05` (R-…, Q-…);
- build findings: `docs/logs/08` (BF-…);
- decisions: [`Appendix/01 Decision Log.md`](Appendix/01%20Decision%20Log.md) (D-…).

## 1. Where the sandbox stands

| | Sandbox today |
|---|---|
| Tenant and licences | One self-provisioned tenant on trials (D-002, D-003): Microsoft 365 Business Premium (ends 2026-12-26), Power Automate Premium, Copilot Studio, Azure free trial (about 2026-12-27) (R-20, R-22) |
| Environments | One: `dev` (Azure) and one Power Platform trial environment |
| Data | Synthetic only: 105 packs, 150 past decisions (60 with precedent summaries), 7 rule documents |
| Users | 10 test personas |
| Network | Public endpoints; access by Entra ID and roles; SQL firewall (D-046) |
| Scale shown | 20 applications at once: outcomes right, completeness too slow under load |
| Officer surface | Copilot Studio test pane; not published (D-004) |
| Run start | A script starts each agent run; nothing starts it when a pack arrives |

## 2. What changes for production

### 2.1 Environments and release

| Change | Why | Size |
|---|---|---|
| Three environments (dev, test, prod): one resource group each from the same Bicep with `env` set, separate search indexes, separate Power Platform environments | Brief §3.10 (an index per environment); test a release before it reaches officers | M |
| A release pipeline: Bicep what-if and deploy, Function publish, agent image and version, prompt registration, Power Platform managed solution through Power Platform pipelines; the regression gate as a required step | Today CI tests and gates, but releases are manual (`08 Operations Pack/06 Release and Rollback.md`) | M |
| Copilot instructions deployed with the solution, not pasted | The live copy can drift from the repo | S |
| A second person approves prompt registrations and production deploys | Today the builder alone registers prompts | S |

### 2.2 Security and identity

| Change | Why | Size |
|---|---|---|
| Private endpoints for SQL, AI Search, storage, Key Vault, Foundry, Document Intelligence and Content Safety; a VNet with private DNS; Function App VNet integration; AI Search Basic or higher (D-046, Q-12) | Brief §2.6 and §3.10 ask for private endpoints | L |
| API Management in front of the intake and tools APIs: rate limits, quotas, one place for policies (D-062) | Protects the APIs from bursts and abuse; a single front door | M |
| Flows owned by a service account or service principal, not the admin | The flows stop if the admin account is disabled | S |
| Replace the copilot connector's client secret with a certificate in Key Vault, with rotation (D-122, R-21) | The one secret in the design expires and is manual | S |
| Privileged Identity Management for admin roles; conditional access for officers | Standard for production tenants | S |
| Better detection of reworded injections: a classifier tested on varied attacks, and Prompt Shields updates as they come (BF-V17, R-23). Keep D-131 and D-087 whatever detection does | Detection caught 1 of 10 unseen attacks; the decision held 20 of 20 only because of the code-side defences | M |
| Sensitivity labels and retention on SharePoint libraries; Purview data-loss prevention for Teams and email | Brief §3.11 (retention rules); applications hold personal data | M |

### 2.3 Data and records

| Change | Why | Size |
|---|---|---|
| Real registry integration (licences, sites, applicants) through views or an API, replacing the synthetic tables | The registry is synthetic | L (depends on the source systems) |
| Retention rules on SQL, SharePoint and Dataverse, with deletion jobs | Brief §3.11 | M |
| Ledger digests stored automatically in immutable storage (D-074) | Today the digest is saved by hand | S |
| Overdue approvals written to the ledger (BF-V32) | The overdue event is only in Dataverse and Teams | S |
| Backup and restore tested; point-in-time restore drill for SQL | Not yet tested | S |
| A re-index flow when the policy owner publishes a rule (Q-15) | New rules need a manual index rebuild today | S |
| Chat models moved to regional (Standard) deployments when quota is granted (D-042) | Residency exception today | S (a parameter) |

### 2.4 Scale (to 10× the tested load: 200 applications at once)

The detail is in the evaluation report §6. In order of what broke first:

1. A queue between intake and the agent (Service Bus), with a fixed number of workers. Start a run and return at once, and follow its progress in SQL (BF-V27, BF-V35). This also adds **the automatic start that's missing today**.
2. Always-ready instances for the tools app (BF-V26).
3. Prompt Shields on a paid tier.
4. Read a pack's documents in parallel, and raise Document Intelligence's request limit.
5. About 1M tokens a minute for `chat-small`, or let the queue keep demand under 200K.
6. Azure SQL off the free offer: paid serverless with a higher vCore ceiling.
7. AI Search Basic or Standard with the paid semantic plan, plus a replica.

Prove each step with the existing load test at 50, 100 and 200.

### 2.5 Operations

| Change | Why | Size |
|---|---|---|
| A work-queue screen for officers (assign, close with a reason) over the D-136 procedures | Items are listed and closed by script today | M |
| Dashboard tiles for queue ageing and dollar cost; a cost alert on document pages | Brief §3.12 monitoring list | S |
| A check every 5 minutes for agent runs that died partway: end the run, put the case in the work queue, raise an alert | A dead run can't report itself. The check is built and tested locally but not yet released; it is designed to run whenever another agent run starts, so after the last run of the day a dead run would wait for the next one. **On a paid database plan I would also run it on a timer.** On the free plan each check wakes the database for about an hour, and one every 5 minutes would keep it awake and use up the monthly allowance (D-138) | S |
| An alert on failed flow runs | A failed approval is silent today | S |
| On-call runbook drills: one failure per month from the troubleshooting guide | Keep the runbook honest | S |
| Clear evaluation cases out of the review queue (D-134, BF-V29) | Test cases trigger Teams messages when the flow is on | S |

### 2.6 Officer experience

| Change | Why | Size |
|---|---|---|
| Publish the copilot to Teams for the officer groups, with DLP policies (D-004) | Officers use Teams, not the test pane | S, plus governance approval |
| Return the agent's explanation with the work-queue reason (BF-V30) | The copilot shows only a code for why a case went to a person | S |
| Officer feedback (rejected findings and their reasons) reviewed monthly to improve prompts and rules | The feedback rows exist; nobody reviews them yet | S |

## 3. Prioritised backlog

Priorities:
- **P0:** before any real application touches the system.
- **P1:** for a pilot with one department.
- **P2:** before full rollout.
- **P3:** later.

Sizes: S is days, M is 1–3 weeks, L is a month or more.

| Priority | Item | Size | Source |
|---|---|---|---|
| **P0** | Keep the environment alive: move off trials (the solution export is current as of 2026-12-18) | S | R-20, R-22 |
| P0 | Separate test and prod environments; release pipeline with the gate as a required step | M | §2.1 |
| P0 | Private endpoints and VNet; APIM in front of the APIs | L | D-046, D-062 |
| P0 | Service-account flow ownership; certificate instead of the connector secret | S | D-122, R-21 |
| P0 | Retention, sensitivity labels, DLP | M | §3.11 |
| P0 | Automatic run start through a queue (also step 1 to 10×) | M | Known gaps |
| P0 | Overdue event in the ledger; automatic ledger digests | S | BF-V32, D-074 |
| P0 | Backup and restore drill | S | Known gaps |
| **P1** | Publish the copilot to the pilot department's officers | S | D-004 |
| P1 | Real registry integration for the pilot department | L | §2.3 |
| P1 | Work-queue screen; flow-failure alerts; the 5-minute check for dead runs | M | D-136, D-138, Known gaps |
| P1 | Injection detection on varied wording | M | BF-V17, R-23 |
| P1 | Pilot measurement of officer review time and the second-RFI rate | M | Evaluation report §3.1 |
| P1 | Re-index flow for published rules | S | Q-15 |
| **P2** | The 10× steps 2 to 7, each proven by the load test | L | Evaluation report §6 |
| P2 | Regional chat models when quota allows | S | D-042 |
| P2 | Secondary language (extraction, retrieval, templates, evaluation per language) | L | D-020, A-06 |
| P2 | Work-queue ageing and cost tiles; page-cost alert | S | §2.5 |
| **P3** | Applicant status assistant (FR-1.21, Could) | M | Architecture §10 |
| P3 | Real GIS for buffer distances instead of the stub | M | Architecture §10 |
| P3 | Code check that `survey_age` cites the branch code computed (BF-V11) | S | BF-V11 |

## 4. Measuring the two targets the sandbox can't measure

Two of the brief's success measures can only be measured with real officers and applicants (evaluation report §3.1).

| Target | How the pilot measures it |
|---|---|
| Officer review time: 45 min → 15 min or less | The ledger already records `case_viewed` and `review_submitted` per officer and case. Take the median time per case over the pilot's first 100 cases, against a timed baseline of the current manual process |
| Second-RFI rate: 35% → 15% or less | Resubmissions link to their parent case. Count cases needing a second RFI over the pilot, against the department's historic rate. The lever is the first RFI naming every defect at once, which the sandbox shows |

## 5. Stated gap: UC2 (monitoring to action)

**Not built, by choice (D-137).** The original plan was to build both, UC1 first (D-001). On 2026-12-18, with the trial environments about to end, UC2 was skipped so that UC1 could be finished, evaluated and documented. Brief §5.2 allows a gap stated with its reason.

**What UC2 would reuse from UC1:**

| UC1 part | Reused for UC2 |
|---|---|
| Bicep, identities, monitoring, CI, regression gate | As is; one more Function App (the module was built for this, D-036) |
| Agent Framework workflow in a Foundry hosted agent | Same pattern: detect → enrich → correlate → propose, with steps bounded and a work queue on failure |
| Tools API pattern (OpenAPI, Entra only, ledger rows) | New tools for meter readings, wells, thresholds |
| AI Search with in-force filter | SOP documents instead of rules |
| Ledger, prompt register, evaluation scripts | As is |
| Power Automate approval with escalation | For inspection dispatch (no dispatch without an authorised officer) |

**What would be new:**
- ingesting a stream of station and meter data;
- threshold detection, written in code;
- an analyst copilot with text-to-SQL prompts, which need their own guardrails;
- Dynamics 365 Field Service or a Dataverse stand-in for inspections (Q-04);
- UC2's own synthetic data: 20 stations and 5,000 wells.

**Estimate:** about 4–6 weeks for one engineer, on top of UC1's foundations.

## 6. Other stated gaps

| Gap | Reason | Where in the backlog |
|---|---|---|
| Secondary language | Deferred to keep the extraction and retrieval evaluation clean; the language itself was never confirmed (D-020, Q-07) | P2 |
| Copilot not published | Test pane only in the sandbox (D-004) | P1 |
| Private endpoints, APIM | Cost in a sandbox (D-046, D-062) | P0 |
| Rebuild in an empty subscription not tested | Time; the README gives the steps | P0, with the test environment |

*Exercise content: fictional data.*
