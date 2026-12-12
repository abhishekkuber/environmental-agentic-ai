---
tags: [projects/tm-assessment, learning, power-platform, power-automate]
aliases: [Power Automate, Flows, Cloud flows]
created: 2026-12-12
updated: 2026-12-12
---

# Power Automate

> **TL;DR:** Power Automate runs **flows**: a trigger, then steps that call ready-made **connectors** (SQL Server, Dataverse, Teams, Outlook, SharePoint, Approvals). In UC1 it does everything that happens *after* the agent: it tells reviewers a case is ready, runs the approval, and only after a human approves sends the letter and archives the pack (brief §3.5 step 9, FR-1.17).

Prerequisites: [[11 Approval and Dataverse]] §2 (environment, Dataverse, solution), [[02 Identity and Access]] (Entra sign-in), [[09 Agents]] (what the agent leaves behind).

## 1. What it is, and why UC1 needs it

- **What:** Microsoft's low-code workflow service, part of the Power Platform. You build a flow in a browser designer; Microsoft runs it on its own servers. Under the hood it is the same engine as **Azure Logic Apps**, with the same expression language.
- **In our project:** the agent (Parts D and E) stops at a **draft**: a decision pack or RFI letter in `Drafts`. Everything with an effect outside the system (telling people, approving, emailing the applicant, archiving) is a flow.
- **Why:** the brief names Power Automate for this step (§3.5 step 9; FR-1.17 "orchestrate approval, notification, case update and archiving with Power Automate; support timeouts and escalation"). It also gives us the **Approvals** service and Teams cards without writing a web app.
- **Analogy (note 01's building):** the agent is the specialist who writes the report in a back office; Power Automate is the building's **post room**: it moves the report to the right desk, waits for a signature, and only then posts the letter out.

> [!warning]
> **"Flow" is not the agent's workflow.** The agent's steps (Intake → Records → Compliance → Risk → Draft → Finish) run in the **Agent Framework** inside Foundry (note 09). Power Automate flows start where that run ends. Two different engines; the only link between them is the SQL view `work.v_review_queue`.

## 2. The parts of a flow

| Term | What it is | Our example |
|---|---|---|
| **Cloud flow** | A flow that runs in Microsoft's cloud (as opposed to a *desktop flow*, which clicks through apps on a PC; we don't use those) | `Case ready` |
| **Trigger** | What starts a run. Every flow has exactly one | *Recurrence*: every 5 minutes |
| **Action** | One step after the trigger | *Get rows (V2)* on the view; *Add a new row*; *Post message* |
| **Connector** | A ready-made wrapper around a service's API, offering triggers and actions | SQL Server, Microsoft Dataverse, Microsoft Teams |
| **Connection** | A connector **plus a sign-in**: whose identity the actions run as | The admin's Entra sign-in to SQL (D-109) |
| **Run** | One execution, with inputs and outputs of every step kept in the **run history** | One poll of the view |
| **Expression** | A small formula inside a step (Logic Apps' Workflow Definition Language) | `if(equals(item()?['status'],'rfi_drafted'), …)` |
| **Control actions** | Built-in logic: *Condition* (if/else), *Apply to each* (loop), *Switch*, *Scope* | Loop over the view's rows; "is the case new?" |

The three kinds of cloud flow differ only in the trigger:

| Kind | Trigger | In UC1 |
|---|---|---|
| **Scheduled** | A clock (*Recurrence*) | `Case ready` (F2) |
| **Instant** | A person or caller presses "run" (manual button, or called from Copilot Studio) | `Review and approval` (F3, planned): the copilot calls it in Part G |
| **Automated** | An event in a service (a new email, a new SharePoint file, a new Dataverse row) | Not used yet |

## 3. Connectors, connections and who the flow "is"

- **A flow has no identity of its own.** Each action runs as the **connection** it uses, and a connection is someone's sign-in. Our SQL, Dataverse and Teams connections are the admin's, so the flow reads SQL *as the admin* and posts in Teams *as the Flow bot on the admin's behalf*.
- **Why that is acceptable here:** D-109 (Decision Log, accepted) records it as the demo trade-off. The SQL role `workflow_rw` (read the view, add ledger rows, nothing else) is ready for a dedicated service account in production.
- **Standard vs premium connectors:** Teams, Outlook, SharePoint and Approvals are *standard* (covered by Microsoft 365). SQL Server, Dataverse and HTTP are *premium*: they need a Power Automate Premium licence. That is why the admin started the Premium trial in F0 ([[11 Approval and Dataverse]] §5).
- **SQL sign-in:** we choose *Microsoft Entra ID Integrated*: no SQL username or password, no gateway. The SQL firewall already admits Power Platform through `AllowAzureServices` (in `infra/main.bicep` since Part A), because the connector runs inside Azure.

| Pair | Difference |
|---|---|
| **Connector** vs **connection** | The connector is the plug type (SQL Server); the connection is that plug wired to one account (the admin's sign-in to our server) |
| **Connection** vs **connection reference** | A flow inside a **solution** points at a *connection reference* (a named slot, e.g. "SQL for PermitsUC1"); the connection fills the slot. On export the slot travels, the sign-in doesn't, so the importer plugs in their own |
| **Turned off** vs **deleted** | Off: the trigger stops firing; the flow, its connections and history stay, and **Run** still works by hand. Deleted: gone |

## 4. Flows live in the solution

- We build every flow **inside the solution `PermitsUC1`** (Solutions → PermitsUC1 → New → Cloud flow), not under "My flows".
- **Why:** F6 exports the solution with `pac solution export` into `powerplatform/PermitsUC1/`, so the flows are in the repo and can be rebuilt (brief §5.1 item 3, §5.2). A flow created outside a solution isn't in the export.
- **Environment variables** (solution settings with a value per environment) will hold values that differ between demo and production, such as D-111's approval timeout (10 minutes in the demo, 2 days in production). Planned for F3.

## 5. How data travels: agent → SQL → Power Automate → Dataverse → Power Apps and Teams

First, what each name is, because three of them are not storage:

| Name | What it is | Holds data? |
|---|---|---|
| **Azure SQL** | The agent's database (`work.*`, the ledger) in our Azure subscription | **Yes**: the source of truth for runs |
| **Power Automate** | The engine that runs flows | Only **in transit**, plus each run's inputs and outputs in the **run history** (kept for a limited time, then deleted) |
| **Dataverse** | The database **inside** the Power Platform environment `permits-dev-trial` | **Yes**: the case-management copy (`tm_permitcase`, later decisions and feedback) |
| **Power Apps** | The app builder; its portal (make.powerapps.com) is also where you **see and edit Dataverse tables** | No: it is a window onto Dataverse. We have built no app (D-114) |
| **Teams** | Where the Flow bot's message lands | The message text, in the reviewer's chat |
| **SharePoint** | Where the Word and PDF drafts are | The files themselves. The flow only passes their **path** |

One A1 run, hop by hop (what actually moved on 2026-12-12):

| # | From → to | Carried by | What moves | Signed in as |
|---|---|---|---|---|
| 1 | Agent → Azure SQL | the agent's SQL client (Part D) | The run, its outcome, the draft paths | The agent's own identity |
| 2 | Azure SQL → Power Automate | SQL Server connector, *Get rows (V2)* | One row per case from `work.v_review_queue`: IDs, codes, paths; **no** applicant names or document text | The admin (the flow's SQL connection, D-109) |
| 3 | Power Automate → Dataverse | Dataverse connector, *List rows* then *Add a new row* | The same fields, now as a `tm_permitcase` row | The admin (the Dataverse connection) |
| 4 | Power Automate → Teams | Teams connector, *Post message* | A sentence with the case ID, status, risk and a folder link | Flow bot, on the admin's connection |
| 5 | Reviewer → SharePoint | their browser, following the link | The Word file and PDF | The reviewer; SharePoint's folder permission decides (D-105) |
| 6 | Admin → Dataverse | Power Apps portal → Tables → Permit cases | Nothing moves; it shows the rows | The admin |

Points that are easy to miss:
- **Power Automate doesn't keep the data.** It reads, passes on and writes. Each run's inputs and outputs stay in the run history for troubleshooting until they expire, which is one reason the view carries no applicant text.
- **The files never travel.** Only `Drafts/air_industrial/UC1-PT1-000013/…docx` as text. Opening it is the reviewer's own request to SharePoint, with the reviewer's own permissions.
- **SQL and Dataverse are two databases, on purpose.** SQL is the agent's working record and the ledger; Dataverse is the officers' case record. Only flows copy from one to the other (D-110), so each has exactly one writer.
- **Data flows back later (F4):** after an approval, the flow adds one ledger row in SQL pointing at the decision row in Dataverse (D-112).

## 6. Two environments: why not "Abhishek Kuber's Environment"?

The environment picker (top right in Power Automate and Power Apps) shows more than one environment:

| Environment | Type | What it is for us |
|---|---|---|
| **Abhishek Kuber's Environment** | **Developer**, with Dataverse, **unmanaged** | Created 2026-11-30 for Parts F and G (D-005). **Nothing is built in it.** Retired by D-068 |
| **permits-dev-trial** | **Trial** (standard), India, Dataverse, security group `grp-env-permits` | Where Parts F and G are built (D-068), since 2026-12-11 |
| The tenant's **default** environment (if listed) | Default; every tenant has one | Not used: every licensed user in the tenant can make things there, and no security group fences it |

Why we couldn't keep using the developer environment (R-12, checked on Microsoft Learn 2026-12-09 and 2026-12-11):
1. **Microsoft is retiring unmanaged developer environments.** Ours is unmanaged ("Managed: No"), so it is **suspended from 15 Dec 2026** and **deleted from 15 Jan 2027**. A suspended environment's flows don't run, and the demo is around 27 Dec.
2. **Making it "managed" isn't free.** Microsoft's fix is to turn on Managed Environments, after which every user needs a **premium licence** to run apps and flows. New developer environments are managed only, so starting a fresh one wouldn't help.
3. **A standard trial environment fits the dates:** 30 days plus one 30-day extension (about 9 Jan 2027, extendable to about 8 Feb 2027), past the demo. Creating it needs a per-user trial licence: the admin's Power Automate Premium trial, which the premium connectors need anyway ([[11 Approval and Dataverse]] §5).
4. **It also gives us what the developer one lacked:** an India region chosen at creation (D-030, D-039) and a **security group** that limits who can enter the environment (`grp-env-permits`).

> [!warning]
> **Check the picker before building anything.** A flow or table made in the wrong environment is invisible in the other one, and the solution `PermitsUC1` exists only in `permits-dev-trial`. If a table or connection seems to be "missing", the picker is the first thing to check.

- **The developer environment** can stay until Microsoft removes it. Nothing in it matters, and it costs nothing.
- **What an environment holds:** each environment is a separate box with its own Dataverse database, flows, connections and solutions. Nothing is shared between them unless you export a solution and import it into the other (F6).

## 7. Expressions in one paragraph

Fields take three kinds of value: a **literal** (typed text), **dynamic content** (⚡, an output of an earlier step) or an **expression** (*fx*, a formula in Logic Apps' expression language: `if`, `concat`, `length`, `first`, …). Inside a loop, `item()` is the current row. Choice columns take numbers, not labels. §8.2 explains each piece with our flow.

> [!tip]
> Name each step before referring to it (click its title). Expressions refer to steps by name, so renaming later breaks them.

## 8. Our first flow: `Case ready` (F2), step by step

**Job:** find runs ready for review, create or update the case row in Dataverse, and tell the department's reviewer **once**.

### 8.1 The shape

```mermaid
flowchart TD
  T["1. Recurrence<br/>every 5 min (only while On)"] --> G["2. Get rows (V2)<br/>SQL: work.v_review_queue<br/>out: list of case rows"]
  G --> L["3. Apply to each<br/>once per row = item()"]
  L --> R["4. Compose: Reviewer<br/>out: reviewer's email"]
  R --> F["5. Compose: Folder link<br/>out: link to Drafts/dept/case"]
  F --> Q["6. List rows<br/>Dataverse: Permit cases where tm_caseid = case<br/>out: 0 or 1 row"]
  Q --> C{"7. Condition<br/>0 rows found?"}
  C -- "True: new case" --> A["8. Add a new row<br/>Permit case"]
  A --> M1["9. Teams: Post message<br/>to Reviewer"]
  C -- "False: case known" --> C2{"10. Condition 2<br/>stored run ID ≠ this run ID?"}
  C2 -- "True: a re-run" --> U["11. Update a row<br/>same Permit case"]
  U --> M2["12. Teams: Post message<br/>to Reviewer"]
  C2 -- "False: same run" --> S["nothing<br/>(already announced)"]
```

- **Why "same run → nothing":** the flow reads the whole view every time; without this check the reviewer would get the same message every 5 minutes. A **re-run** of a case has a new run ID, so it is announced again.
- **It never writes to `work.*`:** "already announced" is known from Dataverse (D-110), so the agent's tables stay the agent's.

### 8.2 Where a field's value comes from: the lightning bolt vs **fx**

Click into any field and two icons appear:

| Icon | Name | What it inserts | Use it when |
|---|---|---|---|
| ⚡ | **Dynamic content** | A pick-list of **outputs of earlier steps** (e.g. `case_id` from Get rows (V2)). The designer writes the expression for you | You want a value exactly as an earlier step produced it |
| *fx* | **Expression** | A formula you type, in Logic Apps' expression language | You need logic: choose between values (`if`), join text (`concat`), count (`length`), take the first item (`first`) |

Both end up as an expression in the code view (`@...`); the lightning bolt is just a shortcut. Plain typed text (no icon) is a **literal**: it is used as written, e.g. Row count `1`.

The words used in the expressions:

| Expression piece | Means, here |
|---|---|
| `item()` | The **current row** of the innermost loop. In our loop: one row of the view, e.g. A1's |
| `items('Apply_to_each')` | The current row of the loop **named** `Apply to each`. Same as `item()` while there is one loop; safer if loops nest |
| `?['case_id']` | Take the field `case_id`; if it's missing, give null instead of failing |
| `outputs('List_rows')` | Everything the step named *List rows* returned (spaces become `_`) |
| `?['body/value']` | Inside that, the list of rows found |

### 8.3 Each step

Values are for **A1** (`UC1-PT1-000013`) as the example. ⚡ = picked with the lightning bolt, *fx* = typed expression.

**1. Recurrence** (trigger, built in)
- **Does:** starts a run every 5 minutes, while the flow is **On**.
- **Fields:** Interval `5`, Frequency `Minute` (literals).
- **Out:** just the start time. Nothing else is passed on.

**2. Get rows (V2)** (SQL Server connector, premium)
- **Does:** runs `SELECT * FROM work.v_review_queue` as the admin (Entra sign-in, D-109).
- **Fields:** Server name, Database name (literals: our server and `sqldb-permits-dev`); Table name `[work].[v_review_queue]` (a **view** typed as a custom value; the list only offers tables).
- **Out:** `value` = a list with one item per case ready for review. Each item has the view's columns: `case_id`, `run_id`, `permit_type`, `department`, `status`, `recommendation`, `risk_tier`, `route_to_role`, `work_queue_reason`, `pack_path`, `letter_path`, `letter_type`, …
- **A1's item:** `case_id = UC1-PT1-000013`, `status = awaiting_review`, `department = air_industrial`, `pack_path = Drafts/air_industrial/UC1-PT1-000013/decision_pack_…docx`.

**3. Apply to each** (control: loop)
- **Does:** runs steps 4–12 once per item of the list.
- **Field:** "Select an output" = ⚡ **value** from Get rows (V2) (code: `@outputs('Get_rows_(V2)')?['body/value']`).
- **Inside the loop:** `item()` is the current case's row.

**4. Compose `Reviewer`** (built in; holds one value)
- **Does:** picks who to tell, by department.
- **Inputs (*fx*):** `if(equals(item()?['department'],'air_industrial'),'reviewer.air@…','reviewer.gw@…')`, meaning "if the department is air_industrial, use reviewer.air's address, else reviewer.gw's".
- **Out:** `reviewer.air@<domain>` for A1. Later steps use it as ⚡ **Outputs** of Reviewer.
- **Why a Compose:** computed once, used by two Teams steps; one place to change it.

**5. Compose `Folder link`**
- **Does:** builds a web link to the case's folder in `Drafts` (Word draft and PDF copy, Part E).
- **Inputs (*fx*):** `concat('https://<host>/sites/Permits/', substring(P, 0, lastIndexOf(P,'/')))` with `P = coalesce(item()?['pack_path'], item()?['letter_path'])`:
  - `coalesce` = the pack path, or the letter path if there is no pack (A2 has only an RFI letter);
  - `lastIndexOf(P,'/')` = where the file name starts; `substring(P, 0, that)` = the path without the file name, so the folder;
  - `concat` = glue the site address in front.
- **Out (A1):** `https://<host>/sites/Permits/Drafts/air_industrial/UC1-PT1-000013`.

**6. List rows** (Dataverse connector, premium)
- **Does:** asks Dataverse "do we already have a Permit case for this case ID?"
- **Fields:** Table name `Permit cases` (literal); Filter rows `tm_caseid eq '` + ⚡/*fx* `item()?['case_id']` + `'` (an OData filter: "Case ID equals UC1-PT1-000013"); Row count `1`.
- **Out:** `value` = 0 rows (first time) or 1 row (already announced), with Dataverse columns `tm_permitcaseid` (the row's own ID), `tm_runid`, …

**7. Condition** (control: if/else)
- **Does:** splits new cases from known ones.
- **Left (*fx*):** `length(outputs('List_rows')?['body/value'])` = how many rows List rows found. **Operator:** is equal to. **Right:** `0` (literal).
- **True** → steps 8–9. **False** → step 10.

**8. Add a new row** (Dataverse; True branch)
- **Does:** creates the Permit case.
- **Fields:** all ⚡ from **Get rows (V2)**, never from List rows (which found nothing here): Case ID ← `case_id`, Permit type ← `permit_type`, Department ← `department`, Run ID ← `run_id`, Recommendation ← `recommendation`, Risk tier ← `risk_tier`, Approver role ← `route_to_role`, Work-queue reason ← `work_queue_reason`, Decision pack path ← `pack_path`, Letter path ← `letter_path`, Letter type ← `letter_type`.
- **Status (*fx*, "Enter custom value"):** `if(equals(item()?['status'],'rfi_drafted'), 527140004, 527140000)`: *awaiting_information* for an RFI case, else *ready_for_review*. A choice is stored as a number (prefix 52714, [[11 Approval and Dataverse]] §6).
- **Out:** the new row, with its `tm_permitcaseid`.

**9. Post message in a chat or channel** (Teams connector, standard)
- **Does:** the Flow bot sends the reviewer a 1:1 chat message.
- **Fields:** Post as `Flow bot`, Post in `Chat with Flow bot` (literals); Recipient = ⚡ Outputs of **Reviewer**; Message = text with *fx* pieces: `item()?['case_id']`, `item()?['status']`, `item()?['risk_tier']`, `item()?['recommendation']`, and ⚡ Outputs of **Folder link**.
- **A1's message:** "Case UC1-PT1-000013 is ready for review. Status: awaiting_review, risk: low, recommendation: … Drafts (Word and PDF): https://…/UC1-PT1-000013".

**10. Condition 2** (False branch: the case is known)
- **Does:** checks whether this is a **new run** of a known case.
- **Left (*fx*):** `first(outputs('List_rows')?['body/value'])?['tm_runid']` = the run ID stored on the Dataverse row. **Operator:** is not equal to. **Right (*fx*):** `item()?['run_id']` = the run ID in the view now.
- **True** (a re-run) → steps 11–12. **False** (same run) → nothing.

**11. Update a row** (Dataverse)
- **Does:** points the existing Permit case at the new run and resets its status.
- **Row ID (*fx*):** `first(outputs('List_rows')?['body/value'])?['tm_permitcaseid']` = which Dataverse row to change. This is the **only** field from List rows.
- **Other fields:** as step 8, ⚡ from Get rows (V2); Case ID not needed (it doesn't change).

**12. Post message** (Teams): a copy of step 9, recipient again ⚡ Outputs of **Reviewer**.

### 8.4 How the first build went (2026-12-12)

1. **Saved with no errors, but no messages, and 0 rows in Dataverse.** The code view showed why: the designer had wrapped steps 8–9 in a second loop, `Apply_to_each_2`, over **List rows'** results. It does that automatically when you pick a field from a list-returning step. In the True branch List rows found nothing, so that loop ran **0 times**, silently.
   **Fix:** drag the two steps out into the True box and delete the extra loop.
2. **Nested loops change `item()`:** inside the extra loop, `item()` meant a List rows row, not the view's row. Using `items('Apply_to_each')` avoids that whatever the nesting.
3. **The copied Teams step pointed at the wrong output** (Recipient = Folder link). After copying a step, re-check every ⚡ field.
4. **Lesson:** "no errors" only means the flow is well formed. Check the **run history** (each step's inputs and outputs) and the result itself (rows in Dataverse, messages in Teams).

> [!tip]
> The **code view** (… → Peek code, or the flow's code view) shows each step as JSON: `foreach`, `expression`, `runAfter`. It's the quickest way to spot an unexpected loop or a field pointing at the wrong step.

> [!warning]
> **The flow is Off except during a test or demo (D-115).** A read every 5 minutes keeps the serverless Azure SQL database awake: about 43,200 vCore-seconds a day against the free offer's 100,000 a month. Left on for about 2 days, the database pauses until the 1st of the next month (R-17). Turn it on a few minutes before a session (the first read wakes the database and may fail once), and off after it. **Run** checks once without turning it on.

Not chosen (D-115): the agent calling the flow at the end of each run (an Entra-protected HTTP trigger). It avoids polling, but needs an agent change, a redeploy and an identity path no source confirms; it is the production design.

## 9. Planned flows (Part F, not built yet)

| Flow | Kind | Does | Why |
|---|---|---|---|
| `Review and approval` (F3) | Instant (inputs: case, run, proposed outcome, reason, feedback) | Saves officer feedback (`tm_reviewfeedback`); sends a Teams **approval** to the reviewer or section head by risk tier; escalates on timeout | FR-1.16, FR-1.17, D-111 |
| On approval (F4) | Part of the same flow | Writes `tm_reviewdecision`, emails the letter to `applicant.inbox`, copies pack and letter to `Archive`, adds one ledger row | FR-1.17 ("nothing external before approval"), FR-1.19, D-112 |

**Approvals** in one line: an action *Start and wait for an approval* posts a card in Teams and Outlook, **pauses the run** until someone answers (or the timeout passes), and returns who answered, when, and their comment. That answer is the human decision the brief's hard rule requires (§3.2 "Human control: 0 decisions without officer approval").

## 10. Status

| Piece | Status |
|---|---|
| Premium trial licence (admin), environment `permits-dev-trial`, solution `PermitsUC1` | Done (F0) |
| View `work.v_review_queue` in Azure SQL; firewall | Done (F2, 2026-12-12) |
| `Case ready` flow | Built and run 2026-12-12: 3 Permit case rows (A1, A5 `ready_for_review`; A2 `awaiting_information`), 3 Teams messages, links open; a second run added nothing |
| `Review and approval`, on-approval steps | Planned (F3, F4) |
| Solution export to the repo | Planned (F6) |

## 11. Common confusions

- **Is a flow an agent?** No. A flow follows fixed steps you drew; it makes no judgements. The agent judges and drafts; the flow moves the result and waits for a human.
- **Whose permissions does the flow use?** Its connections', which are the admin's sign-ins in the demo (D-109).
- **Why not let the agent write Dataverse itself?** One writer to Dataverse keeps the record simple and gives the agent no Dataverse access (D-110, D-017).
- **If the flow is off, are cases lost?** No. The view keeps showing a ready run for 14 days; the next run of the flow picks it up.
- **Why does Dataverse show 527140000 instead of "ready_for_review"?** A choice is stored as a number; the label is for display. Custom values start with the publisher's prefix 52714.
- **Is Power Automate the same as Logic Apps?** Same engine and expression language. Power Automate is the Microsoft 365 / Power Platform product (per-user licences, solutions); Logic Apps is the Azure resource (pay per run, Bicep).
- **Is Power Apps where the data lives?** No. Dataverse holds it; the Power Apps portal is a window onto the tables. We have built no app.
- **Why not just keep using "Abhishek Kuber's Environment"?** It's an unmanaged developer environment: suspended from 15 Dec 2026 and deleted from 15 Jan 2027 (R-12). The trial environment outlives the demo (D-068).
