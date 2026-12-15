---
tags: [projects/tm-assessment, learning, power-platform, power-automate]
aliases: [Power Automate, Flows, Cloud flows]
created: 2026-12-12
updated: 2026-12-15
---

# Power Automate

> **TL;DR:** Power Automate runs **flows**: a trigger, then steps that call ready-made **connectors** (SQL Server, Dataverse, Teams, Outlook, SharePoint, Approvals). In UC1 three flows do everything that happens _after_ the agent: `Case ready` tells reviewers a case is ready, `Send to approval` passes the officer's review from the copilot, and `Review and approval` runs the approval and, only after a human approves, sends the letter and archives the pack (brief §3.5 step 9, FR-1.17). The running order of all of them is in §1.3.

Prerequisites: [[11 Approval and Dataverse]] §2 (environment, Dataverse, solution), [[02 Identity and Access]] (Entra sign-in), [[09 Agents]] (what the agent leaves behind).

## 1. How data travels: agent → SQL → Power Automate → Dataverse → Power Apps and Teams

### 1.1 Two separate worlds: Azure (the agent) and the Power Platform (the flows)

The agent and the flows don't live in the same place, and they never call each other.

|                 | **Azure** (the agent's world)                                                                                                                      | **Power Platform** (the flows' world)                                                 |
| --------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Container       | Subscription → resource group `rg-permits-dev` (South India)                                                                                       | Environment `permits-dev-trial` (India)                                               |
| What runs there | Foundry `aif-permits-dev-…`, project `proj-permits-dev`, hosted agent `uc1-agent`; Function Apps `func-tools`, `func-intake`; Azure SQL; AI Search | Flows (`Case ready`, `Send to approval`, `Review and approval`); Dataverse; Copilot Studio agent `Permits officer copilot` (Part G) |

**What joins the two worlds: three things, none of them a direct call.**

| Joint                                                     | How                                                                                                                                                                                                                        | Direction                 | Status               |
| --------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- | -------------------- |
| 1. **The same Entra tenant** (note 02)                    | Both worlds trust the same sign-in directory: the same people (reviewer.air), groups (`grp-dept-air`) and identities. The flow's SQL connection is an Entra sign-in; SQL accepts it because it trusts the same tenant      | (identity, not data)      | Built                |
| 2. **Azure SQL** as the meeting point                     | The agent writes its run into `work.*`; the flow reads `work.v_review_queue` through the SQL Server connector. The view's columns are the **contract** between them: as long as they stay the same, either side can change | Agent → SQL ← flow        | Built (F2)           |
| 3. **SharePoint** (Microsoft 365, a third world both use) | The agent, through the tool `func-tools`, saves drafts into `Drafts/…`; the flow sends the reviewer a link; later (F4) the flow copies the approved files to `Archive/…`                                                   | Agent → SharePoint ← flow | Built; Archive in F4 |

How the flow reaches Azure SQL over the network:

- The SQL Server connector runs on **Microsoft's connector servers**, which are inside Azure, not in our resource group.
- They connect to the database's public address `sql-permits-dev-….database.windows.net` over TLS. The SQL firewall lets them in through the rule `AllowAzureServices`, and SQL checks the admin's Entra token.
- Nothing is opened on the agent's side. The agent doesn't know the flow exists.

Why no direct link (D-109, D-115):

- The agent keeps **no** Dataverse permission and no flow address or secret. If the Power Platform side broke, the agent would still finish runs, and the flow would pick them up when it's next on.
- The price is a delay (up to 5 minutes while the flow is on) and the on/off toggle. A push from the agent to the flow is the production design (D-115, not chosen for the demo).

Later links, for orientation:

- **F4:** the flow adds one ledger row in Azure SQL after an approval. This is the second time data goes from the Power Platform into Azure (the first is `Case ready` reading the view). Since G5 the flow can also add an `access_denied` row (§4.3, step 4a).
- **Part G:** Copilot Studio (in the Power Platform environment) calls the agent's **tools** in `func-tools`, over HTTPS with the officer's sign-in. It doesn't call the Foundry agent itself ([[12 Copilot Studio]] §4).

### 1.3 Running order, end to end (after Part G)

One case (A1, `UC1-PT1-000013`), from the applicant to the letter. Each line says **who acts** and **what starts it**.

```text
 1  func-intake (Azure)         applicant submits a pack           → case UC1-PT1-000013 in Azure SQL
 2  uc1-agent (Foundry)         started for the case               → findings, risk, recommendation in work.*;
                                                                      pack and letter drafts in SharePoint Drafts/;
                                                                      ledger rows; run status awaiting_review
 3  Case ready (flow 1)         clock: every 5 min, while On       → reads work.v_review_queue; Dataverse case row
                                                                      ready_for_review; Teams message to reviewer.air
 4  Copilot (Copilot Studio)    reviewer.air asks questions        → get_case_summary, get_finding_evidence on
                                                                      func-tools, in reviewer.air's name; ledger rows
 5  Copilot topic               "review and submit", then Yes      → submit_review on func-tools: checks the review,
     "Review and submit"                                              ledger row review_submitted, returns the officer
                                                                      (from the token) and the feedback as JSON
 6  Send to approval (flow 3)   the topic calls it                 → Run a Child Flow: Review and approval
 7  Review and approval         started by flow 3                  → checks the run, the officer's department;
     (flow 2), first part                                             saves feedback; finds the approver;
                                                                      status under_approval; REPLIES "submitted"
 8  back up the chain           the reply                          → flow 3 answers the topic → the officer reads
                                                                      "Submitted. Approval sent to reviewer.air@…"
 9  Review and approval,        keeps running after its reply      → approval card in Teams; waits (10 min, then
     second part                                                      escalation to head.air)
10  Approver                    clicks Approve in Teams            → letter finished, archived, emailed to
                                                                      applicant.inbox; decision row; status decided;
                                                                      ledger row decision_recorded
```

- **Two time scales.** Steps 5 to 8 take seconds: the officer is waiting in the chat. Steps 9 and 10 take minutes in the demo and days in real use, and nobody is waiting.
- **Two kinds of start.** Flow 1 starts itself on a clock. Flows 2 and 3 never start themselves: someone calls them.

**Why it's built this way:**

| Choice | Why |
|---|---|
| The agent never calls a flow; they meet in Azure SQL (steps 2 → 3) | The agent holds no Dataverse permission and no flow address or secret. Either side can break or change without the other (D-109) |
| `Case ready` runs on a clock, and is Off outside sessions | Simple and safe for a demo; while On it keeps the serverless database awake (D-115, R-17) |
| The copilot calls our tools, not the database or Dataverse (steps 4, 5) | Same contracts, tests and ledger as the agents' tools; every call is made in the officer's own name and logged (D-121, D-124) |
| Submitting is two steps: a tool, then a flow (steps 5, 6) | The tool can check the review and prove who the officer is from their token; only a flow can start a Teams approval (D-125) |
| A small wrapper flow (flow 3) in front of flow 2 | Copilot Studio can only call a flow whose trigger is *When an agent calls the flow*. Flow 2 keeps its manual trigger, so it can still be tested by hand with **Test → Manually** |
| Flow 3 is a Power Automate flow, not one made in Copilot Studio | A flow billed to Copilot Studio can't call a Power Automate child flow (BF-G22) |
| Flow 2 replies before it waits (step 7) | Copilot Studio waits at most 100 seconds for a flow; an approval can take days (D-117) |
| Flow 2 checks the officer's department again | The tool already refuses another department, but the flow could be called without the copilot. The second check stops that (D-125, §3.11 Access) |
| Only flows write Dataverse; only a person approves | One writer keeps the record simple (D-110, D-017); nothing reaches the applicant before a human approves (FR-1.17)

### 1.2 One case hop by hop

**Flow 1, `Case ready`**: A1 announced (what actually moved on 2026-12-12):

