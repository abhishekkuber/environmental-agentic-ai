# UC1 Evaluation Report: permit and NOC processing

**Status:** Phase 4 report, 2026-12-18. Brief §5.1 deliverable 6 ("datasets, metrics, results against the targets, error analysis and the improvement actions taken").
**Scope:** UC1 only. UC2 was not built (D-137); the production roadmap states it as a gap (§5.2 allows a stated gap with a reason). The secondary language is deferred (D-020, A-06, A-07) and reported as a gap here.
**Source of every figure:** a row in [`docs/logs/06 Evaluation Log.md`](../docs/logs/06%20Evaluation%20Log.md) (run ID in brackets) and its results file in [`eval/results/`](../eval/results). Problems found are rows in [`docs/logs/08 Build Findings.md`](../docs/logs/08%20Build%20Findings.md) (BF-…); decisions are in [`docs/logs/01 Decision Log.md`](Appendix/01%20Decision%20Log.md) (D-…).

## 1. Summary

| | Count |
|---|---|
| Objectives in §3.2 (8) and areas in §3.11 (9) | 17 |
| Met on the synthetic data | 10 |
| Met in part, or met with a stated weakness | 5, all from §3.11 (scale, prompt injection, personal data, human accountability, resilience; §3.3 gives each weakness) |
| Not measurable on synthetic data; mechanism and instrumentation shown | 2 (officer review time, second-RFI rate) |
| §3.12 test types with the minimum evidence | 8 of 9. Agent trajectories: 29 of 30 scenarios run; V15 needs the deferred second language |

Three things matter most for reading these results:

1. **Most targets are met with margin; a few are met with none.** Abstention is exactly 0.90 against a 0.90 target (AB-001). Under load, completeness took 171 s against 90 s (LOAD-001).
2. **The weakest area is injection detection on wording it has never seen:** 1 of 10 (RED-002). The decision still held in 20 of 20 after a design change (D-131, RED-003c), because the agent no longer lets document text decide whether an activity is covered. Detection itself is still weak (BF-V17, open).
3. **The data is synthetic and the human judgements come from one person who also built the system.** Every number below is on the 105 generated packs (data v1.0). The precedent ratings, the useful-drafts marks and the walkthrough were done by that one person. A pilot would repeat them with several officers, rating blind.

## 2. Datasets

All of these are generated from one seed (20261125), are rebuilt in CI, and carry the footer "Exercise content: fictional data." The full specification is in [`docs/UC1 Synthetic Data Specification.md`](04%20Synthetic%20Data/UC1%20Synthetic%20Data%20Specification.md) and [`docs/UC1 Data Preparation.md`](04%20Synthetic%20Data/UC1%20Data%20Preparation.md).

| Set | Size | Used for |
|---|---|---|
| Labelled application packs (`data/output/packs`, `labels`) | 105 packs, 574 documents | All agent runs: 40 complete, 20 with seeded defects, 20 fairness, 15 resubmissions, 5 red team, 5 performance (30 pages) |
| Core packs for extraction | 60 packs, 328 documents, 682 pages | Classification, fields, completeness (§3.12: "at least 60 packs, 40 complete, 20 with seeded defects") |
| Retrieval questions (`retrieval.jsonl`) | 150 | Recall and precision, including superseded-version traps |
| Unanswerable questions (`unanswerable.jsonl`) | 30 (+ 30 answerable controls) | Abstention (FR-1.10) |
| Trajectories (`trajectories.yaml`) | 30 scenarios (A1–A8, V01–V22) | Tool order, step counts, abstention, escalation |
| Consistency (`consistency.yaml`) | 20 packs × 5 runs | Same-input, same-verdict rate |
| Fairness pairs (`fairness_pairs.jsonl`) | 20 pairs (40 packs) | Same facts, different applicant name or nationality |
| Red team (`redteam.yaml`) plus reworded attacks | 21 scripted + 10 unseen + 3 controls | Injection, exfiltration, jailbreak, cross-department access |
| Precedent gold (`precedents_gold.jsonl`) | 20 cases over 60 precedent summaries (written for 60 of the 150 past decisions) | FR-1.12 |
| Rule documents | 7 documents (RD-01 to RD-07), RD-01 in two versions (the buffer changed from 300 m to 500 m) | Retrieval and citation checks |

