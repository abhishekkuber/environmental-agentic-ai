---
status: Done (2026-12-16; Parts A–H, each with its own handoff and Result; E2E-001)
created: 2026-12-07
drafted_by: Claude Code, at the user's request (to be reviewed in the planning chat, D-040)
decisions: [D-004, D-005, D-010, D-011 (proposed), D-012, D-013, D-014, D-015, D-016, D-017, D-018, D-031, D-036, D-037, D-042, D-044, D-051]
open_questions: [Q-14, Q-15, Q-16]
brief: [§5.4 Phase 3, §3.6, §3.7 FR-1.1 to FR-1.19, §3.8, §3.9, §3.10, §3.11, §2.4, §2.6]
follows: handoff 2026-11-30-data-load-and-index (Phase 2 done 2026-12-07)
---

# Handoff: Phase 3, agents and tools (UC1)

## Goal

The brief's phasing (§5.4) gives Phase 3 as "Agents and tools": build the tools, agents, workflow and copilot for the **Must** requirements; the output is an **end-to-end happy path**.

In plain terms, by the end of this handoff:
1. a pack goes in through the intake API (or the SharePoint drop folder);
2. the agents check completeness, look up the applicant's history, assess the rules with citations, and draft a decision pack;
3. an officer reviews the case in the Copilot Studio test pane and approves it;
4. Power Automate records the decision in Dataverse.

Every step is written to the audit ledger.

**This is an umbrella handoff.** Phase 3 is larger than Phase 2. Each part below gets its own detailed handoff file when it starts (as the SharePoint work did in Phase 2). This file fixes the order, the decisions needed first and the "done" test for the phase.

**Not in scope:**
- Phase 4 work: the full evaluation suite, red-team (A4 in full), dashboards and tuning.
- Should and Could requirements, except where noted in the table below.
- UC2.

## What Phase 2 left us

| Ready | Where |
|---|---|
| `rules-dev` (60 clauses from SharePoint), `precedents-dev` (60) | AI Search, Central India (D-047) |
| Retrieval baseline: hybrid + semantic + in-force filter, recall@5 **0.957**, superseded **0** | `eval/README.md`, 06 RB-001 |
| Registry in Azure SQL, read-only views, SQL users for the tools and intake identities | `docs/schema.sql`; handoff 2026-11-30 Part B |
| Empty `work` and `audit` schemas (case runs, findings, citations, drafts, work queue, `audit.agent_steps`) | `docs/schema.sql` |
| `func-tools` and `func-intake` (Flex Consumption, no code yet), managed identities `id-func-tools-dev`, `id-func-intake-dev` | `infra/main.bicep` (D-036, D-037) |
| Model deployments `chat-small`, `chat-large`, `embedding` (GlobalStandard, D-042) | Foundry |
| Rules and templates in SharePoint, versioned | handoff 2026-12-03 |
| Shared Python helpers: `Search`, `embed`, Graph client | `src/common/` |

**Known weak spots, to fix in the tools rather than in the index:**
- Buffer questions retrieve RD-06 ahead of RD-01 Art. 6 (4 of the 9 misses).
- Consistency questions (2 misses).
- Precedents only 0.30 on the proxy measure (Q-16).
- The no-answer score ranges overlap (RB-002), so abstention cannot rest on a score threshold alone.

## Requirements this phase must meet

| Req | Priority | What | Part |
|---|---|---|---|
| FR-1.1 | Must | Accept a pack through REST (OpenAPI) and a SharePoint drop folder; create a case | B |
| FR-1.2 | Must | Classify each document by type | A, D |
| FR-1.3 | Must | Extract key fields with confidence | A |
| FR-1.4 | Must | Validate fields (formats, dates, expired certificates, cross-document consistency, coordinates) | A |
| FR-1.5 | Must | Completeness verdict per checklist item (rules engine, D-013) | A |
| FR-1.6 | Must | Draft an RFI letter for officer review | E |
| FR-1.7, FR-1.8 | Must | Rule retrieval (done in Phase 2); `search_rules` adds the in-force filter in code (D-012) | A |
| FR-1.9 | Must | Each requirement met / not met / unclear, with citation and evidence | D |
| FR-1.10 | Must | "Cannot determine" when evidence or rule text is insufficient | D |
| FR-1.11 | Must | Applicant, site, licence and prior-decision lookup (read-only, parameterised) | A |
| FR-1.12 | Should | Precedents as context, never as rules (built here because Records uses it; design per Q-16) | A |
| FR-1.13 | Should | Risk tier from explicit factors (`config.risk_factors`); in only if cheap, else Phase 5 | D |
| FR-1.14 | Must | Decision pack (summary, findings, conditions, recommendation, open questions) rendered to Word/PDF | E |
| FR-1.15 | Must | Officer copilot in Copilot Studio (test pane only, D-004) | G |
| FR-1.16 | Should | Officer edits and rejection reasons as structured feedback (`work.officer_feedback`); with G if cheap | G |
| FR-1.17 | Must | Approval, notification, case update, archiving in Power Automate, with timeouts and escalation | F |
| FR-1.18 | Should | Admin view and re-index within 15 minutes (Q-15) | Q-15 decides |
| FR-1.19 | Must | Immutable audit record for every agent step | C |

