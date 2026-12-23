---
tags: [projects/tm-assessment, learning, power-platform, dataverse, power-automate, approval]
aliases: [Approval, Part F, Dataverse, Power Platform environment, approval workflow]
created: 2026-12-11
updated: 2026-12-23
---

# Approval and Dataverse

> **TL;DR:** Part F puts a **person** between the agent's draft and anything leaving the system. A flow shows the right officer the draft, records their approval with identity and time, and only then finishes the letter, sends it, archives it and records the decision in Dataverse and the audit ledger. **Part F is done (2026-12-14):** two flows built and tested on A1, A2, A5 and A6 (WF-001), and the solution exported into the repo. How each flow step works is in [[11b Power Automate]].

Prerequisites: [[09 Agents]] §3 (how a run ends); [[11b Power Automate]] for the flows step by step; [[10 Drafting]] §3 (which run gets which draft); [[02 Identity and Access]] (Entra groups, app vs user sign-in).

---

## 1. What Part F builds and why

- **Brief:** §3.5 steps 8–9 (the officer reviews; on approval the workflow updates the case, issues the letter, notifies, archives); FR-1.17 (approval, notification, case update and archiving in Power Automate, with timeouts and escalation; nothing external before approval); BR-1.3 (no decision issued without an authorised officer's approval); data table (case management in Dataverse, written only through the workflow after approval); §3.11 (approval is a recorded human action with identity and time); A6 (an officer edits a draft and rejects a finding with a reason, then approves).
- **In the building analogy** ([[01 Microsoft Cloud Basics]]): the agent is the clerk who prepares the file. Part F is the **registry office**: it notices a file is ready, hands it to the right officer, records their signature, and only then posts the letter and files the case. The clerk never touches the post box.

## 2. New words

| Term | What it is | In our project |
|---|---|---|
| **Power Platform** | Microsoft's low-code family: Power Apps, Power Automate, Copilot Studio, all sharing Dataverse | Parts F and G |
| **Environment** | A separate workspace in the Power Platform with its own data, apps and flows; like a resource group for Power Platform | `permits-dev-trial` (India) |
| **Dataverse** | The database inside an environment: tables with typed columns, choices, lookups, security | The case, decision and feedback tables |
| **Solution** | A container that groups our tables and flows so they can be exported and imported as one package | `PermitsUC1` |
| **Publisher** | The owner stamp on a solution; it gives every component a prefix | `tmpermits`, prefix `tm` (so `tm_permitcase`) |
| **Power Automate flow** | A workflow: a trigger, then steps that call **connectors** (ready-made integrations: SQL Server, Teams, Outlook, SharePoint, Dataverse) | `Case ready`, `Review and approval` |
| **Premium connector** | A connector that needs a paid (or trial) Power Automate licence: SQL Server, Dataverse, HTTP | Why the admin needs the Power Automate Premium trial |
| **Approvals** | Power Automate's approval service: sends an approval card in Teams, waits, and records who answered and when | D-111: the approver's click is the human decision |
| **Content control** | A named box inside a Word document that a program can fill | The letter's `Notice` and `Signature`, filled after approval (D-120) |
| **Solution export** | The solution downloaded as files (`pac solution export` + `unpack`): the Power Platform's equivalent of Bicep | `powerplatform/PermitsUC1/`, with placeholders for tenant values |

Two pairs that are easy to mix up:

| Pair | Difference |
|---|---|
| **Trial licence** vs **trial environment** | The licence is per person (the admin's Power Automate Premium trial, 30 days); the environment is the workspace (30 days, one 30-day extension). Microsoft requires the licence before you can create the environment, even for an admin |
| **Azure SQL** vs **Dataverse** | Azure SQL holds the agent's work (`work.*`, the ledger). Dataverse holds case management: the case as the officers see it, and the decisions. The agent writes SQL only; only the flows write Dataverse (D-110) |

> [!warning]
> "Managed" means two different things. A **managed environment** is a governance feature (Microsoft now requires it for developer environments, with premium licences). A **managed solution** is a locked, installable package. Our environment is a trial; our solution `PermitsUC1` is **unmanaged** (editable).

## 3. The decisions

D-109 to D-114 accepted 2026-12-11; D-115 to D-120 accepted 2026-12-12 to 2026-12-14 while building (Decision Log).

| Decision | What | Why, in one line |
|---|---|---|
| D-068 (earlier) | A Power Platform **trial environment**, created at Part F | The free developer environment is suspended from 15 Dec 2026 (R-12) |
| D-109 | A flow reads a SQL view **every 5 minutes** to find runs ready for review | The agent keeps no Dataverse write and no flow secret |
| D-110 | **Three Dataverse tables**, written only by the flows; the case row is created when its run is ready | One writer to Dataverse (D-017); updates A-15 |
| D-111 | **Teams approval by risk tier**, with timeout and escalation to the section head; high risk needs a reason | FR-1.17; §3.14 (automation bias) |
| D-112 | The decision in Dataverse **plus one ledger row** pointing to it | Any decision replays from the ledger (FR-1.19) |
| D-113 | A **decision letter**, drafted by the agent, sent by the flow after approval | §3.5 step 7; A6 |
| D-114 | Officers **don't open Dataverse** in the demo; Teams now, the copilot in Part G | A Power Apps licence per officer otherwise |
| D-115 | `Case ready` is **off except during sessions** (adjusts D-109) | A 5-minute poll keeps the serverless database awake and uses its free month in about 2 days (R-17) |
| D-116 | The approver is found from **Entra groups**: role group ∩ department group | No names in the flow; a joiner changes only in Entra |
| D-117 | The approval flow is a **child flow that replies first** ("submitted"), then waits | The copilot waits at most 100 seconds; an approval can take days |
| D-118 | The ledger row is written through a **stored procedure** that hashes the comment | Power Automate has no SHA-256; the flow can write only that one row kind |
| D-119 | A **returned** case can be resubmitted on the same run | A missing reason shouldn't cost a new agent run |
| D-120 | The flow **finishes the letter** after approval (content controls, then PDF) | The agent drafts before approval, so its letter can only say "Draft"; also lets the officer's Word edits reach the applicant (R-18) |

## 4. One case, start to finish (A1)

As built and tested (WF-001). The real A1 run: approved by reviewer.air on 2026-12-14, ledger row 575.

```mermaid
sequenceDiagram
  participant AG as Agent (Parts D, E)
  participant SQL as Azure SQL
  participant F1 as Flow "Case ready" (F2)
  participant DV as Dataverse
  participant R as reviewer.air (Teams)
  participant F2 as Flow "Review and approval" (F3, F4)
  AG->>SQL: run ends awaiting_review, pack in Drafts
  F1->>SQL: every 5 min: read work.v_review_queue
  F1->>DV: create tm_permitcase (ready_for_review)
  F1->>R: "UC1-PT1-000013 is ready", links to the pack
  R->>F2: submit review (Part G: from the copilot)
  F2->>R: Teams approval (low risk → reviewer)
  R->>F2: Approve, with a reason
  Note over F2: only now: letter finished, archived, emailed
  F2->>DV: tm_reviewdecision (who, when, outcome); case decided
  F2->>SQL: ledger row workflow.decision_recorded (comment as a hash)
```

- **A return** ("send it back", or a high-risk approval without a reason) sets the case to `returned` and writes a `return` ledger row: no email, no archive, no decision row. The officer can resubmit (D-119).
- **No answer** within the timeout (10 minutes in the demo) → the approval moves to the section head (`head.air`); if they are silent too, the case becomes `escalation_overdue` and the admin is told.

## 5. F0: the environment

**What we have:** `permits-dev-trial`, a standard trial environment in India, with Dataverse, English, INR, no Dynamics 365 apps. It expires about **9 Jan 2027** (one 30-day extension possible in the last 7 days). The full address is in the local `.env`, not the repo.

How it went:
1. **Re-checked R-12 on Microsoft Learn** (pages updated Oct–Nov 2026): unmanaged developer environments are suspended from 15 Dec 2026; new developer environments are managed only and need premium licences, so they're no cheaper than a trial. D-068 stands.
2. **The licence rule:** Microsoft says creating a standard trial environment needs a per-user trial licence (Power Apps or Power Automate), **even for admins**; the "for Office 365" plans included in Microsoft 365 don't count. So the admin started the **Power Automate Premium trial** first (Microsoft 365 admin center → Billing → Purchase services). We need it anyway for premium connectors.
3. **The security group:** the create form now requires one; only its members can use the environment. `grp-env-permits` (admin, intake officers, reviewers, section heads) was made by `infra/entra/group-env.sh`, so approvers can answer approvals there. It opens the environment's door only; department rules stay in SQL, SharePoint and the tools.

> [!warning]
> Starting the trial in the admin center required ticking **monthly renewal**. Left on, the trial turns into a paid subscription at the end. Turn it off: Billing → Your products → the trial → Edit recurring billing → Off. The trial still runs to its end date.

- **`pac`**: Microsoft's Power Platform command-line tool (here: .NET 11 from Homebrew, `pac` 2.17.1). It signs in to the environment (`pac auth create`) and exported the solution in F6 (2026-12-14), then again after each change (G7, 2026-12-18, 2026-12-19).

## 6. F1: the review queue and the tables

### The view `work.v_review_queue` (Azure SQL)

**What it is:** a saved query the flow reads (D-109). One row per case: the **latest** run, if it ended ready for review (`awaiting_review`, `routed_to_officer`, `rfi_drafted`) in the last 14 days, with recommendation, tier, who approves (`route_to_role`), the work-queue reason, and the pack and letter paths. IDs, codes and paths only: no names or document text.

| Case | What the view shows |
|---|---|
| A1, run twice | Only the second run (a re-run supersedes the first) |
| A2 | `rfi_drafted`, letter path, no pack |
| A5 | `routed_to_officer`, no recommendation, reason `activity_not_covered` |
| A8 | Nothing: a stopped run has nothing to review |

- **No "picked up" marker:** the flow skips cases already in Dataverse, so it never writes to `work.*`.
- **Role `workflow_rw`:** read the view, run `audit.record_decision`; nothing else. In the demo the flow signs in as the admin (the D-109 trade-off); the role is ready for a production service account.
- Applied to Azure SQL in F2; in F4a the role lost its raw ledger insert and got only the procedure (D-118).

### The Dataverse tables (solution `PermitsUC1`)

| Table | One row per | Key columns |
|---|---|---|
| `tm_permitcase` | Case | Case ID (**alternate key**, so the flow can create-or-update by case ID), department, run ID, status (choice), recommendation, risk tier, approver role, draft paths |
| `tm_reviewdecision` | Approved decision | Case (**lookup**), outcome (choice), approver (UPN), decided at, reason, letter and archive links, escalated (yes/no) |
| `tm_reviewfeedback` | Officer comment on a finding | Case (lookup), officer, requirement code, action (accept / edit / reject), reason (FR-1.16) |

- **Choice** = a fixed list stored as numbers. Custom choice values must start with the publisher's option prefix: ours is 52714, so "approve" is 527140000.
- **Lookup** = a link to a row in another table (decision → case).
- **Alternate key** = a second unique identifier (the case ID) besides Dataverse's own row ID.
- **How they were made:** `powerplatform/dataverse_tables.py` calls the Dataverse Web API with the admin's Azure CLI sign-in (no app, no secret). `plan` lists what's missing; `--apply` creates it inside the solution and reads back.

Lessons worth keeping:
- **A component joins a solution through a request header** (`MSCRM.SolutionUniqueName`). The first run sent it on every call, including the one creating the publisher, before the solution existed; Dataverse refused it and nothing was created. Now only table changes carry it.
- **Script it, then read it back.** The same plan step that showed 34 missing items showed none after `--apply`: that's the evidence, not the "created" lines.

## 7. F2–F5: the flows, in short

Step by step, with every expression: [[11b Power Automate]] §3 and §4. Here, what each flow is for and what was proven.

| Flow | Does | Proven by |
|---|---|---|
| `Case ready` (F2) | Reads `work.v_review_queue`, creates or updates the case row in Dataverse, tells the department's reviewer once in Teams | 2026-12-12: 3 case rows, 3 messages; re-queues a case when a new run appears |
| `Review and approval` (F3, F4; guard G5) | Checks the case and run, and (since G5) that the officer is in the case's department; saves the officer's feedback; finds the approver; sends the Teams approval with escalation; on approval finishes the letter (Notice "Approved on … by …", Signature), archives Word and PDF, emails the PDF, writes the decision row and the ledger row; on a return, the ledger row only | WF-001 (below); guard TS-006 |
| `Send to approval` (Part G, G5) | The copilot's doorbell: called by the topic Review and submit, starts `Review and approval` with *Run a Child Flow*, passes its reply back | Read back 2026-12-15; full runs in G6 |

**WF-001 (2026-12-14), every path but one:**

| Case | Path | Result |
|---|---|---|
| A1 | Approve (low risk, reviewer.air) | Letter sent and archived; decision row; ledger rows 531, 575 |
| A5 | Reject | Returned, nothing sent |
| A2 | Request for information; reviewer.gw silent → escalated to head.gw, who approves | RFI letter sent; decision row **Escalated True**; ledger 641 |
| A6 | High risk approved **without** a reason | Returned, nothing sent; ledger 642 `return` |
| A6 | Resubmitted (D-119), approved with a reason | The officer's own sentence, added in Word, is in the sent letter; ledger 643 |

**Overdue** (both approvers silent) wasn't run in F5. It ran in Phase 4 (ACC-001): it failed the first time (BF-V31), was fixed, and passed on A3 (`escalation_overdue`, the admin told, nothing sent). The overdue event still has no ledger row (BF-V32, open).

How it went (the lessons that teach something; the full list is in [[11b Power Automate]] §4.5):
1. **The first sent letter still said "Draft"** and "[Name of approving officer]". The agent drafts before anyone approves; nothing changed the file after. A small portal test proved Word Online could fill named boxes in a different file each run, then D-120 moved the finishing into the flow.
2. **Every case type needs walking through a branch before testing.** A2 has no pack, so the archive step failed on an empty path; a condition `Has pack` fixed it.
3. **Connectors don't send empty values.** An approval with no comment left `@comment` out entirely, and the procedure refused; its comment and row ID became optional.
4. **A failed run leaves debris.** The case stays `under_approval` (reset by hand) and an archived Word file stays locked by Word Online for a while, so it can't be overwritten on a retry.

## 8. F6: the export

- **Why:** the flows and tables exist only in `permits-dev-trial`, which expires about 9 Jan 2027. The brief wants the Power Platform export in the repo and the solution rebuildable from it (§5.1 item 3, §5.2).
- **What:** `python -m powerplatform.solution unpack` runs `pac solution export` and `unpack`, then swaps every tenant-specific value (tenant name, admin user, SQL server, four group IDs, SharePoint site, library and file IDs) for a placeholder like `{{SQL_SERVER}}`. The real values go to the local `.env` as `PP_*`. It refuses to finish if anything tenant-shaped is left.
- **Rebuild:** `pack` puts the values back from `.env` and builds a zip to import; the steps are in `powerplatform/README.md`.
- **Not done:** solution **environment variables**, the Power Platform's own way to vary values per environment. Placeholders do the same job for the repo without reworking about 20 flow fields.

## 9. Status

| Step | What | Status |
|---|---|---|
| F0 | Trial licence, group, environment, `pac` | Done 2026-12-11 |
| F1 | Review-queue view, Dataverse tables in `PermitsUC1` | Done 2026-12-11 |
| F2 | Flow `Case ready` | Done 2026-12-12 (off except during sessions, D-115) |
| F3 | Flow `Review and approval` | Done 2026-12-13 |
| F4 | On approval: decision letter (D-113), ledger procedure (D-118), letter finishing (D-120) | Done 2026-12-14 |
| F5 | Runs (WF-001) | Done 2026-12-14; overdue path run in Phase 4 (ACC-001, after the BF-V31 fix) |
| F6 | Solution export with placeholders | Done 2026-12-14; re-exported at G7 (2026-12-15), 2026-12-18 and 2026-12-19 |

Open risks carried forward: R-16 (a brief model refusal; warm up before the demo), R-17 (keep `Case ready` off), R-19 (two approvals finishing together; accepted for the demo).

## 10. Common confusions

- **"Does the agent write the decision?"** → No. The agent writes its assessment and drafts (SQL, SharePoint). Only the flow writes the decision, and only after a person approves.
- **"Is the environment the same as the solution?"** → No. The environment is the workspace (it expires); the solution is the package of our tables and flows (it goes into the repo and can be imported into any environment).
- **"Why a trial, not the free developer environment?"** → Microsoft is switching off unmanaged developer environments on 15 Dec 2026, and the managed ones need premium licences.
- **"Why does the admin need a licence to create an environment they administer?"** → Microsoft's rule for standard trials: a per-user trial licence, admins included.
- **"Does `grp-env-permits` give officers access to cases?"** → No. It lets them into the environment (to answer approvals); which cases they see is still decided by department, elsewhere.
- **"Why read a view every 5 minutes instead of the agent triggering the flow?"** → The trigger would need a secret in its address or a premium sign-in setup; 5 minutes doesn't matter for a human review.
- **"Doesn't the applicant get the agent's letter?"** → They get the agent's letter **finished by the flow after approval**: the draft line replaced by who approved it and when, signed by the approver, with any edits the officer made in Word.
- **"Is a return a decision?"** → It's a human decision not to approve yet, so it is in the ledger; it isn't a decision on the application, so there's no decision row and nothing is sent.

## 11. Code reading order

1. `docs/handoffs/2026-12-12-phase3f-approval.md`: §2 (one case, A1), §3 (decisions), Result (F0–F6).
2. `infra/sql/review_queue.sql` and `infra/sql/record_decision.sql`, then `tests/agents/test_review_queue.py` and `tests/agents/test_record_decision.py`.
3. `powerplatform/dataverse_tables.py`: the `TABLES` dict is the whole design.
4. [[11b Power Automate]] §3 and §4 with the portal open (make.powerautomate.com → `permits-dev-trial` → Solutions → Permits UC1 → Cloud flows), or `powerplatform/PermitsUC1/Workflows/*.json` for the same flows as files.
5. `data/generators/make_word_templates.py` (the letters' `Notice` and `Signature` boxes, D-120) and `src/tools/generate_pack.py` (`decision_letter`).
6. `powerplatform/solution.py` and `powerplatform/README.md` (export and rebuild).
7. `docs/logs/06 Evaluation Log.md`: DR-002 to DR-004, WF-001.
