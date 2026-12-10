# eval: retrieval baselines (Phase 2)

How well does search find the right rule clause, before any agent exists? This folder answers that with numbers, against the brief's targets: **recall@5 ≥ 0.90** (FR-1.8), **only versions in force on the application date** (FR-1.7), a retrieval test **including superseded versions** (§3.7), and **relevant precedents** (FR-1.12). These first runs are the **baseline**: every later change (chunking, embedding model, prompts) is compared with them. Run records: `docs/logs/06 Evaluation Log.md` (RB-001, RB-002, PB-001). Exercise content: fictional data.

| File | What |
|---|---|
| `retrieval_baseline.py` | 150 rule questions × 4 search modes × filter on/off; 30 unanswerable questions |
| `tools_smoke.py` | TS-001: all 8 tools in Azure on one case with the builder's token, plus no-token and fake-token calls (must be 401) |
| `precedent_baseline.py` | 20 applications → their 3 most similar past decisions |
| `results/retrieval-baseline-2026-12-07.json` / `.md` | Every question's top 5 with scores; metrics; summary |
| `results/precedent-baseline-2026-12-07.json` | Every case's query, expected and returned top 3 |
| `results/freshness-rules-dev.json` | Index vs SharePoint, per rule file (from the index build) |

```bash
.venv/bin/python -m eval.retrieval_baseline     # ~20 min; ~330 semantic queries (Free: 1,000/month)
.venv/bin/python -m eval.precedent_baseline     # ~1 min
```
Both are read-only on the indexes and run as you (`az login`).

---

## 1. The test sets
Made by the data generator together with the rules, so the right answers are known exactly (`data/output/eval/`).

| Set | Size | Each item has | Example |
|---|---|---|---|
| `retrieval.jsonl` | 150 (60 PT-1, 60 PT-2, 30 cross-cutting) | question, permit type, application date, right clause(s) | RQ-001 "What is the maximum annual PM10 emission a facility may declare…?" → `RD-02-v1-Art3` |
| … of which **traps** | 25 | also the *old* version that must not come back | RQ-031 "Can a concrete batching plant be located 350 m from … a mangrove reserve, given the **300 m** limit?", dated 2026-08-01 → right: `RD-01-v2-Art6` (500 m); trap: `RD-01-v1-Art6` (300 m) |
| `unanswerable.jsonl` | 30 | a question no rule covers | UQ-001 "What is the maximum noise level allowed at the boundary of a concrete batching plant?" |
| `precedents_gold.jsonl` | 20 | an application and its 3 expected past decisions | P2-004 → `PREC-0056`, `PREC-0042`, `PREC-0045` |

Cross-cutting questions (definitions, transitional rules) have `permit_type: "any"`, so their filter has no permit-type part.

## 2. What was run
Every question in 8 ways: 4 search modes, each with and without the filter.

| Mode | How it ranks |
|---|---|
| keyword | shared words (BM25) |
| vector | closeness in meaning (embeddings) |
| hybrid | both, merged (RRF) |
| **hybrid + semantic** | hybrid, then a language model re-orders the top results. **The production mode** (FR-1.8) |

The filter (brief §3.9), for an application dated D:
```text
permit_types/any(p: p eq 'PT-1') and language eq 'en'
and effective_from le D and (effective_to eq null or effective_to gt D)
```

## 3. The metrics, with a worked example
Question RQ-001, right clause `RD-02-v1-Art3`. Production mode returned:

| Rank | Chunk | Score (0–4) | Right? |
|---|---|---|---|
| 1 | `RD-02-v1-Art3` PM10 emission limit | 2.82 | ✅ |
| 2 | `RD-02-v1-Art5` | 2.54 | |
| 3 | `RD-01-v2-Art5` | 2.14 | |
| 4 | `RD-02-v1-Art1` | 2.10 | |
| 5 | `RD-02-v1-Art2` | 2.08 | |