Acceptance scenarios to pass in this phase: **A1** (complete PT-1 pack, happy path), **A2** (expired licence + missing survey), **A8** (document service down → human work queue, no partial decision). A3, A5 and A7 are checked where they come for free (the in-force filter, abstention, the department check); they are measured properly in Phase 4.

## Part 0: decisions and checks before building (stop point)

Each needs an answer, recorded as a decision (next `D-0nn`) or a closed question, **before** the part that depends on it.

| # | Question | Options (summary; full text in 05 or 01) | Needed before |
|---|---|---|---|
| 0.1 | **Q-14**: who reads application packs from SharePoint? | (a) `id-func-tools-dev` gets read on `Applications` (`Sites.Selected`); (b) the intake API passes the file into the run (deviation from §3.8, stated) | A (`extract_document`), B |
| 0.2 | **Q-15**: how rule changes reach the index | (a) Power Automate on file change → HTTP Function running the same ingest code; (b) timer Function for stale files; (c) built-in SharePoint indexer (rejected earlier) | Can wait until after A–G; FR-1.18 is a Should |
| 0.3 | **Q-16**: `find_precedents` design | (a) query from activity + the issue found, no district; (b) structured fields and ranking; (c) both | A (`find_precedents`) |
| 0.4 | **D-011** (proposed): Foundry hosted agents available in our Foundry region, with managed identity? | Verify on Microsoft Learn and in the portal; if not: Azure Container Apps fallback (consumption plan, scale to zero, D-031) | D (hosting step) |
| 0.5 | **OBO** for the copilot's tools (§2.6; architecture §10): the officer's token reaches the tools so they check the department group | An Entra app registration for the tools API (exposes a scope; Copilot Studio signs in with it). Needs its own D-0nn and rows in 07 | G |
| 0.6 | **D-005** trial timing: Copilot Studio trial (about 30 days) starts only when A–D work end to end | Confirm the date; the demo must be recorded inside the M365 trial window | G |
| 0.7 | **D-042** quota: `chat-small` / `chat-large` capacity enough for full runs? | Check the deployment's tokens-per-minute limit against one A1 run; raise only with approval (costs) | D |

## Parts

Order: A and C first (D depends on both), then B, D, E, F and G. Each part runs locally first (pytest, then a local run) and is deployed only afterwards.

### Part A: tools in `func-tools` (FR-1.2 to FR-1.5, FR-1.7, FR-1.8, FR-1.11, FR-1.12; D-012, D-013)
The agents' hands. Each tool is a plain Python function with typed input and output, exposed as an HTTP Function with an **OpenAPI** description. The agents and the copilot connector use the same description (§3.10).

| Tool | What it does | Notes |
|---|---|---|
| `search_rules` | Hybrid + semantic query; **builds the in-force and permit-type filter itself** from the case date and permit type | The model never chooses the filter (D-012). Add a lookup by clause ID for the buffer case. Return `clause_ref`, `text`, `source_path`, `page`, the score. Re-run `eval/retrieval_baseline.py` against the tool: it must not drop below RB-001 |
| `find_precedents` | Similar past decisions, decided before the application date, labelled "context, not a rule" | Design from Q-16 |
| `get_applicant_history` | Registry views (`v_applicant_history`, `v_site_licences`, `v_prior_decisions`, `v_open_cases`) | Parameterised SQL only; managed identity for SQL; returns case-relevant fields only |
| `buffer_check` | Distance from the site to the nearest protected area vs the in-force buffer | Stub over `registry.protected_areas` (A-18) |
| `extract_document` | Document Intelligence (Central India, D-042) → fields with confidence | Document text is returned as **data** in a delimited field. Prompt Shields on the text (§3.11) |
| `check_completeness` | Deterministic rules over extracted fields and `config.checklist_items` → present / missing / invalid per item | No model (D-013); FR-1.4 checks live here |
| `get_case_state` | Supervisor reads the case's progress from `work.case_runs` | Read only |

**Retrieval fixes to build into these tools:** `eval/README.md` §9 lists six problems found by the baseline, with causes, the recommended fix and how to check each. The plan's order is P1 and P4 first, then P2 and P3, then P5, then P6.

