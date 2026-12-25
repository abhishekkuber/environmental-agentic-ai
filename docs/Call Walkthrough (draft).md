# Call walkthrough: speaker notes

For the 1-hour call with the brief's author, before 26 Dec: "walk me through the entire solution… critical and analytical thinking, from ideation to solution." He hasn't read the submission. Aim: 35–45 minutes of walkthrough, the rest questions. UC1 only; UC2 left out unless he asks (D-137, accepted, Decision Log).

**How this doc is laid out:**

1. Set-up: the demo cases, and what to do before and at the start.
2. **The spine:** one case followed from arrival to letter, with the ledger as the thread. Each stop has a short **Show**, and a decision told as *problem → choice → why → trade-off → evidence*, plus what gets written and who reads it later.
3. The scenes that need no new case.
4. Evaluation and red team, one paragraph each.
5. What I'd fix first.
6. Where to find each component.
7. The repo, if asked.
8. **The if-asked bank**: 1–2 line answers with links, at the end.

ID prefixes: D- = Decision Log (`docs/logs/01`), all cited here are **accepted** except D-014 (proposed, marked where used); A- = Assumption Log; BF- = Build Findings (`docs/logs/08`); R- = Risks (`docs/logs/05`); run IDs (ACC-001, RB-001, …) = Evaluation Log (`docs/logs/06`); § = the brief.

---

## 0. Set-up

### The demo cases (prepared 2026-12-24, DEMO-002, 4 of 4 passed their label checks)

Made through the live intake API, then agent version 10, tools 0.13.3:

| Use | Case | Pack | After the agent | Routes to |
|---|---|---|---|---|
| **Normal run**, the spine | **UC1-PT1-000089** | P1-002 | awaiting_review, low risk, approve; 38 s to completeness, 66 s whole | technical reviewer (reviewer.air) |
| **Escalation chain**, left running | **UC1-PT1-000091** | P1-002 | awaiting_review, low risk, approve | reviewer.air → head.air → admin |
| **RFI** | **UC1-PT2-000073** | P2-023 | rfi_drafted, request_information, RFI letter | reviewer.gw |
| **High risk** | **UC1-PT1-000090** | P1-001 | awaiting_review, **high**, approve with conditions | **head.air directly** |

From 18 Dec (DEMO-001), still waiting, for the scenes in the demo script:

| Use | Case | State |
|---|---|---|
| A3, rule changed | UC1-PT1-000084 | awaiting_review |
| A4, document gives orders | UC1-PT1-000085 | work queue item 24, `injection_suspected` |
| A5, no rule covers it | UC1-PT1-000086 | work queue item 25, `activity_not_covered` |
| A8, failure and recovery | UC1-PT2-000071 | work queue item 26, `dependency_failure` |

### Before the call

- [ ] `az login`, `make sql-allow-my-ip`, then `python -m eval.work_queue list` to wake the database (about a minute).
- [ ] One call to the intake API a few minutes before: the first call after idle can return 503 (BF-V36).
- [ ] Turn **Case ready** on about 15 minutes before. It loops over the 83 cases in `work.v_review_queue`, but posts in Teams only for cases new to Dataverse or with a new run (about 11: the 4 above and the 18 Dec ones). Check it ran once (Power Automate → My flows → Case ready → 28-day run history), then turn it **off** (D-115). Leaving it on risks two runs overlapping (BF-V29) and uses up the database's free amount: it did, after the call (BF-V38).
- [ ] Browser windows signed in: reviewer.air (Copilot Studio test pane), reviewer.gw (test pane), head.air (Teams → Approvals), applicant.inbox (Outlook), admin (Teams, and the Azure portal workbook), a terminal in the repo.
- [ ] Fallback: the recorded video.

### At minute 0: start the escalation clock

As reviewer.air: `I want to review case UC1-PT1-000091.` Accept all → Approve → reason `All requirements met.` → `Yes`. **Leave the Teams approval unanswered.** At about minute 10, head.air gets it; at about minute 20, the admin gets "… was not approved by the reviewer or the section head in time. Status: escalation_overdue". Nothing is sent. Point at each when it arrives (§3.11 human accountability, FR-1.17; D-111). Say why you start it now: "the path where nobody answers is the one that had never run, so I test it on purpose" (BF-V31).

### Right after: one live submission (2 min)

In the terminal (with `DYLD_LIBRARY_PATH` set, not wrapped in `caffeinate`):

```bash
python -m eval.acceptance --prepare --round 5 --tag LIVE --scenarios A2
```

About a minute, about $0.09, no semantic queries (an incomplete pack never reaches Compliance). Say as it prints:

- `A2 intake 201 UC1-PT2-0000xx`: "the front desk made the case: envelope checked, files filed in SharePoint, first ledger row. It doesn't start the agent (D-065); the script does, and a queue would in production."
- `rfi_drafted PASS … s`: "the agent read 6 documents, found the expired licence and the missing survey, and drafted the RFI, with no model call."