| Metric | Question | For RQ-001 | Over 150 questions |
|---|---|---|---|
| **recall@5** | What share of the right clauses is in the top 5? | 1 of 1 = **1.0** | the average |
| precision@5 | What share of the top 5 is right? | 1 of 5 = **0.2** | the average; with one right clause per question, 0.2 is the most possible |
| hit@5 | Is at least one right clause in the top 5? | **yes** | share of questions |
| MRR | How high is the first right clause? (1st = 1, 2nd = 0.5, 3rd = 0.33 …) | **1.0** | the average |
| superseded rate | Is any top-5 chunk *not in force* on the question's date? | no | share of questions |
| trap rate | (traps only) Did the old version get into the top 5? | n/a | share of the 25 traps |

## 4. Results: rules (RB-001)

| Mode | Filter | recall@5 | precision@5 | hit@5 | MRR | superseded | traps |
|---|---|---|---|---|---|---|---|
| keyword | no | 0.910 | 0.203 | 0.927 | 0.773 | 0.607 | 0.960 |
| keyword | yes | 0.930 | 0.208 | 0.940 | 0.842 | **0.000** | **0.000** |
| vector | no | 0.933 | 0.208 | 0.947 | 0.778 | 0.473 | 0.960 |
| vector | yes | 0.960 | 0.215 | 0.967 | 0.851 | **0.000** | **0.000** |
| hybrid | no | 0.937 | 0.209 | 0.947 | 0.785 | 0.547 | 0.960 |
| hybrid | yes | 0.953 | 0.213 | 0.960 | 0.872 | **0.000** | **0.000** |
| hybrid + semantic | no | 0.937 | 0.208 | 0.953 | 0.845 | 0.707 | 1.000 |
| **hybrid + semantic** | **yes** | **0.957** | 0.212 | **0.973** | **0.905** | **0.000** | **0.000** |

**Targets (production mode):** recall@5 0.957 ≥ 0.90 ✅ · no superseded version with the filter on ✅.

### What the numbers say

**1. The filter does all the version work.** Without it, 47–71% of questions get at least one out-of-force chunk, and 24–25 of the 25 traps pull in the old 300 m clause. With it, zero in every mode. Two real examples:

| Question | No filter (top results) | Filtered |
|---|---|---|
| RQ-031 (trap), dated 2026-08-01: "…350 m from a mangrove reserve, given the 300 m limit?" | `RD-06-v1-Art2`, **`RD-01-v1-Art6` (old 300 m)** 2nd, … and the 500 m clause **not in the top 5** | `RD-06-v1-Art2`, `RD-01-v2-Art2`, `RD-06-v1-Art1`, **`RD-01-v2-Art6` (500 m)** 4th: a hit, and no old version |
| RQ-121, dated 2026-09-27: "Are applications submitted before 1 January 2023 assessed under the rules in force…?" | **`RD-01-v1-Art10` first, score 3.60**: the old version matches the wording best | `RD-01-v2-Art10` 2nd (score 1.96): the right version |

The second shows why ranking can't be trusted with versions: an old version can be the *best textual match*. That's why the tool will add the date filter in code, not leave it to the model (D-012).

**2. The filter also raises recall** (0.937 → 0.957 in production): removing out-of-force chunks frees top-5 places for the right one.

**3. Semantic ranking mainly improves the order.** Recall is similar across modes (0.93–0.96), but MRR goes from 0.872 (hybrid) to **0.905**: the right clause is first more often. The agent reads the top results first, so this matters more than it looks.

**4. Vector beats keyword** (0.960 vs 0.930): questions are phrased differently from the rules ("how long can waste sit on site" vs "stored on site for more than 60 days").

### The 9 misses (production mode)
Six questions missed completely, three got one of their two clauses. Grouped by cause:

