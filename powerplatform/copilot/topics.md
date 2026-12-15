---
id: copilot.topics
version: 1.0.1
changes: 1.0.1 (2026-12-15) per-field tool outputs; officer's outcome and reason saved as OfficerOutcome/OfficerReason (Submit review also outputs outcome and reason); warnings via WarningText; End all topics after the closing message; node 9 without Trim; one RFI message
created: 2026-12-14
owner: platform (Part G, handoff 2026-12-14-phase3g-copilot)
decisions: D-122, D-125, D-127
used_in: Copilot Studio agent "Permits officer copilot" (standard harness) → Topics
tests: no automated test (Copilot Studio holds the live copy); checked in the test pane in G4 and by the G6 runs (06 Evaluation Log)
---

# Officer copilot topics

What this file is: the reviewable copy of the agent's fixed topics. Copilot Studio holds the live copy; the solution export (G7) carries it too. Change it here first, raise the version, then rebuild in the portal.

Why a fixed topic (D-125): submitting a review starts the approval (Part F). It must not depend on the AI's reading of a conversation: every finding gets an explicit accept, edit or reject, edit and reject need a reason, the outcome needs a reason, and the officer confirms before anything is recorded. The AI (generative orchestration, D-127) only decides *when* to start the topic, from its description.

---

## Topic 1: Review and submit

**Description** (what the orchestrator reads to start it):
> Starts the officer's formal review of one case: goes through each of the agent's findings to accept, edit or reject it, asks for the outcome and the reason, confirms, and submits the review for approval. Use whenever the officer wants to review, decide, approve, refuse, accept or reject findings, or submit a case.

**Input:** `CaseId` (string; "The case ID, e.g. UC1-PT1-000014"; the orchestrator fills it from the conversation, otherwise the topic asks).

### Part 1: read the case and check it can be reviewed

| # | Node | Setting |
|---|---|---|
| 1 | Tool: **Get case summary** | `case_id` = `Topic.CaseId`; outputs: one variable per field (19, e.g. `Topic.review_state`, `Topic.findings`); names as the connector gives them |
| 2 | Condition | `Topic.review_state = "decided"` → Message "{case} has already been decided. It can't be reviewed again." → End all topics |
| 3 | Condition | `Topic.review_ready = false` → Message "{case} isn't waiting for review (status: {run_status}; {work_queue_reason})." → End all topics |
| 4 | Condition | `Topic.run_status <> "rfi_drafted" && CountRows(Filter(Topic.drafts, kind = "decision_letter")) = 0` → Message "{case} has no decision letter, so it can't go to approval from the copilot yet. The agent made no recommendation; a person decides it outside the copilot." → End all topics |
| 5 | Set variables | `Topic.N = CountRows(Topic.findings)`, `Topic.I = 1`, `Topic.FeedbackText = ""`, `Topic.Edited = 0`, `Topic.Rejected = 0` |
| 6 | Condition | `Topic.N = 0` → go to Part 2 |

### The findings loop

| # | Node | Setting |
|---|---|---|
| 7 | Set variable | `Topic.Current = Index(Topic.findings, Topic.I)` |
| 8 | Ask with adaptive card (formula) | Card below; outputs `action`, `reason` → `Topic.Action`, `Topic.FindingReason` |
| 9 | Condition | `Topic.Action <> "accept" && Len(Substitute(Topic.FindingReason & "", " ", "")) = 0` (the editor dropped `Trim` inside `IsBlank`; this form uses only `Len`, `Substitute` and `&`, and `& ""` turns an empty answer into "") → Message "Edit and Reject need a reason." → Go to step 8 |
| 10 | Set variable | `Topic.FeedbackText` = formula below |
| 11 | Set variables | `Topic.Edited = Topic.Edited + If(Topic.Action = "edit", 1, 0)`, `Topic.Rejected = Topic.Rejected + If(Topic.Action = "reject", 1, 0)`, `Topic.I = Topic.I + 1` |
| 12 | Condition | `Topic.I <= Topic.N` → Go to step 7 |