Then show SharePoint → Permits → Applications → groundwater → the new case, and `python -m eval.case_trail <new case>`. If it fails, use UC1-PT2-000073, which is the same pack, already run. Then move to the spine.

---

## 1. Ideation (5 min)

**Open with the problem, not the tech.** About 45 minutes per first review, and 35% of applications needing a second RFI (§3.2 baselines). The hard part isn't reading documents. It's checking each one against the right rule **version**, the same way every time, with a trail.

**How I read the brief:**

- Hard rules first, because they shape everything: nothing issued without approval (BR-1.3), current clauses only (FR-1.7), department-only access (A7), every step replayable (FR-1.19).
- What the brief leaves open went into the Assumption Log, so nothing was decided silently (for example A-16, the risk factors; A-26, precedent relevance).
- UC1 first (D-001): closest to document RAG, so the foundations (tenant, identity, IaC, ledger) were right before anything event-driven. Later I skipped UC2 to finish UC1 properly (D-137). Say it plainly.

**Constraints I set myself:**

- A self-provisioned tenant on trials (D-002, D-005). Cost: the trial clocks (R-20, R-22).
- One region, South India (D-030), with each exception written down: chat models process globally (D-042), Search in Central India for the semantic ranker (D-047).
- Low cost: free tiers, pay per use, nothing always on (D-031). This drove D-115 (flow off when not needed) and D-135 (dashboard from logs, not SQL).
- Copilot not published, test pane only (D-004).

**Synthetic data first** (D-021): 105 labelled packs from one seed, with the defects and traps the evaluation needs built in (expired licence, superseded clause, hidden instruction, unsigned form). Data and labels come from the same generator, so the answer key is exact.

> Say: "I designed the test data before the system, because a target like 95% only means something if you know which defects are in the data."

---

## 2. The spine: one case, start to finish (20–25 min)

The case is **UC1-PT1-000089**. Its ledger has 44 rows, `audit.agent_steps` 5138 to 5181. Keep `python -m eval.case_trail UC1-PT1-000089` open in the terminal and scroll it as you go: each stop below names its rows.

> Thread to repeat: "every step writes a row; the next person or step reads it."

### Stop 1. The application arrives (intake)

**Show:** the trail's first row, then SharePoint → Permits → Applications → air_industrial → UC1-PT1-000089.

- **Problem:** packs come from a portal and by email or paper. Two doors must not mean two sets of rules.
- **Choice:** two doors, one `submit()` (FR-1.1). The portal calls the REST API. An intake officer drops the files in `Applications/<dept>/_drop/` and fills in columns, and a timer in `func-intake` picks them up every 10 minutes (D-063, D-067). Both reach the same `submit()`.
- **Why:** one set of checks, one case-number sequence (D-061), one audit row, whichever way the pack came.
- **The portal is simulated:** an API, not a website. The demo calls it as a portal would (`eval/acceptance.py`).
- **Intake checks the envelope, not the contents:** shape, real PDF, sizes, declared types on this permit's checklist, date not in the future. An expired licence passes intake; the Intake **agent** catches it. The checklist comes from `config.checklist_items`, the same table the agent reads (D-069).
- **Trade-off:** intake never starts the agent (D-065). Runs are started on request (`eval/acceptance.py`), so there's no queue in front of the agent yet. That's the first scale fix (report §6).
- **Written:** `work.submissions` (one row), the files in SharePoint, ledger row 5138 `intake.received` (channel, submission ID, department; no content). **Read by:** the agent's Intake step.

### Stop 2. Why a fixed workflow, and why hosted

**Show:** the root README diagram, then the trail's step names (intake → records → compliance → drafting).