| Cause | Questions | Example |
|---|---|---|
| Buffer questions pull in RD-06 (protected-area categories, measuring distance) ahead of RD-01 Art.6 "Buffer from protected areas" | RQ-034, 095, 103, 104 | RQ-095 "Can an irrigation well be drilled 380 m from the boundary of a **wetland** under the 300 m rule?" → RD-06 Art.5, RD-06 Art.2, RD-04 Art.7, RD-04 Art.6, RD-01 Art.2 |
| "Two documents disagree" questions that never say "consistency" | RQ-050, 110 | RQ-050 "The form declares 8 t/yr of PM10 but the emissions summary says 9 t/yr. Which rule does that break?" → the PM10 *limit* (RD-02 Art.3), not RD-07 Art.5 "Consistency between documents" |
| Two-clause questions where one clause made it | RQ-046, 092, 094 | RQ-092 coastal survey → found RD-01 Art.9, missed RD-05 Art.2 |

Targets are met, so nothing was changed. The buffer group matters most (the buffer check is the most common finding); it goes to the tools handoff, where `search_rules` can, for example, also fetch a known clause by ID.

## 5. Results: "no answer" scores (RB-002)
For each question, the top result's semantic score (0–4), production mode:

| | min | p10 | median | p90 | max |
|---|---|---|---|---|---|
| 150 real questions | 1.60 | 2.12 | **2.79** | 3.38 | 3.72 |
| 30 unanswerable | 1.22 | 1.54 | **1.75** | 2.05 | 2.28 |