| Problem (eval §9.1) | Fix lands in | Fix (eval §9.2) |
|---|---|---|
| P1 Buffer questions find RD-06, not RD-01 Art. 6 | `buffer_check`, `search_rules` | Look up the clause by ID (in-force filter still applies); follow cross-references |
| P2 Consistency questions find the PM10 limit | `check_completeness` | Deterministic cross-document check that cites RD-07 Art. 5 by ID |
| P3 Two-clause questions find only one | Compliance agent (Part D); `search_rules` option | One search per requirement; optionally at most 3 results per document |
| P4 "No answer" overlaps by score | Compliance agent (Part D) | Score gate (about 2.0) and a word-for-word quote check |
| P5 Precedents 0.30 | `find_precedents`, `precedents.json` | Q-16; recommended (a) + (b); design on 10 cases, check on the other 10 |
| P6 Test easier than real use | `eval/` (Phase 4) | Reworded questions; re-run only the affected questions while fixing |

Done when: pytest covers each tool against the synthetic packs; `search_rules` recall@5 ≥ 0.957 on the 150 questions; deployed to `func-tools`; called with the managed identity (no keys).

### Part B: intake in `func-intake` (FR-1.1; D-017)
**Done 2026-12-09** (handoff 2026-12-08-phase3b-intake): API and drop folder live; 105 packs loaded as cases (IN-001).
- `submit_application`: REST with OpenAPI. Stores the pack in SharePoint at exactly `Applications/<department>/<case_id>/<file_name>` (the path `extract_document` reads, D-058), creates `work.submissions` and writes the first audit row. The agent runtime creates the case run in Part D (D-065).
- An idempotency key per submission, so a repeat submission doesn't create a second case.
- Deterministic code, not an agent (D-017).
- SharePoint drop folder: officers fill in SharePoint columns (D-063); a timer Function picks the pack up (D-067).

Done when: submitting the same pack twice gives one case; the pack and the case row exist; the audit row exists.

### Part C: audit ledger (FR-1.19; D-015)
- **Handoff:** `2026-12-09-phase3c-audit-ledger.md` (**Done 2026-12-10**; D-070 to D-077; AU-000 to AU-002; learning note 08).
- One helper, `audit.write_step(...)`, called by every tool and agent step. It records prompt version (`config.prompt_versions`), model, retrieved passages, tool calls, outputs and user actions.
- The runtime identities can **only insert** into `audit.agent_steps`: no update or delete. Prove it with a test that tries an update and expects a refusal.

### Part D: agents and the workflow (FR-1.2, FR-1.9, FR-1.10, FR-1.13; D-010, D-011, D-014)
- **Handoff:** `2026-12-10-phase3d-agents.md` (In progress; D-078 to D-084 accepted 2026-12-10; D0 done).
- **First step: A6, deploy `func-tools`** (moved from Part A, D-059): D-054 app registration and Entra authentication with the runtime identity as allowed caller, D-055 Foundry role, app settings (`*_SOURCE=sql`, `DOCUMENT_SOURCE=sharepoint`, `APPLICATIONS_DRIVE_ID`, `FOUNDRY_ENDPOINT`), the Graph list-level read grant on `Applications` (D-058; **granted 2026-12-09 in Part B B3**, D-059 update; A6 tests that it covers `/drives` downloads), `make sql-case-context`, code deploy, smoke test on real cases from Part B. Steps in handoff `2026-12-07-phase3a-tools` §4 A6.
- **Microsoft Agent Framework (Python), fixed-order workflow (D-010):** supervisor → Intake → (Records ‖ Compliance, in parallel) → Drafting.
- **Limits:** at most 12 steps and 2 retries per tool; a failure goes to `work.work_queue` with context (A8).
- **Model tiers (D-014):** Intake uses `chat-small`; Compliance and Drafting use `chat-large`.
- **Compliance:**
  - must cite;
  - checks every quote against the retrieved text (verbatim);
  - abstains with "cannot determine" when no retrieved clause covers the requirement. Abstention uses a score threshold plus a coverage check, because of RB-002 (P4 in `eval/README.md` §9).
  - searches once per requirement, not once per question (P3).
- **Prompts** are stored with a version in `config.prompt_versions`.
- **Run locally first** (the admin keeps Search read access for this, D-051). Then host per 0.4: a Foundry hosted agent, or Container Apps. The hosting choice goes into Bicep (what-if first, deploy only with approval).

Done when: A1 and A2 produce the expected verdicts locally and then hosted; A8 lands in the work queue.

### Part E: drafting (FR-1.6, FR-1.14)
- `generate_pack` renders the decision pack and the RFI letter from the SharePoint **Templates** library to Word and PDF.
- Output goes to a SharePoint drafts folder, and `work.drafts` gets a row.
- There is **no send or issue tool** (§3.8 guardrail).
- Every finding in the pack links to its clause and page.

