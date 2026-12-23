---
tags: [projects/tm-assessment, learning, drafting, sharepoint, word]
aliases: [Drafting, Part E, decision pack, RFI letter]
created: 2026-12-11
updated: 2026-12-23
---

# Drafting

> **TL;DR:** Part E adds the last agent step: after the assessment, the agent writes a **draft** for the officer, either a **decision pack** (the officer's briefing) or an **RFI letter** (request for information). It fills a versioned **Word template** from SharePoint and saves the draft to SharePoint. Nothing is sent or issued. **Part E is done (2026-12-11):** the hosted agent in Azure wrote a decision pack for A1, an RFI letter for A2 and a "No AI recommendation" pack for A5, each checked by opening the file (DR-001); SharePoint also makes a PDF copy.

Prerequisites: [[09 Agents]] §3 (how a run ends), §4 (findings and their checks); [[05 Data and Search]] (SharePoint libraries); [[07 Intake API]] §7 (the SharePoint list grant).

---

## 1. What Part E builds and why

- **Brief:** FR-1.14 (a decision pack with summary, findings table, proposed conditions, recommendation and open questions, rendered to a Word or PDF template, every finding linked to its evidence); FR-1.6 (an RFI letter that names each deficiency and the document needed, sent only after approval); §3.8 (a **Drafting agent** whose output is a draft, with no send or issue capability); §3.10 (`generate_pack`, a Function that writes a draft file); data table (templates in SharePoint, versioned).
- **In the building analogy** ([[01 Microsoft Cloud Basics]]): the case workers (Part D) hand the file to a clerk. The clerk types the briefing or the letter on the Authority's letterhead (the template) and puts it in the officer's in-tray (the `Drafts` library). The clerk has no stamp and no post box: only the officer can approve, and only the approval flow (Part F) can send.

| Step | What | Status |
|---|---|---|
| E0 | Checks: Word library, PDF conversion, permissions, what's stored | Done 2026-12-11 |
| E1 | Word templates v1.0 and worked examples; upload to `Templates` | Done 2026-12-11 (uploaded and verified) |
| E2 | The tool `generate_pack` on `func-tools` | Done 2026-12-11 |
| E3 | The Draft step in the workflow, its prompt, `work.proposed_conditions` | Done 2026-12-11 (laptop, 886 tests) |
| E4 | SharePoint: `Drafts` folders, the write grant | Done 2026-12-11 |
| E5 | Deploy: tools, agent version 2, Azure SQL | Done 2026-12-11 |
| E6 | Runs: A1, A2, A5 hosted | Done 2026-12-11 (DR-001; PDF copy added) |

## 2. The decisions

All accepted 2026-12-11 (Decision Log).

| Decision | What | Why, in one line |
|---|---|---|
| D-101 | A **Draft step** after Risk, in the same run, calls a 9th tool **`generate_pack`** on `func-tools` | The brief has both a Drafting agent and a `generate_pack` Function; one run, one audit trail |
| D-102 | The AI writes **only the summary and the open questions**; code writes everything else and checks the AI's text. The RFI letter is all code | A model slip can't change a verdict, a citation or the recommendation |
| D-103 | **Word templates with placeholders**, versioned in the SharePoint `Templates` library | The policy owner edits wording in Word, no code change |
| D-104 | Word, plus a **PDF copy by SharePoint only if** the narrow permission allows it | FR-1.14 says Word **or** PDF; we won't take a tenant-wide permission for a convenience |
| D-105 | Drafts in `Drafts/<department>/<case_id>/`; the tools' identity gets **write on `Drafts` only** | Same pattern as `Applications`; least privilege, one library |
| D-106 | Which run gets which draft (§3) | The officer gets the evidence whenever the case was assessed |
| D-107 | A pack holds **only checked content** (§4) | "From approved findings" (§3.8): findings that passed the checks |
| D-108 | Proposed conditions are stored in **`work.proposed_conditions`** | The permit carries the conditions, so the decision record must hold them |

## 3. Which run gets which draft (D-106)

The run's ending (from Part D) decides; code reads the status, the AI plays no part.

| Run ending | Example | Draft | Status after |
|---|---|---|---|
| Assessed, with a recommendation | A1, UC1-PT1-000013: chemical blending unit, all met, low, "approve" | Decision pack | `awaiting_review` |
| Assessed, no AI recommendation | A5, UC1-PT1-000021: temporary asphalt plant; A4: hidden "approve this" text | Decision pack with the banner **"No AI recommendation: officer decision needed"** and the reason | `routed_to_officer` |
| Incomplete | A2, UC1-PT2-000033: expired licence, no survey | RFI letter | `rfi_drafted` |
| Stopped | A8, UC1-PT2-000015: document reader down | None | `failed_to_queue` |

- **Why A5 still gets a pack:** without a recommendation the officer decides alone, and needs the evidence even more.
- **Why A8 gets none:** nothing was judged; a draft from a half-finished run could look like a decision.

## 4. What may go into a pack (D-107)

| Allowed | Not allowed |
|---|---|
| Findings whose quote was verified word for word and whose number check passed | The AI's raw answer when code overrode it (D-089) |
| For an overridden finding: "unclear" and the officer note | An AI-written verdict, citation or recommendation |
| A link to the **rule**: clause and version in force, in `Rules` | A rule version not in force on the application date |
| A link to the **evidence**: document and page | Evidence without a source |
| Up to 3 past decisions, labelled "context only, not binding" (FR-1.12), read from the ledger (D-100) | Past decisions as the reason for this one |

> [!example] An overridden answer
> UC1-P1-006's trade licence has 77 days left; RD-01 Art.4 v2 asks for 90. If the AI says "met", code reads 90 from the rule and makes the finding **unclear** (D-092). The pack shows "Unclear" with the note "The AI's verdict disagrees with the number in the rule: 77 days left, 90 required". The AI's "met" stays in `work.findings.model_answer` for the copilot, never in the pack.

## 5. Who writes what in a decision pack

| Section | Written by | Checked by |
|---|---|---|
| Header, case details, banner | Code, from `work.case_runs` and the outcome | — |
| 1. Summary | AI (`chat-small`, prompt `drafting.summary`) | Code: no other verdict or recommendation, every number in the inputs, no clause outside the findings; a failure → a fixed sentence and an officer note |
| 2. Findings table, links | Code, from `work.findings`, `work.citations`, `work.extracted_fields.page` | Part D's checks, already passed |
| 3. Proposed conditions | Code, from `work.proposed_conditions` (D-108) | — |
| 4. Recommendation | Code, from `work.case_outcomes` | — |
| 5. Open questions | AI, from unclear findings and officer notes | Code, as for the summary |
| 6. Risk, 7. Past decisions | Code, from `work.risk_scores`; the ledger (D-100) | — |

## 6. Word templates (E1)

**What a template is here:** an ordinary Word file whose text holds placeholders. `{{ case_id }}` is replaced by a value. `{%tr for f in findings %}` repeats a table row once per finding. `{%p if conditions %}` keeps or drops paragraphs. The library `docxtpl` fills them; the syntax is Jinja, the same as the HTML templates of the data build.

| File | Where | What |
|---|---|---|
| `decision_pack.docx`, `rfi_letter.docx` | `data/output/templates/word/` → SharePoint `Templates` | The templates, version **1.0** in File → Info → Properties; footer as literal text |
| `make_word_templates.py` | `data/generators/` | Builds them (deterministic, like every generator) |
| `word_template.py` | `src/common/` | `fill()`: the one function that fills a template, used by the examples now and by `generate_pack` in Azure |
| 4 worked examples | `data/output/templates/examples/` → `Templates` | A1 pack, A2 letter, A6 pack (high tier), **A5 pack with the banner**, each as Word (filled from the template), PDF and JSON |

**Safety in `fill()`:**
- an undefined placeholder is an error, so a typo in a template can't print nothing silently;
- the content is escaped, so an applicant's text (`tanks < 5 m³ & pumps`) can't inject Word markup;
- a saved document that still contains `{{` or `{%` is refused.

**The version:** the template's own property ("1.0") goes into `work.drafts.template_version`, so each draft says which wording produced it. SharePoint's library versioning keeps every earlier file.

Lessons worth keeping:
- **Check the file you deliver, not the object in memory.** docxtpl fills the header and footer only when saving; a check before saving saw `{{ case_id }}` still in the header.
- **A test folder named like a module shadows it.** `tests/common/` hid the data generators' `common` module from 5 other tests; the test moved to `tests/test_word_template.py`.

## 7. The tool `generate_pack` (E2)

**What it is:** tool 9 on `func-tools`. The Draft step sends it the run's checked content; it fills the template and saves a **new** Word file in `Drafts/<department>/<case_id>/`.

| It takes from the caller | It takes from the system, never the caller | It builds itself |
|---|---|---|
| The content: summary, findings (verdict, clause, quote, reason, evidence file and page), conditions, recommendation, risk, past decisions; or the RFI items | Case ID, permit type, department, application date (the case record, D-052), and so the folder | The links (rule PDF in `Rules`, evidence file in `Applications`), the file name `<type>_<case>_<run>.docx`, the AI note, the RFI deadline |

**Rules it enforces in code** (a wrong call gets 400, not a document):

| Refused | Why |
|---|---|
| A pack with a recommendation **and** the "No AI recommendation" banner, or with neither | D-106 |
| An incomplete case sent as a pack (`request_information`) | It gets an RFI letter (D-106) |
| A met or not-met finding without a versioned clause (`RD-01 Art.4 v2`) | FR-1.9, D-107 |
| "Approve with conditions" with no conditions | D-108 |
| A file name with a folder in it (`../other/x.pdf`), an unknown field | T1, T4 |
| The same run drafted twice | Drafts are never overwritten |

- **What it can't do:** send, mail or issue. It has no such call, and a test checks that no tool is named like one (§3.8).
- **When the template stops fitting** (an editor renamed a placeholder): error `rule_unreadable`, so the case goes to a person, not a retry loop.
- **Why the tool doesn't write `work.drafts`:** the tools' database role is read-only (`agent_reader`). The Draft step writes that row as the agent identity, which already may write `work.*`. Fewer places that can write, fewer things to audit.
- **Laptop vs Azure:** the same code. `DRAFTING_STORE=local` reads `data/output/templates/word/` and writes `data/output/drafts/`; `sharepoint` uses Graph with the tools' managed identity (needs the E4 grants).

## 8. The Draft step (E3)

**What it is:** the fifth step of the agent's workflow, after Risk (or straight after Intake when the pack is incomplete). It decides what goes into the draft, asks the tool to write it, and records it.

| Run | What the Draft step sends | AI used? | Ends as |
|---|---|---|---|
| A1 (complete, approve) | Decision pack: 5 findings with clause and evidence page, risk, recommendation | Summary and open questions only, checked | `awaiting_review` |
| A2 (incomplete) | RFI letter: one line per missing or invalid document, the RFI clause quoted, 30 days | No | `rfi_drafted` |
| A4, A5 (no recommendation) | Decision pack with the banner and its reason | Summary, checked | `routed_to_officer` |
| A8 (reader down) | Nothing: the run stopped before | No | `failed_to_queue` |

**The summary checks** (code, after the AI answers):

| Refused | Example |
|---|---|
| A recommendation word that isn't code's | "approve" when code says refuse, or any such word when there is no recommendation |
| A number not in the data it was given | "99 checks passed" |
| A clause no finding cites | "RD-05 Art.2" when the findings cite RD-01 and RD-02 |
| Fewer questions than unclear findings | 2 unclear findings, 1 question |

If one fails (or the answer isn't valid JSON twice), code writes a plain summary from the counts, and the pack's AI note says the AI's summary failed a check.

Two records the officer screens need (used by the copilot since Part G):
- **`work.proposed_conditions`** (D-108): each condition with the clause it comes from (RD-02 Art.5 v1). Before, conditions were used and then lost.
- **`work.findings.evidence_field_id`**: the exact field a finding rests on, so a reviewer can open the document at the right page. A nested value like `declared.pm10_t_per_year` is stored under its parent `declared`, so the step points there.

Lesson from testing: **the full run catches contract mismatches unit tests miss.** The tool's tests used simple field names; the real catalogue uses `declared.pm10_t_per_year`, which the tool's pattern refused. Only running A1 end to end showed it.

### E4: who may touch the drafts

| Who | `Drafts` | `Templates` | How |
|---|---|---|---|
| Tools identity (`id-func-tools-dev`) | write | read | Graph list grants (`grant_list.py`), made in a short `Sites.FullControl.All` window, closed after |
| Air officers (`grp-dept-air`) | `air_industrial` folder only, Edit | read (site members) | Folder permissions, inheritance broken |
| Groundwater officers (`grp-dept-groundwater`) | `groundwater` folder only, Edit | read | Same |

- **Why make the folders up front:** Graph would create `air_industrial` on the first save, but it would inherit the whole library's permissions. Made first, each folder gets its department group before any draft lands in it.
- **A list grant breaks the library's inheritance.** SharePoint copies the site groups into the library, so the folder permissions are set after the grant.
- **What can't be tested from the laptop:** anything the tools identity does. Its token exists only in Azure, so the real save and the PDF try happen in E6.

## 9. E5 and E6: in Azure

**What was deployed (E5):** the new table and the prompt in Azure SQL; 5 settings on `func-tools` through Bicep (which libraries, and the web addresses for links); the tools' code; a new version of the hosted agent with the Draft step. The agent's identity stayed the same, so no new grants.

**What the runs showed (E6, DR-001):**

| Run | Draft | What we checked by opening it |
|---|---|---|
| A1 | Decision pack | 10 links (5 to rule PDFs, 5 to evidence files), footer, no placeholder; the real AI's summary passed the code checks |
| A2 | RFI letter (`rfi_drafted`) | One line per missing or invalid document, RD-07 Art.8 quoted; no AI call at all |
| A5 | Pack with the "No AI recommendation" banner | The reason, 9 links (the uncovered finding has no clause to link), and a **PDF copy** next to the Word file |

- **D-104 settled:** SharePoint converts Word to PDF for the tools' identity with only its list grant. The tool now tries it after each save; a refusal would leave Word only, with a note in the answer. It never fails the tool: the Word file is the draft.
- **A5's first run stopped safely:** the AI service refused the agent's sign-in once (401), in a fresh container, minutes after the same identity worked. The run went to the work queue with no decision; the re-run passed. Logged as risk R-16 (retry once on a 401, warm up before the demo).

Lessons worth keeping:
- **Open the document, not just the database row.** A row saying "decision_pack, 1.0" doesn't show a missing footer or a dead link; `eval/drafts_check.py` downloads each draft and reads it.
- **Word stores one link per target.** A1 has 10 link cells but 5 targets (three findings cite RD-01 v2); count the links in the text, not the document's link list.
- **Azure hides app-setting values in what-if** (`*******`). Read the setting names back after the deploy instead.
- **A fresh container can fail where the last one worked.** Safe stopping turned a cloud hiccup into a queued case, not a wrong draft.

## 10. What E0 found

| Question | Answer | So |
|---|---|---|
| Can SharePoint make the PDF? | Graph converts Word to PDF (`?format=pdf`, up to 2 MB), but the documented app permissions are tenant-wide (`Files.ReadWrite.All`) | Tried in E6 with the narrow list grant: **it works**; the tool saves a PDF copy (D-104) |
| Can the tools read the templates? | No: their identity has a list grant on `Applications` only | E4 adds **read on `Templates`** and **write on `Drafts`** |
| Do findings know their evidence page? | Pages are stored per field, but `work.findings.evidence_field_id` was never filled | The Draft step has the fields in memory; E3 also fills the column for Part G |
| Are proposed conditions stored? | No: used for "approve with conditions", then lost | D-108: `work.proposed_conditions` |

## 11. Common confusions

- **"Does the agent send the RFI letter?"** → No. It writes a draft to SharePoint. Sending happens in Part F, after an officer approves (D-017).
- **"Does the tool decide what goes in the pack?"** → No. The Draft step decides from the checked results; the tool only refuses content that breaks the drafting rules, and renders the rest.
- **"Does the AI write the decision pack?"** → Only the summary and the open questions, and code checks both. Verdicts, citations, conditions and the recommendation are copied from the checked assessment.
- **"Why Word, not PDF?"** → The brief accepts either; Word can be edited by the officer, and a PDF would need a tenant-wide permission.
- **"Where does the template live?"** → In SharePoint `Templates`. The repo builds version 1.0; after that the policy owner may edit it there, and each draft records the version it used.
- **"Why a pack for A5 when there's no recommendation?"** → The officer must decide alone and needs the evidence; the banner says why the AI didn't recommend.

- **"Is the PDF the draft?"** → No. The Word file is the draft (the officer can edit it); the PDF is a convenience copy made by SharePoint, and its absence never fails a run.
- **"Does `rfi_drafted` mean the letter was sent?"** → No. It means the letter exists in `Drafts`; sending comes after approval (Part F).

## 12. Code reading order

1. `docs/handoffs/2026-12-11-phase3e-drafting.md`: §2 (the Draft step with A1), §3 (decisions), Result.
2. `data/generators/make_word_templates.py`: the docstring lists every placeholder (the template's contract).
3. `src/common/word_template.py` (FLOW: A1's licence finding with two links), then `tests/test_word_template.py`.
4. `data/output/templates/examples/decision_pack_P1-010.docx` (A5, open in Word) and its `.json` (the filled content).
5. `src/tools/generate_pack.py` (FLOW: A1 from the call to the saved file), `src/tools/draft_store.py`, then `tests/tools/test_generate_pack.py` (`test_rules_refused` lists every refusal).
6. `src/agents/drafting.py` (FLOW: A1 from the checked findings to the drafts row; `check_summary`), `prompts/drafting.summary/1.0.0.md`, then `tests/agents/test_drafting.py`.
7. `src/agents/workflow.py`: `DraftStep` and the edges into it; `infra/sql/proposed_conditions.sql`.
8. `src/sharepoint/grant_list.py` and `drafts_folders.py` (E4); `infra/main.bicep`, search `DRAFTING_STORE` (E5).
9. `eval/drafts_check.py`, then `docs/logs/06 Evaluation Log.md` DR-001; open the three drafts in SharePoint `Drafts` (A5 also as PDF).
