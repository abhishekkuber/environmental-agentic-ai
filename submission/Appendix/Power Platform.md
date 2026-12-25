# Appendix: the Power Platform part (flows, Dataverse, copilot)

**What this is:** the part of UC1 that runs in the Power Platform environment `permits-dev-trial` (solution `PermitsUC1`): three Power Automate flows, three Dataverse tables, the officer copilot in Copilot Studio and its custom connector. The trial tenant ends at the turn of the year (Microsoft 365 on 2026-12-26, R-20; Azure about 2026-12-27, R-22; the Power Platform environment about 2027-01-09). This page, the export in [`powerplatform/PermitsUC1/`](../../powerplatform/PermitsUC1) and the evidence files listed at the end keep what the environment held.

The full step-by-step is in the learning notes: [11 Approval and Dataverse](../../docs/learning/11%20Approval%20and%20Dataverse.md), [11b Power Automate](../../docs/learning/11b%20Power%20Automate.md) (every step of every flow), [12 Copilot Studio](../../docs/learning/12%20Copilot%20Studio.md), [12b The Review Flow](../../docs/learning/12b%20The%20Review%20Flow.md) (every node of the review topic).

## 1. Where it sits

The agent and the flows never call each other. They hand over through Azure SQL (D-017, D-065, D-109):

1. The **agent run** ends with the case `awaiting_review` (or `rfi_drafted`, `routed_to_officer`) and its drafts in SharePoint.
2. **Case ready** reads the SQL view `work.v_review_queue` and tells the reviewer.
3. The **officer** reviews in the copilot, which calls the tools as the officer.
4. **Send to approval** starts **Review and approval**, which runs the Teams approval and sends the letter.
5. Every human step is written back to the SQL ledger through stored procedures (D-118, D-124).

**Why this way:** the agent holds no Dataverse write and no flow secret, so it can't record a decision or send anything. If one part is down, work waits rather than being lost.

## 2. Flow 1: Case ready (D-109, D-115)