| #   | From → to                  | Carried by                                            | What moves                                                                                              | Signed in as                                                 |
| --- | -------------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| 1   | Agent → Azure SQL          | the agent's SQL client (Part D)                       | The run, its outcome, the draft paths                                                                   | The agent's own identity                                     |
| 2   | Azure SQL → Power Automate | SQL Server connector, _Get rows (V2)_                 | One row per case from `work.v_review_queue`: IDs, codes, paths; **no** applicant names or document text | The admin (the flow's SQL connection, D-109)                 |
| 3   | Power Automate → Dataverse | Dataverse connector, _List rows_ then _Add a new row_ | The same fields, now as a `tm_permitcase` row                                                           | The admin (the Dataverse connection)                         |
| 4   | Power Automate → Teams     | Teams connector, _Post message_                       | A sentence with the case ID, status, risk and a folder link                                             | Flow bot, on the admin's connection                          |
| 5   | Reviewer → SharePoint      | their browser, following the link                     | The Word file and PDF                                                                                   | The reviewer; SharePoint's folder permission decides (D-105) |
| 6   | Admin → Dataverse          | Power Apps portal → Tables → Permit cases             | Nothing moves; it shows the rows                                                                        | The admin                                                    |

**Flow 2, `Review and approval`**: A1 reviewed and approved (what actually moved in Test 1, 2026-12-13: card sent 08:13, reviewer.air approved 08:15):

| #    | From → to                                        | Carried by                                             | What moves                                                                                                                                                                                         | Signed in as                                                                 |
| ---- | ------------------------------------------------ | ------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| 7    | Officer (in Test 1 by hand; since G5 the copilot, through `Send to approval`) → flow | The trigger _Manually trigger a flow_                  | The six inputs: case ID, run ID, proposed outcome, reason, officer, feedback JSON                                                                                                                  | Today the admin (Test button); in Part G the copilot's wrapper flow          |
| 8    | Dataverse → flow                                 | Dataverse connector, _List rows_                       | A1's Permit case row (run ID, status, department, approver role, draft paths)                                                                                                                      | The admin                                                                    |
| 9    | Flow → Dataverse                                 | _Add a new row_ (×2), _Update a row_                   | 2 `tm_reviewfeedback` rows linked to the case; status `under_approval`                                                                                                                             | The admin                                                                    |
| 10   | Entra ID → flow                                  | Microsoft Entra ID connector, _Get group members_ (×3) | Members of the department, reviewer and section-head groups: IDs, names, UPNs. **Read only, nothing stored** outside the run history                                                               | The admin                                                                    |
| 11   | Flow → caller                                    | _Respond to a PowerApp or flow_                        | `result = submitted`, `message = Submitted. Approval sent to reviewer.air@…`                                                                                                                       | (a reply, no sign-in)                                                        |
| 12   | Flow → Approvals → Teams                         | Approvals connector, _Start and wait for an approval_  | An approval card for reviewer.air: title, the officer's proposal and reason, risk tier, the Drafts link. Approvals keeps its own record of the request in Dataverse (Microsoft's Approvals tables) | The admin creates it; **only reviewer.air can answer it**                    |
| 13   | Approver → Approvals → flow                      | reviewer.air clicks **Approve** in Teams               | Outcome, comment, who, when; the paused run continues                                                                                                                                              | **reviewer.air** (their own Teams sign-in; this is the human decision, §3.2) |
| 14   | Flow → Teams                                     | Teams connector, _Post message_                        | "UC1-PT1-000013 approved by reviewer.air@…. Comment: …" to the officer                                                                                                                             | Flow bot, on the admin's connection                                          |
| 15 | SharePoint → flow → Word Online | SharePoint _Get file content using path_, _Create file_; Word Online _Populate a Microsoft Word template_ | The agent's Word letter, copied to `Drafts/_work/letter.docx`, filled (Notice, Signature); the pack PDF read from `Drafts` | The admin |
| 16 | Flow → SharePoint → Word Online | _Create file_ (×3), _Convert Word Document to PDF_ | The finished letter (Word and PDF) and the pack PDF to `Archive/air_industrial/UC1-PT1-000013/` | The admin |
| 17 | Flow → Outlook → applicant | Office 365 Outlook, _Send an email (V2)_ | The letter PDF to `applicant.inbox`, **the only hop that leaves the Authority** | The admin's mailbox (D-111) |
| 18 | Flow → Dataverse | _Add a new row_, _Update a row_ | A `tm_reviewdecision` row (who, outcome, when, comment, links); case status `decided` | The admin |
| 19 | Flow → Azure SQL | SQL Server, _Execute stored procedure (V2)_ | Case, run, approver, outcome, comment, decision row ID → one ledger row holding the comment's fingerprint, not its text | The admin (D-109); the role meant for a flow's own account, `workflow_rw`, may run only this procedure (D-118) |

Hops 15 to 19 run only after an approval with, for high risk, a reason; then hop 14 tells the officer. Hops 17–19 confirmed for A1 on 2026-12-14 (decision row, ledger row 531 with matching comment hash); hops 15–16 changed the same day to finish the letter (D-120) and passed the retest.

**On a return** (Reject, or a high-risk approval without a reason), hops 15–18 don't happen: the case goes back to `returned`, the officer is told, and hop 19 still runs with outcome `return` and no decision row, so the ledger records the human decision either way.

If nobody answers in 10 minutes, hop 12 repeats for head.air (escalation); if head.air is silent too, the flow writes `escalation_overdue` and messages the admin instead of hops 13–14.

Points that are easy to miss:

- **Power Automate doesn't keep the data.** It reads, passes on and writes. Each run's inputs and outputs stay in the run history for troubleshooting until they expire, which is one reason the view carries no applicant text.
- **Before approval, the files never travel.** Flow 1 and the review only pass the path `Drafts/air_industrial/UC1-PT1-000013/…docx` as text; opening it is the reviewer's own request to SharePoint, with their own permissions. **After approval** (hops 15–17) the flow does move file contents: it reads the letter, fills it, archives it and attaches the PDF to the email.
- **SQL and Dataverse are two databases, on purpose.** SQL is the agent's working record and the ledger; Dataverse is the officers' case record. Only flows copy from one to the other (D-110), so each has exactly one writer.
- **Only hop 13 is a human decision.** Every other hop runs on the admin's connections; the approval card is answered with the approver's own sign-in, so the record shows who decided and when (D-112).
- **Data flows back (hop 19):** after an approval or a return, the flow adds one ledger row in SQL; for an approval it points at the decision row in Dataverse (D-112, D-118).

## 2. Building blocks: a refresher before the flows

Every flow is a **trigger** followed by **actions**. Each action takes something from an earlier step, does one job, and hands an output to later steps. This section explains each block we use once; §3 and §4 then use them.

### 2.1 Triggers: what starts a run