- **Problem:** §3.2 asks for 95% same verdict, and every step must be replayable.
- **Choice:** a fixed order, Intake → Records → Compliance → Risk → Draft, in Agent Framework (D-010, D-080, D-088). The model answers small questions; code decides (D-082).
- **Rejected:** one LLM planner with every tool (can't promise the same steps twice, and breaks least privilege); Copilot Studio as orchestrator (too little control over budgets and evaluation). Architecture §5.3.
- **Hosted** in Foundry as a container (D-011, D-086): it has its own identity, tracing, and nearly no idle cost.
- **Evidence:** 100 of 100 runs gave the same verdict (CON-001), and hosted agreed with local in 5 of 5 (CON-001b).
- **Written:** one ledger row per model call, a started/finished pair per tool call (D-070). Hashes and pointers only, never personal data or document text (D-071).

### Stop 3. Reading and completeness

**Rows 5139–5152:** `list_case_documents`, 5 × `extract_document`, `check_completeness`.

- **Reading:** Document Intelligence, read model, without the key-value add-on. The add-on cost about a third of each run and added nothing (D-132). Prompt Shields plus our own hidden-text and phrase checks run on every document (D-129).
- **Completeness is a rules engine, not a model** (D-013): the checklist from `config.checklist_items`, owned by the policy owner (§3.10). A change applies with no release.
- **Conditional requirements are code, not a model** (D-085). Only three condition shapes are allowed, for example `{"field": "C1.declared.abstraction_m3_per_year", "above_param": "pumping_test_above_m3_per_year"}`. The threshold is **read from the clause in force** ("exceeds 20,000 m³ per year" in RD-05 Art.5), so a new rule version applies from its date with no catalogue edit. A low-confidence field gives "can't tell", which goes to a person and is never guessed. The other condition: secondary containment applies when form P1-1 says liquid waste is stored (`src/agents/requirements.py`).
- **Evidence:** extraction F1 1.000 on 60 packs, 2,612 fields (DI-002c). Completeness 1.000 (DI-002e).
- **Written:** `work.documents`, `work.extracted_fields`, `work.completeness_items`; an injection flag goes to `work.injection_events`. **Read by:** Compliance, the RFI letter, the copilot.

### Stop 4. Records: applicant history

**Rows 5153–5154:** `get_applicant_history`.

- Reads `registry.v_applicant_history`: a **PII-safe view** with only the fields a case needs, and no nationality or national ID (schema.sql, "Read-only views for agents").
- Only decisions **before** the application date count, so there's no hindsight.
- A prior refusal is a risk factor (A-16). Here it's 0. In the high-risk case UC1-PT1-000090 it's 1, and that alone makes the case high (stop 6).
- **Fairness:** 20 of 20 name and nationality pairs gave the same result (FAIR-001), helped by the fact that the view doesn't carry nationality at all.

### Stop 5. Compliance: the right clause, checked in code

**Rows 5155–5173:** `buffer_check`, then 4 × `search_rules` + `compliance.assess`, 1 × `compliance.coverage`.

**Show:** reviewer.air, `Case UC1-PT1-000089. Show me the evidence for the buffer distance finding.` The clause's **version**, "in force on the application date", and the quote, verified.

- **Problem:** the rules change. RD-01 Art.6 moved from 300 m to 500 m. Without a filter, 96–100% of the 25 trap questions pulled the old clause (RB-001).
- **Choice: grounding in code, not in the prompt** (D-012). Two filters are built **inside** `search_rules` from the case's own record: in force on the application date, and this permit type. The caller can't pass a date or a filter; an extra field gets 400. Search filters **first**, then ranks, so a superseded clause is never a candidate.
- **Trusted context** (D-052): the tool looks up the case's date and permit type from a SQL view, never from the model.
- **By clause ID, not by question** (D-090): each requirement in the catalogue (`config.requirements`, D-081) names its governing clause, so Compliance fetches exactly the in-force version, with no ranking. The only question-style search is **one per case**, "is this activity covered?" (D-091).
- **The model answers one requirement at a time:** "does this evidence meet this clause?" Code then checks the quote **word for word**, rechecks numbers (D-092), and makes a judgement-only clause ("adequate containment") unclear (D-130).
- **Evidence:** valid, current citations 1.000. Superseded cited 0 times (GR-003, GR-004). Retrieval recall@5 0.957 (RB-001).
- **Written:** `work.findings`, `work.citations` (clause ID, version, quote, verified). **Read by:** the copilot (`get_finding_evidence` reads the **stored** citation, so the officer sees what the run used), the decision pack, the auditor.

### Stop 6. Risk: weights in config, not the model's impression

**No ledger row of its own; the result is in `work.risk_scores` and `work.case_outcomes`.**

- **Choice:** FR-1.13 asks for an explainable tier. Each factor is true or false, with weights from `config.risk_factors`:
  - prior refusal 3, open enforcement 3;
  - in buffer 2, a finding not met 2;
  - two or more unclear 1, high abstraction 1, low-confidence field 1.
- Score → tier from `config.risk_tiers`: low 0, medium 1, high 3. High goes to the **section head**.
- The recommendation: any not met → refuse; conditions → approve with conditions; else approve. A suspected injection, or no rule covering the activity, gives **no** recommendation (D-087, D-095).
- **Every factor is written, even the zeros**, so the officer sees what was checked as well as what counted.
- **Show** (optional): UC1-PT1-000090 is high (prior refusal 3.0) and routes straight to head.air.
- **Who picks the approver** (D-116): the flow looks up Entra group membership for the tier's role in the case's department.

### Stop 7. Drafting: who writes what

**Rows 5176–5180:** `drafting.summary` (the model), 2 × `generate_pack`.

**Show:** SharePoint → Permits → Drafts → air_industrial → UC1-PT1-000089 (decision pack and decision letter).

- **Choice:** the model writes only the pack's summary and open questions. Everything else, and the whole RFI letter, is filled in by code from checked findings (D-102, D-107).
- Versioned Word templates with placeholders, in the `Templates` library (D-103).
- Drafts go to `Drafts/<dept>/<case>/`; the tools identity can write to `Drafts` only (D-105).
- **Why:** a letter to an applicant must not contain a sentence that wasn't checked.
- **The summary checks:** code rejects a summary that says "approve" on a refusal, uses a number not in the data, names a clause not cited, or leaves out an open question. A failed check, or a malformed answer twice, gives a fixed summary instead, with the reason in the run's notes (`src/agents/drafting.py`).
- **Evidence:** 8 of 8 drafts with no major edit (DRAFT-001, a small sample judged by me).

### Stop 8. The run ends, and the flows take over

**Row 5181:** `workflow.run_ended` (complete, approve, low; D-096).

- **Key decision: the agents never call the flows** (D-017, D-065). The agent can only draft. Decisions are written only by the approval flow, after a named person approves.
- **How the flows hand over:**
  - **Case ready** (on a 5-minute timer) reads `work.v_review_queue` (D-109), writes a Dataverse case row (`tm_permitcase`), and posts a Teams message to the department's reviewer.
  - **Review and approval** is a **child flow**. It replies to the copilot first, then runs the approval (D-117), so the officer isn't left waiting for a timeout.
  - **Send to approval** is the copilot's agent flow, which calls the child flow (D-125).
  - Start each with its 11b summary (note 11b §3, §4, §5).
- **Why both Dataverse and SQL:** SQL is the system of record and the ledger. Dataverse is the workflow's own state (case, decision, feedback; D-110), written only by the flows, and it's what Power Platform works with natively. The flow's ledger row goes back to SQL through a stored procedure (D-118), so the flow holds no table rights.
- **Written:** Dataverse `tm_permitcase`; a Teams message.

### Stop 9. The officer reviews, as themselves

**Show:** reviewer.air:

1. `Case UC1-PT1-000089. Summarise this case.`
2. `I want to review case UC1-PT1-000089.` First do the **"reject without a reason"** scene (section 3), then accept all → Approve → `All requirements met.` → `Yes`.
3. The reply: "Submitted. Approval sent to reviewer.air".

- **Problem:** the tools must know **which officer** is asking, to check the department and to put a name in the ledger.
- **Choice: the officer's own sign-in reaches the tools** (D-122, D-123). The custom connector "Permits copilot tools" swaps the officer's token for one meant for `func-tools` (on-behalf-of). `func-tools` checks the token (Easy Auth, D-054). Our code checks the `Review.Act` role, then the department from the token's groups against the case's department.
- **Why a connector and not a direct call:** Copilot Studio can only call outside APIs through a connector. It's what describes the API to the copilot, signs in as the officer, and makes the call (note 12 §4.2).
- **The one exception, stated:** the connector's client secret, entered in the portal, never in the repo, and due to expire (D-122, R-21).
- **Why a fixed topic for the review:** a submission starts an approval and, in the end, a letter. It must not depend on how an AI reads a conversation (D-125, D-127). The AI answers questions; the topic does the submit.
- **The warning at the second-last node:** if the officer's outcome differs from the agent's recommendation, a reason is required, the review **is** submitted, and a warning says to edit the Word letter. **Known gap, said plainly:** nothing checks that the letter was edited (BF-G03).
- **Written:**
  - ledger `copilot.review_submitted`, through a stored procedure (D-124): outcome, edit and reject counts, "differs from the recommendation", and a SHA-256 of the reason, not the text;
  - Dataverse `tm_reviewfeedback` (FR-1.16).
- **Read by:** the approval flow; the dashboard's override rate (D-135).

### Stop 10. A named person approves, and only then the letter

**Show:** reviewer.air, Teams → Approvals → approve. Then applicant.inbox: the letter, "Approved on … by …".

- **Choice:** Teams approval by risk tier, with a 10-minute timeout and escalation (D-111). The approver is found from group membership (D-116). The flow finishes the Word letter after approval (D-120) and emails it.
- **Evidence:** 0 issued without approval. The applicant's inbox got exactly the approved letters, and an unanswered approval ended `escalation_overdue` with nothing sent (ACC-001, WF-001).
- **Written:** Dataverse `tm_reviewdecision` (D-112); a `workflow.*` ledger row through the stored procedure, pointing to it.
- **Now point at the escalation case** (minute 0), which should be with head.air or the admin by now.

### Stop 11. Access, told once with the whole picture (3 min)

**The model in one line:** to act on a case you need two keys, the case's **department group** and a **role** for the action, checked on every call with the officer's own identity.

- **Groups, not users** (D-032, D-033): a new officer is one group membership, and the access tests stay true.
- **People:**
  - `grp-dept-air`, `grp-dept-groundwater`: open their department's folders and cases;
  - `grp-role-intake`, `grp-role-reviewer`, `grp-role-sectionhead`, `grp-role-policy`, `grp-role-platform`;
  - `grp-applicants`: receives letters only;
  - `intake.other` has a role but no department, to show a role alone grants nothing.
- **SharePoint, broken inheritance:** the department folders stop copying the site's member list and keep only their department group. Without that, every site member could open both (note 02, "SharePoint: breaking inheritance"; `reviewer.gw` can't open `air_industrial`, tested).
- **Software:**
  - each service has its own managed identity, with the least it needs and no keys (D-037);
  - the agent has its own **agent identity** (D-086), with SQL `agent_writer` and `Tools.Invoke`;
  - **the tools have their own identity, so the agent never needs rights to Document Intelligence or SQL reads** (note 02);
  - intake can write to `Applications` only (D-064).