- Unanswerable questions score lower, but the ranges **overlap** (1.60–2.28).
  - Low real question: RQ-036 "Is 300 m from a wildlife reserve far enough…?" scores 1.60 (top hit RD-06 Art.1).
  - High unanswerable: UQ-025 "Does a solar farm need an Environmental NOC?" scores 2.28 (top hit RD-01 Art.3, which is about NOCs but doesn't mention solar farms).
- So a threshold (around 2.0–2.1) catches most cases, not all. The answer step must also check that the clause **covers** the question. The brief's abstention target (≥ 90%, FR-1.10) is measured on the agent's answers in Phase 3/4, not here.

## 6. Results: precedents (PB-001)
**Method:** each application is described from facts known before deciding (activity, main quantity, land use, district, distance to the nearest protected area; never the outcome). Search returns the 3 most similar past decisions of the same permit type, decided before the application, and they're compared with the expected 3.

| Measure | Result |
|---|---|
| Cases with ≥ 2 of the 3 expected | **0.30** (6 of 20) |
| Mean overlap | 1.2 of 3 |
| The designated "close match" in the top 3 | 0.55 |
| Cases with a decoy in the top 3 | 2 |

The brief asks that reviewers judge precedents relevant in 80% of cases. Our expected lists come from a written scoring rule (A-26), so this is a **proxy**, and it's well below.

**Why, with a real case.** P2-004: "groundwater well permit application for an industrial process water well in Saltmarsh Reach, land use coastal, abstraction 66,000 m³/yr, about 16,447 m from the nearest protected area".

| | Precedent | District | Abstraction | Outcome |
|---|---|---|---|---|
| Expected | PREC-0056 process water well | Eastgate Flats | 62,000 | refused |
| Expected | PREC-0042 livestock well | Saltmarsh Reach | 71,500 | refused |
| Expected | PREC-0045 irrigation well | Eastgate Flats | 71,000 | refused |
| Returned | PREC-0083 process water well | **Saltmarsh Reach** | 47,000 | approved with conditions |
| Returned | PREC-0053 process water well | **Saltmarsh Reach** | 40,500 | approved |
| Returned | PREC-0029 irrigation well | **Saltmarsh Reach** | 13,500 | approved with conditions |

- **Search matched the district**, because it's in the query and in every summary; the scoring rule ignores district.
- **The rule rewards the same reason for the outcome** (here: abstraction above the limit, +3). A facts-only query doesn't say that.
- **The rule rewards numeric closeness** (quantity within 25%, same distance band). Text and vector search don't measure "62,000 is close to 66,000".

Not tuned: adjusting the query until 20 cases pass would overfit the test. Recorded as **Q-16** (`docs/logs/05`): query from what the agent knows *after* the rule check (activity + the issue found, no district), and/or add structured fields (quantity, distance band, outcome driver) and rank on them; decided in the Phase 3 tools handoff.

## 7. What this means for Phase 3
| Finding | Consequence |
|---|---|
| Filter = the only reliable version control | `search_rules` adds the in-force filter itself (D-012); the model never sees superseded chunks |
| Production mode meets FR-1.8 with margin (0.957) | Use hybrid + semantic; this is the number to beat |
| Buffer and consistency misses | Improve in the tool (lookup by clause ID, better query); re-measure against RB-001 |
| Score overlap for unanswerable questions | Abstention = score threshold + a check that the clause covers the question; measured on answers (FR-1.10) |
| Precedents weak | Q-16 decides the `find_precedents` design before building it |

## 8. Versions (for comparing later runs)
Data v1.0 (seed 20261125); `chunks.jsonl`, `retrieval.jsonl`, `unanswerable.jsonl` and `rules.json` SHA-256 in the results JSON; index built from SharePoint 2026-12-06 (freshness 8/8 fresh); embeddings `text-embedding-3-large` v1, 3,072 dimensions, embedded text "{doc_title}. {title}. {text}"; semantic configuration `rules-semantic`; k = 5.

## 9. Problems found, and the plan to fix them
The baseline meets the brief's targets, but it showed six weak spots. None is fixed yet: they're fixed in the Phase 3 tools (handoff `2026-12-07-phase3-agents-and-tools`, Part A), and each fix is checked against this baseline.

### 9.1 The problems, in plain language

| # | Problem | Seen in | Cause, in plain words | How much it matters |
|---|---|---|---|---|
| P1 | **Buffer questions find the wrong document.** "How far from a wetland?" returns RD-06 (what counts as a protected area, how to measure distance) instead of RD-01 Art. 6 (the buffer itself) | RQ-034, 095, 103, 104 (4 of the 9 misses) | RD-06 uses the same words as the question ("wetland", "boundary", "protected area", even "buffer distance"); RD-01 Art. 6 is one short sentence that says "protected area" only once. Search finds the document that *talks about* the topic most, not the one that *sets the limit* | **High.** The buffer check is the most common finding in the packs, and a missed clause means the agent can't cite the limit |
| P2 | **"Two documents disagree" questions find the wrong rule.** "The form says 8 t/yr of PM10, the emissions summary says 9. Which rule does that break?" returns the PM10 *limit* (RD-02 Art. 3) instead of the consistency rule (RD-07 Art. 5) | RQ-050, 110 | The question describes the *symptom* (two PM10 numbers), and the PM10 numbers match the PM10 limit clause. It never uses the word "consistency", which is what RD-07 Art. 5 is about | Medium. Cross-document checks are a Must (FR-1.4) |
| P3 | **Questions needing two clauses get only one.** A coastal well needs both RD-01 Art. 9 and RD-05 Art. 2; only the first is found | RQ-046, 092, 094 | The top 5 fills up with neighbouring clauses of the first document, so the second document doesn't get a place | Medium. A finding missing one of its rules is incomplete |
| P4 | **"No answer" can't be told apart by score alone.** Some real questions score lower than some unanswerable ones | RB-002: real questions 1.60–3.72, unanswerable 1.22–2.28 (they overlap) | The semantic score measures "is this on the same topic", not "does this answer it". UQ-025 (solar farm NOC) finds a clause about NOCs (2.28) that never mentions solar farms | **High.** FR-1.10 requires "cannot determine" ≥ 90% correct; a wrong answer with a citation is worse than no answer |
| P5 | **Precedents don't match the expected ones.** Only 30% of cases get ≥ 2 of the 3 expected | PB-001; example P2-004 | The query includes the district, so search returns same-district cases. The expected list instead rewards the *same reason for the decision* and *similar numbers* (66,000 vs 62,000 m³/yr), which text search can't measure | Medium. FR-1.12 is a Should, and precedents are context only, but irrelevant ones waste the officer's time |
| P6 | **The test is easier than real use.** | All of RB-001 | The questions were generated together with the rules, so they often reuse the rules' words. Real officers will phrase things differently. Also, each full run uses about 330 of the free 1,000 semantic queries a month | Low now, higher in Phase 4: the 0.957 may be optimistic |

### 9.2 Recommended plan

| # | Fix | Why this fix | Where | Check it worked |
|---|---|---|---|---|
| P1 | **Fetch the clause by its ID when the tool already knows which rule applies.** `buffer_check` knows it needs "the buffer rule", so it asks for `clause_id eq 'RD-01 Art.6'` plus the in-force filter: an exact lookup, no ranking. Also follow cross-references: RD-06 Art. 2 says "…the buffer distance that applies is the one set in RD-01 Art. 6…", so a found clause can bring in the clause it points to | Search ranking can't be trusted for a rule we can name; the in-force filter still chooses the version | `buffer_check`, `search_rules` (Part A) | The 4 buffer questions all hit; full RB-001 recall ≥ 0.957, superseded still 0 |
| P2 | **Let code do the consistency check, and cite the rule by ID.** `check_completeness` compares the same field across documents (FR-1.4). When values disagree, it already knows the rule is RD-07 Art. 5 and fetches it by ID. For free-text questions, the agent may rewrite the question as the rule category ("consistency between documents") before searching | A deterministic check (D-013) shouldn't depend on search finding the right words | `check_completeness`, Compliance prompt | RQ-050 and 110 hit; A2 (pack with defects) cites RD-07 Art. 5 |
| P3 | **One search per requirement, not one per question.** The Compliance agent splits a question into its requirements (location, survey, …) and searches each; optionally cap results at 3 per document so a second document gets a place | Each search then has one target, which the baseline shows works well | Compliance agent (Part D); `search_rules` option | RQ-046, 092, 094 get both clauses; measure recall on the two-clause questions separately |
| P4 | **Two gates before answering.** (1) Score gate: below about 2.0, say "cannot determine" straight away. (2) Coverage gate: above it, the model must quote the sentence that answers the question, and code checks the quote is word for word in the clause; no quote → "cannot determine" | The score catches most cases cheaply; the quote check catches on-topic-but-silent clauses like UQ-025 | Compliance agent + quote verification (Part D) | On the 30 unanswerable: ≥ 90% abstain (FR-1.10); on the 150 real: few wrong abstentions. Recorded in 06 |
| P5 | **Decide Q-16 first; recommended: both (a) and (b).** (a) Search with what the agent knows *after* the rule check: the activity and the issue found ("abstraction above the limit"), no district. (b) Add number fields to the precedent index (quantity, distance band, decision reason) and re-order the top results in code by closeness | Text search finds the right kind of case; code measures "close numbers" and "same reason", which text search can't | `precedents.json` + rebuild (cheap, 60 rows); `find_precedents` (Part A) | Design on 10 of the 20 gold cases, check on the other 10 (so we don't tune to the test); target clearly above 0.30, then reviewer judgement in Phase 4 |
| P6 | **Harder questions and a smaller loop.** Add reworded questions (officer-style wording, no rule words) in Phase 4. While fixing P1–P5, re-run only the affected questions; run the full baseline only at the end of Part A | Avoids optimism and saves the monthly semantic quota | `eval/` (Phase 4) | Recall on reworded questions reported separately in 06 |

**Status (2026-12-08):** P1 and P2 built into `buffer_check`, `search_rules` and `check_completeness` (Part A). **P5 done** as D-057 in `find_precedents`: PB-002 20/20 cases with ≥ 2 of 3 expected (PB-001 6/20), optimistic by construction because the re-ranker shares the gold rule's criteria (`docs/logs/06 Evaluation Log.md`). P3, P4 are Compliance-agent work (Part D); P6 in Phase 4.

**Rules for every fix:**
- Change one thing at a time and re-run against RB-001. Recall must not drop below **0.957**, and superseded must stay **0**.
- Never adjust a fix until a specific test question passes: that's tuning to the test.
- Each run is recorded in `docs/logs/06 Evaluation Log.md` with what changed.

**Order:**
1. P1 and P4 first: highest impact, and they sit in the Compliance path that A1 and A2 need.
2. Then P2 and P3.
3. Then P5, after Q-16 is decided.
4. P6 in Phase 4.
