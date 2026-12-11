---
status: Done (2026-12-11; E0–E6; DR-001 passed; learning note 10 complete)
created: 2026-12-11
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part E)
decisions: [D-017, D-031, D-037, D-048, D-064, D-070 to D-077, D-078 to D-100; D-101 to D-107 (this handoff, proposed)]
assumptions: [A-34]
open_questions: []
brief: [§3.7 FR-1.6, FR-1.14; §3.8 agent table (Drafting agent: decision pack and letters, output is a draft, no send or issue capability); §3.10 tools (generate_pack: Function, write draft file); data table (Templates: SharePoint, versioned); non-functional (full decision pack within 5 minutes)]
inputs: [hosted agent uc1-agent (Part D), work.* results of a run, the ledger's find_precedents rows (D-100), data/generators/render/templates/en/ (HTML design of both documents), data/output/templates/examples/]
---

# Handoff: Phase 3 Part E, drafting the decision pack and the RFI letter

## Goal

After the assessment, the agent writes **drafts** for the officer: a **decision pack** for an assessed case, or an **RFI letter** (request for information) for an incomplete one. The drafts go to SharePoint, and nothing is sent or issued.

By the end of this handoff:
1. A **Draft** step (the brief's Drafting agent) runs after Risk, inside the same run, and calls a 9th tool, **`generate_pack`**, on `func-tools`.
2. `generate_pack` fills a **versioned Word template** from the SharePoint `Templates` library and writes the draft to `Drafts/<department>/<case_id>/`. A `work.drafts` row records the run, the type, the path and the template version.
3. **Decision pack** (FR-1.14): summary, findings table, proposed conditions, recommendation, open questions. Every finding links to its clause (version in force) and to the evidence (document and page).
4. **RFI letter** (FR-1.6): names each deficiency and the document needed; a draft for officer review, never sent by the agent.
5. **No send or issue tool exists** (§3.8). Issuing happens only in Part F, after a recorded approval (D-017).
6. A1 (decision pack), A2 (RFI letter) and A5 (pack with no AI recommendation) produce the expected drafts, first on the laptop, then hosted.

**Not in scope:** approval, Dataverse, sending or issuing letters (Part F); the officer copilot (Part G); the secondary language (deferred, `language = 'en'`).

## 1. What already exists

| Ready | Where |
|---|---|
| A run's results: findings with citations (`work.findings`, `work.citations`, quote verified), risk scores, outcome (tier, recommendation, reviewer role), completeness items with RFI text, extracted fields **with page numbers** | `work.*` (Part D) |
| Precedent IDs of a run in the ledger's `find_precedents` row | D-100 |
| `work.drafts` (run, type `decision_pack` / `rfi_letter` / `decision_letter`, language, SharePoint path, template version) | `docs/schema.sql` (not used yet) |
| SharePoint libraries `Templates` (versioning on, 500 major versions) and `Drafts` (empty, no permissions set up) | 02 Setup Log, SharePoint |
| HTML design of both documents and 3 worked examples (Word, PDF, JSON), footer "Draft: requires officer approval. Exercise content: fictional data." | `data/generators/render_templates.py`, `render/templates/en/` |
| The 3 examples in `Templates`, uploaded 2026-12-06; **2 are out of date** since labels v1.1 (D4e: the A1 pack now has the `activity_coverage` finding) | 02 Setup Log, 03 Data Record |
| `id-func-tools-dev`: Graph `Lists.SelectedOperations.Selected`, **read** on `Applications` only | 07 |
| Hosted agent `uc1-agent` (image, deploy script), prompt register | Part D |

**Missing:** Word templates with placeholders, the `generate_pack` tool, the Draft step and its prompt, the folders and the write grant on `Drafts`.

## 2. The Draft step, with a real example

A1, case `UC1-PT1-000013`, after Risk: 5 findings met, tier low, recommendation approve.

| # | Who | What | Result for A1 |
|---|---|---|---|
| 1 | Draft step (code) | Reads the run's results from `work.*`, the precedent IDs from the ledger (D-100) | Findings, citations, conditions (none), tier, 3 precedents |
| 2 | Draft step (`chat-small`, prompt `drafting.summary` 1.0.0) | Writes the **summary** (3–5 sentences) and the **open questions**, from the checked findings only | "The application for a chemical blending unit meets the four requirements assessed…" |
| 3 | Code | Checks the model's text: no verdict or recommendation other than code's, every number appears in the inputs, no clause not in the findings. A failure falls back to a fixed sentence, with a note for the officer | Passed |
| 4 | `generate_pack` (tool, `func-tools`) | Fetches `decision_pack.docx` v1.0 from `Templates`, fills it, writes `Drafts/air_industrial/UC1-PT1-000013/decision_pack_<run>.docx` (+ PDF, D-104), inserts the `work.drafts` row | 1 draft row, ledger rows started/finished |
| 5 | Finish | Status stays `awaiting_review`; for an RFI letter it becomes `rfi_drafted` | Ready for the officer |

## 3. Decisions (all accepted 2026-12-11 as recommended; Decision Log D-101 to D-107)

| # | Question | Options | Recommendation and why |
|---|---|---|---|
| **D-101** | Where does drafting run? | (a) a **Draft step** in the workflow, after Risk, calling a 9th tool `generate_pack` on `func-tools`; (b) render inside the hosted agent, no tool; (c) a separate Function triggered later | **(a)**. The brief has both a Drafting agent and a `generate_pack` Function (§3.8, §3.10). Same run, same audit trail and step budget, and the tool has write access to `Drafts` only |
| **D-102** | What does the model write? | (a) `chat-small` writes **only the summary and the open questions**, from checked findings; code fills everything else and checks the text; (b) no model, all code; (c) the model writes the whole pack | **(a)**. The brief's Drafting agent uses Azure OpenAI (§3.8). Keeping verdicts, citations and the recommendation in code means a model slip can't change a decision; (b) misses the brief, (c) risks invented findings. **RFI letter: code only**: each line is the checklist's deficiency and the document needed (FR-1.6), so no model is needed |
| **D-103** | Templates | (a) **Word templates with placeholders** (`docxtpl`) in the `Templates` library, versioned; the tool reads them from SharePoint each time and records the version; (b) keep HTML + WeasyPrint; (c) build the document in code | **(a)**. The brief's templates are in SharePoint and versioned (data table) and render to Word (FR-1.14); the policy owner (`grp-role-policy`, Contribute on `Templates`) can edit them without a code change. (b) needs system libraries the Functions plan doesn't have; (c) isn't a template |
| **D-104** | PDF too? | (a) **Word, plus a PDF copy made by SharePoint** (Graph converts a stored Word file with `?format=pdf`); (b) Word only | **(a) if E0 shows it works** with the tools identity's list-only permission, else (b). FR-1.14 asks for Word **or** PDF, so (b) still meets the brief |
| **D-105** | Where drafts go, who may write | (a) `Drafts/<department>/<case_id>/`, department permissions as in `Applications`; **`id-func-tools-dev` gets write on `Drafts` only**; (b) a separate Function App and identity for `generate_pack` | **(a)**. Same pattern and script as Part B (`grant_list.py`, the FullControl window, then removed). The tools identity stays read-only on `Applications`; (b) adds an app and an identity for one tool (D-031). Recorded as a least-privilege trade-off |
| **D-106** | Which runs get which draft | Decision pack: `awaiting_review` with a recommendation (A1, A3); **pack with "No AI recommendation: officer decision needed" and the reason**: `routed_to_officer` (A4, A5); RFI letter: `request_information` (A2), status `rfi_drafted`; nothing: `failed_to_queue` (A8) | As listed. The officer gets the evidence in every assessed case, even when the AI makes no recommendation (D-087, D-095) |
| **D-107** | What may go into a pack | Only **checked** content: findings with verified citations; for an overridden AI answer (D-089) only "unclear" and the officer note; precedents labelled "context only, not binding" (FR-1.12); every finding links to the rule document in `Rules` (clause, version) and to the evidence document and page | The brief's "from approved findings" (§3.8) read as "from findings that passed the checks"; the officer approves the decision in Part F |

## 4. Steps

### E0: checks (no cost)
- `docxtpl` with our pinned packages; deployment size on Flex Consumption.
- Graph PDF conversion of a `Drafts` file with an app-only token limited to selected lists (D-104). If refused → Word only.
- Where Part D stores the proposed conditions and the evidence page for each finding; how a SharePoint link to a document page is formed.

### E1: templates (approval: upload to SharePoint)
- `data/generators/make_word_templates.py`: Word templates `decision_pack.docx` and `rfi_letter.docx` (v1.0) from the existing design, footer kept; examples rebuilt from labels v1.1.
- Upload templates and examples to `Templates` with `src/sharepoint/upload.py` (as the builder, `app-permits-ingest-dev`).

### E2: `generate_pack` (no cost)
- `src/tools/generate_pack.py` with a strict contract (input: run ID, draft type, the filled content; output: paths, template version), local files mode for tests, the route on `func-tools`, OpenAPI regenerated. Tests: every placeholder filled, footer present, each finding has its two links, no send capability.

### E3: the Draft step (no cost)
- `src/agents/drafting.py` and prompt `prompts/drafting.summary` 1.0.0 (registered, D-072); the text checks of §2 step 3; workflow edge Risk → Draft → Finish; `rfi_drafted` status. Tests with the stand-in model: A1, A2, A4, A5, A8 against `trajectories.yaml`.

### E4: SharePoint (approval: tenant change)
- Folders `Drafts/air_industrial`, `Drafts/groundwater` with department permissions; list grant **write** for `id-func-tools-dev` on `Drafts`; `Sites.FullControl.All` on for the grant only, then removed.

### E5: deploy (approvals: what-if if Bicep changes; code publish; new agent version)
- Prompt registered in Azure SQL; `func-tools` publish; agent image v2 and `deploy_agent.py deploy`.

### E6: runs (approval: cost estimate first)
- AI check on the laptop, then hosted A1, A2, A5: drafts in `Drafts`, `work.drafts` rows, ledger rows by the agent identity, placeholders filled, links open. Record in 06 (DR-001).

## 5. Done when
- A1 and A5 have a decision pack and A2 an RFI letter in `Drafts`, from the hosted agent; A8 has none.
- Every finding in a pack links to its clause and its evidence page; every RFI line names a deficiency and the document needed.
- No tool can send or issue; the tools identity can write to `Drafts` and nowhere else in SharePoint.
- Tests pass; 01, 02, 04, 06, 07 and the learning note updated.

## 6. Cost (D-031)
- Model: about 2,000 tokens a case for the summary, under 1 cent.
- Hosted runs: Document Intelligence pages again (about 25 pages for A1, A2, A5, about $0.40); the agent's running time, cents. Semantic queries: 2 (A1, A5), about 449 of 1,000.
- SharePoint, Functions: within the current plans.

## 7. Record
01 (D-101 to D-107), 02 (SharePoint folders and grant, deploys), 04, 06 (DR-001), 07 (write on `Drafts`), 03 (templates v1.0, examples rebuilt), learning note (drafting, added to 09 or a new note 10), STATUS, Project Index.

## Result

### E0: checks (done 2026-12-11; no cost, no changes)

| Check | Finding | Consequence |
|---|---|---|
| `docxtpl` | 0.20.2 installs cleanly beside our packages (adds `python-docx` 1.2.0; `lxml`, `jinja2` already present); pure Python plus `lxml` wheels, small enough for `func-tools` | D-103 as planned; add to `requirements.in` and `func-tools/requirements.txt` in E2 |
| PDF copy (D-104) | Microsoft Learn (Graph `driveitem-get-content-format`): `?format=pdf` converts docx, max **2 MB**, answers 302 with a short-lived download link. App-only permissions listed: **`Files.ReadWrite.All`** (least) or `Sites.ReadWrite.All`; no `*.SelectedOperations.Selected` scope listed | Tenant-wide write is not acceptable (D-037, least privilege). Try once with the list grant after E4; if refused, **Word only** (D-104 fallback). No wider permission |
| Reading `Templates` | `id-func-tools-dev` has a list grant on `Applications` only | E4 adds **read on `Templates`** as well as write on `Drafts` |
| List grant reaching files | Not stated on the Learn page for `Lists.SelectedOperations.Selected`, but proven in practice: `extract_document` downloads PDFs from `Applications` with it (AG-001, AG-002) | Writing to `Drafts` with a list **write** grant is expected to work; checked in E4 |
| Evidence page per finding | Pages are stored per field (`work.extracted_fields.page`, filled from Document Intelligence). But `work.findings.evidence_field_id` is **never written**, so a stored finding doesn't point to its field | In the same run the Draft step has the fields in memory; E3 also writes `evidence_field_id` (column exists, no schema change), so Part G's evidence drill-down can use it |
| Proposed conditions | Computed by Compliance (PT-1 monitoring condition, RD-02 Art.5) and used for the recommendation, but **stored nowhere** in `work.*` | **D-108** accepted (option a): table `work.proposed_conditions`, built in E3 |
| Link to a page | A SharePoint link opens the file; a page anchor in SharePoint's viewer is unverified | The pack links the file and states the page ("page 2"); anchor tested in E6 |

### E1: templates (done 2026-12-11)
- `data/generators/make_word_templates.py` → `data/output/templates/word/decision_pack.docx`, `rfi_letter.docx` (v1.0): placeholders, row loops for findings, factors, precedents and RFI items, the D-106 banner, the footer as literal text. `make templates` builds them, then the examples.
- `src/common/word_template.py`: `fill()` (docxtpl; undefined placeholder = error; content escaped; clause and evidence as hyperlinks when a URL is given; leftover tags refused on the saved file), `template_version()`. Shared by the examples and, in E2, `generate_pack`.
- Examples rebuilt from labels v1.1 and filled from the templates; new A5 example `decision_pack_P1-010`. Two builds byte-identical.
- `docxtpl` 0.20.2 pinned in `requirements.txt`. Checks: `check_eval` (templates v1.0; example .docx carry footer and clauses, D-106 banner exactly when there is no recommendation, no tag left), summary 2 templates / 4 examples; all `make check` pass. Tests: `tests/test_word_template.py` (7); **833 pass**.
- **Upload (approved, 2026-12-11):** 12 uploaded (2 templates v1.0, the A5 example, the changed examples), 18 unchanged skipped; `--verify` all good (`Templates` 14 files). **E1 done.**
- Learning: permanent note `docs/learning/10 Drafting.md` started (built parts only); temporary entry note `_Drafting (temporary).md` (never committed).

### E2: `generate_pack` (done 2026-12-11 on the laptop; no cost)
- `src/tools/generate_pack.py` (tool 9) and `src/tools/draft_store.py` (local folders or SharePoint `Templates`/`Drafts`, chosen by `DRAFTING_STORE`); registered in `src/tools/registry.py`; `TOOL_VERSION` 0.7.0; `func-tools/openapi.json` regenerated.
- **Input:** the run's checked content (decision pack or RFI letter), strictly typed. **Trusted from the case record (T4):** case ID, permit type, department, application date, the folder. **Built by the tool:** links (rule PDF in `Rules`, evidence file in `Applications`), the file name `<type>_<case>_<run8>.docx`, the AI note, the RFI deadline.
- **Rules in code (T5):** a pack has a recommendation or the D-106 banner with its reason (never both or neither); no `request_information` pack; every met/not-met finding cites a versioned clause (FR-1.9); "approve with conditions" needs conditions (D-108); a run ID is required. A template that no longer fits → `rule_unreadable` (a person fixes it), not a retry.
- **Writes:** one new file in `Drafts/<department>/<case_id>/`; Graph told to fail if it exists (never overwritten). No send, mail or issue call anywhere (test).
- **Deviation from §2 step 4 of this handoff:** the tool does **not** insert the `work.drafts` row. The tools' SQL role stays read-only (`agent_reader`, T7); the Draft step writes the row as the agent identity (`agent_writer`) in E3. No accepted decision changes.
- `func-tools/requirements.txt`: `docxtpl`, `python-docx`, `lxml`, `jinja2` (pinned as the root). Settings for E5: `DRAFTING_STORE=sharepoint`, `TEMPLATES_DRIVE_ID`, `DRAFTS_DRIVE_ID`, `RULES_WEB_URL`, `APPLICATIONS_WEB_URL` (IDs and addresses, not secrets).
- Tests: `tests/tools/test_generate_pack.py` (26); **859 pass**.

### E3: the Draft step (done 2026-12-11 on the laptop; no cost)
- `src/agents/drafting.py`: the Draft step (D-106): incomplete → RFI letter (code only, D-102; lines from Intake's completeness check, the RFI clause RD-07 Art.8 fetched by ID and quoted, 30 days from `config.thresholds`); otherwise a decision pack with only checked content (D-107: quote only if verified; an overridden AI answer never shown, D-089); no recommendation → the banner and its reason. Then `generate_pack`, then the `work.drafts` row (as the agent identity).
- Prompt `prompts/drafting.summary/1.0.0.md` (D-102): the AI writes the summary and open questions only. Code refuses a recommendation word that isn't code's, a number not in the data, a clause no finding cites, fewer questions than unclear findings; then a fixed summary written by code is used and the pack says so. Registered locally; **Azure registration in E5**. Prompt bundle `uc1-agents-1.2.0`.
- Workflow: Intake → Draft (go or incomplete), Risk → Draft → Finish; status `rfi_drafted` for an incomplete pack with its letter (V19: incomplete + injection stays `routed_to_officer`). A drafting failure → work queue `dependency_failure`, like any tool.
- **D-108 built:** `infra/sql/proposed_conditions.sql` (table `work.proposed_conditions`, mirrored in `docs/schema.sql`); Compliance stores each condition with its clause (RD-02 Art.5 and version). Applied to the **local** SQL Server (`make sql-conditions-local`, twice: re-runnable); **Azure SQL in E5** (`make sql-conditions`, approval).
- `work.findings.evidence_field_id` now written: the extracted field the finding rests on (a nested field such as `declared.pm10_t_per_year` points to its stored parent `declared`).
- Found while testing: `generate_pack` refused catalogue field names with a dot → pattern widened; `TOOL_VERSION` **0.7.1**, OpenAPI regenerated.
- Evaluation scorer (`eval/agent_runs.py`): expects `generate_pack` (+1 `search_rules` for the RFI clause) and `rfi_drafted` as the trajectories say.
- Tests: `tests/agents/test_drafting.py` (24); workflow tests updated (A2 2 steps, 105 packs incl. `rfi_drafted`, local SQL checks drafts row and evidence fields); **886 pass, 0 skipped** (local SQL Server up).
- Known gap: the reasons a summary was refused stay in the run's notes (not stored); the pack and the ledger's model-call row show that the fixed text was used.

### E4: SharePoint (done 2026-12-11; approved; no cost)
- Folders `Drafts/air_industrial`, `Drafts/groundwater` created by `src/sharepoint/drafts_folders.py` (build app, `Sites.Selected`: no extra permission).
- `Sites.FullControl.All` consented for the grants only; `grant_list.py` (now takes a library and `identity:role`; 7 tests in `tests/test_sharepoint_admin.py`): `id-func-tools-dev` **write on `Drafts`**, **read on `Templates`** (before: no apps on either). Window closed; read back: permissions and consent `Sites.Selected` only.
- Department permissions by the admin in SharePoint (inheritance broken, department group Edit, as `Applications`). Check: `reviewer.gw` can't see `Drafts/air_industrial` (A7) **passed**.
- **PDF test (D-104) moved to E6:** it must run as the tools identity, whose token exists only in Azure; a laptop sign-in would test the admin's rights, not the list grant.

### E5: deploy (done 2026-12-11; approved)
- Azure SQL: `work.proposed_conditions` (D-108) created; re-run changed nothing. Prompt `drafting.summary` 1.0.0 registered (chat-small, sha256 `91da965c…`; `SQL_SERVER`/`SQL_DATABASE` from `infra/outputs-dev.json` must be exported for `src.prompts.register`).
- Bicep `core-20261211-1859`: 5 `func-tools` settings (drafting store, `Templates`/`Drafts` drive IDs, `Rules`/`Applications` web addresses; from `infra/env.sh`). What-if 0 Create, 0 Delete, 32 Modify (noise; app-setting values masked), read back by name after. **Succeeded.**
- `func-tools` published (`--python` needed when the build folder has no `local.settings.json`); contract 0.7.1 with 9 tools read back with a token. The full smoke test (TS-001) was not run: it uses a semantic query and Document Intelligence; E6 exercises the tools.
- Hosted agent `uc1-agent` version 2 (image `414b7d7-dirty`) active; same agent identity, no new grants.

### E6: hosted runs (done 2026-12-11; approved; DR-001)
- **A1 PASS** (decision pack, 10 links, AI summary passed the checks), **A2 PASS** (`rfi_drafted`, RFI letter, no AI). **A5 PASS on the re-run** (banner and reason, AI summary passed). A5's first run stopped safely (`failed_to_queue`, `other`) on a **401 from the model service** in a fresh container, with the same identity and role that worked for A1 minutes before: transient; recorded in 06 and 05.
- **PDF (D-104): works with the list grant.** Added a best-effort PDF copy to `generate_pack` (`draft_store.pdf()`, output `pdf_path`/`pdf_note`, `TOOL_VERSION` 0.8.0, 4 tests, 894 pass); `func-tools` republished; A5's PDF (3 pages, banner, footer, links) is next to its Word file.
- New checker `eval/drafts_check.py` (downloads and inspects each draft). 3 semantic queries in total.
- **Done when (§5):** A1 and A5 packs and A2 letter from the hosted agent ✓; links to clause and evidence ✓ (a finding with no clause in force has no rule link); no send tool, tools write to `Drafts` only ✓; tests pass ✓; records updated ✓. A8 not re-run (no draft by design; unchanged path, tests).