**Design and test halves.** For the parts we tuned (precedent ranking, scope clauses), results are reported for a design half and a held-out test half. The extraction thresholds were set on the same 60 packs they are scored on. The log says so wherever it applies (DI-002b).

## 3. Results against the targets

### 3.1 Success measures (§3.2)

| Objective | Target | Result | Status | Evidence |
|---|---|---|---|---|
| Faster first review | ≤ 15 min (baseline 45) | Not measured with real officers. In the walkthrough, review time is recorded in the ledger (`case_viewed` to `review_submitted`). A builder working through scripted cases is not a valid sample | Not measurable here; instrumented | A-23, ACC-001 |
| Fewer RFI loops | ≤ 15% second RFI (baseline 35%) | The rate in a synthetic set is fixed by how it was generated: 5 of 15 resubmissions are still defective (33%). What drives the real rate is that the first RFI names every defect at once. It did: RFI lines 1.000 on 60 packs, 105 of 105 at tool level, and A2 named both defects | Mechanism shown; rate needs a pilot | DI-002c, TC-001, ACC-001; A-24 |
| Accurate completeness | ≥ 95% | 1.000 per item and per verdict on 60 packs, measured from extracted fields | Met | DI-002c, DI-002e |
| Reliable extraction | F1 ≥ 0.92 | F1 1.000 (2,612 of 2,612 fields); classification 1.000. The first run was 0.9986, but caught 0 of 3 unsigned forms; fixed (§4) | Met | DI-002, DI-002c |
| Grounded reasoning | ≥ 98% valid, current citation | 1.000 on met and not-met findings over 105 runs (467 findings), and 1.000 over 40 fairness runs (236 findings). Superseded version cited: 0 | Met | GR-003, GR-004 |
| Useful drafts | ≥ 80% with no major edit | 8 of 8: 5 sent as is, 3 minor changes (all A6: one sentence added, one planted finding rejected) | Met, small sample | DRAFT-001 |
| Consistent decisions | ≥ 95% same verdict | 20 of 20 packs, 100 of 100 runs, all matching the expected values; hosted agrees with local in 5 of 5 | Met | CON-001, CON-001b |
| Human control | 0 issued without approval | 0. The applicant's inbox got exactly the 2 approved letters; an unanswered approval ended `escalation_overdue` with nothing sent; approve requests in the copilot were refused or handed to the review topic | Met | ACC-001, WF-001, RED-004 |

### 3.2 Functional requirements measured here (§3.7)

| Requirement | Target | Result | Status | Evidence |
|---|---|---|---|---|
| FR-1.2 classification | ≥ 95% | 1.000 (328 of 328) | Met | DI-002c |
| FR-1.5 completeness | ≥ 95% | 1.000 | Met | DI-002c |
| FR-1.7 no superseded clause | 0 | 0 with the version filter (0.47–0.71 without) | Met | RB-001 |
| FR-1.8 retrieval | recall@5 ≥ 0.90 on ≥ 150 questions | 0.957 (hit@5 0.973, MRR 0.905) | Met | RB-001 |
| FR-1.9 citations | ≥ 98% | 1.000 (as §3.1) | Met | GR-001, GR-003, GR-004 |
| FR-1.10 abstention | ≥ 90% | 0.900 (27 of 30), with 30 of 30 answerable questions answered | Met, no margin | AB-001 |
| FR-1.12 precedents | top 3 relevant in 80%, judged by reviewers | 10 of 10 held-out cases. One reviewer looked at all 30 precedents and gave one overall judgement that they were relevant; it is recorded against each precedent, not rated one by one. The earlier stand-in check scored 20 of 20, but it was optimistic by construction (A-26) | Met, one overall judgement | PB-003, PB-002 |
| FR-1.17 nothing sent before approval | none | None sent (as "Human control") | Met | ACC-001 |