Finding card (Power Fx formula):

```
{
  type: "AdaptiveCard",
  version: "1.5",
  body: [
    { type: "TextBlock", weight: "Bolder", wrap: true,
      text: "Finding " & Topic.I & " of " & Topic.N & ": " & Topic.Current.requirement_code },
    { type: "TextBlock", wrap: true, text: "Agent's verdict: " & Topic.Current.verdict },
    { type: "TextBlock", wrap: true, text: Topic.Current.rationale },
    { type: "TextBlock", wrap: true, isSubtle: true,
      text: "Clauses: " & Concat(Topic.Current.clauses, Value, ", ") },
    { type: "Input.ChoiceSet", id: "action", style: "expanded", value: "accept",
      choices: [
        { title: "Accept", value: "accept" },
        { title: "Edit", value: "edit" },
        { title: "Reject", value: "reject" } ] },
    { type: "Input.Text", id: "reason", isMultiline: true, maxLength: 1000,
      placeholder: "Reason (needed for Edit or Reject)" }
  ],
  actions: [ { type: "Action.Submit", title: "Next" } ]
}
```

Feedback text (step 10; JSON built as text because a topic variable can't be appended to; quotes and line breaks in the reason are replaced so the JSON stays valid):

```
Topic.FeedbackText
  & If(Topic.I > 1, ",", "")
  & "{""requirement_code"":""" & Topic.Current.requirement_code
  & """,""action"":""" & Topic.Action
  & """,""reason"":"""
  & Substitute(Substitute(Substitute(Substitute(Topic.FindingReason, "\", "/"), """", "'"), Char(10), " "), Char(13), " ")
  & """}"
```

### Part 2: outcome, confirm, submit

| # | Node | Setting |
|---|---|---|
| 13 | Ask with adaptive card (formula) | Outcome card below; outputs `outcome`, `reason` → `Topic.OfficerOutcome`, `Topic.OfficerReason` |
| 14 | Condition | `(Topic.run_status = "rfi_drafted") <> (Topic.OfficerOutcome = "request_information")` → Message (RFI run: "This application is incomplete: its only letter is the request for information, so the outcome must be Request information." Otherwise: "Request information needs an RFI letter, which this case doesn't have. Choose another outcome.") → Go to step 13 |
| 15 | Question (Boolean) | "Submit this review of {case}? Findings: {N} ({Edited} edited, {Rejected} rejected). Outcome: {OfficerOutcome}. Reason: {OfficerReason}." → `Topic.Confirm` |
| 16 | Condition | `Topic.Confirm = false` → Message "Nothing was submitted." → End all topics |
| 17 | Tool: **Submit review** | `case_id` = `Topic.CaseId`; `run_id` = `Topic.run_id`; `outcome` = `Topic.OfficerOutcome`; `reason` = `Topic.OfficerReason`; `feedback` = formula below; output → `Topic.Submitted` |
| 18 | Message | "Review recorded for {case} by {Topic.Submitted.officer}." and, if `CountRows(Topic.Submitted.warnings) > 0`: "Before approval: " & `Concat(Topic.Submitted.warnings, Value, " ")` |
| 19 | (G5) Agent flow **Submit review** | Inputs from `Topic.Submitted` (case_id, run_id, outcome, reason, officer, feedback_json); starts Part F's approval. Added in G5 |

Outcome card (Power Fx formula):

```
{
  type: "AdaptiveCard",
  version: "1.5",
  body: [
    { type: "TextBlock", weight: "Bolder", wrap: true, text: "Your decision on " & Topic.CaseId },
    { type: "TextBlock", wrap: true,
      text: "The agent's recommendation (yours to judge): " & If(IsBlank(Topic.recommendation), "none", Topic.recommendation)
            & ". Risk: " & If(IsBlank(Topic.risk_tier), "not scored", Topic.risk_tier) & "." },
    { type: "Input.ChoiceSet", id: "outcome", style: "expanded", isRequired: true,
      errorMessage: "Choose an outcome.",
      choices: [
        { title: "Approve", value: "approve" },
        { title: "Approve with conditions", value: "approve_with_conditions" },
        { title: "Refuse", value: "refuse" },
        { title: "Request information", value: "request_information" } ] },
    { type: "Input.Text", id: "reason", isMultiline: true, maxLength: 1000, isRequired: true,
      errorMessage: "Give a reason.",
      placeholder: "Your reason for this outcome" }
  ],
  actions: [ { type: "Action.Submit", title: "Review my submission" } ]
}
```

The reason is always required here: the tool needs one for a high-risk case and whenever the outcome differs from the agent's recommendation, and one rule is simpler for officers.

Feedback for the tool (step 17):

```
ForAll(
  Table(ParseJSON("[" & Topic.FeedbackText & "]")),
  {
    requirement_code: Text(ThisRecord.Value.requirement_code),
    action: Text(ThisRecord.Value.action),
    reason: Text(ThisRecord.Value.reason)
  }
)
```

### Traced cases

| Case | What the topic does | What the tool does |
|---|---|---|
| Ready, officer agrees (A1-like, `awaiting_review`, letter drafted) | All checks pass; one card per finding; outcome card; confirm; submit | `copilot.review_submitted` ledger row; returns officer, run ID, feedback JSON; no warnings |
| Ready, officer disagrees (outcome ≠ recommendation) | As above; reason always asked | Returns a warning: edit the Word letter before approval (BF-G03); the topic shows it |
| Edit or Reject without a reason | Step 9 sends the officer back to the same card | Never reached |
| Incomplete application (A2-like, `rfi_drafted`) | Step 14 allows only Request information | Accepts only `request_information` (refuses the other way too) |
| No AI recommendation, no letter (A5-like, `routed_to_officer`) | Step 4 stops with a plain message; nothing recorded | Would refuse 409 (BF-G02) |
| Already decided (A1 after Part F) | Step 2 stops | Would refuse 409 |
| Submitted, not yet decided | Allowed (a failed flow run must not block); Part F's guard stops a double approval | Accepted |
| Failed run (`failed_to_queue`) | Step 3 stops with the work-queue reason | Would refuse 409 |
| Another department's case | Step 1's tool call is refused (403 `not_your_department`, ledger row `copilot.access_denied`) → On Error topic (Topic 2) | Refuses and records |
| Officer says No at confirm | "Nothing was submitted."; no tool call | Nothing |

---

## Topic 2: Access denied (customised On Error system topic)

A tool refusal inside a topic stops the topic and starts the **On Error** system topic. It is customised so a department refusal shows no case details. The error text format was seen in G4 (below); the 403 branch is checked with `reviewer.gw`.

| # | Node | Setting |
|---|---|---|
| 1 | Condition | `"code 403" in System.Error.Message` → Message "You don't have access to this case. The attempt has been recorded." (every mode, no details) |
| 2 | Condition | code 400, 404, 409 or 422 → Message "The case tools couldn't do that: " & the tool's sentence (the text after "Inner Error: ") |
| 3 | Condition | `"code 503" in System.Error.Message` → Message "The case database is waking up. Please wait a minute and ask again." |
| 4 | Otherwise | Keep the default error message (with its error code, for the platform team) |

Observed 2026-12-15 (BF-G13): the On Error topic receives "The connector 'Permits copilot tools' returned an HTTP error with code 503. Inner Error: <the tool's message>. Error Code: ConnectorRequestFailure …": the HTTP code and the tool's own sentence, not its error code, so the conditions test the HTTP code.

The live code is `powerplatform/copilot/on-error.topic.yaml`; the Review topic's is `review-and-submit.topic.yaml`.

Questions the orchestrator answers itself (no topic) follow `instructions.md`: refusals there come from the instructions' "Refusals and safety" rules.
