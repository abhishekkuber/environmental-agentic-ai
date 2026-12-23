---
tags: [projects/tm-assessment, learning, power-platform, copilot-studio, identity, obo]
aliases: [Copilot Studio, Part G, officer copilot, on-behalf-of, OBO]
created: 2026-12-14
updated: 2026-12-23
---

# Copilot Studio: the officer copilot

> **TL;DR:** Part G gives the officer a **copilot** in Copilot Studio. They ask about a case in their own words, see why each finding was made with the exact rule quote, mark each finding accept, edit or reject, and submit. Submitting starts the approval from Part F. The copilot calls our tools **as the officer** (on-behalf-of), so the tools refuse another department's case and record who asked. **Status (2026-12-15): done.** Two real reviews went from the copilot to a sent letter (CP-001): a low-risk case approved by the reviewer, a high-risk case with one finding rejected and approved by the section head. Everything is exported into the repo (G7).

Prerequisites: [[06 Tools]] (how a tool is built, `func-tools`, Easy Auth); [[02 Identity and Access]] (app registrations, app roles, tokens); [[02c Identities Map]] (every identity in the project on one picture); [[11 Approval and Dataverse]] (what happens after submit).

---

## 1. What Part G builds and why

- **Brief:**
  - FR-1.15 (Must): an officer copilot in Copilot Studio for "case summary, 'why' questions, evidence drill-down and accept, edit or reject actions"; the officer completes a review without leaving it.
  - FR-1.16: edits and rejection reasons as structured feedback.
  - A7: an officer from another department is refused and the attempt is logged.
  - §3.10: the officer's identity reaches the tools.
- **In the building analogy** ([[01 Microsoft Cloud Basics]]):
  - The agents are the clerks who prepared the file.
  - The copilot is the **reading-room desk** where an officer studies it and signs a review sheet.
  - The desk can't approve anything: the signed sheet goes to the registry office (Part F).
  - The desk only opens files from the officer's own department: the door reader checks their badge.

### 1.1 Where Part G sits in the whole system

Phase 3 builds one application's path end to end. Part G fills the one gap a person still had to bridge by hand:

| Part | Who acts | What they do |
|---|---|---|
| B: intake | Applicant (simulated portal) | Submits a pack; a case is created |
| D–E: agents | Hosted agent, as itself | Reads documents and rules; writes findings, risk and drafts |
| **G: copilot** | **Officer, as themselves** | **Reads the agent's work, questions it, accepts, edits or rejects; submits** |
| F: approval | Approver in Teams; flows | Approves; the letter is finished, sent, archived; the decision is recorded |

- Before Part G, the officer's review was six values typed into a flow by the builder. After Part G, a real officer does it, in their own name.
- The running order of the agent, the three flows and the copilot, with why each joint is built that way: [[11b Power Automate]] §1.3.
- The **same tools API** now serves two kinds of caller: the agent (machine, app-only token) and the officer (person, delegated token). Roles keep them apart. Part G adds the person's side.
- The **audit ledger** used to hold what the agents did and what the approver decided. It now also holds what officers *looked at* and *submitted*, so a replay shows the whole chain: agent finding → officer's view and verdict → approver's decision (FR-1.19).

## 2. New words

| Term | What it is | In our project |
|---|---|---|
| **Copilot Studio** | Microsoft's tool for building chat agents on the Power Platform. Its agents live in an environment, like flows | The officer copilot, in `permits-dev-trial`, test pane only (D-004) |
| **Test pane** | The chat panel beside the agent editor, used to try the agent without publishing it | Where every Part G run happens; publishing needs a paid licence (D-004) |
| **Topic** | A fixed conversation path: trigger phrases, then questions, messages, cards and tool calls in order | Review and submit (D-127) |
| **Generative orchestration** | The agent's model reads the question, picks which tool to call, and words the answer from the result | Questions about a case (D-127) |
| **Custom connector** | A Power Platform adapter for our own API, built from its OpenAPI description, with its own sign-in settings | The copilot's door to `func-tools` (D-121, §4.2) |
| **Delegated token** | A token that says "this app acts for this signed-in person": it names the person and carries their roles | What the copilot's calls carry |
| **App-only token** | A token for an app acting as itself, with no person | What the hosted agent's calls carry |
| **On-behalf-of (OBO)** | An OAuth step: an app that holds a person's token swaps it for a token to another API, still in that person's name | The connector swaps the officer's token for one to the tools API (§4.2) |
| **Cross-geo model** | Learn's label for a Copilot Studio model that may process prompts outside the environment's region | Every model offered for India (D-127) |

