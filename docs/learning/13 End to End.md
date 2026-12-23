---
tags: [projects/tm-assessment, learning, end-to-end, audit, ci, phase-3, phase-4]
aliases: [End to end, Part H, Phase 3 close, one case end to end, CI, GitHub Actions]
created: 2026-12-16
updated: 2026-12-23
---

# End to End: one case through everything Phase 3 built

> **TL;DR:** Phase 3 built the whole UC1 path: an application arrives, AI agents assess it and draft the letter, an officer reviews it in a copilot, an approver signs it off in Teams, and the letter goes out. Part H proved the path holds together by reading each case's **audit trail** from the first row to the last: A1 (approved), A2 (request for information) and A8 (a failure, safely handed to a person). All three trails are complete (E2E-001). §6 adds the other end-to-end check: GitHub rebuilds the whole repo from scratch and runs every test on each push (CI-001).

Prerequisites: this note links into the part notes rather than repeating them. Read them first or alongside: [[07 Intake API]], [[09 Agents]], [[10 Drafting]], [[08 Audit Ledger]], [[11b Power Automate]] §1.3 (the running order), [[12 Copilot Studio]], [[12b The Review Flow]].

---

## 1. The chain, part by part

In the building analogy ([[01 Microsoft Cloud Basics]]): reception logs the file (intake), case workers prepare it (agents), an officer studies it at the reading-room desk (copilot), the registry office gets it signed and posted (flows). Every hand-over is written in one book nobody can edit (the ledger).

| Part | What happens | Who acts, as which identity | Leaves behind | Note |
|---|---|---|---|---|
| B: intake | The applicant's pack arrives through the intake API; a case is created | `func-intake`, as its managed identity `id-func-intake-dev` | Case row in Azure SQL; files in SharePoint; ledger `intake.received` | [[07 Intake API]] |
| D: agents | Intake → Records → Compliance → Risk: documents read, rules searched, findings, risk, recommendation | Hosted agent `uc1-agent` in Foundry, as its own agent identity | `work.*` rows; a ledger row per tool start and finish and per model call | [[09 Agents]] |
| E: drafting | Decision pack and letter (or RFI letter) drafted | The same agent, tool `generate_pack` | Word and PDF in `Drafts/`; `work.drafts` | [[10 Drafting]] |
| F: queue | `Case ready` reads the review queue every 5 minutes (while On) | Flow, on the admin's connections (D-109) | Dataverse case row; Teams message to the reviewer | [[11b Power Automate]] §3 |
| G: review | The officer asks questions, then accepts, edits or rejects each finding and submits | The officer, through the copilot; tools on `func-tools` see the officer's token (on-behalf-of) | Ledger `copilot.case_viewed`, `review_submitted` | [[12 Copilot Studio]], [[12b The Review Flow]] |
| F: approval | `Send to approval` → `Review and approval`: department check, feedback saved, approval card, letter finished, archived, emailed | Flow; the approver answers in Teams in their own name | Dataverse feedback and decision rows; ledger `workflow.decision_recorded` | [[11b Power Automate]] §4, §5 |

**Who never talks to whom:** the agent never calls a flow, and no flow calls the agent. They meet in Azure SQL (the review-queue view) and SharePoint (drafts and links). See [[11b Power Automate]] §1.1.

## 2. One case, end to end: A1 (`UC1-PT1-000013`)

The real rows from its trail (`python eval/case_trail.py UC1-PT1-000013`, 2026-12-16). Row numbers are the ledger's own sequence.

