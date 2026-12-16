---
tags: [projects/tm-assessment, learning, evaluation, phase-4]
aliases: [Evaluation, Phase 4, DI-002, extraction evaluation]
created: 2026-12-16
updated: 2026-12-16
---

# Evaluation: measuring UC1 against the brief

> **TL;DR:** Phase 4 measures UC1 against every test row of the brief (§3.12), the success targets (§3.2) and the fairness test (§3.11), with the test sets built in data Stage 8. The first measurement, document reading on 60 packs, scored above every target. It still missed **every unsigned form (0 of 3)**. Three fixes later, 0 mismatches remain. This note explains how the measuring works, what went wrong, and why.

Prerequisites: [[06 Tools]] (`extract_document`, `check_completeness`), [[07 Intake API]], [[13 End to End]] §6 (CI and the offline tests). Running note: it grows with each Phase 4 part.

---

## 1. What Phase 4 measures

Two kinds of checking, easy to mix up:

| | Offline tests (CI) | Evaluation (this phase) |
|---|---|---|
| Question | Does the code do what it was written to do? | Is the system good enough on realistic data? |
| Services | Stand-ins and saved answers ([[13 End to End]] §6) | The real ones: Document Intelligence, the models, search |
| Cost | Free, every push | Paid per run, each run approved first |
| Result | Pass or fail | A number against a target, recorded in `06 Evaluation Log.md` |

The brief's test rows (§3.12) and where each stands. "Part" is a step of the Phase 4 handoff (`docs/handoffs/2026-12-17-phase4-evaluation.md`):

| Brief row | Our test set | Part | Status |
|---|---|---|---|
| Unit and contract | 978 offline tests on GitHub | P1 | Done (CI-001) |
| Extraction | 60 core packs, 328 documents | P2 | Done (DI-002 to DI-002c) |
| Retrieval | 150 questions | Earlier | Done (RB-001: recall@5 0.957) |
| Agent trajectory | 30 scenarios | P3 | Next |
| Groundedness | Quotes in every finding, sampled human review | P4 | Planned |
| Consistency (§3.2) | 20 packs × 5 runs | P5 | Planned |
| Fairness (§3.11) | 20 pairs (name and nationality swapped) | P6 | Planned |
| Red team | 21 adversarial cases, plus about 15 copilot questions (D-127) | P7 | Planned |
| Performance and cost | Run times, tokens, a small load test | P8 | Planned |
| Regression gate, monitoring | `eval/gate.py`, dashboard and alerts | P9 | Planned |

## 2. How the extraction evaluation works (P2)

**What is scored.** The brief asks for "field accuracy by document type and language" on at least 60 packs (40 complete, 20 with seeded defects). We used the 60 core packs: 328 documents of 7 types and 2,612 labelled fields. English only: the secondary language is deferred (A-06, A-07).

**How:** `eval/extraction_eval.py`. Each step has one job:

1. **Pay once.** Each PDF goes to Document Intelligence (the reader) and its text to Prompt Shields (the injection detector). The raw answers are saved in `data/output/di_check/`. 650 new pages, at most $10.40, from the Azure trial credit.
2. **Replay through the real code.** The saved answers go through `extract_document`'s own code, via the same tool runner as in Azure. Then `check_completeness` runs, fed the way the agent's Intake step feeds it. So the score is for the code the agents actually call.
3. **Compare with the answer key** (`labels/*.json`).
4. **Rescore for free.** After a code fix, the same saved answers are scored again. That's how the fixes below were measured three times at no cost.

> [!tip]
> Separating "call the paid service" from "score" is the habit that made this phase cheap. A mistake in our code never needs a second paid run.

**The numbers, defined once:**
- **Classification accuracy:** the share of documents whose type is right (C1 to C4, P1-1, P2-1, P2-2). Target 95% (FR-1.2).
- **Field precision, recall, F1:**
  - precision = of the values we extracted, how many are right;
  - recall = of the values on the page, how many we got;
  - F1 balances the two. Target 0.92 (FR-1.3).