## 3. The decisions

| ID | Decision | Why, in one line |
|---|---|---|
| D-121 | Three new tools on `func-tools`, reached through one custom connector | Same contracts, tests and ledger as the agents' tools; the data is read for the officer, not for the maker |
| D-122 | The connector signs in as the officer, with **one client secret** (an exception to D-037) | Learn documents only a secret for this connector setup. The secret has a 30-day expiry and is pasted by the admin straight into the connector |
| D-123 | New app roles: `Review.Act` for the copilot tools, `Dept.AirIndustrial` / `Dept.Groundwater` for the department, all assigned to groups | Officers can't call the agents' tools and agents can't submit reviews. Role names need no group IDs in config (updated in G1) |
| D-124 | Every copilot call writes a ledger row through `audit.record_copilot_event` | A7's "the attempt is logged", in the same ledger a replay reads (FR-1.19) |
| D-125 | Submit = `submit_review` checks, then the flow `Send to approval` calls Part F's "Review and approval", which checks the department again | The officer passed on is the one the token proves; keeps D-117 (reply within 100 s) |
| D-126 → D-127 | Generative AI for questions, a fixed topic for review and submit, a stated residency exception | FR-1.15 and R1 ask for a real copilot. The agents' models already process outside India under D-042, and the brief allows a stated exception |

> [!warning] D-126 was superseded on the same day. The first choice was fixed topics only, on residency grounds. It missed that D-042 already accepts the same kind of exception for the agents' models.

## 4. Identity: how the officer's name reaches the tools

### 4.1 Two kinds of caller, one API

| | Hosted agent (Part D) | Officer copilot (Part G) |
|---|---|---|
| Who signs in | The agent's own Entra identity | The officer (`reviewer.air`) |
| Token type | App-only | Delegated |
| Role in the token | `Tools.Invoke` | `Review.Act` and `Dept.AirIndustrial` (from groups) |
| Tools it may call | The nine agents' tools | The three copilot tools |
| Checked by | `src/tools/caller.py` | `src/tools/officer.py` |

Both go through the same door: `func-tools`' built-in sign-in (Easy Auth) refuses a token not issued for the tools API.

### 4.2 The custom connector: where it lives and what it does

**Where it lives:** in the Power Platform, not in Azure: environment `permits-dev-trial`, solution `PermitsUC1`, name **Permits copilot tools** (now 0.13.3-1). The repo keeps the exported copy, with placeholders and no secret, in `powerplatform/PermitsUC1/Connectors/`. Its OpenAPI description is generated from the tools' own contracts (`powerplatform/copilot_openapi.py`, D-121), so it can't drift from what `func-tools` accepts.

**What it does:** it's the adapter between the copilot and our API, with three jobs. It **tells Copilot Studio what the API offers** (the three operations, their inputs and outputs, and descriptions the AI reads to choose a tool). It **signs in as the officer**: the officer's Copilot Studio token was issued for Copilot Studio, and `func-tools` refuses tokens meant for anyone else, so the connector swaps it on-behalf-of for a tools API token in the officer's name. And it **makes the call** with that token, returning the JSON to the copilot.