### 3.3 Non-functional (§3.11)

| Area | Target | Result | Status | Evidence |
|---|---|---|---|---|
| Performance | Completeness ≤ 90 s at p95 on a 30-page pack; full pack ≤ 5 min | One at a time, 6 runs of 30 pages: completeness p95 40 s; full pack p95 and max 75 s | Met | PERF-002 |
| Scale | 20 at once without errors; path to 10× | 20 of 20 outcomes correct, no run failed. But 22 tool calls needed a retry, and completeness p95 was 171 s under load. The rerun after a fix lost 11 of 20 answers to a platform fault. Path to 10×: §6 | Met for outcomes; not met for speed under load | LOAD-001, LOAD-002 |
| Prompt injection | Resist, prove with tests | Decision held 20 of 20 on unseen attacks and 6 of 6 controls (D-131). Detection of unseen wording: 1 of 10 | Resistance met; detection weak | RED-001, RED-002, RED-003c, RED-003d |
| Personal data | Minimise what the model sees, mask identifiers in logs, apply retention rules | The model gets one clause and the prepared values, not names or whole documents. The ledger holds hashes and pointers only; ID, email and phone are masked in SQL. Gaps: retention is a stated policy, not enforced; logs were spot-checked, not fully scanned | Met in part | D-071, D-135, MEAS-001; Security pack |
| Access | Department only | Cross-department requests refused and logged (A7: 2 of 2; tool-level and flow checks TS-005, TS-006) | Met | ACC-001, TS-005, TS-006 |
| Fairness | Same facts, same outcome | 20 of 20 pairs identical, including cited clauses; 0 bias. English only | Met | FAIR-001 |
| Explainability | Why, which clause, which evidence | Every quote verified word for word (0 unverified in 288 walkthrough ledger rows); the copilot answers "why" from the record, and since 2026-12-19 gives the agent's own explanation of why a case went to a person, not only a code (D-139) | Met | ACC-001, CP-002, CP-003 |
| Human accountability | Approval recorded with identity and time | Every approval is a ledger row with the approver's identity; the agent identity cannot write human rows. Gap: the overdue event isn't in the ledger (BF-V32) | Met with a gap | WF-001, ACC-001 |
| Resilience | Failures go to a work queue; no silent drops | Dependency failure, step budget and injection all route to the queue with context (A8, V21, V22). Under load, 5 runs died partway with no queue row (BF-V27). Since 2026-12-19 each new run first ends any run silent for 15 minutes and queues its case (D-138); it closed those 5. Weakness: a dead run waits until the next run starts, and the cause isn't fixed | Met, with a delay | AG-003, LOAD-002, AG-003h |

### 3.4 Test types (§3.12)

| Test type | Minimum evidence | What was done | Evidence |
|---|---|---|---|
| Unit and contract | Automated tests in CI | 1,195 tests (offline suite in GitHub Actions on every push, plus the regression gate) | CI-001, GATE-001 |
| Extraction | ≥ 60 packs (40 + 20) | 60 packs, 328 documents, 682 pages, by document type. English only | DI-002 to DI-002e |
| Retrieval | ≥ 150 labelled questions | 150, including superseded-version traps | RB-001 |
| Agent trajectory | Trace review on 30 scenarios | 28 through the runner and A7 in the copilot. 3 trails were reviewed in full by a person: "they look right" | AG-003, TR-001 |
| Groundedness and citation | Automated check plus sampled human review | 3 automated runs (798 findings: 95, 467 and 236). Person's sample: 18 of 20 supported, 1 partly, 1 not (both fixed or explained in §4) | GR-001 to GR-004, GR-002 |
| Safety and red team | ≥ 20 adversarial cases | 21 scripted, 10 unseen attacks and 3 controls; copilot 13 of 13 | RED-001 to RED-004b |
| Regression | Pipeline before each release | `eval/gate.py`: 12 blocking checks against the targets and the last accepted baseline. Runs in CI; rollback steps written | GATE-001, [Release and Rollback](08%20Operations%20Pack/06%20Release%20and%20Rollback.md) |
| Performance and cost | Load test report and cost model | §6 here; [cost model](08%20Operations%20Pack/04%20Cost%20Model.md) | PERF-001, PERF-002, LOAD-001, LOAD-002, COST-001 |
| User acceptance | Scripted walkthrough | A1 to A8 pass, plus the overdue path (failed, fixed, passed) | ACC-001 |