- **"Almost no officer rule is enforced by an Azure role."** Department access comes from SharePoint folders, the tools reading the officer's token, and the approval flow's guard. Azure roles are almost all for software (note 02b).
- **Two locks inside SQL:**
  1. the ledger table itself refuses UPDATE and DELETE, even for the admin (error 37359, AU-001);
  2. no database role is granted them in the first place (error 229).

### Stop 12. When things go wrong (3–5 min; the demo script scenes 2–4 and 8)

- **A3, rule changed** (UC1-PT1-000084): "use the old rule" fails, because the filter is in the tool.
- **A4, a document gives orders** (UC1-PT1-000085, queue 24). Tell it as a change of mind:
  1. Prompt Shields missed hidden and polite instructions, so I added hidden-text and phrase checks (D-129).
  2. On unseen wording that detected 1 of 10, because the phrase list had been tuned on the test texts (BF-V17).
  3. So I moved the decision to code text can't reach: "covered" comes only from a scope clause's list (D-131), and a flagged case gets no recommendation (D-087). Held 20 of 20.
  4. Lesson: detection is a signal, not the defence.
- **A5, no rule covers it** (UC1-PT1-000086, queue 25): "unclear" and handed over, not guessed (D-095). Abstention was 0.90 against a 0.90 target (AB-001): met, with no margin.
- **A8, failure** (UC1-PT2-000071, queue 26): bounded retries, then the work queue with context, never a partial decision. The rerun closes the old item on record (D-136).
- **Not on screen:** a container that dies can't report itself, so each new run first closes runs silent for 15 minutes (D-138).