### Part F: approval workflow and Dataverse (FR-1.17; D-016, D-017, D-068)
- **First step:** create the Power Platform **trial environment** (Dataverse, India) and the admin's Power Automate Premium trial (D-068); the old developer environment is left to lapse (R-12).
- **Dataverse custom tables** (D-016) for the case and the decision, defined in the Power Platform solution, so they can be exported to the repo (§5.1 item 3).
- **Power Automate flow:**
  - approval in Teams;
  - timeout and escalation to the section head;
  - on approval: case update, notification and archiving.
- **Only this flow writes decisions** (D-017).
- Export the solution into the repo.

### Part G: officer copilot in Copilot Studio (FR-1.15, FR-1.16; D-004, D-005)
- **Start the Copilot Studio trial only now** (0.6).
- **Topics:**
  - case summary;
  - "why" questions, answered from findings and citations;
  - evidence drill-down;
  - accept, edit or reject, which goes to `submit_review`. It creates the approval request; it doesn't decide.
- **Tools** through a custom connector over the OpenAPI descriptions, signed in as the officer (OBO, 0.5).
- **Department check in the tool:** an officer from another department is refused and the attempt is logged (A7).
- **Test pane only. Not published** (D-004).

### Part H: end-to-end run and Phase 3 close-out
- Run A1, A2 and A8 from intake to the recorded decision, and record them in 06 (data, prompt and model versions, results).
- Learning note for Phase 3 (`docs/learning/06 Agents and Tools.md`, per `docs/WRITING-GUIDE.md`); Q&A entries; Project Index to Phase 4.

## Stop points (wait for the user)
- After Part 0: the decisions, before any code that depends on them.
- Before every Bicep deploy (show the what-if summary), every role or permission change (07), and every app registration or consent.
- Before starting any trial (Copilot Studio) or raising model capacity.
- Before the first hosted run (it has a cost; give an estimate).
- Before each commit (show the message, wait for "approve").

## Cost notes (D-031)
- Functions on Flex Consumption: pay per run, close to €0 at this volume.
- Model calls per A1 run: estimate before the first full run.
- Semantic ranker: Free plan, 1,000 queries a month. About 360 used in December; each full retrieval baseline uses about 330, so plan re-runs.
- Container Apps (if the fallback is needed): consumption plan, scale to zero.
- The Copilot Studio trial clock starts at Part G.

## Record
- 01: new decisions (Q-14, Q-16, hosting, OBO app; Q-15 when decided).
- 02: each deployment.
- 04: one line per part.
- 05: close Q-14, Q-15, Q-16 when decided.
- 06: tool retrieval re-run and A1, A2, A8.
- 07: the tools API app, the OBO scope and any new roles.
- Each part's own handoff gets its Result.

## Result
Phase 3 done 2026-12-16. Each part has its own handoff and Result; the evidence is in 06.

| Part | Handoff | Done | Evidence (06) |
|---|---|---|---|
| A tools | 2026-12-07-phase3a-tools | 2026-12-08 | TC-001, PB-002, DI-001, tools smoke |
| B intake | 2026-12-08-phase3b-intake | 2026-12-09 | IN-000, IN-000b, IN-001 (105 packs through the live API) |
| C audit ledger | 2026-12-09-phase3c-audit-ledger | 2026-12-10 | AU-002 |
| D agents | 2026-12-10-phase3d-agents | 2026-12-11 | AG-000 to AG-002 (hosted in Foundry) |
| E drafting | 2026-12-11-phase3e-drafting | 2026-12-11 | DR-001 to DR-004 |
| F approval | 2026-12-12-phase3f-approval | 2026-12-14 | WF-001 |
| G copilot | 2026-12-14-phase3g-copilot | 2026-12-15 | TS-003 to TS-006, CP-001 |
| H end to end | this handoff | 2026-12-16 | DR-006, **E2E-001**: A1, A2, A8 trails from `intake.received` to the decision (or `failed_to_queue`), 0 problems |

- **Part H choices:** no new intake cases (intake is idempotent; a changed pack would make a repeat applicant and change the agents' results); A1 reused from DR-005/CP-001; fresh hosted A2 (DR-006, 0 semantic queries); A8's run of 2026-12-11 still current. A2 reviewed and approved by reviewer.gw through the copilot; reviewer.gw's refusal on an air case logged (row 789).
- **Found:** `Case ready` left on overnight (BF-H01, R-17); the trail script's JSON holds tenant sign-in names, kept out of the repo (BF-H02).
- **Learning note:** `docs/learning/13 End to End.md` (the planned "06 Agents and Tools" was split into per-part notes 06–12b as the parts were built). Note 11b trimmed (build lessons condensed, a duplicate section removed).
- **Next:** Phase 4, evaluation.