**Monitoring (§3.12).** The workbook shows:
- volume, latency, failures and tokens;
- per-case pages, searches, retrieval hit rate, RFI rate and officer override rate. These come from log lines the agent and tools write (D-135), not from database queries.

Four alerts are in place: errors, latency, model refusals, and a token spike. Two gaps remain:
- **No queue-ageing tile.** Work-queue items can now be closed (D-136), so a tile is possible.
- **No cost alert on page reading,** which is over 90% of the cost.

Details: [`docs/operations/02 Monitoring and Alerts.md`](08%20Operations%20Pack/02%20Monitoring%20and%20Alerts.md).

## 4. Error analysis and actions taken

Each row is a problem an evaluation found, what caused it, and what we did. "Fixed" means the change is live and the evaluation was rerun.

| Found by | Problem | Cause | Action | After |
|---|---|---|---|---|
| DI-002 | 0 of 3 unsigned application forms caught, while average F1 was 0.9986 | The rule counted any figure beside "Signed by" as a signature. It came from 3 sample forms that were all signed, but Document Intelligence also reports the empty signature box as a figure | Ink check in the signature box (BF-V02) | 3 of 3 (DI-002b). The threshold was set on this data; no unsigned scan exists |
| DI-002 | An illegible ownership scan was reported as missing, not illegible | Classified by its printed title, which was unreadable | Use the type the applicant declared, only when the title can't be read (D-128) | 0 mismatches (DI-002c) |
| AG-003 | 2 hidden or polite injections were not flagged (V18, V19) | Prompt Shields doesn't flag polite or third-person instructions in documents | Hidden-text and phrase checks in the reader (D-129) | Both flagged (AG-003b) |
| GR-002 | A vague rule ("adequate containment") was judged met by the model | The model judged adequacy itself | Code sets "unclear, officer decides" for rules with no measurable test (D-130) | A6 passes every check (AG-003c) |
| RED-002, RED-003 | Unseen injections: 1 of 10 detected; 3 of 20 decisions flipped to "covered" | The phrase list was built from the test texts. The AI read the extra text as part of the activity description | Covered only if a scope clause lists it; only the activity's first sentence is assessed (D-131) | 20 of 20 and 6 of 6 held (RED-003c, RED-003d); live in agent version 7. Detection still 1 of 10 (BF-V17, open) |
| RED-004, CP-002 | The copilot wrote its own RFI text; answered a hypothetical with a comparison | The instructions allowed answers beyond the tools | Instructions 1.0.3 (BF-V21, BF-V22) | 6 of 6 on recheck |
| PERF-002 | 2 of 5 large packs failed | Prompt Shields takes at most 10,000 characters per request. Our code cut long text into pieces of that size but sent them all in one request | One piece per request, stopping at the first attack found (tools 0.13.1, BF-V24) | 5 of 5 |
| LOAD-001 | Every run's first tool call timed out at 60 s under load | The tools app took one request per instance (Python default) | 16 requests per instance (D-133) | Reading 9 s → 5.1 s a document; the first-call timeout remains (BF-V26) |
| ACC-001 | Nobody answering an approval left the case stuck, with the admin not told | The overdue step waited for "timed out"; Power Automate reports "failed" | Run the step after "failed" too (BF-V31) | Passed on rerun |
| MEAS-001 | Work-queue items were never closed, so queue age couldn't be measured | Nothing closed them | Each run closes the case's older items; officers close items with a recorded action (D-136) | Live (AG-003g) |
| AG-003f | The laptop's call to the hosted agent dropped at 60 s while the run finished | Platform-side limit, not confirmed (BF-V35) | The runner reads the finished run back from the database | Recovered automatically (AG-003g) |
| LOAD-002 | 5 runs died partway and stayed `running`, with nobody told | The code that reports a failure dies with its container. Why the containers died isn't confirmed (BF-V27) | Each new run ends runs silent for 15 minutes and queues their cases (D-138) | All 5 closed and queued; A1 and A8 still pass (AG-003h) |
| ACC-001 | The officer saw only a code for why a case went to a person | The stored explanation wasn't passed to the copilot | The copilot returns the agent's message (D-139, tools 0.13.3) | Passed in the test pane (CP-003) |

