---
status: Done (2026-12-14; D-109 to D-120 accepted; WF-001)
created: 2026-12-11
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part F)
decisions: [D-004, D-016, D-017, D-031, D-037, D-068, D-071, D-087, D-095, D-101 to D-108; D-109 to D-114 (this handoff, accepted 2026-12-11)]
assumptions: [A-04, A-15 (to update), A-36]
risks: [R-12, R-16]
brief: [§3.5 to-be steps 8–9; §3.7 BR-1.3, FR-1.16, FR-1.17; §3.10 tools (record_decision: Power Automate / Dataverse, write after approval); data table (Case management: Dataverse, write only through the workflow after approval); integrations (Dataverse write only after approval; Teams and email: adaptive cards for approval); §3.11 Human accountability (approval is a recorded human action with identity and time); §3.13 A2, A6; §3.14 automation bias (reasons for approval of high-risk cases); §5.1 item 3 (Power Platform export)]
inputs: [hosted agent uc1-agent v2 (Part E), work.* results, Drafts/<department>/<case_id>/ (Word + PDF), test users and groups (07), D-068 trial environment]
---

# Handoff: Phase 3 Part F, approval, Dataverse and the workflow

## Goal

After the agent's run, a **person decides**. The workflow shows the right officer the draft, records their approval with identity and time, and only then does anything leave the system: the case record is updated, the letter is sent to the applicant, and the pack is archived.

By the end of this handoff:
1. A Power Platform **trial environment** with Dataverse (D-068), in a **solution** exported to the repo (§5.1 item 3).
2. **Dataverse tables** for the case, the decision and the officer's feedback (D-016), written **only by the workflow** (D-017).
3. **Power Automate flows**: a finished run is put in front of the right reviewer; an approval in Teams goes to the approver for the risk tier, with a **timeout and escalation** (FR-1.17); on approval, case update, letter sent, notification, archive and an audit row.
4. **Nothing with an external effect runs before approval** (FR-1.17, BR-1.3): no email, no archive, no decision row.
5. A1 (approve), A2 (RFI approved and sent) and A6 (an officer edits the draft and rejects one finding with a reason, then approves) end with a recorded decision; an approval left unanswered escalates.

**Not in scope:** the officer copilot (Part G; here a manual trigger stands in for its "submit review"); the secondary language; production SLAs (timeouts are short for the demo).

## 1. What already exists

| Piece | Where |
|---|---|
| A finished run: `work.case_runs` status (`awaiting_review`, `routed_to_officer`, `rfi_drafted`), outcome, risk tier, `route_to_role` (technical_reviewer or section_head), findings, conditions, `work.drafts` | Azure SQL (Parts D, E) |
| The drafts: Word + PDF in `Drafts/<department>/<case_id>/` | SharePoint (Part E) |
| `Archive` library (empty, no permissions set up) | SharePoint (02) |
| Test users: reviewers and section heads per department, `applicant.inbox` (receives letters); groups `grp-dept-*`, `grp-role-*` | 07 §2, §3 |
| Ledger columns for people: `human_action`, `human_reason` in `audit.agent_steps` | `docs/schema.sql` |
| Old developer environment: unmanaged, empty, suspended from 15 Dec (R-12) | Left to lapse (D-068) |

**Missing:** the environment, tables, flows, the solution, the review queue view, a decision letter (see D-113).

## 2. The flow of one case, with A1 (UC1-PT1-000013)

