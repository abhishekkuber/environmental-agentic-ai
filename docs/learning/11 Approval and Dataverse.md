---
tags: [projects/tm-assessment, learning, power-platform, dataverse, power-automate, approval]
aliases: [Approval, Part F, Dataverse, Power Platform environment, approval workflow]
created: 2026-12-11
updated: 2026-12-11
---

# Approval and Dataverse

> **TL;DR:** Part F puts a **person** between the agent's draft and anything leaving the system. A flow shows the right officer the draft, records their approval with identity and time, and only then updates the case, sends the letter and archives the pack. **Part F is in progress:** the decisions are made (D-109 to D-114), the Power Platform trial environment exists (F0), and the review-queue view and the three Dataverse tables are built (F1). The flows come next.

Prerequisites: [[09 Agents]] §3 (how a run ends); [[10 Drafting]] §3 (which run gets which draft); [[02 Identity and Access]] (Entra groups, app vs user sign-in).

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
| **Power Automate flow** | A workflow: a trigger, then steps that call **connectors** (ready-made integrations: SQL Server, Teams, Outlook, SharePoint, Dataverse) | F2–F4 (planned) |
| **Premium connector** | A connector that needs a paid (or trial) Power Automate licence: SQL Server, Dataverse, HTTP | Why the admin needs the Power Automate Premium trial |
| **Approvals** | Power Automate's approval service: sends an approval card in Teams, waits, and records who answered and when | D-111 (planned) |

Two pairs that are easy to mix up:

| Pair | Difference |
|---|---|
| **Trial licence** vs **trial environment** | The licence is per person (the admin's Power Automate Premium trial, 30 days); the environment is the workspace (30 days, one 30-day extension). Microsoft requires the licence before you can create the environment, even for an admin |
| **Azure SQL** vs **Dataverse** | Azure SQL holds the agent's work (`work.*`, the ledger). Dataverse holds case management: the case as the officers see it, and the decisions. The agent writes SQL only; only the flows write Dataverse (D-110) |

> [!warning]
> "Managed" means two different things. A **managed environment** is a governance feature (Microsoft now requires it for developer environments, with premium licences). A **managed solution** is a locked, installable package. Our environment is a trial; our solution `PermitsUC1` is **unmanaged** (editable).

## 3. The decisions

All accepted 2026-12-11 (Decision Log).

| Decision | What | Why, in one line |
|---|---|---|
| D-068 (earlier) | A Power Platform **trial environment**, created at Part F | The free developer environment is suspended from 15 Dec 2026 (R-12) |
| D-109 | A flow reads a SQL view **every 5 minutes** to find runs ready for review | The agent keeps no Dataverse write and no flow secret |
| D-110 | **Three Dataverse tables**, written only by the flows; the case row is created when its run is ready | One writer to Dataverse (D-017); updates A-15 |
| D-111 | **Teams approval by risk tier**, with timeout and escalation to the section head; high risk needs a reason | FR-1.17; §3.14 (automation bias) |
| D-112 | The decision in Dataverse **plus one ledger row** pointing to it | Any decision replays from the ledger (FR-1.19) |
| D-113 | A **decision letter**, drafted by the agent, sent by the flow after approval | §3.5 step 7; A6 |
| D-114 | Officers **don't open Dataverse** in the demo; Teams now, the copilot in Part G | A Power Apps licence per officer otherwise |

## 4. One case, start to finish (A1)

Built so far: the left half (the run and the view). The flows are planned.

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
  F2->>DV: tm_reviewdecision (who, when, outcome)
  F2->>SQL: ledger row workflow.decision_recorded
  Note over F2: only now: letter emailed, pack archived
```

- **A return** ("send it back") updates the case status only: no email, no archive, no decision row.
- **No answer** within the timeout (10 minutes in the demo) → the approval moves to the section head (`head.air`).

## 5. F0: the environment

**What we have:** `permits-dev-trial`, a standard trial environment in India, with Dataverse, English, INR, no Dynamics 365 apps. It expires about **9 Jan 2027** (one 30-day extension possible in the last 7 days). The full address is in the local `.env`, not the repo.

How it went:
1. **Re-checked R-12 on Microsoft Learn** (pages updated Oct–Nov 2026): unmanaged developer environments are suspended from 15 Dec 2026; new developer environments are managed only and need premium licences, so they're no cheaper than a trial. D-068 stands.
2. **The licence rule:** Microsoft says creating a standard trial environment needs a per-user trial licence (Power Apps or Power Automate), **even for admins**; the "for Office 365" plans included in Microsoft 365 don't count. So the admin started the **Power Automate Premium trial** first (Microsoft 365 admin center → Billing → Purchase services). We need it anyway for premium connectors.
3. **The security group:** the create form now requires one; only its members can use the environment. `grp-env-permits` (admin, intake officers, reviewers, section heads) was made by `infra/entra/group-env.sh`, so approvers can answer approvals there. It opens the environment's door only; department rules stay in SQL, SharePoint and the tools.

> [!warning]
> Starting the trial in the admin center required ticking **monthly renewal**. Left on, the trial turns into a paid subscription at the end. Turn it off: Billing → Your products → the trial → Edit recurring billing → Off. The trial still runs to its end date.

- **`pac`**: Microsoft's Power Platform command-line tool (here: .NET 11 from Homebrew, `pac` 2.17.1). It signs in to the environment (`pac auth create`) and will export the solution in F6.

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
- **Role `workflow_rw`:** read the view, add ledger rows; nothing else. In the demo the flow signs in as the admin (the D-109 trade-off); the role is ready for a production service account.
- Built on the laptop database; Azure SQL comes with F2.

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

## 7. Status

| Step | What | Status |
|---|---|---|
| F0 | Trial licence, group, environment, `pac` | Done 2026-12-11 |
| F1 | Review-queue view (laptop), Dataverse tables in `PermitsUC1` | Done 2026-12-11 (903 tests) |
| F2 | Flow "Case ready" (Azure SQL view and firewall first) | Planned |
| F3 | Flow "Review and approval" (Teams approval, timeout, escalation) | Planned |
| F4 | On approval: decision, letter, archive, ledger row; decision letter (D-113) | Planned |
| F5 | Runs A1, A2, A6, an escalation | Planned |
| F6 | Solution export into the repo | Planned |

## 8. Common confusions

- **"Does the agent write the decision?"** → No. The agent writes its assessment and drafts (SQL, SharePoint). Only the flow writes the decision, and only after a person approves.
- **"Is the environment the same as the solution?"** → No. The environment is the workspace (it expires); the solution is the package of our tables and flows (it goes into the repo and can be imported into any environment).
- **"Why a trial, not the free developer environment?"** → Microsoft is switching off unmanaged developer environments on 15 Dec 2026, and the managed ones need premium licences.
- **"Why does the admin need a licence to create an environment they administer?"** → Microsoft's rule for standard trials: a per-user trial licence, admins included.
- **"Does `grp-env-permits` give officers access to cases?"** → No. It lets them into the environment (to answer approvals); which cases they see is still decided by department, elsewhere.
- **"Why read a view every 5 minutes instead of the agent triggering the flow?"** → The trigger would need a secret in its address or a premium sign-in setup; 5 minutes doesn't matter for a human review.

## 9. Code reading order

1. `docs/handoffs/2026-12-12-phase3f-approval.md`: §2 (one case, A1), §3 (decisions), Result.
2. `infra/sql/review_queue.sql`, then `tests/agents/test_review_queue.py`.
3. `powerplatform/dataverse_tables.py`: the `TABLES` dict is the whole design; then make.powerapps.com → `permits-dev-trial` → Solutions → Permits UC1 → Tables.
4. `infra/entra/group-env.sh`.