| | |
|---|---|
| **Trigger** | Recurrence, every 5 minutes, **only while turned on** (off outside test and demo sessions: each poll wakes the database, which uses the free offer's monthly compute, R-17) |
| **Steps** | 1. `Get rows (V2)` from `work.v_review_queue` (SQL connector, Entra sign-in as the flow owner).<br>2. For each case: build the reviewer's address and the drafts folder link.<br>3. Look up the case in Dataverse.<br>4. **New case:** add a `tm_permitcase` row and post a Teams message to the department's reviewer. **Same case, new run:** update the row and post again. **Same run:** do nothing. |
| **Writes** | Dataverse `tm_permitcase`; Teams messages. Never writes `work.*` |
| **Decisions** | Polling a view, not the agent calling the flow (no secret in a trigger URL, no Dataverse write for the agent, D-109). "Already announced" is known from Dataverse, so the agent's tables stay the agent's (D-110) |
| **Known issues** | Two polls can overlap when the queue is long; the Dataverse key on the case ID refuses the duplicate (BF-V29). Left on, it used the database's December free amount (BF-V38) |

## 3. Flow 2: Review and approval (D-111, D-112, D-116, D-117, D-120)

| | |
|---|---|
| **Trigger** | *Manually trigger a flow* (a child flow) with six inputs: case ID, run ID, proposed outcome, reason, officer, feedback JSON |
| **Checks** | 1. The case is on its current run and waiting for review (or returned).<br>2. **The officer is in the case's department group** (the guard, D-125): a refusal writes `access_denied` to the ledger.<br>3. An approver exists. |
| **Approver** | Found from Entra group membership: the risk tier's role group (reviewers for low and medium, section heads for high) intersected with the case's department group (D-116) |
| **Then** | 1. Save each finding's feedback (`tm_reviewfeedback`).<br>2. Set the case `under_approval`.<br>3. **Reply "submitted" to the caller**, then carry on: Copilot Studio waits at most 100 seconds, and an approval takes minutes or days (D-117). |
| **Approval** | Teams approval to the approver, **10 minutes** (demo setting). Timed out → **Escalate**: to the section head, 10 minutes. Timed out or failed → **Overdue**: status `escalation_overdue`, the admin is told, nothing is sent (D-111; BF-V31 added "or failed") |
| **Approved** | 1. A high-risk case approved without a reason is returned.<br>2. Otherwise the flow fills the Word letter's content controls (notice, signature: D-120), archives the Word and PDF copies with the pack in `Archive/<dept>/<case>`, and emails the PDF to the applicant.<br>3. It adds a `tm_reviewdecision` row, sets the case `decided`, and writes `audit.record_decision` to the ledger (D-112, D-118). |
| **Rejected** | Case `returned`, a ledger row, the officer told. The case can be resubmitted on the same run (D-119) |
| **Connections** | Run only users → every connection set to **Use this connection** (a child flow can't ask its caller for connections) |

## 4. Flow 3: Send to approval (D-125)

The copilot's doorbell. **When an agent calls the flow** (six text inputs from the review topic, all from `submit_review`'s answer, so the officer is the name the token proved) → **Run a Child Flow** "Review and approval" → **Respond to the agent** (`result`, `message`). No checks, no writes of its own.

It was first built inside Copilot Studio, but a Copilot Studio agent flow can't call a Power Automate child flow (`McsChildFlowTypeViolation`), so it lives in Power Automate in the same solution.

## 5. Dataverse tables (D-016, D-110)

Written only by the flows:

| Table | One row per | Holds |
|---|---|---|
| `tm_permitcase` | Case | Case and run ID, permit type, department, status (`ready_for_review`, `awaiting_information`, `under_approval`, `decided`, `returned`, `escalation_overdue`), risk tier, approver role, recommendation, links to the pack and letter |
| `tm_reviewdecision` | Approval | Outcome, approver, decided at, escalated or not, reason, links to the sent letter and the archive |
| `tm_reviewfeedback` | Finding the officer reviewed | Requirement, action (accept, edit, reject), reason, officer, submitted at |

**Why both Dataverse and SQL:** SQL is the system of record and the append-only ledger. Dataverse is the workflow's own state, in the platform the flows are built on, and only the flows write it. The ledger points at each Dataverse decision (D-112).

## 6. The officer copilot (D-121 to D-127, D-139)

- **Agent:** "Permits officer copilot", tested in the Copilot Studio test pane only, never published (D-004).
  - Generative orchestration answers the officer's questions using **three tools only** (D-127). Web search and general knowledge are off.
  - Instructions version 1.0.4 ([`powerplatform/copilot/instructions.md`](../../powerplatform/copilot/instructions.md)).
- **Tools** (routes on `func-tools`, D-121):
  - `get_case_summary`: recommendation, risk, findings, drafts, and the work-queue reason in words (D-139);
  - `get_finding_evidence`: one finding's rationale and its **stored** clause quote and version;
  - `submit_review`: checks the review and prepares it for approval; decides nothing.
- **Connector:** "Permits copilot tools" (Swagger 2.0, generated from the tools' contracts by [`powerplatform/copilot_openapi.py`](../../powerplatform/copilot_openapi.py)).
  - It signs in **as the officer** with Entra ID and swaps the token on behalf of the officer for one `func-tools` accepts (D-122). It needs one client secret, entered in the portal and never in the repo (R-21).
  - `func-tools` checks the app role `Review.Act` and the department from the token's groups (D-123).
- **Review and submit topic:** a fixed topic, not the AI (D-125).
  - It walks through every finding: accept, edit or reject. Edit and reject need a reason.
  - It enforces the RFI rule: an incomplete case can only request information.
  - It asks for the outcome and a reason, confirms, then calls `submit_review` and **Send to approval**.
  - An outcome that differs from the agent's recommendation returns a warning to edit the letter. Nothing checks that edit (known gap BF-G03).

## 7. Rebuild

[`powerplatform/README.md`](../../powerplatform/README.md), steps 1–9:

1. Fill the `PP_*` values for the new tenant.
2. `python -m powerplatform.solution pack`.
3. `pac solution import`.
4. Create the connections as the flow owner.
5. Set **Run only users**.
6. Add the copilot's prerequisites, then the connector secret, the agent settings, and the check (CP-001).

The export has every tenant-specific value replaced by a placeholder (`tests/test_solution_placeholders.py`).

## 8. Evidence kept after the trial

| What | Where |
|---|---|
| The solution as exported on 2026-12-25 (matches the live environment; `Case ready` kept off in the copy) | [`powerplatform/PermitsUC1/`](../../powerplatform/PermitsUC1) |
| Every Dataverse row on 2026-12-25 (84 cases, 10 decisions, 47 feedback rows) | `eval/results/dataverse-2026-12-25.json` |
| Every flow run still in the 28-day history (Case ready 405, Review and approval 24, Send to approval 11) | `eval/results/flow-runs-2026-12-25.json` |
| The ledger trails of the 18 walkthrough, call and video cases | `eval/results/trails-2026-12-25/` |
| The runs behind them | [`docs/logs/06 Evaluation Log.md`](../../docs/logs/06%20Evaluation%20Log.md): WF-001, CP-001, E2E-001, ACC-001, DEMO-001, DEMO-002, VIDEO-001 |

Sign-in names in these files are cut at "@", and the admin account appears as `admin` (BF-H02, BF-V40). They were made by [`powerplatform/evidence.py`](../../powerplatform/evidence.py) and `eval/case_trail.py`.

*Exercise content: fictional data.*