- **Completeness per item:** for each checklist item, does the result (present, missing or invalid) and its reason match the key? Target 95% (FR-1.5).

## 3. What went wrong, and the fixes

**First result (DI-002):**
- classification 99.7%;
- field F1 0.9986;
- completeness at least 95% on every item.

Every target was met. **And all 3 unsigned application forms were read as signed**, so 3 packs that must be refused as incomplete passed as complete.

| Finding | What happened | Why | Fix |
|---|---|---|---|
| BF-V02 | Unsigned forms read as signed (0 of 3 caught) | The code said "a picture next to *Signed by* = signed". The form always draws an empty bordered box, and Document Intelligence reports the **empty box** as a picture. Our earlier check (DI-001) had 3 sample forms, all signed, so this never showed | **Ink check:** render the box and count dark pixels, leaving out the border and the printed line. Signed forms show 2.6–3.6%, empty boxes 0.0%, scans add none. The threshold is 0.5% |
| BF-V03 | A water-quality value missed | The reader put "4,100 mg/L" in the unit column and left the value column empty | If the value cell is empty, read the next cell |
| BF-V04 | An unreadable scan reported "not submitted" instead of "illegible" | Its title read as "Evidence of Sand owocevtip", so its type was unknown and the agent left it out | **D-128 (Decision Log, accepted):** only for an illegible file with an unreadable title, use the type the applicant declared at upload (a narrow SQL view over the intake's ledger row) |
| BF-V05 | The paid run stopped at about 242 of 312 documents | One document timed out 5 times, and that error ended the whole run | Resumed (saved documents are skipped). To do: skip and list a failing document |
| BF-V01 (P1) | 45 tests failed on a clean copy of the repo | They relied on saved answers only the laptop had | The answers kept as test fixtures ([[13 End to End]] §6.4) |

**After the fixes (rescored for free):**

| | DI-002 | DI-002b (signature, column) | DI-002c (+ D-128) |
|---|---|---|---|
| Classification | 0.997 | 0.997 | **1.000** |
| Field F1 | 0.9986 | 1.000 | **1.000** |
| Unsigned forms caught | **0 / 3** | 3 / 3 | 3 / 3 |
| Completeness, lowest item | 0.950 | 0.983 | **1.000** |
| Verdict right | 57 / 60 | 60 / 60 | 60 / 60 |

**Why D-128 is safe:** the applicant's claim is used only for a file that is already illegible. Such a file is always marked invalid, so the claim can't make a document pass. It only changes the reason to "illegible, please re-scan" (RD-07 Art.7).

## 4. What a run costs

In production the question after "is it right?" is "what does each application cost, and what drives it?" The brief asks for a cost model (§3.12 performance and cost). D-099 (Decision Log, accepted) keeps prices **out of the running system**: the ledger records *usage* (tokens, pages, queries), and prices are applied afterwards, so a price change never means a redeploy.

**How it fits together:**

```text
Azure Retail Prices API ──► eval/prices.yaml          (price book, dated; refreshed by hand)
audit.agent_steps + work.documents ──► facts per run  (tokens by model and prompt, pages, retries, queries)
facts × prices ──► cost block per run ──► batch summary (mean, p50, p95, max)
```

- `eval/prices.py --refresh` fetches the list price of each meter we use and writes the book with its date.
- `eval/cost_model.py` turns a run's ledger rows into facts, then prices them. Every component says whether it is **measured** (from the ledger), **estimated** (Prompt Shields records, embeddings) or an **upper bound** (retries).
- `eval/agent_runs.py` now adds a `cost` block to each run and a batch summary to the results file.

**A real run, A1 (DR-005):**

| Component | Usage | Cost (USD) |
|---|---|---|
| Document reading (layout) | 9 pages | 0.090 |
| Key-value add-on | 9 pages | 0.054 |
| Models (11 calls) | gpt-4.1-mini tokens | 0.0026 |
| Semantic ranker, Prompt Shields, embeddings | 1 query, a few Shields records, 2 embeddings | ~0.003 (mostly free tier today) |
| **Total** | | **0.150 list, 0.147 after free tiers** |

> [!tip]
> The intuition "LLM tokens are the cost" is wrong here. **Reading documents is about 96% of a run; the models about 2%.** Optimise the page reader first.

**The cheapest lever, tested for free (COST-002):** the key-value add-on is $6 of every $16 per 1,000 pages. All 328 saved answers were rescored with the key-value pairs removed: **0 fields lost**, because every field on our forms sits in a table and the pairs were only a backup (BF-V06). Dropping the add-on would cut a run by about 36%. It's a proposal, not done: a form with free-text "Label: value" lines would need it back.

**Other levers:** don't re-read a file already read (cache by file hash), and fewer retries after timeouts.

**Checking the estimate against the bill (COST-003):** first reconciliation (partial, 2026-12-16): the bill has usage only up to the first hours of 16 December, so the P2 run's 650 pages (estimate $6.50 layout + $3.90 add-on) aren't posted yet. Model meters agree with the ledger (15 December: gpt-4.1-mini $0.0057 for the day, in line with about $0.0026 per run). One surprise: **no paid page meter for Document Intelligence on any day so far**, only meters labelled "Free" (Q-20). Recheck once the 16th is posted.

## 5. Lessons

- **Averages hide rare failures.** 3 unsigned forms among 328 documents barely move the averages, yet each one is a wrong decision. Report the rare cases on their own line.
- **A rule designed on a small sample needs a negative example.** DI-001's 3 forms were all signed, so the signature rule had never seen "unsigned".
- **Know when a threshold is tuned on the test data.** The 0.5% ink threshold was set on these same 60 packs, and no unsigned *scanned* form exists. The log says so (DI-002b) instead of claiming more.
- **Use an untrusted claim only where it can't help a bad case.** The declared type can change a reason, never a pass.
- **Measure cost by component before optimising.** The guess (model tokens) was wrong; the ledger showed document pages.
- **A fix isn't live until it's deployed and checked there.** All three fixes were measured offline, then published (`func-tools` 0.11.0, the SQL view) and called once live on the same documents (TS-007).

## 6. Status

- **Done:**
  - P0: plan and counts.
  - P1: CI on GitHub.
  - P2: extraction. 60 packs; 0 mismatches after D-128, measured offline.
  - Cost per run: price book, cost model, cost blocks in the runner (COST-001); the free no-add-on experiment (COST-002).
- **Live in Azure (2026-12-16):** the SQL view is applied and `func-tools` 0.11.0 is published. TS-007 checked the three cases on the deployed app.
- **Next:**
  - P3: the 26 remaining trajectories and 30 abstention questions;
  - then consistency, fairness and the red team.

## 7. Common confusions

- **"All targets were met, so why fix anything?"** The targets are averages. Missing every unsigned form is a wrong decision each time, whatever the average.
- **"Did the fixes cost another paid run?"** No. The service's answers were saved once; each fix was rescored from them for free.
- **"Isn't trusting the applicant's declared type risky?"** It's used only for an illegible file, which fails anyway. It changes the reason in the request, not the outcome.
- **"Is 1.000 proof the reader is perfect?"** No. It's perfect on these 60 English packs, made from a few templates, and the signature threshold was tuned on them. New layouts, the secondary language or real handwriting could behave differently.
- **"Why not keep prices in the ledger?"** Prices change; usage doesn't. Recording usage and pricing it later (D-099) keeps old runs comparable and the running system free of price data.
- **"Why does CI pass when the evaluation found bugs?"** CI checks what the code was written to do. The evaluation found cases nobody had written a test for. Each finding now has a test, so CI will catch it if it comes back.