| Trigger                                    | Starts a run when…                                                                                                                                  | Our flow              | On/off matters?                                                                                                       |
| ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------- | --------------------------------------------------------------------------------------------------------------------- |
| **Recurrence** (scheduled flow)            | The clock says so: every 5 minutes                                                                                                                  | `Case ready`          | **Yes**: while On, it runs 288 times a day by itself, so it stays Off except during sessions (D-115)                  |
| **Manually trigger a flow** (instant flow) | Someone or something **starts it**, handing over its inputs: a person pressing **Test**/**Run**, or another flow calling it with _Run a Child Flow_ | `Review and approval` | **No**: it never runs by itself, so leaving it On costs nothing. Off means it **can't** be started (not even by Test) |
| **When an agent calls the flow** (Copilot Studio) | A Copilot Studio agent calls it from a topic, handing over its inputs; it answers with **Respond to the agent** | `Send to approval` | **No**, as above. It must be On to be offered as a tool in Copilot Studio |

> [!example]
> `Case ready` is like an alarm clock: it goes off every 5 minutes whether or not there is work. `Review and approval` is like a doorbell: nothing happens until someone presses it, and whoever presses it hands over a note (the six inputs). `Send to approval` is the copilot's finger on that doorbell.

### 2.2 How a value gets into a field

Click into any field and two icons appear:

| Way                 | Icon | What it is                                                                             | Example from our flows                                            |
| ------------------- | ---- | -------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| **Literal**         | none | Text typed as is                                                                       | Row count `1`; Status `527140001`                                 |
| **Dynamic content** | ⚡   | A pick-list of **outputs of earlier steps**; the designer writes the reference for you | Recipient = ⚡ Outputs of `Reviewer`                              |
| **Expression**      | _fx_ | A formula in Logic Apps' expression language                                           | `if(equals(item()?['status'],'rfi_drafted'),527140004,527140000)` |

All three end up as JSON in the step's **Code view**. The pieces that appear in our expressions:

| Piece                                                                    | Means                                                                        |
| ------------------------------------------------------------------------ | ---------------------------------------------------------------------------- |
| `item()`                                                                 | The current item of the innermost loop                                       |
| `items('Apply_to_each')`                                                 | The current item of the loop **named** `Apply to each` (safer if loops nest) |
| `outputs('Case')`                                                        | What the step named `Case` produced (spaces in names become `_`)             |
| `body('Dept_members')`                                                   | The body of that step's result (for connector steps, the data part)          |
| `?['tm_runid']`                                                          | Take this field; if missing, give null instead of failing                    |
| `?['body/value']`                                                        | The list of rows inside a Dataverse or SQL result                            |
| `first(list)`, `length(list)`, `empty(x)`, `contains(list, x)`           | First item; how many; is it empty; is x in the list                          |
| `if(test, a, b)`, `equals(a, b)`, `or(…)`, `coalesce(a, b)`, `concat(…)` | Choose; compare; either; first non-empty; glue text                          |
| `utcNow()`, `variables('escalated')`, `triggerBody()`                    | Current time; a variable's value; the trigger's inputs                       |

> [!tip]
> Rename a step **before** an expression refers to it. Expressions use the name, so renaming later breaks them.

### 2.3 The actions, each as "in → does → out"

| Action (connector)                                     | Takes in (usually from the step before)                  | Does                                                                                                           | Hands out                                                       |
| ------------------------------------------------------ | -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| **Compose** (Data Operation)                           | Any value or expression                                  | Works out **one value** and holds it under a name; changes nothing anywhere                                    | That value, as ⚡ **Outputs** of the step                       |
| **Initialize variable** / **Set variable** (Variables) | A name, a type, a start value / a new value              | Creates a value that later steps can **change** (Compose can't be changed). Must be created at the top level   | The variable, read with `variables('name')`                     |
| **Get rows (V2)** (SQL Server)                         | Server, database, table or view                          | Reads rows from Azure SQL, signed in as the connection's account                                               | `value` = list of rows                                          |
| **List rows** (Dataverse)                              | Table, optional filter and row count                     | Reads rows from a Dataverse table                                                                              | `value` = list of rows (each with its own row ID)               |
| **Add a new row** (Dataverse)                          | Table, column values                                     | Creates one row                                                                                                | The new row, including its row ID                               |
| **Update a row** (Dataverse)                           | Table, **Row ID**, the columns to change                 | Changes one existing row; columns left empty stay as they are                                                  | The updated row                                                 |
| **Condition** (Control)                                | One or more comparisons, joined by AND/OR                | Picks the **True** or **False** box; the main line continues below both                                        | Nothing; it only steers                                         |
| **Apply to each** (Control)                            | A list                                                   | Runs the steps inside it **once per item**; inside, `item()` is the current one                                | Nothing of its own                                              |
| **Parse JSON** (Data Operation)                        | JSON text plus a **schema** (a description of its shape) | Turns text into structured data whose fields later steps can pick                                              | The parsed data (`Body`)                                        |
| **Select** (Data Operation)                            | A list, and what to keep from each item                  | Reshapes every item: here, keeps only the `id`                                                                 | A new list (e.g. a list of IDs)                                 |
| **Filter array** (Data Operation)                      | A list and a test                                        | Keeps the items that pass the test                                                                             | The shorter list                                                |
| **Get group members** (Microsoft Entra ID)             | A group's **object ID**                                  | Reads the members of an Entra group, as the connection's account                                               | `value` = list of people (`id`, `userPrincipalName`, `mail`, …) |
| **Scope** (Control)                                    | Steps placed inside it                                   | Groups steps so they can share one **Run after** rule                                                          | Its status: succeeded, failed, timed out, skipped               |
| **Respond to a PowerApp or flow**                      | Named outputs (here `result`, `message`)                 | Sends the reply to whoever started the flow; **the run continues** after it                                    | The reply to the caller                                         |
| **Terminate** (Control)                                | A status (Succeeded, Failed, Cancelled)                  | Ends the run at once                                                                                           | Nothing                                                         |
| **Start and wait for an approval** (Approvals)         | Type, title, who, details, link, timeout                 | Posts an approval card in Teams and Outlook and **pauses the run** until someone answers or the timeout passes | `outcome` (Approve/Reject) and `responses` (who, when, comment) |
| **Post message in a chat or channel** (Teams)          | Who, where, text                                         | The Flow bot sends a chat message                                                                              | The message ID                                                  |
| **Get file content using path** (SharePoint)           | Site, file path (`/Library/folder/file`)                 | Reads one file from SharePoint                                                                                 | ⚡ **File Content**: the file's bytes                            |
| **Create file** (SharePoint)                           | Site, folder path, file name, file content               | Writes a new file; creates missing folders on the way                                                          | The new file's `Id`, `Name`, `Path`                             |
| **Send an email (V2)** (Office 365 Outlook)            | To, subject, body, optional attachments (name + bytes)   | Sends an email from the connection's mailbox                                                                   | Nothing useful; success or failure                              |
| **Populate a Microsoft Word template** (Word Online (Business), premium) | A Word file picked at design time; a value per content control | Fills the file's named content controls; the file itself is not changed | ⚡ **Microsoft Word document**: the filled copy's bytes |
| **Convert Word Document to PDF** (Word Online (Business), premium) | A Word file in SharePoint or OneDrive | Makes a PDF of it | ⚡ **PDF document**: the PDF's bytes |
| **Delay** (Schedule)                                   | A count and a unit                                       | Pauses the run                                                                                                 | Nothing                                                         |
| **Execute stored procedure (V2)** (SQL Server)         | Server, database, procedure, its parameters              | Runs a stored procedure in Azure SQL, signed in as the connection's account                                    | What the procedure returns (here `step_seq`)                    |

> [!example]
> **One action in its place** (`Review and approval`, A1): the step before, `Case`, hands out A1's Permit case row → **Compose `Dept group`** reads its `tm_department` (`air_industrial`) and picks the ID of `grp-dept-air` → its output (`2938eb70-…`) goes to **Get group members `Dept members`** as the Group Id.

### 2.4 How a step picks _which_ row (Row ID)

**Update a row** must be told exactly which row to change. Dataverse rows have their own ID (a GUID, e.g. `3f2a…`), separate from our case ID.

- **How we get it:** first **List rows** with a filter on the case ID (`tm_caseid eq 'UC1-PT1-000013'`). It returns the matching row, **including its row ID** in the column `tm_permitcaseid`. Then Row ID = `first(outputs('List_rows')?['body/value'])?['tm_permitcaseid']` ("the row ID of the first row found"), or, in `Review and approval`, `outputs('Case')?['tm_permitcaseid']`, because `Case` already holds that first row.
- **Why not the case ID directly?** The Row ID field expects Dataverse's own ID. The case ID is our **alternate key** (unique, used to search), not the row ID.
- **A lookup** (a link from one row to another, e.g. a feedback row's _Case_) uses the same row ID, written as `tm_permitcases(<row ID>)`: table name plus row ID.

### 2.5 Run after: when a step runs

Every step has **Settings → Run after**: it runs only if the step before it ended in one of the ticked states.

| State                           | Means                                                                             |
| ------------------------------- | --------------------------------------------------------------------------------- |
| **Is successful** (the default) | The step before worked                                                            |
| **Has timed out**               | The step before waited longer than its timeout (e.g. an approval nobody answered) |
| **Has failed**                  | The step before went wrong (for a Scope: something inside it failed or timed out) |
| **Is skipped**                  | The step before didn't run at all, because _its_ Run after didn't match           |

A step whose Run after doesn't match is **skipped**, and a skip passes down the line. That is how `Review and approval` builds a "plan B" path without any Condition (§4.4).

## 3. Flow 1: `Case ready` (F2), step by step

**In short:** the agents have finished their work on a case and stopped at the point where a person must look: a pack is ready, a request for information is drafted, or the case needs an officer. This flow finds those cases in Azure SQL, writes or updates one row per case in Dataverse, and sends the department's reviewer one Teams message: "this case is ready for your review". It is mostly data entry plus a doorbell. It decides nothing and changes nothing in Azure.

**Job:** find runs ready for review, create or update the case row in Dataverse, and tell the department's reviewer **once**.

### 3.1 The shape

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

### 3.2 Each step

Values are for **A1** (`UC1-PT1-000013`) as the example. ⚡ = picked with the lightning bolt, _fx_ = typed expression.

**1. Recurrence** (the trigger: an alarm clock, §2.1)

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
- **Inputs (_fx_):** `if(equals(item()?['department'],'air_industrial'),'reviewer.air@…','reviewer.gw@…')`, meaning "if the department is air_industrial, use reviewer.air's address, else reviewer.gw's".
- **Out:** `reviewer.air@<domain>` for A1. Later steps use it as ⚡ **Outputs** of Reviewer.
- **Why a Compose:** computed once, used by two Teams steps; one place to change it.

**5. Compose `Folder link`**

- **Does:** builds a web link to the case's folder in `Drafts` (Word draft and PDF copy, Part E).
- **Inputs (_fx_):** `concat('https://<host>/sites/Permits/', substring(P, 0, lastIndexOf(P,'/')))` with `P = coalesce(item()?['pack_path'], item()?['letter_path'])`:
  - `coalesce` = the pack path, or the letter path if there is no pack (A2 has only an RFI letter);
  - `lastIndexOf(P,'/')` = where the file name starts; `substring(P, 0, that)` = the path without the file name, so the folder;
  - `concat` = glue the site address in front.
- **Out (A1):** `https://<host>/sites/Permits/Drafts/air_industrial/UC1-PT1-000013`.

**6. List rows** (Dataverse connector, premium)

- **Does:** asks Dataverse "do we already have a Permit case for this case ID?"
- **Fields:** Table name `Permit cases` (literal); Filter rows `tm_caseid eq '` + ⚡/_fx_ `item()?['case_id']` + `'` (an OData filter: "Case ID equals UC1-PT1-000013"); Row count `1`.
- **Out:** `value` = 0 rows (first time) or 1 row (already announced), with Dataverse columns `tm_permitcaseid` (the row's own ID), `tm_runid`, …

**7. Condition** (control: if/else)

- **Does:** splits new cases from known ones.
- **Left (_fx_):** `length(outputs('List_rows')?['body/value'])` = how many rows List rows found. **Operator:** is equal to. **Right:** `0` (literal).
- **True** → steps 8–9. **False** → step 10.

**8. Add a new row** (Dataverse; True branch)

- **Does:** creates the Permit case.
- **Fields:** all ⚡ from **Get rows (V2)**, never from List rows (which found nothing here): Case ID ← `case_id`, Permit type ← `permit_type`, Department ← `department`, Run ID ← `run_id`, Recommendation ← `recommendation`, Risk tier ← `risk_tier`, Approver role ← `route_to_role`, Work-queue reason ← `work_queue_reason`, Decision pack path ← `pack_path`, Letter path ← `letter_path`, Letter type ← `letter_type`.
- **Status (_fx_, "Enter custom value"):** `if(equals(item()?['status'],'rfi_drafted'), 527140004, 527140000)`: _awaiting_information_ for an RFI case, else _ready_for_review_. A choice is stored as a number (prefix 52714, [[11 Approval and Dataverse]] §6).
- **Out:** the new row, with its `tm_permitcaseid`.

**9. Post message in a chat or channel** (Teams connector, standard)

- **Does:** the Flow bot sends the reviewer a 1:1 chat message.
- **Fields:** Post as `Flow bot`, Post in `Chat with Flow bot` (literals); Recipient = ⚡ Outputs of **Reviewer**; Message = text with _fx_ pieces: `item()?['case_id']`, `item()?['status']`, `item()?['risk_tier']`, `item()?['recommendation']`, and ⚡ Outputs of **Folder link**.
- **A1's message:** "Case UC1-PT1-000013 is ready for review. Status: awaiting_review, risk: low, recommendation: … Drafts (Word and PDF): https://…/UC1-PT1-000013".

**10. Condition 2** (False branch: the case is known)

- **Does:** checks whether this is a **new run** of a known case.
- **Left (_fx_):** `first(outputs('List_rows')?['body/value'])?['tm_runid']` = the run ID stored on the Dataverse row. **Operator:** is not equal to. **Right (_fx_):** `item()?['run_id']` = the run ID in the view now.
- **True** (a re-run) → steps 11–12. **False** (same run) → nothing.

**11. Update a row** (Dataverse)

- **Does:** points the existing Permit case at the new run and resets its status.
- **Row ID (_fx_):** `first(outputs('List_rows')?['body/value'])?['tm_permitcaseid']` = which Dataverse row to change. This is the **only** field from List rows.
- **Other fields:** as step 8, ⚡ from Get rows (V2); Case ID not needed (it doesn't change).

**12. Post message** (Teams): a copy of step 9, recipient again ⚡ Outputs of **Reviewer**.

### 3.3 How the first build went (2026-12-12)

1. **Saved with no errors, but no messages, and 0 rows in Dataverse.** The code view showed why: the designer had wrapped steps 8–9 in a second loop, `Apply_to_each_2`, over **List rows'** results. It does that automatically when you pick a field from a list-returning step. In the True branch List rows found nothing, so that loop ran **0 times**, silently.
   **Fix:** drag the two steps out into the True box and delete the extra loop.
2. **Nested loops change `item()`:** inside the extra loop, `item()` meant a List rows row, not the view's row. Using `items('Apply_to_each')` avoids that whatever the nesting.
3. **The copied Teams step pointed at the wrong output** (Recipient = Folder link). After copying a step, re-check every ⚡ field.
4. **Lesson:** "no errors" only means the flow is well formed. Check the **run history** (each step's inputs and outputs) and the result itself (rows in Dataverse, messages in Teams).

> [!tip]
> The **code view** (… → Peek code, or the flow's code view) shows each step as JSON: `foreach`, `expression`, `runAfter`. It's the quickest way to spot an unexpected loop or a field pointing at the wrong step.

> [!warning]
> **The flow is Off except during a test or demo (D-115).** A read every 5 minutes keeps the serverless Azure SQL database awake: about 43,200 vCore-seconds a day against the free offer's 100,000 a month. Left on for about 2 days, the database pauses until the 1st of the next month (R-17). Turn it on a few minutes before a session (the first read wakes the database and may fail once), and off after it. **Run** checks once without turning it on. **Where:** make.powerautomate.com (environment `permits-dev-trial`) → Solutions → PermitsUC1 → Cloud flows → tick `Case ready` → **Turn on** / **Turn off** in the top bar (or open the flow → Turn off). Off keeps the flow, its connections and history; only the clock stops.

Not chosen (D-115): the agent calling the flow at the end of each run (an Entra-protected HTTP trigger). It avoids polling, but needs an agent change, a redeploy and an identity path no source confirms; it is the production design.

## 4. Flow 2: `Review and approval` (F3, F4), step by step

**In short:** an officer has reviewed a case and pressed submit. This flow checks the case really is waiting for review, saves the officer's comments on each finding, finds the right approver from the Entra groups, and sends them an Approve/Reject card in Teams. If nobody answers, it reminds the department head; if still nobody answers, it tells the admin. On Approve it sends the letter to the applicant, archives the files, and records the decision (F4). On Reject the case goes back to the officer and the applicant hears nothing.

**Between the two flows: what the officer does** (Part G, built 2026-12-15; FR-1.15, FR-1.16; the topic node by node is in [[12b The Review Flow]]):

```
Flow 1 ── Teams message: "UC1-PT1-000013 is ready for review" + folder link
   │
   ▼  the officer (reviewer.air)
1  Opens the copilot in Teams: "summarise UC1-PT1-000013"
   → the case in a few lines: activity, risk tier and why, recommendation, open questions.
2  Asks why: "why is waste_storage not met?"
   → the finding, the rule clause it rests on, and the evidence in the application (each with a link).
3  Reads the decision pack only where needed. The pack is the summary: a findings table where every
   finding links to its rule and evidence (FR-1.14), so nobody has to read the whole application.
4  Goes through the findings: accept, edit, or reject each one with a reason.
5  Chooses the proposed outcome (usually the agent's recommendation; the officer may change it) and writes a reason.
6  Submits → submit_review checks it → Send to approval (§5) calls Flow 2 with case, run,
   outcome, reason, officer, feedback.
   │
   ▼
Flow 2 ── approval card to the approver (the same reviewer for low and medium risk, the section head for high)
          → the approver opens the folder link, reads the pack and letter, and clicks Approve or Reject.
```

- **Without the copilot** (for tests), steps 1 to 6 can still be done by hand: read the pack from the folder link, and start Flow 2 with **Test → Manually**, typing the six inputs.
- **The agent never decides.** It drafts and recommends. The officer proposes, the approver approves, and only then does anything reach the applicant.

**Job:** take an officer's review of a case, save their comments on findings, send the decision to the right approver in Teams, escalate if nobody answers, and tell the officer the result. Nothing goes to the applicant here (FR-1.17); that comes after approval, in F4.

**Trigger: _Manually trigger a flow_, with six text inputs** (§2.1, D-117):

| Input              | A1 example                                                         | From                                                                                  |
| ------------------ | ------------------------------------------------------------------ | ------------------------------------------------------------------------------------- |
| `case_id`          | `UC1-PT1-000013`                                                   | The case under review                                                                 |
| `run_id`           | `3803B6DA-…`                                                       | The run the officer reviewed (stops approvals of an out-of-date run)                  |
| `proposed_outcome` | `approve`                                                          | The officer's proposal: approve, approve_with_conditions, refuse, request_information |
| `reason`           | `All requirements met; standard conditions apply.`                 | The officer's reason. **Optional** since G5: it is empty when the officer agrees with the recommendation (BF-G21) |
| `officer`          | `reviewer.air@…`                                                   | Who submitted; gets the result message                                                |
| `feedback`         | `[{"requirement":"waste_storage","action":"reject","reason":"…"}]` | Comments on individual findings, as JSON text (FR-1.16)                               |

**Who presses the doorbell:**

- **In use:** the copilot, through `Send to approval` (§5), which calls this one with _Run a Child Flow_.
- **For tests:** you, with **Test → Manually**, typing the inputs.

**Why it replies early:** Copilot Studio waits at most 100 seconds for a flow's reply, and an approval can take days. So this flow replies "submitted" within seconds and keeps running (D-117).

### 4.1 The shape

```mermaid
flowchart TD
  T["Trigger: Manually trigger a flow<br/>6 inputs"] --> V["Initialize variable: escalated = false"]
  V --> LR["List rows: Permit case for case_id"] --> CA["Compose Case: the first row"]
  CA --> OK{"Case is ready?<br/>current run AND waiting for review or returned"}
  OK -- no --> R1["Respond: refused"] --> X1["Terminate"]
  OK -- yes --> DG["Compose Dept group<br/>Get group members: Dept members"]
  DG --> OM{"Officer in dept?<br/>(G5 guard)"}
  OM -- no --> RL["Execute stored procedure:<br/>access_denied"] --> R0["Respond: refused"] --> X0["Terminate"]
  OM -- yes --> PJ["Parse JSON: feedback"] --> EF["Apply to each: Add a new row<br/>Review feedback"]
  EF --> GM["Get group members x2<br/>reviewers, section heads"]
  GM --> FA["Select + Filter array<br/>role group ∩ dept group"] --> AP["Compose Approver, Head"]
  AP --> NA{"No approver?"}
  NA -- yes --> R2["Respond: refused"] --> X2["Terminate"]
  NA -- no --> UA["Update a row: under_approval"] --> RS["Respond: submitted<br/>(caller is done; flow continues)"]
  RS --> A1["Approval to Approver<br/>timeout 10 min"]
  A1 -- "timed out" --> ES["Scope Escalate:<br/>escalated = true; approval to Head, 10 min"]
  ES -- "timed out / failed" --> OD["Scope Overdue:<br/>escalation_overdue, tell admin, Terminate"]
  A1 -- "answered" --> AN["Compose Answer, Comment, Responder"]
  ES -- "answered" --> AN
  AN --> AQ{"Approved?"}
  AQ -- "yes" --> HR{"High risk without a reason?"}
  HR -- yes --> RT1["returned + ledger: return<br/>+ tell officer"]
  HR -- no --> LW["Letter Word → Working copy<br/>→ Populate: Notice, Signature"]
  LW --> AW["Archive letter Word → wait 1 min<br/>→ Convert to PDF"]
  AW --> AR["Archive letter PDF + pack PDF<br/>Archive/dept/case"] --> EM["Send an email:<br/>letter PDF to applicant.inbox"]
  EM --> AD["Add a new row: Review decision"] --> SD["Update a row: decided"]
  SD --> LG["Execute stored procedure:<br/>audit.record_decision"] --> OKM["tell officer approved"]
  AQ -- "no" --> RT2["returned + ledger: return<br/>+ tell officer"]
```

### 4.2 How the approver is chosen, and where the group IDs came from (D-116)

**The rule (D-111):** the case row's `route_to_role` says which **role** approves: `technical_reviewer` (low and medium risk) or `section_head` (high). The **department** narrows it to one person. The approver is anyone in **both** the role group and the department group.

**The groups** (created in Phase 2, `infra/entra/`; listed in 07):

| Group                  | Members                            | Used for                           |
| ---------------------- | ---------------------------------- | ---------------------------------- |
| `grp-role-reviewer`    | reviewer.air, reviewer.gw          | Approver for low and medium risk   |
| `grp-role-sectionhead` | head.air, head.gw                  | Approver for high risk; escalation |
| `grp-dept-air`         | intake.air, reviewer.air, head.air | Narrows to air                     |
| `grp-dept-groundwater` | intake.gw, reviewer.gw, head.gw    | Narrows to groundwater             |

**Where the IDs came from:**

- _Get group members_ wants a group's **object ID**: Entra's permanent unique ID for the group, a GUID. It doesn't take the group's name, because names can change and needn't be unique.
- We looked them up read-only with the Azure CLI, signed in as the admin:

```bash
az ad group show -g grp-role-reviewer --query id -o tsv           # e3ab486e-…
az ad group member list -g grp-role-reviewer --query "[].userPrincipalName" -o tsv
```

- The same object IDs are shown in the Entra admin center: **Groups → the group → Overview → Object ID**.
- The full IDs are typed into the flow only (tenant-specific; not in the repo). The exported solution in F6 will contain them.

**How the flow intersects the groups** (A1, department `air_industrial`, role `technical_reviewer`):

| Step                              | Takes in                              | Does                                                             | Hands out                                              |
| --------------------------------- | ------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------------------ |
| Compose `Dept group`              | `Case.tm_department` = air_industrial | Picks the department group's ID                                  | `2938eb70-…` (`grp-dept-air`)                          |
| Get group members `Dept members`  | that ID                               | Reads the department's members                                   | intake.air, reviewer.air, head.air (with their `id`s)  |
| Get group members `Reviewers`     | `e3ab486e-…` (typed)                  | Reads all technical reviewers                                    | reviewer.air, reviewer.gw                              |
| Get group members `Section heads` | `a6588e15-…` (typed)                  | Reads all section heads                                          | head.air, head.gw                                      |
| Select `Dept ids`                 | the department's members              | Keeps only each member's `id`                                    | [id of intake.air, id of reviewer.air, id of head.air] |
| Filter array `Dept reviewers`     | `Reviewers`' list                     | Keeps those whose `id` is in `Dept ids`                          | reviewer.air                                           |
| Filter array `Dept heads`         | `Section heads`' list                 | Same test                                                        | head.air                                               |
| Compose `Approver`                | `Case.tm_approverrole`, the two lists | section_head → first of Dept heads, else first of Dept reviewers | `reviewer.air@…`                                       |
| Compose `Head`                    | Dept heads                            | First of them (the escalation contact)                           | `head.air@…`                                           |
| Condition `No approver`           | `Approver`                            | If empty: reply "refused" and stop                               | (steers)                                               |

**Why match by `id` and not by name or email:** the `id` is the one field that is the same person in every list and never changes.

**Why groups, not a fixed list in the flow:** a new reviewer is added in Entra once, and the flow, SharePoint, SQL and the tools all follow (D-116).

### 4.3 Each step

⚡ = dynamic content, _fx_ = expression; values for A1.

**Start and guard**

1. **Initialize variable `escalated`**: Boolean, `false`. Later set to `true` if the section head had to be asked; F4 writes it to the decision row.
2. **List rows**: Permit cases, Filter rows `tm_caseid eq '` ⚡`case_id` `'`, Row count `1`. **Out:** A1's row.
3. **Compose `Case`**: _fx_ `first(outputs('List_rows')?['body/value'])`. **Out:** A1's row, under a short name used by every later step.
4. **Condition `Case is ready`** (AND):
   - _fx_ `outputs('Case')?['tm_runid']` = ⚡`run_id`, so this is the current run;
   - _fx_ `or(equals(…tm_status…,527140000),equals(…,527140004),equals(…,527140002))` = `true`, so the status is ready_for_review, awaiting_information or returned. `returned` was added by D-119 (2026-12-13), so an officer can resubmit a returned case on the same run.
   - **False:** _Respond_ `result = refused`, `message = This case isn't waiting for review, or the run is out of date.`, then _Terminate_ (Cancelled).
   - **Why:** no one can approve an old run, or a case already under approval. This also stops double submissions.

**Department guard (G5, D-125)**

4a. **Compose `Dept group`** and **Get group members `Dept members`**, moved up from step 7 so the check runs **before anything is written** (BF-G20). Then:
   - **Filter array `Officer match`**: From _fx_ `body('Dept_members')?['value']`; keep the member whose `toLower(userPrincipalName)` equals `toLower(`⚡`officer)`.
   - **Condition `Officer in dept`**: _fx_ `length(body('Officer_match'))` is greater than `0`.
   - **False:** **Execute stored procedure (V2) `Record refusal`**: `[audit].[record_copilot_event]` with event `access_denied`, the officer, case and run, and the note `{"source":"approval_flow","requested_department":"air_industrial"}`. Then _Respond_ `refused` "This officer is not in the case's department, so the review was not sent for approval." and _Terminate_ (Cancelled).
   - **Why:** the copilot's `submit_review` already refuses another department, but this flow can be started without the copilot. Tested 2026-12-15: reviewer.gw on an air case → refused, ledger rows 663 and 664, nothing else changed (TS-006).

**Feedback (FR-1.16)**

5. **Parse JSON**: Content ⚡`feedback`; the schema says "a list of {requirement, action, reason}".
6. **Apply to each `Each feedback`** over ⚡ Body of Parse JSON. Inside it, **Add a new row** in _Review feedback_:

| Column           | Value                                                                           |
| ---------------- | ------------------------------------------------------------------------------- |
| Name             | _fx_ `concat(outputs('Case')?['tm_caseid'],' ',item()?['requirement'])`         |
| Case (lookup)    | _fx_ `concat('tm_permitcases(',outputs('Case')?['tm_permitcaseid'],')')` (§2.4) |
| Run ID           | ⚡`run_id`                                                                      |
| Officer          | ⚡`officer`                                                                     |
| Requirement code | _fx_ `item()?['requirement']`                                                   |
| Action           | _fx_ `if(…'accept'…,527140000, if(…'edit'…,527140001,527140002))`               |
| Reason           | _fx_ `item()?['reason']`                                                        |
| Submitted at     | _fx_ `utcNow()`                                                                 |

**Out (A1 test):** 2 rows: `UC1-PT1-000013 buffer_distance` (accept), `UC1-PT1-000013 waste_storage` (reject, with the reason).

**Approver (§4.2)**

7. (Compose `Dept group` and Get group members `Dept members` now run at step 4a.) Get group members ×2 (read the members of the reviewers group [hardcoded] and the section heads group [hardcoded]) → Select `Dept ids` (keep only the member IDs of the department group) → Filter array ×2 (keep the reviewers, then the section heads, whose ID is in that department list) → Compose `Approver` (the role from the case picks a department reviewer or the department head) and `Head` (the department head, for escalation) → Condition `No approver` (if nobody was found, reply "refused" and terminate). Table by table in §4.2.

   **Which group IDs are typed into the flow:** all four. The two role groups (`grp-role-reviewer` `e3ab486e-…`, `grp-role-sectionhead` `a6588e15-…`) are typed straight into their Get group members steps. The two department groups (`grp-dept-air` `2938eb70-…`, `grp-dept-groundwater` `da81b83c-…`) are typed inside the `Dept group` expression, which picks one of them. Only the **members** are read live, on every run.
   - **Why that's acceptable:** a group's object ID never changes, even if the group is renamed. Adding or removing a reviewer changes the members, not the ID, so the flow keeps working without an edit.
   - **What it costs:** the IDs belong to this tenant. Imported into another tenant (F6), the flow would point at groups that don't exist there. The usual fix is a solution **environment variable** for each ID: a setting stored with the solution and asked for at import. That's worth doing in F6; for now the IDs are typed in.

   **The rules in plain words** (D-111, D-116, both accepted, Decision Log):

   | Who                                      | Rule                                                                                                                                                                                                                                                                                                                                | A1 (air, medium risk)                                      |
   | ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
   | **Officer**                              | Whoever submits the review. The flow takes their sign-in name from the trigger input `officer` and doesn't choose them                                                                                                                                                                                                              | `reviewer.air`                                             |
   | **Which role approves**                  | Set by the risk tier, which the Risk step works out from weighted factors (FR-1.13). The tiers live in `config.risk_tiers`, owned by the policy owner, not in the flow. Score 0 to under 1: **low**; 1 to under 3: **medium**, both approved by a **technical reviewer**. Score 3 or more: **high**, approved by a **section head** | score 1.0 → medium → technical reviewer                    |
   | **Incomplete pack** (RFI, A2)            | Not scored. The request-for-information letter goes to the lowest tier's role: a **technical reviewer**                                                                                                                                                                                                                             |                                                            |
   | **Which person (the approver)**          | Someone in **both** that role's group **and** the case's department group. One per department today; if there were more, the flow takes the first                                                                                                                                                                                   | `reviewer.air` (in `grp-role-reviewer` and `grp-dept-air`) |
   | **Department head** (escalation contact) | Always the **section head of the case's department**: in both `grp-role-sectionhead` and the department group, whatever the risk tier                                                                                                                                                                                               | `head.air`                                                 |
   | **Escalation**                           | If the approver doesn't answer within 10 minutes (demo value), a second approval goes to the department head and `escalated` is set to true. For a high-risk case the approver and the head are the same person, so the reminder goes to them again                                                                                 | head.air asked after 10 min                                |
   | **Overdue**                              | If the head doesn't answer within another 10 minutes either, the case becomes `escalation_overdue` and the admin is told in Teams. Nobody decides automatically                                                                                                                                                                     | admin messaged                                             |
   | **No match**                             | If nobody is in both groups (for example, a group was left empty), the flow refuses the submission and changes nothing. It doesn't pick someone at random                                                                                                                                                                           |                                                            |
   | **Department other than the two**        | `Dept group` only tests for `air_industrial`; **anything else is treated as groundwater**. That's fine for the two departments in the data. A third department would need its group added to that expression first                                                                                                                  |                                                            |
   | **Other department**                     | Never: a reviewer or head from another department is filtered out by the department group (§3.11 Access). An **officer** from another department is refused at step 4a                                                                                                                                                                                                                            | `reviewer.gw` is never asked about A1                      |

   **Same person as officer and approver?** For a low or medium case the reviewer often submits the review **and** approves it, as in Test 1. That's because the demo has one reviewer per department. A real Authority would usually stop someone approving their own submission. That would be one more Filter array step that removes the officer from `Dept reviewers`, plus a fallback to the head. It's not built.

   **Changing who approves** never needs a flow edit. Add or move a person between groups in Entra, or the policy owner changes a tier's `approver_role` or `min_score` in `config.risk_tiers`.

**Mark and reply (D-117)**

8. **Update a row `Set under approval`**: Row ID _fx_ `outputs('Case')?['tm_permitcaseid']`; Status `527140001`.
9. **Compose `Folder link`**: as in `Case ready`, built from `Case`'s pack or letter path.
10. **Respond `Reply submitted`**: `result = submitted`, `message` = _fx_ `concat('Submitted. Approval sent to ', outputs('Approver'), '.')`. **The caller is answered here**; the run goes on.

**Approval and escalation (D-111)**

11. **Start and wait for an approval `Approval`**:
    - Type _Approve/Reject – First to respond_;
    - Title `Approve ` ⚡case_id `: ` ⚡proposed_outcome;
    - Assigned to ⚡ Outputs of `Approver`;
    - Details: the proposed outcome, reason, officer and risk tier;
    - Item link ⚡ `Folder link`;
    - **Settings → Timeout `PT10M`** (ISO 8601 for 10 minutes; demo value).
12. **Scope `Escalate`**, Run after `Approval`: **Has timed out** only. Inside:
    - _Set variable_ `escalated` = `true`;
    - _Start and wait for an approval_ `Escalated approval` to ⚡ `Head`: title starts `ESCALATED:`, details add "Not answered by … within 10 minutes", timeout `PT10M`.
13. **Scope `Overdue`**, Run after `Escalate`: **Has failed** and **Has timed out**. Inside:
    - _Update a row_ Status `527140005` (escalation_overdue);
    - Teams message to the admin;
    - _Terminate_ (Cancelled).
14. **Compose `Answer`**, Run after `Overdue`: **Is skipped** only. _fx_ `if(variables('escalated'), body('Escalated_approval'), body('Approval'))`, meaning whichever approval was answered.
15. **Compose `Comment`**: _fx_ `first(outputs('Answer')?['responses'])?['comments']`. **Compose `Responder`**: _fx_ `first(outputs('Answer')?['responses'])?['responder']?['email']`.

**Outcome**

16. **Condition `Approved`**: _fx_ `outputs('Answer')?['outcome']` = `Approve`.
    - **True** → **Condition `High risk without reason`** (risk tier = `high` AND _fx_ `empty(outputs('Comment'))` = `true`):
      - True: _Update a row_ `Set returned (no reason)` → `returned` (527140002); **`Record return (no reason)`**; tell the officer "a high-risk approval needs a reason" (§3.14).
      - False: the on-approval steps below (summary, then steps 17 to 25), ending with "approved by …" to the officer.
    - **False** (Reject) → _Update a row_ `Set returned` → `returned`; **`Record return`**; tell the officer "returned by …: comment".
    - **The two `Record return` steps** (added 2026-12-14) are copies of step 24's `Record in ledger` with two changes: **outcome** `return`, and **decision_row_id** _fx_ `null`, because a return has no Review decision row. The ledger then holds a human row for every answer, not only approvals (A6: "the audit trail is complete"). With no reason given, the stored fingerprint is that of an empty text, which is itself the evidence of why the case was returned.
    - The officer can then fix and resubmit on the same run (D-119).

**On approval (F4b, saved 2026-12-13; letter finishing added 2026-12-14, D-120)**

All inside **High risk without reason → False**, so they run only once an approver has clicked **Approve** and, for a high-risk case, given a reason. Nothing reaches the applicant before this point (FR-1.17).

> [!summary] The branch in plain words
> 1. **Letter Word**: reads the letter the agent drafted for this case from `Drafts`. The flow needs its contents to finish it.
> 2. **Working copy**: puts that letter into the fixed file `Drafts/_work/letter.docx`. The fill step only works on one fixed file.
> 3. **Final letter**: fills the two boxes: "Approved on 14 Dec 2026 by reviewer.air@…" and the approver's name. The letter stops saying "draft" and shows who approved it (D-120).
> 4. **Archive letter Word**: saves the finished Word letter in `Archive/<department>/<case>/` under the case's own file name. That keeps the exact letter that was sent, and the PDF is made from it.
> 5. **Wait for the file**: pauses one minute. Microsoft says a newly created file may not be ready for the next step straight away.
> 6. **Letter PDF**: turns the archived Word letter into a PDF. Applicants get a PDF, which they can't edit and which looks the same everywhere.
> 7. **Pack file** (inside the condition **Has pack**, because a request for information has no pack): reads the decision pack's PDF from `Drafts`. The pack is the Authority's reasoning, so it's kept with the decision even though it's never sent.
> 8. **Archive letter**: saves the letter PDF in the case's archive folder. This is the record of exactly what the applicant received.
> 9. **Archive pack**: saves the pack PDF next to it. Anyone checking later sees the decision and its reasoning together.
> 10. **Email applicant**: emails the letter PDF to the applicant. This is the only step that reaches outside the Authority, so it comes after the files are safely archived.
> 11. **Outcome map**: a small lookup from outcome words to numbers (approve → 527140000…), because Dataverse stores choices as numbers.
> 12. **Proposed outcome**: holds the officer's proposed outcome under a step name. The next step can only read it in an expression this way.
> 13. **Add decision**: writes a Review decision row in Dataverse: who approved, the outcome, when, the comment, whether it was escalated, and links to the letter and archive. This is the officers' record of the decision.
> 14. **Set decided**: changes the case status to **decided**. The case leaves the review queue and can't be submitted again.
> 15. **Record in ledger**: adds one row to the tamper-proof audit ledger in Azure SQL. The row has the approver, the outcome, a fingerprint of the comment, and a pointer to the decision row (D-118, FR-1.19). It's the permanent proof that a human decided.
> 16. **Tell officer approved**: sends the officer a Teams message that the case was approved, the letter was sent, and where it's archived. That closes the loop with the person who submitted it.
>
> **Why this order:** the records (13–15) come after the email. If the email fails, the run stops before anything says "decided", so the case never looks finished when the applicant heard nothing.

The steps in detail (numbering continues from step 16):

17. **Finish the letter** (D-120). The agent's letter carries two Word **content controls** (named boxes), `Notice` ("Draft: requires officer approval before it is sent.") and `Signature` ("[Name of approving officer]"), template v1.1.
    - **Get file content using path `Letter Word`**: File Path _fx_ `concat('/', outputs('Case')?['tm_letterpath'])`. **Out:** the agent's Word letter for this case.
    - **Create file `Working copy`**: Folder `/Drafts/_work` (admin-only folder), File Name `letter.docx`, content ⚡ File Content of `Letter Word`. **Out:** the fixed working file now holds this case's letter (it overwrites the previous one).
    - **Populate a Microsoft Word template `Final letter`** (Word Online (Business), premium): File **browsed** to `_work/letter.docx`. **Notice** _fx_ `concat('Approved on ', formatDateTime(first(outputs('Answer')?['responses'])?['responseDate'], 'd MMM yyyy'), ' by ', outputs('Responder'), '.')`; **Signature** _fx_ `first(outputs('Answer')?['responses'])?['responder']?['displayName']`. **Out:** ⚡ **Microsoft Word document**, the finished letter.
    - **Why a fixed working file:** the designer builds the Notice and Signature fields by opening the file **at design time**. With an expression in **File**, it can't, and the fields vanish. A fixed file keeps them; every letter has the same two box names, so each case's letter fits.
    - **Limit (R-19, accepted for the demo):** two approvals finishing in the same seconds would share `letter.docx`. Not fixed with concurrency 1 on the trigger, because that would hold every later submission behind the first unanswered approval (§7). The real fix, if needed: put these three steps in a child flow with concurrency 1.
18. **Archive and convert**
    - **Create file `Archive letter Word`**: Folder _fx_ `concat('/Archive/', outputs('Case')?['tm_department'], '/', outputs('Case')?['tm_caseid'])`; File Name _fx_ `last(split(outputs('Case')?['tm_letterpath'], '/'))`; content ⚡ Microsoft Word document of `Final letter`. `last(split(…,'/'))` cuts the path at every `/` and keeps the last piece, the file name.
    - **Delay `Wait for the file`**: 1 minute (Microsoft's advice for a newly created file).
    - **Convert Word Document to PDF `Letter PDF`**: Library **Archive**, File _fx_ `concat('/', outputs('Case')?['tm_department'], '/', outputs('Case')?['tm_caseid'], '/', last(split(outputs('Case')?['tm_letterpath'], '/')))`. **Out:** ⚡ **PDF document**. An expression is fine here: this action has no fields that depend on the file.
    - **Condition `Has pack`**: _fx_ `empty(outputs('Case')?['tm_packpath'])` is equal to `false`; **Pack file** and **Archive pack** sit in its **True** box. An RFI case (A2) has only a letter, so both are skipped.
    - **Get file content using path `Pack file`**: _fx_ `concat('/', replace(outputs('Case')?['tm_packpath'], '.docx', '.pdf'))`, the pack PDF the agent saved (D-104).
    - **Who can see the archive** (07, 2026-12-14): the department folders `Archive/air_industrial` and `Archive/groundwater` don't inherit the library's access; each gives its department group **Read** (not Edit: an archived letter is the record of what was sent), and case folders inherit from them. Only the flow, as the admin, writes there.
    - **Create file `Archive letter`** (the PDF, name as the Word file with `.pdf`, content ⚡ PDF document of `Letter PDF`) and **`Archive pack`** (content ⚡ File Content of `Pack file`). **Out:** `/Archive/air_industrial/UC1-PT1-000013/` holds the letter (Word and PDF) and the pack PDF.
19. **Send an email (V2) `Email applicant`**: To `applicant.inbox@…`; Subject `Decision on your application ` ⚡`case_id`; a short body ending "Exercise content: fictional data."; attachment content ⚡ **PDF document** of `Letter PDF`.
    - **Out:** the finished letter in the applicant's mailbox, sent from the admin's mailbox (D-111). **This is the only step that reaches outside the Authority.**
    - The email goes out for every approved outcome: grant, grant with conditions, refusal, or a request for information (A2). Whichever letter the agent drafted is the one in `tm_letterpath`.
20. **Compose `Outcome map`**: _fx_ `json('{"approve":527140000,"approve_with_conditions":527140001,"refuse":527140002,"request_information":527140003}')`. A small lookup table: outcome text → choice number.
21. **Compose `Proposed outcome`**: ⚡`proposed_outcome`. Holds the trigger input under a step name, so step 22 can use it in an expression (the expression picker didn't offer the trigger input).
22. **Add a new row `Add decision`** in *Review decisions*:

| Column | Value | A1 |
|---|---|---|
| Name | _fx_ `concat(outputs('Case')?['tm_caseid'], ' decision')` | `UC1-PT1-000013 decision` |
| Case (lookup) | _fx_ `concat('tm_permitcases(', outputs('Case')?['tm_permitcaseid'], ')')` (§2.4) | A1's case row |
| Run ID | ⚡`run_id` | `4d6d9980-…` |
| Outcome | custom value, _fx_ `outputs('Outcome_map')?[outputs('Proposed_outcome')]` | 527140000 (approve) |
| Approver (UPN) | ⚡ Outputs of `Responder` | `reviewer.air@…` |
| Decided at | _fx_ `first(outputs('Answer')?['responses'])?['responseDate']` | when the card was answered |
| Reason | ⚡ Outputs of `Comment` | the approver's comment |
| Letter link | _fx_ `concat('<site>', body('Archive_letter')?['Path'])` | the archived PDF |
| Archive link | _fx_ `concat('<site>/Archive/', outputs('Case')?['tm_department'], '/', outputs('Case')?['tm_caseid'])` | the case's archive folder |
| Approval ID | _fx_ `outputs('Answer')?['name']` | the Approvals record |
| Escalated | custom value, _fx_ `variables('escalated')` | false |

   `<site>` stands for the SharePoint site address, typed in full in the flow.

   **Out:** the new row, including its own ID `tm_reviewdecisionid`. Every Dataverse table gets a `<table>id` column, like `tm_permitcaseid`.

23. **Update a row `Set decided`**: Row ID _fx_ `outputs('Case')?['tm_permitcaseid']`; Status **decided**, picked from the drop-down because it's a fixed value (§7).
24. **Execute stored procedure (V2) `Record in ledger`**: Server and Database typed as custom values (the lists stay empty on an Entra sign-in connection); Procedure `[audit].[record_decision]`.

| Parameter | Value |
|---|---|
| case_id, run_id | ⚡ trigger inputs |
| approver | ⚡ Outputs of `Responder` |
| outcome | `approve` (typed) |
| comment | ⚡ Outputs of `Comment` |
| decision_row_id | _fx_ `outputs('Add_decision')?['body/tm_reviewdecisionid']` |
| proposed_outcome | ⚡ Outputs of `Proposed outcome` |
| escalated | _fx_ `variables('escalated')` |

   **Does:** SQL checks the run belongs to the case, keeps a SHA-256 fingerprint of the comment (not its text), and adds one `workflow.decision_recorded` row to the append-only ledger, pointing at the Dataverse row (D-118, FR-1.19).

   **Out:** `step_seq`, the ledger row's number.

25. **Post message `Tell officer approved`**: _fx_ `concat('Case ', outputs('Case')?['tm_caseid'], ' approved by ', outputs('Responder'), '. The letter was emailed to the applicant and archived: ', body('Add_decision')?['tm_archivelink'])`.

### 4.4 Why the Run after settings are what they are

**The problem:** after the approval there are three possible futures:

- someone answers;
- the first approver doesn't answer, but the section head does;
- nobody answers.

A Condition can't test "did the step before time out?", but **Run after** can (§2.5).

| What happened                         | `Approval` ends | `Escalate` (runs if Approval **timed out**)                                                                  | `Overdue` (runs if Escalate **failed / timed out**)   | `Answer` (runs if Overdue **is skipped**)                         |
| ------------------------------------- | --------------- | ------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------- | ----------------------------------------------------------------- |
| reviewer.air answers within 10 min    | succeeded       | **skipped**                                                                                                  | **skipped** (its step before was skipped, not failed) | **runs**, uses `Approval`                                         |
| reviewer.air silent; head.air answers | timed out       | **runs**; inside, `escalated = true`; head answers → Escalate succeeds                                       | **skipped**                                           | **runs**, uses `Escalated approval` (because `escalated` is true) |
| Both silent                           | timed out       | **runs**; inside, its approval times out → Escalate counts as failed or timed out (we tick both, to be safe) | **runs**: overdue status, tell admin, **Terminate**   | never reached                                                     |

- **Why Scopes:** Run after looks at **one** step. Wrapping several steps in a Scope lets them share one rule, and lets the _next_ step react to the outcome of the whole group.
- **Why `Answer` is needed:** after the two branches, the answer is in one of two places. Without Run after "Is skipped", `Answer` would never run in the normal case, because the default "Is successful" doesn't match a skipped `Overdue`.

### 4.5 How the build went (2026-12-13)

1. **New connection for Entra ID.** The first _Get group members_ asked for a connection name and an **authentication type**. We chose the type that signs in **as the admin**, not _Service principal_ or _Client certificate_, which would need a stored secret (D-037).
2. **"The schema definitions for actions with same status code must match"** on save. The flow has three _Respond_ steps (two "refused", one "submitted"). Power Automate requires every possible reply to have **the same output names, order and types**, because the caller must know the reply's shape in advance. One differed slightly.
   **Fix:** delete the odd one, **Copy action** from the first _Respond_, **Paste an action**, and change only the values. Lesson: build every further _Respond_ by copying.
3. **Turned off ≠ safe default here.** An instant flow has no clock; while Off it simply can't be started, not even by Test. Leave it On. Only `Case ready` must be Off (D-115).

4. **F4b (2026-12-13), five small snags:**
   - **⚡ shows "File Content", not "Body".** *Get file content using path* has one output, and the picker calls it **File Content**. `Body` is its name inside expressions (`body('Letter_file')`).
   - **A trigger input missing from the expression picker.** `proposed_outcome` showed in the normal ⚡ list but not inside **fx**. **Fix:** a Compose `Proposed outcome` holding it, then `outputs('Proposed_outcome')` in the expression.
   - **"Invalid reference to 'Proposed'".** The expression named a step that didn't exist under that title (the step was called `Proposed outcome`). An expression refers to a step by its **title with spaces as `_`**, so a renamed step breaks expressions that use the old name.
   - **Empty Server and Database lists** in *Execute stored procedure (V2)*. With an Entra sign-in connection the designer doesn't list them. **Fix:** *Enter custom value* and type the server and database names; the procedure list then loads.
   - **OData ID is not the row ID.** *Add a new row* offers an "OData ID", which is the row's full web address (`…/tm_reviewdecisions(<GUID>)`). The procedure wants only the GUID: `body/tm_reviewdecisionid`.
5. **D-120 (2026-12-14), finishing the letter:**
   - **The sent letter still said "Draft"** and "[Name of approving officer]" in the first F4b test: the agent drafts before approval, and nothing changed the file afterwards. Fixed by content controls that the flow fills (template v1.1).
   - **A short portal test first** (`Spike letter`) proved that *Populate* can fill a different file from the one picked at design time, if the box names are the same.
   - **The fields vanish when File is an expression.** The designer reads the boxes from the picked file at design time. **Fix:** copy each case's letter into one fixed file, `Drafts/_work/letter.docx`, and always populate that.
   - **python-docx skips text inside content controls**, so our checks would have stopped seeing the draft line without failing. A shared reader (`body_text` in `src/common/word_template.py`) now includes it.

6. **F5 runs (2026-12-14), three surprises:**
   - **A2 has no pack**, so `Archive pack` failed on an empty path. **Fix:** the condition `Has pack` around the two pack steps. Lesson: walk every case type (pack, RFI, no recommendation) through a branch before testing.
   - **The SQL connector leaves out empty parameters.** A high-risk approval without a reason has an empty comment, so `@comment` was never sent and the procedure refused. **Fix:** the procedure's `@comment` and `@decision_row_id` default to NULL.
   - **A retry can't overwrite an archived Word file** that Word Online converted a moment ago: it keeps a lock for a while ("lock arguments are not valid"). Delete a failed run's partial archive files before retrying. A failed run also leaves the case `under_approval`, which has to be reset by hand.

> [!warning]
> **First use of Approvals in a new environment:** Power Automate installs Microsoft's Approvals tables into Dataverse on the first approval, which can take a few minutes. A first test that "hangs" before the card appears is usually this.

## 5. Flow 3: `Send to approval` (Part G, G5), the copilot's doorbell

**Job:** let the copilot start `Review and approval` and pass its reply back to the officer. It does nothing else: no checks, no writes.

**Shape (3 steps):**

| Step | In | Does | Out |
|---|---|---|---|
| **When an agent calls the flow** | Six text inputs from the topic: `case_id`, `run_id`, `outcome`, `reason` (optional), `officer`, `feedback_json`. All come from `submit_review`'s answer, so `officer` is the name the token proved, not anything typed | Starts the run | The six values |
| **Run a Child Flow** `Review and approval` | The six values, mapped to `case_id`, `run_id`, `proposed_outcome`, `reason`, `officer`, `feedback` | Starts flow 2 and waits for its _Respond_ (not for the approval) | `result`, `message` |
| **Respond to the agent** | `result`, `message` | Answers the topic | e.g. `submitted`, "Submitted. Approval sent to reviewer.air@…." |

- **Where it lives:** solution `PermitsUC1`, as a Power Automate cloud flow (billed to the Power Automate licence, like flow 2).
- **What the topic does with the answer:** `submitted` → "Review of … by …: Submitted. Approval sent to …"; anything else → "Not sent for approval:" and flow 2's reason ([[12b The Review Flow]] §3).
- **Child-flow rules met:** flow 2 has a manual trigger, replies with _Respond to a PowerApp or flow_, is in the same solution, and its connections are set to **Use this connection** under **Run only users** (a child flow can't ask the caller for connections).

**How the build went (2026-12-15):**
1. **Made in Copilot Studio first** (*Add a tool → New Agent flow*). Publishing failed with `McsChildFlowTypeViolation`: that flow was billed to Copilot Studio and can't call a Power Automate child flow. Rebuilt in Power Automate inside the solution; the first one deleted (BF-G22).
2. **Renamed** from the planned "Submit review" to `Send to approval`, so the topic doesn't show two different things called Submit review.
3. **`reason` was required** in flow 2's trigger, but the tool returns an empty reason when the officer agrees with the recommendation. Made optional in both flows (BF-G21).

## 6. What's left on the approval path

Built: §4.3, steps 1 to 25, plus the return ledger rows (step 16). Done on 2026-12-14: Archive permissions, return rows in the ledger; R-19 accepted for the demo.

Done since: F5 runs (WF-001, 2026-12-14) and F6 export (2026-12-14); `Send to approval` and the department guard (G5, 2026-12-15).

Still to do:
- The **overdue** path (both approvers silent) has not been run.
- The copilot's runs through to an approval (G6), then a fresh export with the guard and flow 3 (G7).

**Approvals** in one line: an action _Start and wait for an approval_ posts a card in Teams and Outlook, **pauses the run** until someone answers (or the timeout passes), and returns who answered, when, and their comment. That answer is the human decision the brief's hard rule requires (§3.2 "Human control: 0 decisions without officer approval").

## 7. Status

| Piece                                                                                 | Status                                                                                                                                                                                      |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Premium trial licence (admin), environment `permits-dev-trial`, solution `PermitsUC1` | Done (F0)                                                                                                                                                                                   |
| View `work.v_review_queue` in Azure SQL; firewall                                     | Done (F2, 2026-12-12)                                                                                                                                                                       |
| `Case ready` flow                                                                     | Built and run 2026-12-12: 3 Permit case rows (A1, A5 `ready_for_review`; A2 `awaiting_information`), 3 Teams messages, links open; a second run added nothing                               |
| `Review and approval` (F3)                                                            | Built 2026-12-13. Test 1 (A1 approve) passed: 2 feedback rows linked to the case, status `under_approval`, approval answered by reviewer.air in 2 minutes. Test 3 (A5 return) passed. Test 2 (escalation) not done yet. Guard accepts `returned` (D-119) |
| On-approval steps (F4)                                                                | F4a done (letter, ledger procedure). F4b steps saved 2026-12-13; **done 2026-12-14**: the letter is finished by the flow (D-120) and the retest on A1 passed (letter, archive, email, decision row, ledger row 575)                                                                                                            |
| Archive permissions; return rows in the ledger                                        | Done 2026-12-14 (by the admin, in the portal); tested in F5                                                                                                                                  |
| F5 runs (A2, A6, escalation, return)                                                  | **Done 2026-12-14 (WF-001)**: A2 RFI with escalation, A6 returned without a reason, then resubmitted and approved with the officer's edit in the letter                                       |
| Solution export to the repo                                                           | Done (F6, 2026-12-14); to be refreshed in G7 with flow 3 and the guard |
| `Send to approval` (flow 3) and the department guard                                  | Done 2026-12-15 (G5): read back from Dataverse; guard tested (TS-006) |

## 8. Common confusions

- **Why not just set concurrency 1 so runs can't collide?** Concurrency limits whole runs, and this flow's runs wait for an approval: minutes in the demo, days in real use. With concurrency 1, a second officer's submission would wait for the first approval to be answered, including its "submitted" reply, which the copilot waits at most 100 seconds for. Microsoft's documentation also says, as far as we recall, that the setting can't be switched off once on. So R-19 is accepted for the demo; the narrow fix is a child flow around the few seconds that use the working file.
- **Is a flow an agent?** No. A flow follows fixed steps you drew; it makes no judgements. The agent judges and drafts; the flow moves the result and waits for a human.
- **Whose permissions does the flow use?** Its connections', which are the admin's sign-ins in the demo (D-109).
- **Why not let the agent write Dataverse itself?** One writer to Dataverse keeps the record simple and gives the agent no Dataverse access (D-110, D-017).
- **If the flow is off, are cases lost?** No. The view keeps showing a ready run for 14 days; the next run of the flow picks it up.
- **Why does Dataverse show 527140000 instead of "ready_for_review"?** A choice is stored as a number; the label is for display. Custom values start with the publisher's prefix 52714.
- **Why does the case show "Active" when the flow set ready_for_review?** Every Dataverse table has a built-in **Status** column (`statecode`: Active or Inactive, meaning whether the row is in use) and **Status Reason** (`statuscode`). Ours is a separate custom column, also labelled **Status** (`tm_status`). "Active" is the built-in one. To see ours in the table view: **Edit columns** → **+ Add columns** → the Status whose name is `tm_status`.
- **Why are some statuses typed as numbers and not picked from the drop-down?** It depends where the value goes.
  - **A fixed value in a field** (Update a row → Status = decided): the drop-down works and is easier to read. Picking "decided" stores 527140003, the same as typing it.
  - **Inside an expression** (Condition `Case is ready`, the feedback Action `if(…)`, the decision Outcome built from the text input): it has to be the number. An expression only sees what Dataverse stores, and that is the number, not the label.
  - **A value that depends on an input** (the officer's `proposed_outcome` text turned into the Outcome choice): the drop-down can't do it, because it only offers fixed labels. An expression has to map the text to the number.
  - The build steps gave numbers everywhere so that they could be pasted exactly. For fixed values, the drop-down is the better habit.
- **Is Power Automate the same as Logic Apps?** Same engine and expression language. Power Automate is the Microsoft 365 / Power Platform product (per-user licences, solutions); Logic Apps is the Azure resource (pay per run, Bicep).
- **Is Power Apps where the data lives?** No. Dataverse holds it; the Power Apps portal is a window onto the tables. We have built no app.
- **Why not just keep using "Abhishek Kuber's Environment"?** It's an unmanaged developer environment: suspended from 15 Dec 2026 and deleted from 15 Jan 2027 (R-12). The trial environment outlives the demo (D-068).
- **How is the Foundry agent connected to the flow?** It isn't, directly. They share the Entra tenant, and they meet in Azure SQL (the agent writes, the flow reads the view) and in SharePoint (drafts and links). See §1.1.
- **What starts `Review and approval`?** Nothing by itself. Its trigger is _Manually trigger a flow_: `Send to approval` starts it for the copilot, or you with Test. `Case ready` instead starts itself every 5 minutes.
- **Why not give `Review and approval` the agent trigger and drop the wrapper?** A flow has one trigger. With the agent trigger it could no longer be started by Test with typed inputs, and its replies would have to change type. The wrapper is three steps and changes nothing in flow 2.
- **Why does the flow reply "submitted" before the approval is answered?** The copilot waits at most 100 seconds; an approval can take days. The reply ends the caller's wait; the run continues (D-117).
- **Why several _Respond_ steps but only one reply?** Each run follows one path, so only one _Respond_ ever runs. All must have the same outputs, because the caller can't know in advance which path was taken.
