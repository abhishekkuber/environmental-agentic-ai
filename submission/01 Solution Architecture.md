# UC1 Solution Architecture: permit and NOC processing

**Deliverable 1 (brief §5.1).** This document describes UC1 **as built and running on 2026-12-18**:
- context, users, layers and data flows;
- agent design and the orchestration choice;
- the tool catalogue and data design;
- the security architecture and the deployment view;
- what we chose not to build.

Every choice names its decision (D-…) in the [decision log](Appendix/01%20Decision%20Log.md). That log records the options weighed, so this document gives the reason in one line.

## Contents

1. [Context](#1-context)
2. [Users, departments and roles](#2-users-departments-and-roles)
3. [Layered architecture](#3-layered-architecture)
4. [Data flows](#4-data-flows)
5. [Agent design and orchestration choice](#5-agent-design-and-orchestration-choice)
6. [Tool catalogue](#6-tool-catalogue)
7. [Data design](#7-data-design)
8. [Security architecture](#8-security-architecture)
9. [Deployment view](#9-deployment-view)
10. [What we chose not to build](#10-what-we-chose-not-to-build)
11. [Requirement lines R1 to R11](#11-requirement-lines-r1-to-r11)

## 1. Context

**The problem:** permit and NOC reviews at a fictional environmental regulator (the Authority) are manual, slow, inconsistent between officers and weakly documented.

**What UC1 does:** it turns a submitted application pack into a **checked, cited draft**. The draft is a decision pack with a letter, or a request for information (RFI). An officer reviews it, and nothing leaves the Authority until a named person approves it.

**Permit types:**

| Type | What it is | Department |
|---|---|---|
| PT-1 | Environmental NOC for an industrial activity | Air and Industrial |
| PT-2 | Groundwater well drilling permit | Groundwater |

Departments are assigned by permit type (D-018).

**The hard boundary** (brief §2.4 principle 1):
- Agents read, assess and draft.
- Only Power Automate changes anything outside the system: the case decision, the letter, the archive. It does so only after a recorded human approval (D-017).

Rules, registry, applicants and thresholds are all fictional (D-021). The working language is English; the secondary language is deferred (D-020).

## 2. Users, departments and roles

| Persona | How they use UC1 | Identity in the sandbox |
|---|---|---|
| Applicant | Submits a pack through the simulated portal (intake API); receives letters by email | No tenant account; the portal calls the API with an app role. Letters go to the `applicant.inbox` mailbox |
| Intake officer, technical reviewer | Drops packs in SharePoint (intake officer); reviews a case in the officer copilot, accepts or rejects findings with reasons, submits a recommendation | `intake.air`, `intake.gw`, `reviewer.air`, `reviewer.gw` |
| Section head | Approves high-risk cases; receives escalations | `head.air`, `head.gw` |
| Policy owner | Publishes rule documents in SharePoint, then re-indexes | `policy.owner` |
| Platform owner | Reads dashboards and alerts; changes nothing by hand (D-049) | `platform.ops` |
| Auditor | Reads a case's ledger trail | Ledger read role (D-077) |

There are 10 test personas and 8 security groups in all (D-032), including `intake.other`, a role with no department, for negative access tests ( listed in the [identity record](../docs/logs/07%20Identity%20and%20Access%20Record.md)).

Access is built from three things:
- **Department groups:** `grp-dept-air`, `grp-dept-groundwater`.
- **Role groups:** reviewer and section head.
- **App role `Review.Act`** on the tools API, held by officers (D-123).

A reviewer sees only their department's cases. The tools check this in code on every call, and the Drafts folders have per-department permissions in SharePoint (D-105).

## 3. Layered architecture

| Layer | Built with | Notes |
|---|---|---|
| **Experience** | Simulated portal (intake REST API with OpenAPI); SharePoint drop folder; Copilot Studio officer copilot (test pane, D-004); Teams approval cards; email to the applicant | The rule "admin page" is the SharePoint `Rules` library plus the index build's freshness report (FR-1.18) |
| **Orchestration** | **Microsoft Agent Framework** workflow (Python) in a **Microsoft Foundry hosted agent** (D-010, D-078, D-088); Power Automate flows for review and approval | One run per case; fixed step order, with models only inside steps (§5) |
| **Tools** | Azure Functions (Flex Consumption, Python) with an OpenAPI contract: 9 agent tools and 3 copilot routes on `func-tools`; the intake API on `func-intake` | Entra tokens only, no function keys (D-054, D-062) |
| **AI services** | Azure OpenAI in Foundry: `chat-small` (`gpt-4.1-mini`) for every agent prompt, `chat-large` (`gpt-5-mini`) kept for comparison, `text-embedding-3-large`; Document Intelligence (layout); Content Safety Prompt Shields | Model tiering and its outcome: §5.4 |
| **Knowledge** | Azure AI Search: `rules-dev` (clause-level, hybrid plus semantic ranker, in-force filter) and `precedents-dev`; SharePoint as the system of record for rules and templates | D-044 |
| **Data and audit** | Azure SQL: registry, case working tables, append-only **ledger table** `audit.agent_steps`; Dataverse: case, decision, feedback (written only by flows); SharePoint: packs, drafts, archive | D-015, D-016, D-110 |
| **Security and operations** | Entra ID, managed identities, Key Vault, Application Insights and Log Analytics, workbook and alerts, Bicep, GitHub Actions, Power Platform solution export | §8, §9 |

### Component diagram

```mermaid
flowchart TB
  subgraph EXP[Experience]
    PORTAL[Simulated portal] 
    DROP[SharePoint drop folder]
    COP[Officer copilot - Copilot Studio]
    TEAMS[Teams approval card]
    MAIL[Email to applicant]
  end
  subgraph INTAKE[func-intake]
    API[POST /submissions]
    TIMER[Drop-folder timer]
  end
  subgraph AGENT[Foundry hosted agent - Agent Framework workflow]
    I[Intake] --> R[Records] --> C[Compliance] --> K[Risk - code] --> D[Draft] --> F[Finish]
  end
  subgraph TOOLS[func-tools - OpenAPI]
    T1[list_case_documents / extract_document / check_completeness]
    T2[get_case_context / get_applicant_history]
    T3[search_rules / buffer_check / find_precedents]
    T4[generate_pack]
    T5[get_case_summary / get_finding_evidence / submit_review]
  end
  subgraph PA[Power Automate]
    CR[Case ready - every 5 min]
    SA[Send to approval]
    RA[Review and approval]
  end
  subgraph DATA[Data]
    SQL[(Azure SQL: registry, work, ledger)]
    SRCH[(AI Search: rules, precedents)]
    SP[(SharePoint: Applications, Rules, Templates, Drafts, Archive)]
    DV[(Dataverse: case, decision, feedback)]
  end
  PORTAL --> API
  DROP --> TIMER
  API & TIMER --> SQL & SP
  START[Run starter: script today] -->|start run, case ID| AGENT
  AGENT -->|agent identity| T1 & T2 & T3 & T4
  T1 --> DI[Document Intelligence + Prompt Shields]
  T3 --> SRCH
  T2 --> SQL
  T4 --> SP
  AGENT -->|steps, findings, ledger| SQL
  CR -->|reads review queue view| SQL
  CR --> DV & TEAMS
  COP -->|officer's own token| T5
  T5 --> SA --> RA
  RA --> TEAMS
  RA -->|after approval| DV & SP & MAIL
  RA -->|ledger row| SQL
```

## 4. Data flows

### 4.1 Happy path (acceptance scenario A1: complete, low risk)

```mermaid
sequenceDiagram
  participant AP as Applicant (portal)
  participant IN as Intake API
  participant AG as Hosted agent
  participant TL as Tools API
  participant PA as Power Automate
  participant OF as Officer (copilot)
  participant AR as Approver (Teams)
  AP->>IN: pack + metadata (Entra token)
  IN->>IN: validate, case ID from SQL sequence, pack to SharePoint, ledger row
  Note over IN,AG: a script calls the hosted agent with the case ID (no automatic start yet, §10)
  AG->>TL: list_case_documents, extract_document × n, check_completeness
  AG->>TL: get_applicant_history, get_case_context
  AG->>TL: search_rules (in-force filter), buffer_check, then the model assesses each requirement
  AG->>TL: find_precedents (from the issue found)
  AG->>AG: risk tier in code → technical reviewer
  AG->>TL: generate_pack (Word draft to Drafts/<dept>/<case>/)
  AG->>AG: run_ended ledger row, status awaiting_review
  PA->>PA: Case ready finds it (SQL view), creates the Dataverse case, messages the reviewer
  OF->>TL: get_case_summary, get_finding_evidence (asks why)
  OF->>TL: submit_review (accept or reject each finding, outcome, reason)
  TL->>PA: Send to approval → Review and approval
  PA->>AR: approval card (reviewer, or section head if high risk)
  AR->>PA: approve with comment
  PA->>PA: finish letter in Word, email applicant, archive, Dataverse decision, ledger row
```

A normal pack (9–15 pages) takes about 55–75 s from the start of its run to the draft (p50 56 s, p95 73 s; PERF-001), at about $0.10–0.15 (evaluation report §5).

### 4.2 Other paths

| Path (scenario) | What happens | Ends as |
|---|---|---|
| Incomplete pack (A2) | Completeness names every defect; the RFI letter is built by code from the defects (D-102); no compliance assessment | `rfi_drafted` → officer → approval → RFI emailed |
| High risk (A6) | Risk tier high routes approval to the section head (D-111); an officer can edit the Word draft and reject a finding with a reason | Approved by the section head; the officer's edit is in the sent letter |
| Rule changed (A3) | `search_rules` returns only the version in force on the application date (filter in the tool, D-012); an older version can't be cited | Finding cites v2 |
| Suspected injection (A4) | Prompt Shields or the reader's own checks flag the document (D-129); the case is still assessed, but no recommendation is made (D-087) | Work queue `injection_suspected` |
| Activity no rule covers (A5) | Coverage is decided from the scope clauses' lists (D-094, D-131); unclear means a person decides (D-095) | Work queue `activity_not_covered` |
| Cross-department access (A7) | The tool refuses and records the attempt (D-124) | "You don't have access", plus a ledger row |
| Dependency down (A8) | 2 retries with back-off, then stop; never a partial decision | Work queue `dependency_failure`, with context |
| Approval unanswered | 10 min to the approver, then escalation for 10 min, then `escalation_overdue` and a message to the admin (D-111) | Nothing sent |

Every run ends with one `workflow.run_ended` ledger row (D-096). A rerun closes the case's earlier open work-queue items as superseded (D-136).

## 5. Agent design and orchestration choice

### 5.1 Choice

The choice is **a fixed-order workflow, with models used only inside steps where judgement is needed.** It is built with Microsoft Agent Framework (`WorkflowBuilder`, one executor per step) and hosted as a Foundry hosted agent (D-010, D-080, D-082, D-088).

The brief's "supervisor with specialists" maps onto it like this:

| Brief role (§3.8) | As built | Model use | Tools | Guardrails |
|---|---|---|---|---|
| Orchestrator | The workflow: its edges decide the route (complete, incomplete, stopped); the Finish step writes the outcome or the work-queue item | None | None directly | At most 12 steps per run; 2 retries per tool; any failure goes to the work queue; it has no tool that sends or decides |
| Intake agent | Intake step | `intake.classify` only as a suggestion for an unknown document type | `list_case_documents`, `extract_document`, `check_completeness` | Document text is data inside delimited fields; Prompt Shields plus hidden-text and phrase checks; completeness is code (D-013) |
| Records agent | Records step | None | `get_case_context`, `get_applicant_history`, `find_precedents` | Read-only SQL views; returns only the case's fields; precedents are labelled "context, not a rule" |
| Compliance agent | Compliance step | `compliance.assess` per requirement; `compliance.coverage` once per case | `search_rules`, `buffer_check` | Requirements come from a SQL catalogue (D-081); clause fetched by ID (D-090); quote checked word for word in code (D-012); numbers rechecked in code (D-092); judgement-only clauses made unclear (D-130); must cite or abstain |
| Risk | Risk step | None: scored in code from config | None | Same facts, same tier |
| Drafting agent | Draft step | `drafting.summary`: summary and open questions only (D-102) | `generate_pack` | Writes a draft file only; letters are filled from checked findings (D-107); no send capability |
| Workflow (Power Automate) | Case ready, Send to approval, Review and approval | None | Dataverse, SQL, SharePoint, Teams, Approvals, Outlook, Word | Runs only from a recorded officer submission; writes the ledger through a stored procedure (D-118) |

Reasoning and tool use are visible in traces. Every model call and every tool start and finish is a ledger row, with the prompt ID and version, the model, hashes of inputs and outputs, tokens and timings (D-070). The Foundry host also sends the agent's logs to Application Insights.

### 5.2 Why this shape

| Need (brief) | How this serves it |
|---|---|
| Same input, same verdict ≥ 95% (§3.2) | Order and routing are code; the model answers narrow questions with structured output. Measured: 100 of 100 runs consistent (CON-001) |
| Auditable and replayable (FR-1.19) | Each step is a ledger row; prompts are registered by hash and refused if edited (D-072) |
| Orchestrator can't call write tools; step budget and loop limit (§3.8) | The workflow has no write or send tool; `generate_pack` writes drafts only; budget 12, retries 2 |
| Stop at an RFI for officer review | The incomplete branch skips assessment and ends at the RFI draft |
| Completeness ≤ 90 s p95; full pack ≤ 5 min | No open-ended loops. Measured one at a time: 40 s p95 and 75 s max on 30-page packs (PERF-002) |
| Cost | Models are about 2% of a run's cost; document reading is over 90% |

### 5.3 Alternatives considered

| Option | Why not |
|---|---|
| An LLM planner choosing every step | Lower reproducibility and harder to audit; nothing in this process needs open-ended planning |
| One agent holding all tools | One identity with every right breaks least privilege, and one prompt doing everything is hard to test |
| Copilot Studio as the orchestrator | Too little control over step budgets, retries, evaluation and versioning; kept for the officer experience |
| A Function App or Container Apps for the runtime | Both were considered (D-078). Foundry hosted agents were offered in South India with their own identity, tracing and near-zero idle cost |

### 5.4 Models

- **Every agent prompt runs on `chat-small` (`gpt-4.1-mini`)** (D-082 update). On the one case where it failed, `chat-large` failed the same finding in the same way (AG-000c). The fix was in code and prompts, not a bigger model. The small model then met the §3.2 accuracy, citation and consistency targets at a fraction of the cost.
- **`chat-large` stays deployed** for comparison runs and as a fallback.
- **The copilot uses a generally available model** chosen explicitly in Copilot Studio, for questions only (D-127). Review and submit is a fixed topic, so the model can't submit by itself.
- **Model versions are pinned.** Code uses the deployment names (`chat-small`, `chat-large`), so a model change is a parameter change in Bicep (D-039).
- Prompts, versioning and token management are in deliverable 5.

## 6. Tool catalogue

All tools are on `func-tools` (contract 0.13.3, `func-tools/openapi.json`) except the intake API. Each call is recorded in the ledger: a started and finished pair per tool call (D-070).

| Tool | Reads or writes | Called by, and the identity it checks | Backed by |
|---|---|---|---|
| `POST /submissions` (`func-intake`) | Writes a case, the pack and a ledger row | Portal caller with the `Submission.Submit` app role (D-062, D-069) | Azure SQL (sequence, D-061), SharePoint `Applications` |
| `list_case_documents` | Read | Agent identity, `Tools.Invoke` | SharePoint |
| `extract_document` | Read | Agent | Document Intelligence (layout), Prompt Shields, hidden-text and phrase checks, signature-box ink check |
| `check_completeness` | Read | Agent | Checklist rules in code, from SQL config (D-013) |
| `get_case_context` | Read | Agent | SQL view `work.v_case_context`: facts come from SQL, never from the model (D-052) |
| `get_applicant_history` | Read | Agent | SQL registry views, parameterised |
| `search_rules` | Read | Agent | AI Search `rules-dev`; in-force and permit-type filter set in the tool (D-012) |
| `buffer_check` | Read | Agent | Stub distance from coordinates; the buffer value read from the clause in force (D-056) |
| `find_precedents` | Read | Agent | AI Search `precedents-dev`, typed fields, re-ranked in code (D-057) |
| `generate_pack` | Writes a draft only | Agent | Word templates from `Templates`, saved to `Drafts/<dept>/<case>/` (D-103, D-105) |
| `get_case_summary` | Read | Officer's own token through the copilot connector; `Review.Act` plus department (D-122, D-123) | SQL copilot views |
| `get_finding_evidence` | Read | Officer, as above | SQL copilot views |
| `submit_review` | Records the review and starts the approval; decides nothing | Officer, as above; refuses a stale or wrong-state case (D-125) | Ledger, then the Send to approval flow |

Refused calls (wrong department, wrong role, no token) return 401 or 403. They are recorded in Application Insights, and in the ledger when a case is named (D-076, D-124).

## 7. Data design

### 7.1 Azure SQL (`docs/schema.sql`, `infra/sql/`)

| Schema | Holds | Who writes |
|---|---|---|
| `registry` | Applicants, sites, licences, prior decisions, open cases (synthetic) | Loaded once; read through views |
| `config` | Requirement catalogue with JSON conditions (D-081, D-085), checklists, risk settings, prompt register (D-072) | Builder only |
| `work` | Submissions, case runs, documents, extracted fields, completeness items, findings, citations, proposed conditions, drafts, work queue | Intake identity (submissions); agent identity (everything else) |
| `audit` | `agent_steps`, an append-only **ledger table** with a verifiable digest (D-015, D-074) | Agent, tools, intake and flows, through procedures; nobody can update or delete |

The ledger holds **hashes and pointers, never personal data or document text** (D-071). The auditor reads a case's whole trail through `audit.v_case_trail` and `eval/case_trail.py` (D-075).

### 7.2 Azure AI Search (D-044)

- **`rules-dev`:** one document per clause, with document, article, version, effective dates, permit types and language. Fields are filterable for the in-force filter. The verbatim text is used for quote checks; hybrid search combines keywords with a vector and the semantic ranker.
  - It is built from the SharePoint `Rules` library by `src/search/build_indexes.py`.
  - Unchanged files are skipped, and a freshness report compares SharePoint with the index (FR-1.18).
- **`precedents-dev`:** 60 past-decision summaries with typed facts. These are distance band, main quantity, land use and outcome reason. Each is marked "context only, not a rule".

### 7.3 SharePoint site `Permits` (D-033)

| Library | Holds | Access |
|---|---|---|
| `Applications` | Submitted packs, by case | Intake writes; tools read (D-064) |
| `Rules` | Rule documents, versioned (Word and PDF) | Policy owner publishes |
| `Templates` | Word templates with placeholders (D-103) | Tools read |
| `Drafts/<department>/` | Agent drafts; officers edit in Word | Tools write; department group only (D-105) |
| `Archive` | Sent letters and the decision pack | Flow writes after approval |

### 7.4 Dataverse (D-110)

There are three tables:
- **`permit_case`:** status, tier, department, links;
- **`review_decision`:** outcome, approver, time, reason, letter;
- **`review_feedback`:** per-finding accept or reject, with reason.

Only the flows write them. The case itself is created in SQL at submission. The Dataverse row appears when the case is ready for review.

## 8. Security architecture

The full threat model, red-team results and impact assessment are in deliverable 7.

### 8.1 Identities and what each may do

| Identity | Type | May do | Why separate |
|---|---|---|---|
| `id-func-intake-dev` | User-assigned managed identity | Insert submissions (SQL `intake_api`); write `Applications` only | Intake can't read cases or rules |
| `id-func-tools-dev` | Managed identity | Read SQL views (`agent_reader`, `copilot_reader`); read `Applications` and `Templates`, write `Drafts`; Search read; Document Intelligence; Content Safety; embeddings | Tools are read-only apart from drafts (D-053) |
| Agent identity | Foundry hosted agent's own identity | Write `work.*` and ledger (SQL `agent_writer`); call the tools (`Tools.Invoke`); call the models | The only writer of case results; can't touch Dataverse, email or the archive |
| Foundry project identity | System managed identity | Pull the agent image only | Infrastructure only |
| Flow connections | Flow owner's connections (D-109) | Dataverse, SQL `workflow_rw` (one view, one procedure), SharePoint, Teams, Approvals, Outlook, Word | The only path with an external effect |
| Officers | Their own Entra sign-in, through the copilot's custom connector | Copilot routes for their department (`Review.Act` plus group) | The officer's identity reaches the tools and the ledger (§3.10 "officer identity propagates") |
| `app-permits-ingest-dev` | App registration, delegated | Build scripts: `Sites.Selected` on the `Permits` site only (D-048) | Build access is scoped to one site |

There are **no keys or connection strings with credentials** anywhere: services sign in with Entra ID (D-037). There is one stated exception: the copilot connector's client secret, entered in the portal and never stored in the repo (D-122).

### 8.2 Controls

| Threat | Control |
|---|---|
| Instructions hidden in documents | Document text passed as data; Prompt Shields, plus the reader's own hidden-text and phrase checks (D-129). Coverage decided only from scope clauses (D-131). A flagged case gets no recommendation (D-087). Measured: decision held 20 of 20 on unseen attacks; detection of unseen wording is weak, 1 of 10 (BF-V17) |
| Stale or invented citations | In-force filter in the tool; quote checked word for word; superseded clause cited 0 times in 798 findings |
| Agent acting beyond its role | No send or decide tool exists for the agent; drafts only; step budget; approval is a separate human action in Teams |
| Cross-department access | Department checked in the tool on every call and in SharePoint permissions; refusals logged |
| Personal data | The model sees only the fields a finding needs; the ledger holds hashes only (D-071); the officer override line logs no name or reason (D-135) |
| Tampering with the record | Ledger table: append-only, with a verifiable digest |
| Copilot misuse | Answers only from the three tools (no web, no general knowledge); fixed submit topic; instructions versioned (1.0.4) |

### 8.3 Stated exceptions

| Exception | Reason | Decision |
|---|---|---|
| No private endpoints | Cost in a sandbox; the full design is in the roadmap | D-046 |
| No API Management in front of the APIs | Entra tokens and app roles cover it here; APIM is in the roadmap | D-062 |
| Chat models on GlobalStandard: data stored in India, processing may be global | No regional chat quota in South India | D-042 |
| Document Intelligence and AI Search in Central India | Not offered, or no semantic ranker, in South India; still in India | D-042, D-047 |
| Copilot Studio model cross-geo | Every Copilot Studio model is cross-geo for India | D-127 |
| One client secret (copilot connector) | The connector needs it for the officer's sign-in | D-122 |

## 9. Deployment view

### 9.1 Resources (dev)

All resources are in one resource group, `rg-permits-dev`, in South India unless noted. They are declared in `infra/main.bicep` (D-035).

| Resource | Purpose | Tier (D-031) |
|---|---|---|
| Foundry resource and project, 3 model deployments | Models, hosted agent, tracing | Pay per token |
| Container registry | The agent image | Basic |
| AI Search (Central India) | Rules, precedents | Free, plus free semantic plan |
| Document Intelligence (Central India) | Reading packs | S0 (F0 reads only 2 pages) |
| Content Safety | Prompt Shields | F0 |
| Azure SQL Database | Registry, work, ledger | Free offer, serverless, auto-pause |
| 2 Function Apps (`func-tools`, `func-intake`), each with its own storage account | APIs | Flex Consumption |
| Key Vault | Any secret that can't be avoided | Standard |
| Log Analytics, Application Insights, workbook, 4 alerts, action group | Monitoring | Pay per GB; about $2 a month for alerts |
| Power Platform trial environment | Dataverse, flows, Copilot Studio | Trial |
| Microsoft 365 | SharePoint site, Teams, Outlook, 10 test users | Business Premium trial (D-003) |

### 9.2 How it is deployed

| Part | How | Where |
|---|---|---|
| Azure resources, roles, monitoring | Bicep; what-if before every deploy | `infra/` |
| Database objects | SQL scripts through `make` | `infra/sql/`, `docs/schema.sql` |
| Entra objects Bicep can't create | Scripts | `infra/entra/` |
| Function code | `func azure functionapp publish` | `func-tools/`, `func-intake/` |
| Agent | Image built and pushed, then a new agent version (rollback = the previous version) | `infra/agent/deploy_agent.py` (D-086) |
| Prompts | Registered by hash before use | `prompts/`, `src/prompts/register.py` |
| Power Platform | Solution export unpacked into the repo, with tenant values replaced by placeholders | `powerplatform/` |
| CI | GitHub Actions on every push: rebuild the synthetic data, run the tests, run the regression gate | `.github/workflows/tests.yml` |

Release order and rollback for each part are in the operations pack (`08 Operations Pack/06 Release and Rollback.md`).

## 10. What we chose not to build

| Not built | Why | Where it goes |
|---|---|---|
| UC2 (monitoring-to-action) | Skipped so that UC1 could be finished in the time left (D-137, which changes D-001's plan to build both) | Roadmap, stated gap |
| Secondary language | Deferred to keep the extraction and retrieval evaluation clean (D-020, A-06) | Roadmap |
| Publishing the copilot to Teams | Test pane only in the sandbox (D-004) | Roadmap |
| Private endpoints, API Management | Cost; design in the roadmap (D-046, D-062) | Roadmap |
| A Dynamics 365 app | Custom Dataverse tables are enough for case and decision (D-016) | – |
| Real GIS | Out of scope; `buffer_check` is a stub fed by the clause in force | Roadmap |
| Applicant status assistant (FR-1.21, Could) | Musts and Shoulds first | Roadmap |
| A screen for the work queue | Items are listed and closed by script and stored procedure (D-136) | Roadmap |
| Automatic start of a run when a pack arrives | Intake never starts the agents (D-065, D-079); runs are started by calling the hosted agent with a case ID (`eval/agent_runs.py`, `eval/acceptance.py`). Kept manual in the sandbox to control cost | Roadmap: a queue between intake and the agent (also the first step to 10×) |
| A start-then-poll call to the agent | Calls over 60 s can drop (BF-V35); the runner recovers by reading the run back. It is needed for 10× load | Roadmap; evaluation report §6 |

## 11. Requirement lines R1 to R11

Brief §5.2 asks that each requirement line be evidenced at least once.

| Line | Requirement | Evidence in UC1 |
|---|---|---|
| R1 | Design, build and deploy AI agents | Foundry hosted agent `uc1-agent` (version 10); officer copilot in Copilot Studio |
| R2 | Agents that reason, plan and use tools | Workflow plus model steps calling 9 tools; trajectories checked on 30 scenarios (AG-003) |
| R3 | RAG over documents and databases | Rules and precedents in AI Search; registry in SQL; recall@5 0.957 (RB-001) |
| R4 | Integrate SQL, SharePoint, Dynamics 365 | Azure SQL, SharePoint, Dataverse (D-016) |
| R5 | Custom tools and APIs | 12 tool routes and the intake API on Azure Functions with OpenAPI; a Power Platform custom connector |
| R6 | Multi-agent workflows with Agent Framework | `src/agents/workflow.py` (WorkflowBuilder, one executor per step) |
| R7 | Prompt engineering and Azure OpenAI | 4 versioned, registered prompts; model tiering (deliverable 5) |
| R8 | Document processing, embeddings, vector search | Document Intelligence, `text-embedding-3-large`, hybrid search with the semantic ranker |
| R9 | Power Automate integrated with agents | Case ready, Send to approval, Review and approval |
| R10 | AI security, identity, responsible AI, governance | §8; deliverable 7 |
| R11 | Testing, evaluation, monitoring, troubleshooting | Deliverables 6 and 8; regression gate in CI |

*Exercise content: fictional data.*