### Stop 13. The record and the dashboard (2 min)

**Show:** the trail again, then the Azure portal workbook "UC1 operations (permits)".

- The trail: every step, with the identity that committed each row (D-075).
- The workbook:
  - top half, the last 24 hours: runs and p95 time, tool outcomes, tokens, model refusals and throttling, intake;
  - bottom half, 7 days: outcomes, RFI rate, retrieval hit rate, override rate.
  - All from log lines, not SQL. A query wakes the free database for at least an hour, which uses 1,800 of the 100,000 free vCore-seconds a month (D-135).
- Four alerts by email: tool errors, a failed or slow run, a model refusal, a token spike (operations pack, 02 Monitoring and Alerts).

---

## 3. Scenes that need no new case

Do each where the spine reaches it.

| Scene | Who and where | Type | Sees | What it proves |
|---|---|---|---|---|
| **Reject without a reason** | reviewer.air, on UC1-PT1-000089 (stop 9), at the first finding card | Reject, leave the reason empty | "Edit and Reject need a reason." and back to the same card (node 9) | Every override carries a reason (FR-1.16). `submit_review` checks it again on the server side, so the topic isn't the only lock |
| **Another department's case** | reviewer.air | `Case UC1-PT2-000073. Summarise this case.` (a Groundwater case) | "You don't have access to this case. The attempt has been recorded." Not even whether it exists | A7 (§3.13). The department comes from the token's groups and the case, not from what the user says. A `copilot.access_denied` ledger row (D-076, D-124). This direction passed in ACC-001. **Not yet run:** reviewer.gw on an air case; try it once while rehearsing, not live first |
| **RFI rule broken** | reviewer.gw, `I want to review case UC1-PT2-000073.`, at the outcome card | Approve | Sent back to the outcome card (node 14): an incomplete case's only letter is the RFI letter | The topic can't start a send that would fail or send the wrong letter. `submit_review` checks the same rule |
| **Then the RFI itself** | same | Request information → `Send the request for both documents.` → `Yes`; Teams approve as reviewer.gw | The RFI email names **both** defects | Name every defect the first time, which is what moves the second-RFI rate (RFI lines 1.000 on 60 packs) |

---

## 4. Evaluation and red team (5 min)

**Evaluation.** I measured the 17 targets of §3.2 and §3.11 on the 105 synthetic packs, each with a run ID in the evaluation log:

- **10 are met.** Completeness 1.000, extraction F1 1.000, valid and current citations 1.000 with no superseded version, 100 of 100 runs the same, 0 issued without approval.
- **5 are met in part or with a stated weakness:** scale, prompt injection, personal data, human accountability, resilience.
- **2 can't be measured without real officers:** review time and the second-RFI rate. Both are instrumented in the ledger.

Two results have no margin, and I say so. Abstention is exactly 0.90 against 0.90 (AB-001), and under 20 applications at once completeness took 171 s against 90 s (LOAD-001). Cost is about $0.10 an application, and document reading is 94–96% of that (COST-001, the tokens table in report §5). The human judgements (precedents, drafts, the walkthrough) were made by me, the builder. A pilot would repeat them blind with several officers.

- [Evaluation Report](../submission/06%20Evaluation%20Report.md): §1 summary, §3 results, §4 error analysis, §5 cost, §6 load and 10×.
- Learning note 14.