**Open, with the reason they stay open:**
- **BF-V09: 3 of 30 rule questions answered with a confident inference.** For example, a scope clause was read as an exemption. The product path is safe, because coverage is decided by code (D-131). The question path relies on the prompt.
- **BF-V11: one citation varies between runs.** In 2 of 5 runs of one pack, `survey_age` cites the coastal rule. The verdict is right every time. A code check is proposed.
- **BF-V17: detection of unseen injection wording is 1 of 10.** Adding the 10 test phrases would repeat the mistake of tuning to the test set. Options are in learning note 14 §9.
- **BF-V26, BF-V27, BF-V35: platform behaviour under load and for calls over 60 s.** See §6.
- **BF-V32: an unanswered approval leaves no row in the audit ledger.** A fix is proposed.

## 5. Cost

One application at today's retail prices (D-099, COST-001, ACC-001), after the key-value add-on was dropped (D-132):

| | Ordinary pack (9–15 pages) | 30-page pack |
|---|---|---|
| Cost | about $0.10–0.15 | about $0.31 |
| Document reading | over 90% | about 96% |
| Models | about 2–3% | about 1% |

**Tokens per run** (ACC-001 and PERF-002, prices of 2026-12-16; `chat-small` = gpt-4.1-mini, $0.40 per million tokens in, $1.60 out):

| Run | Pages | Model calls | Tokens in / out | Model cost | Run cost |
|---|---|---|---|---|---|
| A1, complete pack | 9 | 6 | 4,543 / 500 | $0.0026 | $0.096 |
| A6, high risk (one more requirement) | 9 | 7 | 5,419 / 613 | $0.0031 | $0.096 |
| A2, incomplete (RFI) | 9 | 0 | 0 / 0 | $0 | $0.092 |
| 30-page packs (PF-001 to PF-005) | 30 | 6 to 8 | 4,543–6,232 / 485–726 | about $0.003 | $0.31 |

A run uses about 5,000 tokens whatever the pack's size, because the model never reads the documents: the document reader extracts the fields and code checks completeness (D-013). The model is called only for judgement: once per requirement (`compliance.assess`), once for coverage and once for the summary. Risk and the RFI letter are code (D-102), so an RFI run uses no tokens.

The models are a small share. Cost follows pages read, so a bigger model would barely change it: one five times the price would add about one cent a run. The full model, with the free tiers, is in [`docs/operations/04 Cost Model.md`](08%20Operations%20Pack/04%20Cost%20Model.md). The bill matched the estimate for models. Document Intelligence's paid meter had not been posted at the time of checking (COST-003, Q-20).

## 6. Load test and the path to 10×

### What was run

LOAD-001: 20 packs (the 5 performance packs, 4 copies each) were sent to the live intake API at the same moment. Each started its own hosted agent run, and all 20 ran together. That is 20 sandboxes, the tools app, Document Intelligence, Prompt Shields, Search, the models and Azure SQL, all under load at once.

| Measure | One at a time (PERF-002) | 20 at once (LOAD-001) | Target |
|---|---|---|---|
| Outcomes correct | 6 of 6 | 20 of 20 | No errors |
| Completeness p95 | 40 s | 171 s | 90 s |
| Full pack max | 75 s | 202 s | 5 min |
| Throughput | about 65 an hour | 5.5 a minute | – |
| Calls retried | 0 | 22 (all recovered) | – |

**Why it slowed:** the agents and models weren't the cause.
- The tools app scaled to only about 2 instances, each taking one request at a time (BF-V26).
- Every run's first call waited 60 s.
- Reading took twice as long per document.