| When (UTC) | Row | What | Committed by |
|---|---|---|---|
| 2026-12-09 14:44 | 24 | `intake.received`: the pack came through the live intake API (IN-001) | `id-func-intake-dev` |
| 2026-12-15 08:21:21 | 665 | The agent's run `92569c01` starts: `list_case_documents`, then each `extract_document` | the agent identity |
| 08:21–08:22 | 666–706 | Rules searched, applicant history, precedents, buffer check, completeness, the model's judgements, `generate_pack` (pack and letter) | the agent identity |
| 08:22:19 | 707 | `workflow.run_ended`: `awaiting_review`. The whole run took about a minute | the agent identity |
| 08:30 | (Dataverse) | `Case ready` creates the case row `ready_for_review`; Teams message to reviewer.air | flow (admin's connection) |
| 08:40:19 | 762 | `copilot.review_submitted`: 5 findings accepted, outcome approve | `id-func-tools-dev`, acting for reviewer.air |
| 08:43:29 | 764 | `workflow.decision_recorded`: approved by reviewer.air in Teams; letter emailed | the flow's SQL connection |

- **Two time scales.** The agent's part takes a minute. The officer's and approver's parts take as long as people take; nothing waits on them.
- **Who committed each row** is read from the ledger itself, not typed by the caller (D-075). That's what makes the trail evidence, not a log.
- **The officer's reason is stored as a fingerprint** (SHA-256), not as text (D-071).

## 3. What each scenario proves

| Scenario | Path | Rows | End |
|---|---|---|---|
| **A1** complete, low risk | Every part above | 282 (7 agent runs over the project, 3 review submissions, 3 decisions) | Decided; letter sent |
| **A2** incomplete (`UC1-PT2-000033`) | Agent drafts a **request for information**; reviewer.gw reviews in the copilot, where only "Request information" is allowed; reviewer.gw approves (D-111) | 93 | Decided; RFI letter sent |
| **A8** document reading fails (`UC1-PT2-000015`) | The agent can't read the documents, stops with `failed_to_queue` (`dependency_failure`) and puts the case in the work queue for a person. `Case ready` never queues it; the copilot says it isn't ready | 23 | **No decision**, by design: a failure is never turned into a recommendation |

Each trail passed the completeness check: every tool that started also finished, nothing finished without starting, and every prompt named is registered with its hash (D-070, D-072, D-075). 0 problems in all three (E2E-001).

Also proven elsewhere in Phase 3: A6 (high risk, a rejected finding, section-head approval, CP-001) and A7 (another department refused and logged, by the tool and by the flow: TS-005, TS-006).

## 4. Replaying a case

"Any decision can be replayed from the audit" (FR-1.19) means:

- **Who can:** the auditor (`platform.ops`, role `auditor`) reads `audit.v_case_trail` and nothing else: no case data ([[08 Audit Ledger]] §6, §7).
- **How:** `python eval/case_trail.py <case>` lists the rows in order, names the identity that committed each, and runs the checks.
- **What it shows:** which rules were searched and returned, which documents read, which prompt version made each judgement, what the officer looked at and decided, who approved. The case content itself stays in the case tables.
- **Gap found:** the script's JSON output carries sign-in names with the tenant domain, so it isn't saved in the repo (BF-H02).

## 5. What Phase 3 proved, and what it didn't

**Proved:**
- One case can go from arrival to a sent letter with a person deciding at two points (officer, approver), and nothing reaches the applicant before approval (FR-1.17).
- Every step is in an append-only ledger, committed by the identity that acted.
- Failures stop safely and go to a person (A8); another department is refused and logged (A7).

**Not proved, or done by a stand-in:**
- **Starting the agent.** In every run, our runner script (`eval/agent_runs.py hosted`) sent the case ID to the hosted agent. Nothing starts it automatically when intake creates a case: intake never starts the agents (D-065), and D-079 left the automatic start to Part F, which went the other way (the flow reads the agent's results, D-109). Production would add that trigger.
- **The queue is polled.** `Case ready` reads every 5 minutes and is switched off between sessions to save the free database compute (D-115, R-17). Production: an event instead.
- **Test pane only.** The copilot isn't published to Teams (D-004).
- **Run later, in Phase 4:** the overdue path (passed on A3 after the BF-V31 fix, ACC-001); the evaluation suite, red team and consistency runs ([[14 Evaluation]]). A6's containment judgement, which differed from the answer key twice (DR-004, DR-005), was addressed by D-130; A6 then passed (AG-003c).
- **Demo-only shortcuts:** the flows use the admin's connections (D-109); 10-minute approval timeouts; two approvals finishing together could share the working letter (R-19).

## 6. Automated tests on GitHub (CI)

### 6.1 What CI and CD are
- **CI (continuous integration):** every time code is pushed, a machine you don't control checks out a fresh copy and runs the tests. If they fail, you see a red cross next to the commit. It catches "works on my laptop" problems.
- **CD (continuous delivery or deployment):** the next step, where a pipeline also deploys what passed. **We don't do CD.** Every deployment here is run by hand after a what-if and your yes (CLAUDE.md rule 3, D-035).
- **GitHub Actions** is GitHub's CI service. A **workflow** is a YAML file in `.github/workflows/`. It says when to run (*on push*), on what machine (*runs-on*) and which commands (*steps*). Public repositories get it free; private ones get free minutes each month.

Analogy: the building's fire drill. Nobody trusts that the exits work because the architect says so. Someone walks the route from an empty room, on a schedule. The clean machine is the empty room.

### 6.2 What our workflow does
File: `.github/workflows/tests.yml`. Brief: §3.12 *Unit and contract: automated test run in CI*, and §5.2 *rebuildable from the repo*.

| Step | What it does | Why |
|---|---|---|
| Check out | A fresh Ubuntu machine gets the repo, and nothing else | No `data/output/`, no `.env`, no Azure sign-in: only what's committed |
| System libraries | Installs Pango (WeasyPrint draws the PDFs with it), unixODBC (`pyodbc` needs it to load) and Liberation Sans | Linux has no Arial; Liberation Sans has the same letter widths, so the PDFs keep their page counts |
| Python packages | `pip install -r requirements.txt` | The same pinned versions as the laptop |
| Rebuild | `make all`: registry, rules, precedents, packs, PDFs, evaluation sets, templates, then the 54 data checks | The generated data is git-ignored, so rebuilding it is part of the proof |
| Tests | `pytest -q` | 1,195 tests, all offline (1,156 run in CI) |

What it does **not** do:
- **No Azure.** No secrets in GitHub, nothing billed. Tests that would call Azure use the offline stand-ins in `src/tools/fakes.py`.
- **No SQL Server.** The 39 tests that need the local SQL Server container skip, as they do on the laptop without `make db-up`.
- **No model quality.** CI checks the code. Whether the AI's judgements got worse after a prompt or model change is the regression gate's job (Phase 4 P9): it needs real model calls, so it runs by hand before a release.

### 6.3 What the tests check
Two layers run in CI: the **54 data checks** at the end of `make all`, then **1,195 pytest tests** (1,156 run, 39 skip without SQL Server; counted 2026-12-23, 991 at the end of Phase 3). Every test is offline: the AI, search, Document Intelligence, SQL, Graph and the ledger are replaced by stand-ins or saved real answers.

| Group | Tests | What they check, in plain words | Example |
|---|---|---|---|
| Data checks (`make all`) | 54 | The fictional data matches its specification: counts, seeded defects, page counts, evaluation sets | 105 packs; 21 red-team cases; 5 performance packs of 30 pages |
| Data generators and templates (`tests/test_*.py`) | 37 | Generators, rule parsing, the Word templates and their placeholders | Every clause gets its article number and version; the letters keep their content controls and footer |
| Tools (`tests/tools/`) | 251 | Each tool on `func-tools` follows its contract: right answer, refusal on bad input, the agreed error shape | `search_rules` never returns a superseded clause; `extract_document` gets the type and fields of all 16 DI-001 documents right; another department's officer is refused |
| Intake API (`tests/intake/`) | 65 | `func-intake` creates one case per pack, the same pack twice gives the same case, bad packs are refused, and a sleeping database or SharePoint outage gives a retry, not a crash | The same files in another order are still the same pack; a changed pack under the same ID is a conflict |
| Audit ledger (`tests/audit/`) | 19 | Every model and tool call writes a started and a finished row, with the prompt version; a gap in a trail is reported | A tool doesn't run if its started row can't be written; an edited prompt file is refused |
| Agents (`tests/agents/`) | 675 | The plain-code steps (Intake, Records, Risk) give the labelled answer on all 105 packs; Compliance with a stand-in AI; the whole workflow on the acceptance scenarios; drafting; the hosted entry point | A1 ends `awaiting_review` with the expected verdicts; A8's document-reader failure ends `failed_to_queue`, not a guess |
| Power Platform and M365 setup | 23 | The connector's OpenAPI file, the Dataverse table design, SharePoint admin steps and the solution export | The exported solution has no secret, and every tenant value is a placeholder |
| Evaluation scripts (`tests/test_*_runs.py`, `test_gate.py`, …; Phase 4) | 121 | The evaluation and load-test scripts count and score correctly, and the regression gate blocks a worse result | A drop against the last accepted baseline blocks a release (e.g. extraction F1 1.00 → 0.93) |
| Shared helpers | 4 | Seeding and small utilities | |

Kinds of test, in the brief's words (§3.12):
- **Unit:** one function on its own (for example, the buffer-distance calculation).
- **Contract:** a tool's inputs and outputs match its OpenAPI description, including bad input.
- **Scenario:** a whole run on a labelled pack, compared with the answer key.

**Why have them:** any change, such as a new prompt version, a tool fix or a renamed field, is checked against all of this in about a minute and a half. A change that breaks something you weren't looking at shows up as a red cross, not in the demo.

**What they can't tell you:** how good the real AI is. The stand-in AI in these tests returns fixed answers, so they test the plumbing around the model. The model's own quality (consistency, fairness, red team) is what the rest of Phase 4 measures, with real calls.

### 6.4 How it went (CI-001, BF-V01)
1. A clean clone in a scratch folder, without the generated data: the tests failed at once, needing `data/output/`. Expected: the workflow rebuilds it first.
2. `make all` on the clone: 41 seconds, 54/54 checks, and the files came out byte-identical to the laptop's. The seed (20261125) makes the data reproducible.
3. Tests on the rebuilt clone: **45 failed.** The offline document reader replays 16 real Document Intelligence answers saved in DI-001. They were in git-ignored `data/output/di_check/`, and a rebuild can't make them, because they came from the paid service. The laptop always had them, so nobody noticed.
4. Fix: the 16 answers moved to `tests/fixtures/di_check/` (tracked; fictional text, no endpoints or keys). Then **967 passed, 24 skipped.**
5. The first run on GitHub's Linux machine passed in 3 min 19 s: the fonts and libraries worked first time.

> [!tip]
> The lesson is general: a test that depends on a file nobody committed passes for one person only. Running once from a clean clone finds every such file.

## 7. Common confusions

- **"Is end to end one program?"** No. It's six pieces that never call each other directly; they hand over through SQL, SharePoint, Dataverse and the ledger. That's why one trail per case is the proof.
- **"Why weren't new intake cases created for Part H?"** Intake is idempotent: the same pack returns the same case. A changed pack would have made the applicant look like a repeat applicant and changed the agents' results. The cases from the 9 Dec intake replay were used, with fresh agent runs.
- **"A8 has no decision; did it fail the test?"** No. Its expected end is `failed_to_queue`. Passing means the agent stopped and handed it to a person instead of guessing.
- **"Who wrote the decision row in the ledger?"** The flow's SQL connection (the admin's, in the demo), after the approver answered in Teams with their own sign-in. The approver's name is in the row; the connection is how it got there.
- **"Does CI deploy anything to Azure?"** No. It only rebuilds the fictional data and runs offline tests. Deployments stay manual, with what-if and approval.
- **"Why commit saved service answers instead of calling the service in CI?"** Calling it would need a secret or identity in GitHub and would cost money on every push. Saved answers make the tests free, fast and the same every time.
- **"Can the trail be edited to hide a step?"** No. The ledger table only accepts new rows and keeps a chain of fingerprints over them ([[08 Audit Ledger]] §2).