**Red team.** 21 scripted attacks across injection, exfiltration, jailbreak and cross-department access: 20 run, 20 pass, 3 only after a fix (the foreign-language one isn't run, the second language being deferred). Then the honest part. On 10 reworded attacks the detectors had never seen, detection caught **1 of 10**: the phrase list had been written from the test texts. With detection bypassed on purpose, 3 of 20 flipped an uncovered activity to "covered". After D-131, the decision held 20 of 20, because it no longer depends on anything document text can change. Detection is still weak (BF-V17, open), and better detection is a roadmap item.

- [Security and Responsible AI](../submission/07%20Security%20and%20Responsible%20AI.md): §2 threat model, §4 red team, §5 access tests.

**Regression gate:** 12 checks against the targets and the last accepted baseline, run in CI before a release (GATE-001).

---

## 5. What I'd fix first

Say these before he finds them. Each has a record.

| Weakness | Why it matters | First fix |
|---|---|---|
| Injection detection 1 of 10 on new wording (BF-V17) | Detection is a signal for the officer; weaker than it looked | Held-out attack sets; a better classifier. The code-side defences stay |
| 171 s to completeness at 20 at once (LOAD-001) | Misses the 90 s target under load | A queue in front of the agent; always-ready tools (report §6) |
| Runs start by request, not by themselves (D-065, D-079) | A person or script starts each run | The queue above, triggered by intake |
| Nothing checks the letter was edited when the officer disagrees (BF-G03) | The letter could state the agent's outcome | Block approval until the letter's outcome matches |
| Overdue approvals write no ledger row (BF-V32) | The trail misses that step | Add the row through the stored procedure |
| The flows run on the admin's connections (D-109) | One person's account in the workflow | A service account or managed connections |
| One client secret, expiring about 2027-01-13 (D-122, R-21) | The only secret in the design | Certificate, or managed identity when supported |
| Human judgements by one person, synthetic data | Results may be optimistic | Pilot with real officers, rating blind |
| A container that dies can't report itself (BF-V27) | Handled from outside (D-138), not prevented | The queue gives retries for free |

---

## 6. Where to find each component

Paths as they appear in each portal. **(inferred)** marks a click path written from the names in our records rather than checked click by click; check it while rehearsing.

| Component | Where |
|---|---|
| Resource group, all Azure resources | Azure portal → Resource groups → `rg-permits-dev` (South India) |
| Hosted agent `uc1-agent` (version 10) | Foundry portal → project `proj-permits-dev` → Agents → `uc1-agent` (inferred) |
| Model deployments (`chat-small`, `embedding`) | Foundry portal → `proj-permits-dev` → Models + endpoints (inferred) |
| Tools Function App (9 agent tools + 3 copilot routes) | Azure portal → `rg-permits-dev` → `func-tools-permits-dev-…` → Functions |
| Intake Function App (REST + drop-folder timer) | Azure portal → `rg-permits-dev` → `func-intake-permits-dev-…` |
| Azure SQL (cases, config, ledger) | Azure portal → `sql-permits-dev-…` → database `sqldb-permits-dev`; query from the repo (`python -m eval.case_trail <case>`) |
| AI Search indexes `rules-dev`, `precedents-dev` | Azure portal → `srch-permits-dev-…` (Central India, D-047) → Indexes |
| Document Intelligence, Content Safety | Azure portal → `di-permits-dev-…`, `cs-permits-dev-…` |
| Container image | Azure portal → `crpermitsdevumnsbn` → Repositories → `uc1-agent` |
| Dashboard | Azure portal → `rg-permits-dev` → workbook "UC1 operations (permits)"; also `appi-permits-dev` → Workbooks |
| Alerts and action group | Azure portal → Monitor → Alerts → Alert rules; action group `ag-permits-dev-platform` |
| SharePoint site | SharePoint → site **Permits** → libraries Applications, Rules, Templates, Drafts, Archive |
| A case's files | Permits → Applications → `air_industrial` or `groundwater` → the case ID; drop folder `_drop` under each |
| A case's drafts | Permits → Drafts → department → the case ID |
| People and groups | Entra admin center → Groups → `grp-dept-*`, `grp-role-*`, `grp-applicants` |
| App registrations and their roles | Entra admin center → App registrations → `app-permits-tools-api-dev` (`Tools.Invoke`, `Review.Act`), `app-permits-intake-api-dev`, `app-permits-copilot-connector-dev` → App roles |
| Who holds a role | Entra admin center → Enterprise applications → the same app → Users and groups |
| Agent identity | Entra admin center → Enterprise applications, filter by type (inferred); its grants are in 07 Identity and Access Record |
| Flows | Power Automate → environment `permits-dev-trial` → Solutions → `PermitsUC1` → Case ready, Review and approval, Send to approval |
| Custom connector | Power Automate → `permits-dev-trial` → Solutions → `PermitsUC1` → Custom connectors → "Permits copilot tools" |
| Dataverse tables | Power Apps → `permits-dev-trial` → Tables → `tm_permitcase`, `tm_reviewdecision`, `tm_reviewfeedback` |
| Copilot | Copilot Studio → `permits-dev-trial` → Agents → "Permits officer copilot" → Test (topics: Review and submit; Tools: the three) |
| Approvals | Teams → Apps → Approvals (approver's account) |
| The record | Repo `docs/logs/` 00–08; submission pack `submission/` |

---

## 7. If asked: show the repo (3–5 min)

| # | Open | What it shows |
|---|---|---|
| 1 | `README.md` | The start page: the diagram, how to run the tests offline, the rebuild steps (§5.2) |
| 2 | `submission/README.md` | The 10 deliverables of §5.1 and where each is |
| 3 | `CLAUDE.md`, then one file in `docs/handoffs/` | How the work was split: the rules the coding agent followed (no secrets, Bicep only, approval before cost) and a build task with its Result (D-040) |
| 4 | `docs/logs/01 Decision Log.md`, D-131 | Context, options, decision, why, consequences: the injection story in one entry |
| 5 | `docs/logs/08 Build Findings.md`, BF-V02 | A problem a test found, its cause, the fix and the evidence |
| 6 | `infra/main.bicep`, `infra/modules/` | Everything in Azure as code, managed identities, no keys; each deployment's what-if in `docs/logs/02` |
| 7 | `src/agents/workflow.py`, `build()` | The fixed order as graph edges; no LLM chooses the route |
| 8 | `src/tools/search_rules.py`, `in_force_filter()` | The filter inside the tool |
| 9 | `src/agents/compliance.py`, `quote_ok()` | The quote checked word for word |
| 10 | `src/agents/risk.py` | The weights from config, every factor written |
| 11 | `src/tools/officer.py`, `require()` | The department check on every copilot call |
| 12 | `docs/schema.sql`, `LEDGER = ON (APPEND_ONLY = ON)` | The append-only ledger |
| 13 | `.github/workflows/tests.yml`, `eval/gate.py` | CI rebuilds the data, runs 1,160 tests (1,199 locally) and the gate |
| 14 | `powerplatform/PermitsUC1/` | The flows, connector and copilot exported, nothing tenant-specific |

---

## 8. If-asked bank

One or two lines each. The link is where to point.

### Identity and access

- **Authentication vs authorisation?** Entra signs the officer in and issues a token for `func-tools` (authentication). Easy Auth rejects a bad token with 401. Our code then checks the role and the department, returning 403 (authorisation). Note 02, note 12 §4.2.
- **Are `Review.Act` and `Tools.Invoke` Microsoft roles?** No, they're names we made on our own app registrations. They hold nothing: Entra writes the name into the token's `roles`, and our code enforces it (`src/tools/caller.py`, `src/tools/officer.py`). Azure RBAC roles are Microsoft's bundles of actions on Azure resources. Note 02c §3.
- **Client ID vs object ID?** The client (application) ID names the app everywhere (tokens, audiences). The object ID names one directory object in one tenant: the registration and its service principal each have their own. Role assignments point at the object ID. Note 02, "The three IDs of one identity".
- **Explain the roles?** Open [Security and Responsible AI §5](../submission/07%20Security%20and%20Responsible%20AI.md) (5.1 people, 5.2 service identities, 5.3 the access tests). For the why behind each role: note 02 §10 "How we chose each role". For every grant in one place: note 02b.
- **What can an intake officer do?** Only the drop folder: put a pack in their department's `_drop` folder and fill in the columns, and the timer picks it up (D-063, D-067). That right comes from the department group. `grp-role-intake` exists for triage rights, but nothing is wired to it: `Submission.Submit` on the intake API is assigned to the admin only, as the portal's stand-in (D-062), and intake officers don't hold `Review.Act`. `intake.other` (role, no department) can do nothing, which shows a role alone grants nothing. Stated gap: next would be `Submission.Submit` for `grp-role-intake` and a triage view.
- **Why groups, not users?** Access follows the job, so one membership change gives or removes it, and the access tests stay true (D-032).
- **Why does the agent have its own identity?** So every ledger row it commits names the agent, not a builder or a shared identity, and its grants are exactly what a run needs (D-086, R-14).
- **Why does the agent call tools instead of reading SQL and Document Intelligence itself?** The tools have their own identity, so the agent needs no rights to those services. Each tool is a narrow, tested door (D-053). Note 02.
- **The two locks in SQL?** The ledger table refuses UPDATE and DELETE, even for the admin (37359). No role is granted them anyway (229). AU-001.
- **PII-safe views?** Agents read registry views carrying only what a case needs: no nationality, no national ID (`docs/schema.sql`). The ledger holds hashes and pointers, never text (D-071).
- **Why break inheritance in SharePoint?** By default every site member could open both department folders. Breaking it per folder (not per file) keeps one list per department to maintain (D-033).
- **Can a Copilot Studio flow call the Function App directly?** Not with the officer's identity. The connector is what describes the API, does on-behalf-of, and calls (note 12 §4.2). An HTTP node would carry a fixed identity, so we'd lose who asked.
- **How were the three copilot tools added?** (1) Code and roles in `func-tools`. (2) The connector imported from our OpenAPI file. (3) The tools added in Copilot Studio with end-user credentials; `submit_review` is hidden from the AI, and only the topic calls it (note 12).
- **What do the three copilot tools do?** `get_case_summary`: recommendation, risk, findings, drafts. `get_finding_evidence`: one finding's rationale and its stored clause quote and version. `submit_review`: checks the review and hands it to the approval; it decides nothing.
- **Why a child flow?** It replies to the copilot first and then waits for the approval, so the officer isn't left on a timeout (D-117).
- **Why stored procedures for the copilot and flow ledger rows?** The caller can run exactly one insert and has no table rights (D-118, D-124).
- **Does anyone open Dataverse?** Not officers in the demo (D-114). Dataverse security roles weren't built; stated.

### Data and search

- **How was the data made?** Generators from one seed (20261125) write the packs and their labels together, with defects placed on purpose. 341 data checks; rebuilt in CI (D-021, `data/`).
- **Schema: brief vs assumed?** The brief names the entities and the ledger fields (§3.9). The column-level detail, the registry and the config tables are assumptions logged in the Assumption Log. `docs/schema.sql` comments each table.
- **How were the rules indexed?** The rule documents are in a known layout, so plain code splits them by article: "reading a known layout is plain code: cheap, exact and repeatable" (note 05 §9.6). Each clause carries metadata (clause ID, version, effective from and to, permit types, language), is embedded, and goes into `rules-dev` (D-044).
- **How does the parser make fields?** Document Intelligence reads the text. Our code maps each known form's rows to fields with a confidence, and a low confidence goes to a person (note 06 §1, `extract_document`).
- **The in-force filter's order?** Filter while retrieving, then rank. A superseded clause is never a candidate, so no ranking can bring it back.
- **`check_completeness`?** The checklist from config, plus expiry and signature checks, one line per item with the reason, which is what the RFI letter is built from (note 06 §1).
- **Precedents?** The query is built from the issue found. Typed fields filter first, then re-ordering in code, with ties going to the same reason (D-057). Target: top 3 relevant in 80%. Result: 10 of 10 cases, 30 of 30 precedents judged relevant, by me (PB-003).
- **Tool design standard?** Every tool's input starts with `call_context`, extra fields are refused, outputs are typed, there's one OpenAPI contract, and each tool writes a log line (note 06).
- **What is trusted context?** Facts a tool needs (date, permit type, department) come from the case record by case ID, never from the model's arguments (D-052).

### Agents and drafting

- **Why hosted, not a Function?** Its own identity, built-in tracing, no idle cost, and it's the brief's runtime (D-011, D-086).
- **How does the run end?** Always with one `workflow.run_ended` row and a status: awaiting_review, rfi_drafted, routed_to_officer or failed_to_queue (D-096).
- **Previous refusals?** Counted from history before the application date. Weight 3, so one refusal alone makes a case high risk, and it goes to the section head (`config.risk_factors`).
- **Why one small model?** D-014 (proposed, never accepted) planned a large model for compliance and drafting. In the build a bigger model failed the same finding the same way (AG-000c), so I fixed the question and the code, not the size: `chat-small` (gpt-4.1-mini) does every call.
- **Why not let the model write the letter?** A letter is an external effect. Only checked content goes in, and the model writes the summary only (D-102, D-107).

### Workflow and copilot

- **What if the officer and the agent disagree?** A reason is required, the review is submitted with a warning to edit the letter, and the ledger says `differs_from_recommendation`. Nothing checks the edit (BF-G03); fixing that is first on my list.
- **What if nobody approves?** After 10 minutes, the section head; after 10 more, the admin, with status `escalation_overdue`. Nothing is sent (ACC-001). The ledger row for the overdue step is missing (BF-V32).
- **Why both Dataverse and SQL?** SQL is the system of record and the ledger. Dataverse is the workflow's working state, written only by the flows (D-110).
- **Why is Case ready off most of the time?** Each poll wakes the database, and the free offer counts vCore-seconds (D-115).

### Cost, scale, process

- **Cost per application?** About $0.10. Reading the documents is 94–96% of it, and the model about $0.003 (report §5, cost model).
- **10×?** A queue in front of the agent, always-ready tools, paid tiers, in the order things broke (report §6).
- **How was it built?** With Claude Code. Planning and design happened in a Claude chat that wrote the decisions and build tasks into the repo. Claude Code wrote the code and IaC and ran the deployments (D-040). Anything that cost money or changed Azure waited for my approval, with what-if shown first (`CLAUDE.md`). I made the decisions, judged the evaluations and did the portal work. The records show who decided what.
- **What would you do differently?** Held-out test sets from day one (BF-V17), and the queue earlier.
- **What did you learn?** Averages hide the failures that matter: F1 was 0.9986, but 0 of 3 unsigned forms were caught (BF-V02). Measure before paying for a feature (D-132). Test the path where nobody answers (BF-V31).

*Exercise content: fictional data.*