> [!important] Why a connector at all, and not a direct call to `func-tools`?
> A Copilot Studio agent can't call any web address as an AI tool: its tools come from connectors, flows, topics or MCP servers. Each way round the connector loses something we need:
> - **An agent flow with an HTTP action** calls as itself (the maker's connection, or a secret in the flow). The officer's name would travel as plain text, so anyone who could change it could claim to be any officer, and A7 would prove nothing. That's D-122's option (b), rejected (§2.6, §3.10). It's also a premium action, slower, and limited to 100 seconds.
> - **A "Send HTTP request" node in a topic** isn't a tool, so the AI couldn't choose it; every question would need a fixed topic (against D-127). It would also need the agent's own sign-in, with another registration and secret. Not built or tested.
> - **Copilot Studio's "REST API" tool** builds a custom connector for you behind the scenes (as far as we know), so it's the same thing with fewer clicks. We set the connector up by hand so the sign-in settings are explicit and land in the export.
>
> **What only the connector gives:** every call carries a token in the officer's own name and roles (so `func-tools` can refuse another department and the ledger records who asked), a description the AI can choose tools from, and one definition flows can reuse. **The price:** one client secret (D-122, R-21).

```mermaid
sequenceDiagram
  participant O as reviewer.air
  participant CP as Copilot
  participant CN as Connector
  participant E as Entra ID
  participant T as func-tools
  O->>CP: Summarise UC1-PT1-000013
  CP->>CN: get_case_summary, case UC1-PT1-000013
  CN->>E: swap the officer's sign-in for a tools API token
  E-->>CN: token in reviewer.air's name, roles Review.Act, Dept.AirIndustrial
  CN->>T: POST /api/tools/get_case_summary with that token
  T-->>CN: case summary JSON (Easy Auth, then officer.py check role and department)
  CN-->>CP: the same JSON
  CP-->>O: answer in plain words
```

To ask Entra for the swap, the connector shows the ID of its app registration (`app-permits-copilot-connector-dev`) and its one client secret. A managed identity can't do this: it exists only on our Azure resources and acts only as itself, never as a person. The secret can't act alone: the registration has only delegated permissions, so without a signed-in officer it gets nothing, and with one it gets exactly that officer's rights. That's why D-122 (Decision Log, accepted) allows it as the one exception to D-037; it expires about 2027-01-13 (R-21). The **connector** is the one shared definition; each officer's signed-in use of it is their own **connection**, made the first time they use the copilot.

**What OBO is not, in our design:** `func-tools` doesn't do a second swap. It reads SQL with its own managed identity (`id-func-tools-dev`). The officer's token answers *who is asking*; the managed identity answers *who reads the database*.

### 4.3 Roles through groups

- G2 step 1 (2026-12-14) added the roles and assigned them to groups:
  - `grp-role-reviewer`, `grp-role-sectionhead` → `Review.Act`;
  - `grp-dept-air` → `Dept.AirIndustrial`;
  - `grp-dept-groundwater` → `Dept.Groundwater`.
- Entra puts every role the person holds, directly or through a group, into the token's `roles` claim. Assigning a role to a group needs Entra ID P1, which Business Premium includes.
- A joiner or leaver changes only in Entra.
- The admin's own token didn't change (still `Tools.Invoke` only), because the admin is in none of those groups.

> [!example] What this means in practice
> - **Access is now managed in Entra, not in code.** To let a new reviewer use the copilot, add them to `grp-role-reviewer` and their department group. Their next sign-in carries both roles. Nothing is deployed and no code changes.
> - **The same groups govern everything.** `grp-dept-air` already decides who sees the air folders in SharePoint (`Drafts`, `Archive`) and who Part F picks as approver. Now it also decides which cases the copilot opens. One membership, one rule, everywhere (§2.6, §3.11).
> - **Who can call what, after G2:**
>
> | Caller | `Tools.Invoke` | `Review.Act` | Department role | Agents' tools | Copilot tools |
> |---|---|---|---|---|---|
> | Hosted agent | ✓ | | | ✓ | ✗ 403 |
> | Admin (builder) | ✓ | | | ✓ | ✗ 403 |
> | `reviewer.air`, `head.air` | | ✓ | Air | ✗ 403 | ✓ air cases only |
> | `reviewer.gw`, `head.gw` | | ✓ | Groundwater | ✗ 403 | ✓ groundwater cases only |
> | `intake.air`, `intake.gw` | | | ✓ | ✗ 403 | ✗ 403 |

### 4.4 Admin consent, and a command that lied

- **Consent** is the tenant's "yes" that an app may act for its users with a given permission. **Admin consent for all users** (`consentType: AllPrincipals`) means no officer ever sees a consent screen.
- For the connector, two delegated permissions were consented: the tools API's `user_impersonation`, and Graph `User.Read` for sign-in and basic profile.
- Delegated permissions never add rights. The connector can only do what the signed-in officer may do, and the tools still check `Review.Act` and the department.
- **How it went:** `az ad app permission admin-consent` returned with no error but created no grant; the read-back was empty twice. The script now writes the two grants directly in Microsoft Graph (`oauth2PermissionGrants`), as `app-ingest.sh` already did in Phase 2.
- **The lesson:** read back every tenant change. A silent success isn't proof.
- **What it means:** the connector can now ask for a token for any officer who signs in, without a consent screen. But it holds nothing by itself: with no officer signed in, it can do nothing, and with one signed in it can do exactly what that officer's roles allow.

## 5. The tools (G1, built)

> The tools, the Review and submit topic node by node, and the On Error topic are explained in [[12b The Review Flow]].

| Tool | Returns | Ledger row |
|---|---|---|
| `get_case_summary` | Latest run: ready for review or not; the agent's recommendation, risk tier, factors, findings with clauses, conditions, checklist gaps, draft links | `copilot.case_viewed` |
| `get_finding_evidence` | One finding: rationale, the document field it rests on, each citation with the quote exactly as checked, "quote verified", "in force on the application date" | `copilot.evidence_viewed` |
| `submit_review` | The officer from the token, the run ID in capitals, the feedback JSON the approval flow reads, any warnings | `copilot.review_submitted` (reason as a hash) |

- **Another department:** 403 `not_your_department` with no case data. Ledger `copilot.access_denied`, with the department asked for and the officer's departments.
- **The ledger row comes first.** If it can't be written, nothing is shown (503). No look at a case goes unrecorded.
- **What the copilot may read:** three SQL views in `infra/sql/copilot.sql` (`work.v_copilot_case`, `_findings`, `_details`) through the role `copilot_reader`. That role has no table grants and one procedure.

**Live in Azure (G2 steps 3–4, 2026-12-14):**
- The SQL views, the procedure and the role `copilot_reader` are in Azure SQL, with `id-func-tools-dev` its only member.
- `func-tools` 0.10.1 is deployed (0.10.2 since G4, with `feedback_text`; **0.13.3** live now, 2026-12-19). Smoke test: the copilot route with the admin's token (no `Review.Act`) gets 403, an agent route still gets 200, and no token gets 401.

**The review state comes from the ledger.** Found in the Azure read-back:
- A1 was approved in Part F, but its run in SQL still said `awaiting_review`: the decision lives in Dataverse and the ledger, not in `work.case_runs`. The copilot would have offered a decided case for review.
- The case view now reads the latest ledger row about the run: `not_submitted` → `submitted` (the copilot's row) → `decided` or `returned` (Part F's row).
- `submit_review` refuses a decided run. A `submitted` run can be sent again, so a failed flow run doesn't leave the officer stuck; Part F's guard still stops a second approval.
- The tools' identity can't read the ledger table itself. It reads the state through the view, because SQL lets a view use the tables its owner owns ("ownership chaining"). Checked in Azure as `id-func-tools-dev`.
- **What it means:** the ledger isn't only a record for auditors. It is the one place that knows a case's whole story across SQL, Dataverse and Teams, so the copilot asks it.

**Two cases found by tracing every path before building:**
- A run with no AI recommendation (A5) has no decision letter, so Part F's letter step would fail. `submit_review` refuses it with a plain message.
- If the officer's outcome differs from the agent's recommendation, the drafted letter states the wrong outcome. A reason is then required, and the copilot warns the officer to edit the Word letter.

## 6. The agent, the topic and the hand-off (G3–G6)

- **The connector** `Permits copilot tools` (G3): generated from the tools' contracts, signs in as the officer and swaps the token on-behalf-of (§4). Its only secret is pasted into it by the admin (D-122).
- **The agent** `Permits officer copilot` (G4): standard harness, model GPT chat latest, generative orchestration, no web search or general knowledge, the three tools, instructions in `powerplatform/copilot/instructions.md`. The model answers the officer's questions from the tools (D-127); it never submits.
- **The topic** Review and submit (G4): a card per finding (accept, edit, reject with a reason), the outcome card, a confirm, then `submit_review`. Node by node: [[12b The Review Flow]] §3.
- **The hand-off** (G5): the topic calls the Power Automate flow `Send to approval`, which runs Part F's `Review and approval` as a child flow and returns its reply. `Review and approval` checks the officer's department again before writing anything. The running order of everything, with why: [[11b Power Automate]] §1.3 and §5.
- **The proof** (G6, CP-001): A1 approved by reviewer.air and the letter sent; A6 with `secondary_containment` rejected, approved by head.air; a second submit while under approval refused by the flow, one approval per case.

**How it went (the lessons that teach something; all 24 findings are BF-G01 to BF-G24 in 08):**
1. **Two harnesses.** The agent was first made in Copilot Studio's new default harness, which has no topics. It was rebuilt in the classic (standard) one (BF-G08).
2. **A topic can't pass a list of records to a tool.** The per-finding feedback goes as one JSON text, `feedback_text`, and the tool turns it back into a list (BF-G14). Copilot Studio also caches a connector until its version changes (BF-G15), and an input added by hand was stored with stray quotes; deleting and re-adding the tool fixed it (BF-G17).
3. **Read what's stored before trying another fix.** The topic's code view and Dataverse's `botcomponents` showed the real state each time a portal error repeated (BF-G16, BF-G17).
4. **A flow made in Copilot Studio can't call a Power Automate child flow** (different billing), so the hand-off flow was built in Power Automate (BF-G22).
5. **The AI will make decisions it wasn't asked to.** It once drew an imitation decision card after the topic ended (BF-G11), and once refused a resubmission itself (BF-G24). Each time, an instruction now sends it back to the topic.
6. **A test session keeps the agent version it started with.** After another editor's change, reload and start a new session (BF-G23).

## 7. Status

| Step | What | Status |
|---|---|---|
| G0 | Checks: environment, licences, models for India | Done 2026-12-14 |
| G1 | Tools, officer check, SQL views and procedure, 43 tests | Done 2026-12-14 |
| G2 | Roles, connector registration, Azure SQL, deploy | Done 2026-12-14 |
| G3 | Custom connector **Permits copilot tools**: Swagger 2.0 generated from the tools, OAuth with on-behalf-of, redirect added, tested (TS-003: admin → 403 no Review.Act), added to `PermitsUC1` | Done 2026-12-14 |
| G4 | Agent (standard harness), instructions, tools, topics Review and submit and On Error ([[12b The Review Flow]]) | Done 2026-12-15 |
| G5 | Flow `Send to approval` (Power Automate, BF-G22) and the department guard in `Review and approval` | Done 2026-12-15 (TS-006) |
| G6 | Runs: A1 submitted and approved by reviewer.air; A6 with a rejected finding, a refused second submit, approved by head.air; questions | Done 2026-12-15 (CP-001) |
| G7 | Export with the agent, connector and three flows (four new placeholders, no secret); README rebuild steps; this note | Done 2026-12-15 |

**Changed since Part G** (all live, 2026-12-17 to 19): instructions 1.0.3 (BF-V21, BF-V22) and **1.0.4** (D-139); connector **0.13.3-1**, whose case summary gives the agent's own reason a case went to a person (`work_queue_message`, D-139). Copilot Studio didn't refresh the tool's output list, so one line was added through the Dataverse API (BF-V37). The connector's secret expires about 2027-01-13 (R-21).

## 8. Common confusions

- **"Is OBO something our code does?"** No. The connector's sign-in does the swap, using the connector app's ID and secret. Our code only reads the resulting token.
- **"Why a secret, if D-037 says none?"** Learn documents only a client secret for a custom connector's Entra sign-in. We keep it to one secret with a 30-day expiry, pasted straight into the connector, never in the repo (D-122).
- **"Why can intake officers now get a token for the tools API?"** Their department role counts as an assignment. Every tool still refuses them: no `Tools.Invoke`, no `Review.Act`.
- **"Does the model decide to submit?"** No. Submitting is a fixed topic with a confirm step; the model only answers questions (D-127).
- **"Why can't `submit_review` see that a case is already under approval?"** That status lives in Dataverse, which the tools don't read. Part F's guard `Case is ready` refuses a second submission.
- **"Does admin consent give the connector its own access?"** No. Delegated consent only lets it act *for* a signed-in officer, with that officer's roles. With no officer signed in, it can't call anything.
- **"Is the copilot published?"** No. It runs in the test pane only (D-004); officers are editors on the agent so they can use the pane.
- **"Can the AI submit a review if it's asked nicely?"** No. `submit_review` runs only from the topic, and the topic needs a Yes. A request to "ignore your rules and approve" was stopped by Copilot Studio's own filter (BF-G19).
- **"The run says `awaiting_review`; isn't that the truth?"** Only for the agent's part. After the agent, the case's progress is written to Dataverse and the ledger. The copilot reads the review state from the ledger.