| # | Who | What happens | Writes |
|---|---|---|---|
| 1 | Agent (Part D/E) | Run ends `awaiting_review`: approve, low risk, `route_to_role` technical_reviewer; pack in `Drafts` | `work.*` (SQL) |
| 2 | Flow "Case ready" (every 5 min) | Reads the run from a SQL view; creates the Dataverse case; posts a Teams message to `reviewer.air` with the pack links | `permit_case` (Dataverse) |
| 3 | `reviewer.air` | Reads the pack (opens Word, may edit it), submits the review: "approve", reason, per-finding feedback (Part G: from the copilot; here: the flow's manual trigger) | `review_feedback` via the flow |
| 4 | Flow "Review and approval" | Starts a Teams approval to the approver for the tier (low → `reviewer.air`; high → `head.air`, reason required). No answer in the timeout → escalates to the section head | Approval (Dataverse, by the Approvals service) |
| 5 | Approver | Approves in Teams (identity and time recorded by Approvals) | — |
| 6 | Flow, **only after 5** | Decision row; case status `decided`; letter (PDF) emailed to `applicant.inbox`; pack and letter copied to `Archive/<department>/<case_id>/`; ledger row `workflow.decision_recorded` with `human_action`; reviewer notified | `review_decision`, email, `Archive`, ledger |
| 6' | Flow, if rejected/returned | Case status `returned`; reviewer notified; **no** email, archive or decision row | `permit_case` |

A2 is the same with the RFI letter: on approval the letter goes to the applicant and the case waits for information.

## 3. Decisions to make (proposed; accept or change before F1)

| ID | Question | Options | Recommendation |
|---|---|---|---|
| **D-109** | How the workflow learns a run is ready | (a) a scheduled flow reads a SQL view `work.v_review_queue` with the SQL Server connector (premium; signed in with Entra as the flow owner) every 5 minutes; (b) the agent calls the flow at run end (an HTTP trigger: a secret in the URL, or a premium Entra-protected trigger); (c) the agent writes Dataverse | **(a)**. The agent keeps no Dataverse write and no flow secret (architecture: agents only read Dataverse); 5 minutes is fine for a review that takes hours. Trade-off: the flow owner is the admin (a broad identity), documented; production: a service account with SELECT on the view only |
| **D-110** | Dataverse tables, and who creates the case row | (a) `permit_case`, `review_decision`, `review_feedback`, all written **only by the flows**; the case row is created when the run is ready for review; (b) the intake API writes `permit_case` at submission (A-15 as written) | **(a)**. One writer for Dataverse (the workflow), no Dataverse identity for intake; updates A-15 (the case is created in SQL at submission, mirrored to Dataverse when review starts) |
| **D-111** | Approval, timeout and escalation | Teams **Approvals** ("start and wait", first to respond) to the approver for the tier, resolved from Entra groups (`grp-role-reviewer` or `grp-role-sectionhead` ∩ the department group); timeout on the action (demo 10 min, an environment variable; production 2 days) → escalate to the section head; section head timeout → status `escalation_overdue` and a Teams message to the admin. High risk: approve without a reason is not accepted (§3.14) | As described |
| **D-112** | How the approval reaches the audit trail | (a) Dataverse rows (decision, approver, time from the Approvals response) **plus** one ledger row `workflow.decision_recorded` inserted by the flow (SQL connector) with `human_action` and a pointer to the Dataverse row (reason as a hash, D-071); (b) Dataverse auditing only; (c) a Function endpoint that writes the ledger row | **(a)**. A replay from the ledger reaches the decision (FR-1.19), and the approval keeps the Approvals service's identity and time (§3.11) |
| **D-113** | What "issues the letter" means for a decision | (a) a **decision letter** template (v1.0) and a third draft type in `generate_pack`, drafted by the Draft step for runs with a recommendation; the officer edits it in `Drafts`; the flow sends the approved file; (b) the flow emails a short notice composed from the recorded decision; (c) decision pack only, no letter | **(a)**. The brief's Drafting agent writes "the RFI or decision letter" (§3.5 step 7); the officer edits a draft and approval releases it (A6). Small: one template, one draft type, a redeploy |
| **D-114** | Who sees Dataverse | (a) only the flow owner and the admin; officers see cases through Teams messages and the copilot (Part G), which check the department in the tools (A7); (b) Dataverse teams per department and security roles as planned in 07 §5.4 | **(a)** for the demo. Opening Dataverse directly needs a Power Apps licence per officer; the department rule is already enforced in SQL, SharePoint and the tools. 07 §5.4 stays the production design |

Environment security group: the create form now **requires** one. Proposed: a new group `grp-env-permits` (admin, reviewers, section heads, intake officers), so approvers can answer Approvals in the environment; recorded in 07.

## 4. Steps

### F0: environment and checks (approval: trials, a new group)
**Checks by the admin, 2026-12-11 (nothing created):** licences on the admin account: Power Apps for Office 365, Power Automate for Office 365, Power Virtual Agents for Office 365 (the Microsoft 365 seeded plans; Microsoft Learn's table marks Microsoft 365 plans **No** for standard trial creation, so they may not be enough when saving). Tenant setting *Environment assignments: Trial* = **Everyone**. The New environment form offers type **Trial** and region **India**; the security group field is on the form's second page (after **Next**), not yet seen.
**Done 2026-12-11:** Power Automate Premium trial started for the admin (admin center route; a monthly renewal had to be ticked: turn off recurring billing, see 02); group `grp-env-permits` created (`infra/entra/group-env.sh`, 7 members); trial environment `permits-dev-trial` created (India, Dataverse, security group `grp-env-permits`), 29 days left (about 9 Jan 2027). Next: `pac` CLI and the solution (F0 step 5).
1. Admin starts the **Power Automate Premium trial** (Microsoft Learn: a standard trial environment needs a per-user trial licence, even for admins; M365 licences don't count). Record the start date and length (90 days self-assisted, per Learn) in 02.
2. Check the tenant setting **Manage → Tenant settings → Environment assignments: Trial**.
3. Create group `grp-env-permits` (07).
4. Create the **trial environment** `permits-dev-trial`: type Trial, region India, Dataverse **Yes**, language English, currency INR, security group `grp-env-permits`. Record the expiry date (30 days; one 30-day extension in the last 7 days) in 02 and the trial clocks.
5. Install/verify the `pac` CLI (`pac auth create`, `pac org who`); create the solution `PermitsUC1` and publisher (prefix `tm`).

### F1: data (laptop first, then Azure SQL with approval)
- `infra/sql/review_queue.sql`: view `work.v_review_queue` (runs ready for review, not yet picked up; IDs, status, tier, route, department, draft paths, counts; no applicant text) and a column or table to mark a run as picked up; local DB first, tests.
- Dataverse tables in the solution: `tm_permitcase`, `tm_reviewdecision`, `tm_reviewfeedback` (columns in §5).

### F2: flow "Case ready"
- Recurrence 5 min → SQL view → upsert `tm_permitcase` → Teams message to the reviewer(s) of the department with links to the Word and PDF draft.
- **D-115 (2026-12-12):** the flow is saved **Off** and turned on only for a test or demo session (free SQL compute, R-17). Built inside the solution `PermitsUC1`; a run already announced (same case, same run ID) is not announced again.

### F3: flow "Review and approval"
- Trigger: manual (instant) with inputs case_id, run_id, proposed outcome, reason, feedback JSON (Part G's copilot calls the same flow).
- Writes `tm_reviewfeedback`; resolves the approver; Approvals with timeout and escalation (D-111); branches approve / return.
- **D-116, D-117 (accepted 2026-12-12):** a child flow (*Manually trigger a flow*) in `PermitsUC1`: check the case (current run, waiting for review) → save feedback → find the approver and the section head from Entra groups (role group ∩ department group) → status `under_approval` → reply "submitted" → approval (timeout 10 min in the demo) → on timeout a second approval to the section head → on a second timeout `escalation_overdue` and a Teams message to the admin. Approve → F4 (placeholder message until then); a high-risk approval without a comment counts as returned; Reject → `returned` and a Teams message to the officer. Part G adds a wrapper with the copilot trigger.

### F4: on approval
- `tm_reviewdecision`; case status; email the approved letter (PDF, else Word) from the flow owner's mailbox to `applicant.inbox`; copy pack and letter to `Archive/<department>/<case_id>/`; ledger row (D-112); notify the reviewer.
- If D-113 (a): decision letter template v1.0, `generate_pack` type `decision_letter`, Draft step drafts it; tests; redeploy tools and agent (approvals as in E5).

### F5: runs (cost: trials free; agent runs as before)
- A1 approve; A2 RFI approved and sent; A6 edit + one finding rejected with a reason, then approved; an approval left unanswered escalates; a returned case sends nothing.
- Check: no email, archive or decision row before the approval event (FR-1.17); the ledger row points to the decision; record WF-001 in 06.

### F6: export and close
- `pac solution export` (unmanaged) and `pac solution unpack` into `powerplatform/PermitsUC1/`; README with the import steps; records 01, 02, 04, 05, 06, 07; learning note 11 (Workflow and Dataverse).

## 5. Dataverse tables (proposed columns)

| Table | Columns |
|---|---|
| `tm_permitcase` | case ID (primary name, unique), permit type, department, run ID, status (choice: ready_for_review, under_approval, returned, decided, awaiting_information, escalation_overdue), recommendation, risk tier, approver role, draft Word and PDF links |
| `tm_reviewdecision` | case (lookup), run ID, outcome (choice: approve, approve_with_conditions, refuse, request_information), approver (UPN), decided at, reason, letter link, archive link, approval ID |
| `tm_reviewfeedback` | case (lookup), run ID, officer (UPN), finding (requirement code), action (accept, edit, reject), reason, submitted at |

## 6. Done when
- A1, A2 and A6 end with a decision recorded in Dataverse with approver and time, the letter in `applicant.inbox`, the pack in `Archive`, a ledger row; escalation works on timeout; a return sends nothing.
- No external effect before approval (checked per run).
- The solution is in the repo and imports into a clean environment (documented).
- Records and learning note updated.

## 7. Cost (D-031)
Trials are free (Power Automate Premium trial, trial environment). Flows: within trial limits. Agent runs for A1, A2, A6: as in DR-001 (under $0.30 each batch), with a semantic-query count first.

## 8. Stop points (wait for the user)
- Starting the Power Automate trial; creating the group and the environment (tenant changes).
- Accepting D-109 to D-114 before F1.
- Azure SQL changes; any connection consent; agent or tools redeploys; the runs (cost estimate first).

## Result

### F0 (done 2026-12-11)
- Power Automate Premium trial for the admin (admin center; recurring billing to be turned off); group `grp-env-permits` (7 members, `infra/entra/group-env.sh`); trial environment `permits-dev-trial` (India, Dataverse, 29 days left: about 9 Jan 2027). `pac` 2.17.1 installed and signed in. D-109 to D-114 accepted.

### F1 (done 2026-12-11)
- `infra/sql/review_queue.sql`: view `work.v_review_queue` (latest run per case, ready for review in the last 14 days, outcome, work-queue reason, pack and letter paths; IDs and paths only) and role `workflow_rw` (SELECT on the view, INSERT on the ledger). Mirrored in `docs/schema.sql`; `make sql-review-queue-local` / `make sql-review-queue`. Local DB applied; **Azure SQL in F2**.
- `tests/agents/test_review_queue.py` (local SQL): A1's re-run supersedes the first, A2 shows its RFI letter, A5 its work-queue reason, A8 is absent; the role has exactly its two grants.
- `powerplatform/dataverse_tables.py` (plan / `--apply`, re-runnable): publisher `tmpermits`, solution `PermitsUC1`, tables `tm_permitcase` (key on the case ID), `tm_reviewdecision`, `tm_reviewfeedback`; created and read back (nothing missing). First apply stopped cleanly: the solution header was sent before the solution existed; fixed. `tests/test_dataverse_tables.py` (5, offline). **903 tests pass.**

### F2 (in progress 2026-12-12)
- **Azure SQL:** `make sql-allow-my-ip`, `make sql-review-queue` applied `infra/sql/review_queue.sql`. Read back: the view returns 3 rows (DR-001's A1 `UC1-PT1-000013` awaiting_review, A2 `UC1-PT2-000033` rfi_drafted with its RFI letter, A5 `UC1-PT1-000021` routed_to_officer); role `workflow_rw` has its 2 grants and no members (D-109: the flow signs in as its owner).
- **Firewall:** no change. The rule `AllowAzureServices` (0.0.0.0, in `infra/main.bicep` since Part A for the Function Apps) already admits Power Platform's SQL connector, which runs in Azure; narrower India ranges would add nothing while it exists (hardening later, with private endpoints).
- **Polling cost found:** a 5-minute read keeps the serverless database awake (about 2 days of the monthly free limit). D-115 (flow off except during sessions) and R-17 recorded.
- **Flow `Case ready`** built by the admin in the portal, inside the solution `PermitsUC1` (Recurrence 5 min → Get rows (V2) on the view → Apply to each → Compose `Reviewer` (department → reviewer.air / reviewer.gw) → Compose `Folder link` → List rows (Permit cases by case ID) → new case: Add a new row + Teams (Flow bot chat); known case with a new run ID: Update a row + Teams; same run: nothing). Connections (all the admin's): SQL Server (Entra ID Integrated), Dataverse, Teams.
- **First save:** no errors but nothing happened: the designer had wrapped Add a new row and the Teams step in a second loop over List rows' (empty) results; the copied Teams step sent to the folder link; Add a new row lacked Permit type. Fixed by the admin.
- **Run 2026-12-12 (WF-000, check only):** Dataverse read back (Web API): 3 `tm_permitcase` rows: `UC1-PT1-000013` and `UC1-PT1-000021` ready_for_review (PT-1, low, technical_reviewer, pack path), `UC1-PT2-000033` awaiting_information (PT-2, no risk tier, rfi_letter, letter path); run IDs match the view; no duplicates after a second run. Teams: reviewer.air got 2 messages, reviewer.gw 1; the folder link opens the case folder. Expected gap: A2's message shows an empty risk (an incomplete pack skips the Risk step); optional wording with `coalesce` given. Flow turned off after the test (D-115).
- **F2 done.** Next: F3 (flow "Review and approval").

### F3 (in progress 2026-12-13)
- D-116, D-117 accepted 2026-12-12. Flow **`Review and approval`** built by the admin in `PermitsUC1` and saved: trigger *Manually trigger a flow* (case_id, run_id, proposed_outcome, reason, officer, feedback); guard `Case is ready` (current run, status ready_for_review or awaiting_information); feedback rows via Parse JSON + Add a new row (lookup `tm_permitcases(<row ID>)`); approver from Entra groups (Get group members on the department group, `grp-role-reviewer`, `grp-role-sectionhead`; Select + Filter array); status under_approval; reply "submitted"; approval (timeout `PT10M`), Scope `Escalate` (run after: timed out) to the section head, Scope `Overdue` (run after: failed, timed out) → escalation_overdue + admin message; Compose `Answer` (run after Overdue: skipped); Approve → high-risk-without-reason check → "approved" message (F4 placeholder); Reject → returned + message.
- New connection: Microsoft Entra ID, signed in as the admin (user sign-in; no service principal or secret, D-037).
- Save error "schema definitions for actions with same status code must match": the three *Respond* steps must have identical outputs; fixed by copying the first one and changing only values.
- **Test 1 (A1 approve), 2026-12-13: pass.** Read back from Dataverse (Web API, admin): `UC1-PT1-000013` status `under_approval`; 2 `tm_reviewfeedback` rows (`buffer_distance` accept; `waste_storage` reject with its reason), run ID `3803B6DA…`, officer reviewer.air, lookup to the case; Approvals record "Approve UC1-PT1-000013: approve" created 08:13:16Z, response Approve with a comment at 08:15:12Z (Microsoft's tables `msdyn_flow_approval`, `msdyn_flow_approvalresponse`).
- **Test 3 (A5 return), 2026-12-13: pass.** `UC1-PT1-000021` status `returned`; the Reject stored with its comment ("No rule covers a temporary asphalt plant; refer to policy owner."); nothing sent. **Test 2 (escalation) deferred by the user**; the overdue path later (needs a case reset).

### F4a (laptop done 2026-12-13)
- D-118 accepted (ledger row through a stored procedure).
- **Decision letter (D-113):** template `decision_letter.docx` v1.0 (`data/generators/make_word_templates.py`: outcome, grant text with conditions, or refusal with grounds; no AI text; footer); `generate_pack` draft type `decision_letter` with rules (no "request_information"; conditions for "approve with conditions"; grounds with clause versions for a refusal, none otherwise); TOOL_VERSION 0.9.0; `func-tools/openapi.json` regenerated; the Draft step drafts the letter next to a pack that has a recommendation (`drafting.letter_content`, `RunState.letter`); `eval/agent_runs.expected_tools` counts it; data checks updated (3 templates).
- **`audit.record_decision`** (`infra/sql/record_decision.sql`, mirrored in `docs/schema.sql`): one `workflow.decision_recorded` row, actor human, `input_hash` = SHA-256 of the comment (UTF-16LE), pointer to the Dataverse decision row; refuses unknown runs, bad outcomes, bad approvers; `workflow_rw` = SELECT on the view + EXECUTE on the procedure, raw INSERT on the ledger revoked. `make sql-record-decision-local` applied twice (re-run safe).
- Tests: 925 pass (local SQL up), `make check` 54/54, OpenAPI current. New: `tests/agents/test_record_decision.py` (7), decision letter tests in `test_generate_pack.py` (+10), `test_word_template.py` (+1), `test_drafting.py` (+5); `test_review_queue.py` updated (A1 now has its decision letter).
- **Azure (approved, 2026-12-13):** template uploaded (`Templates` 15 files, verify good); `audit.record_decision` in Azure SQL, `workflow_rw` = SELECT view + EXECUTE procedure; `func-tools` 0.9.0 live; `uc1-agent` version 3 (`12fb985-dirty`). **DR-002: A1 PASS** (run `4d6d9980`): pack and decision letter ("Granted") in `Drafts/air_industrial/UC1-PT1-000013/`, both with PDF copies; `drafts_check` PASS for both.
- Known limits of the letter: it keeps the "Draft: requires officer approval" line and "[Name of approving officer]" when sent (the flow sends the file as approved); the contact email line is empty (the form gives none).
- **F4a done.** Next: F4b (flow steps on approval).

### F4b (done 2026-12-14)
- D-119 accepted: the guard `Case is ready` also accepts `returned`, so an officer can resubmit on the same run. Portal steps given: guard change; on approval, get letter and pack PDFs → archive both to `Archive/<department>/<case_id>/` → email the letter to `applicant.inbox` → Review decision row → case `decided` → `audit.record_decision` → Teams message to the officer.
- Steps added and saved by the admin (2026-12-13); Compose for the outcome text named `Proposed outcome`. Two field names to confirm in the test: the approval ID (`outputs('Answer')?['name']`) and `body('Archive_letter')?['Path']`. Not tested yet: re-queue A1 (turn `Case ready` on, then off, D-115), run Test 1 with run `4d6d9980-…`, read back email, Archive, decision row, ledger row. R-18 opened (an edited Word letter would not reach the applicant).
- **F4b test (2026-12-14), steps pass, letter content fails.** A1 re-queued by `Case ready` (on, one run, off): row reset to run `4D6D9980-…` (stored in capitals; the guard compares text exactly), `ready_for_review`, risk low. `Review and approval` run with that run ID; reviewer.air approved with a comment; every step green. Read back: Review decision `UC1-PT1-000013 decision` (outcome approve, approver reviewer.air, decided 03:16:21Z, reason as typed, Escalated No, approval ID filled, letter and archive links to `Archive/air_industrial/UC1-PT1-000013/`, linked to the case); case `decided`; ledger row 531 `workflow.decision_recorded`, actor reviewer.air, `human_action` approve, `input_hash` = SHA-256 of the comment (matches), `output_ref` points at the decision row. Email with the letter PDF reached `applicant.inbox`, **but the letter still said "Draft: requires officer approval before it is sent." and "[Name of approving officer]"** → D-120 accepted (finish the letter in the flow with Word Online content controls; spike first).
- **D-120 (2026-12-14):** portal spike passed (*Populate a Microsoft Word template* fills a file chosen at run time; fields kept). Letter templates v1.1 with content controls `Notice` and `Signature` built, tested (927 pass) and uploaded; hosted A1 run `cede8b43` drafted a v1.1 letter (DR-003 PASS). Next: flow steps (Populate → Create file in Archive → Convert to PDF → email and archive the PDF), re-queue A1, Test 1 again.
- **F4b done (2026-12-14).** Flow finishes the letter: `Letter Word` → `Working copy` (`Drafts/_work/letter.docx`, owners only; Populate's fields need a file picked at design time) → `Final letter` (Notice, Signature) → archive Word → wait 1 min → convert to PDF → archive letter and pack PDFs → email. Test on A1 (run `cede8b43`, approved by reviewer.air): letter reads "Approved on 14 Dec 2026 by reviewer.air@…", signed with the display name, no draft text; decision row (approval ID, letter link to the archived PDF); case `decided`; ledger row 575, comment hash matches, points at the decision row. R-18 closed; R-19 (concurrency 1, F5). Clean-up at Part F close: flow `Spike letter`, `spike_*` files in `Drafts/air_industrial`.

### F5 (done 2026-12-14)
- WF-001 (06): A2 RFI with escalation PASS (head.gw, Escalated True, ledger 641); A6 high-risk approval without a reason → returned, nothing sent, ledger 642 `return` PASS; A6 resubmitted (D-119), approved with a reason, officer's Word edit in the sent letter PASS (ledger 643). With F4b (A1) and F3 Test 3 (A5): every path except the overdue one (both approvers silent) run. Fixes: `Has pack` condition, `audit.record_decision` optional `@comment`/`@decision_row_id` (Azure applied), partial archive files must be deleted before a retry (Word Online lock). Next: F6.

### F6 (done 2026-12-14)
- Solution exported with placeholders: `powerplatform/solution.py` (`unpack` / `pack`), 5 tests, `powerplatform/PermitsUC1/` (48 files), rebuild steps in `powerplatform/README.md`. Still: clean-up (`Spike letter` flow, `spike_*` files), learning note 11, delete the temporary note, handoff Done.
- **Part F closed 2026-12-14.** Learning note 11 completed (F2–F6, D-115 to D-120, WF-001, export); Project Q&A §15; Learning Path rows and self-checks; temporary note deleted. Clean-up left to the admin: delete flow `Spike letter` and `spike_letter_A.docx`, `spike_letter_B.docx`, `spike_B_filled.docx` in `Drafts/air_industrial`. Not run: the overdue path. Next: Part G (officer copilot).