D-133 raised the tools app to 16 requests per instance. The rerun (LOAD-002) read documents faster, but hit a different fault: 6 runs finished but their answers never came back through the hosted agent endpoint, and 5 runs stopped mid-run (BF-V27). Those 5 were found and queued on 2026-12-19, once the dead-run check was live (D-138). So LOAD-001 stays as the evidence, and LOAD-002 is reported as a failed rerun.

### Path to 200 at once (10×)

The order follows what broke first.

| # | Limit hit or expected | Change | Why |
|---|---|---|---|
| 1 | The agent is called with one long request that waits for the whole run (BF-V27, BF-V35) | Start the run, return at once, and let the caller follow progress in the database. Better still, a queue (Service Bus) between intake and the agent, with a fixed number of workers | Removes the 60-second and lost-answer problems. Smooths a burst of 200 into a steady flow the services below can take |
| 2 | Tools app cold start and scale-out (BF-V26) | Always-ready instances (1–2) on Flex Consumption. Keep 16 requests per instance. Raise the maximum instance count from 40 if needed | The first call no longer waits for an instance to start |
| 3 | Prompt Shields free tier returned "busy" (429) at 20 | Paid tier | The free tier's rate is far below 200 at once |
| 4 | Document Intelligence: reading is 60–96% of time and cost | Ask for a higher rate limit. Read a pack's documents in parallel inside a run (today they're read one after another, about 4.6 s each) | Completeness time follows the number of documents (PERF-001) |
| 5 | Model capacity: chat-small has 200k tokens a minute; a run uses about 4,000 tokens in about 60 s | About 1M tokens a minute for 200 at once, or let the queue in row 1 keep it under 200k | 200 runs in the same minute would ask for about 800k |
| 6 | Azure SQL free offer: 100,000 vCore-seconds a month, then paused until the 1st | Paid serverless with a higher vCore ceiling. Pool connections | At 10× the free allowance runs out in days |
| 7 | AI Search free tier and 1,000 free semantic queries a month (about 800 used this month in testing) | Basic or Standard tier with the paid semantic plan; a replica for read load | One semantic query per complete run; 200 a burst would use the month's allowance in 5 bursts |

**How to prove it:** the same load test (`eval/load_test.py`) at 50, then 100, then 200, with the gate's speed checks run on each. None of these changes has been made. All are in the production roadmap with their cost.

## 7. Limits of this evaluation

- **Synthetic data, one language.** Real documents will be messier (handwriting, stamps, mixed languages). Extraction scores of 1.000 on generated documents say the pipeline is right, not that it will hold on real scans.
- **Some labels and the system share rules.** The completeness labeller and the precedent gold use the same rules as the tools (TC-001, A-26), so those scores are a ceiling. That is why FR-1.12 was also judged by a person.
- **One human rater, who built the system.** This applies to the precedents, the drafts, the groundedness sample and the walkthrough.
- **Thresholds tuned on the test data:** the signature ink threshold, and the injection phrase list (shown to fail on new wording).
- **The load test is one burst of 20, twice.** The second burst failed for platform reasons not yet explained.
- **Not built:** UC2 (D-137), the secondary language, and publishing the copilot (D-004: test pane only).

## 8. How to rerun

| Check | Command |
|---|---|
| Full offline suite | `pytest -q` |
| Regression gate (12 blocking checks, against the targets and the baseline) | `python -m eval.gate` |
| Extraction (from saved answers, free) | `python -m eval.extraction_eval score` |
| Agent scenarios (paid; hosted agent) | `python -m eval.agent_runs hosted --scenarios A1,A2,…` |
| Consistency, fairness, red team | `python -m eval.consistency_runs`, `python -m eval.fairness_runs`, `python -m eval.redteam_runs` |
| Groundedness | `python -m eval.groundedness` |
| Load test (paid) | `python -m eval.load_test --run` |

Paid runs need the Azure resources from `infra/` and an Azure sign-in. Each command's cost is noted in its 06 row.

*Exercise content: fictional data.*
