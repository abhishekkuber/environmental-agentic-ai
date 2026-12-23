---
tags: [projects/tm-assessment, learning, moc]
aliases: [Learning path, Learning index]
created: 2026-11-30
updated: 2026-12-23
---

# Learning Path

> **TL;DR:** Learn the Microsoft stack through this project, from zero. One note per area of the system; read them in order. A new note is added only when a new area is built.

| # | Note | What you'll understand | Time |
|---|---|---|---|
| 1 | [[01 Microsoft Cloud Basics]] | Tenant, subscription, resource group, resources; what each Microsoft product does for the Authority | ~15 min |
| 2 | [[02 Identity and Access]] | Who and what has an identity, why keys are off, how roles work, and why we picked each one | ~30 min |
| 2b | [[02b Access Reference]] | Each access statement in the brief traced to the permission that enforces it; then every permission granted today | ~15 min + reference |
| 2c | [[02c Identities Map]] | Every managed identity and app registration on one picture: doors (incoming) vs badges (outgoing) vs callers outside Azure; why each exists; the three "who is asking" moments | ~15 min |
| 3 | [[03 Infrastructure and Core Resources]] | Bicep, every Azure resource we rent and why, how the deployment went | ~25 min |
| 4 | [[04 Azure CLI and Command Line]] | How `az` commands are built, read vs change, every command we've used and why, soft delete and purge | ~20 min |
| 5 | [[05 Data and Search]] | Where each piece of data lives; Azure SQL (schemas, views, masking, ledger); SharePoint documents; **AI Search**: index, search modes, the in-force filter, how SharePoint feeds the index, and the retrieval baseline | ~35 min |
| 5+ | `eval/README.md` (repo) | The baseline results in full: test sets, metrics worked through, every miss, precedents | ~15 min |
| 6 | [[06 Tools]] | What a tool is to an agent; Azure Functions and `func-tools`; the strict contract and generated OpenAPI; why tools take only a case ID; typed errors, retries, logs | ~20 min |
| 7 | [[07 Intake API]] | The front desk (Part B, complete): two ways in (REST and the SharePoint drop folder), one `submit()`; what a request may contain; envelope checks vs the agents' content checks; the fingerprint and "same pack twice"; case numbers, storage and the commit point; who may call it (app registration, Easy Auth 401, role check 403); what it may touch (SQL role, Graph app role + list grant, breaking inheritance); running in Azure (settings, sleeping database, logs); the drop folder (department guard, grid view); how it was proved (IN-001) | ~35 min |
| 8 | [[08 Audit Ledger]] | The record nobody can change (Part C, complete): the ledger table and its two layers of refusal; one row per model call and a pair per tool call; hashes and pointers only; prompt versions; who may do what; reading a trail and checking the digest | ~25 min |
| 9 | [[09 Agents]] | The agents (Part D, complete): the fixed workflow and its decisions; how a run ends; Intake and Compliance case by case; the two ways Compliance finds its rules; the tools in Azure (Function App vs app registration vs managed identity, 401 / 403 / 400); the first Azure runs and what they changed; the Foundry hosted agent, its own identity and its four grants | ~35 min |
| 10 | [[10 Drafting]] | Drafting (Part E, complete): the Draft step and `generate_pack`; which run gets which draft; what may go into a pack; who writes each section (AI vs code) and how code checks the AI's summary; Word templates and their version; who may touch the drafts; the hosted runs and the PDF copy | ~20 min |
| 11 | [[11 Approval and Dataverse]] | Approval and Dataverse (Part F, done): Power Platform words; D-109 to D-120; one case from run to recorded decision; the trial environment; the review queue and the three tables; what the two flows do and what WF-001 proved; the solution export with placeholders | ~20 min |
| 11b | [[11b Power Automate]] | Power Automate step by step: how data travels; triggers, actions, expressions, Row ID, Run after; running order of the agent, the three flows and the copilot (§1.3); `Case ready`, `Review and approval` (with the G5 department guard) and `Send to approval` with every step and expression; the approver rules; finishing the letter after approval; the build lessons | ~35 min |
| 12 | [[12 Copilot Studio]] | The officer copilot (Part G, done 2026-12-15): Copilot Studio words; D-121 to D-127; delegated vs app-only tokens; where on-behalf-of happens; roles through groups; the three copilot tools and their ledger rows; the agent, the topic and the hand-off to approval; the lessons (BF-G08 to G24) | ~15 min |
| 12b | [[12b The Review Flow]] | The officer's review in the copilot: the three tools (summary, evidence, submit) and what each checks and records; the Review and submit topic node by node, its variables and formulas (the findings loop, the RFI rule); the On Error topic; how the review hands over to Part F | ~25 min |
| 13 | [[13 End to End]] | One case through everything Phase 3 built: the chain part by part and who acts as which identity; A1's real trail row by row; what A1, A2 and A8 prove; replaying a case; what Phase 3 proved and what it didn't; CI on GitHub (what CI and CD are, what our workflow does and doesn't, which tests it runs, the clean-clone finding) | ~15 min |
| 14 | [[14 Evaluation]] | Phase 4 (done 2026-12-18; two late fixes live 2026-12-19, D-138 and D-139): offline tests vs evaluation; the brief's test rows and their status; how the extraction evaluation pays once and rescores free; the unsigned-form miss behind good averages, the three fixes (ink check, column, declared type D-128) and before/after scores; §9d the acceptance walkthrough: which tool ran for each question and why | ~12 min for §1–3; read the rest by section |
| — | Operations | No separate note: the operations pack is `submission/08 Operations Pack/` (runbook, monitoring and alerts, troubleshooting, cost model, known gaps, release and rollback) | — |

## How the docs fit together
- **These notes:** understand it.
- [[Project Q&A]]: rehearse short answers before an interview.
- `docs/logs/`: the evidence (what was decided and done, and when).

## Microsoft Learn courses (optional extra material)
Pick modules, not whole certifications. ⭐ = do first. Links checked 2026-12-01.

**With notes 01–03 (foundations, built)**
- ⭐ [Introduction to security, compliance and identity concepts](https://learn.microsoft.com/training/paths/describe-concepts-of-security-compliance-identity/): authN vs authZ, identity providers, Entra ID. Note 02 in Microsoft's words
- [Describe the capabilities of Microsoft Entra](https://learn.microsoft.com/training/paths/describe-capabilities-of-microsoft-identity-access): identity types, access management. Only if gaps remain
- [Azure Fundamentals: architecture and services](https://learn.microsoft.com/training/paths/azure-fundamentals-describe-azure-architecture-services/): skim regions, subscriptions, resource groups
- ⭐ [Fundamentals of Bicep](https://learn.microsoft.com/training/paths/bicep-deploy): parameters, loops, modules, as in `main.bicep`

**Next: data and search**
- ⭐ [Fundamentals of Knowledge Mining and Azure AI Search](https://learn.microsoft.com/training/modules/intro-to-azure-search): create, load and query an index
- ⭐ [Develop a RAG-based solution with your own data using Microsoft Foundry](https://learn.microsoft.com/training/modules/use-own-data-azure-openai)
- [Implement advanced RAG pipelines with Azure AI Search and Foundry](https://learn.microsoft.com/training/modules/aaai-implement-advanced-rag-azure-ai-search/): hybrid search, reranking, chunking. Advanced, but close to KnowledgeDock
- ⭐ [Extract data with Azure Document Intelligence](https://learn.microsoft.com/training/modules/extract-data-with-document-intelligence): prebuilt and custom models; our `extract_document` tool

**Then: agents and tools**
- ⭐ [Develop AI agents on Azure](https://learn.microsoft.com/training/paths/develop-ai-agents-on-azure) (learning path). Focus on:
  - [Develop an AI agent with Microsoft Agent Framework](https://learn.microsoft.com/training/modules/develop-ai-agent-with-semantic-kernel) (the URL still says "semantic-kernel"; the content is Agent Framework)
  - [Orchestrate a multi-agent solution using the Microsoft Agent Framework](https://learn.microsoft.com/training/modules/orchestrate-semantic-kernel-multi-agent-solution): closest to our supervisor + specialists
- [Create serverless logic with Azure Functions](https://learn.microsoft.com/training/modules/create-serverless-logic-with-azure-functions/): triggers, testing, monitoring

**Alongside the agents: safety and evaluation**
- ⭐ [Implement a responsible generative AI solution in Microsoft Foundry](https://learn.microsoft.com/training/modules/responsible-ai-studio)
- [Operationalize AI responsibly with Azure AI Foundry](https://learn.microsoft.com/training/paths/operationalize-ai-responsibly): guided project on Content Safety guardrails and risk evaluation (our Prompt Shields and red-team work)

**Then: workflow and copilot**
- ⭐ [Integrate Power Automate flows and Dataverse](https://learn.microsoft.com/training/paths/integrate-dataverse-power-automate): flows triggered by Dataverse events
- [Automate an approval process in Power Automate](https://learn.microsoft.com/training/modules/approvals-power-automate/): the Teams approval cards
- ⭐ [Create and publish agents with Microsoft Copilot Studio](https://learn.microsoft.com/training/paths/work-power-virtual-agents): topics, generative orchestration. Skip publishing (D-004). Some exercises assume a US-region developer environment; ours is in India, so read along if one fails

**Certification:** AI-102 was retired on 2026-06-30. Its successor, **AI-103: Developing AI Apps and Agents on Azure**, matches this project. Its [study guide](https://learn.microsoft.com/credentials/certifications/resources/study-guides/ai-103) works as a checklist even without the exam.

## Can I explain it? (self-check)
- [ ] Tenant vs subscription vs resource group, and why one tenant matters
- [ ] Authentication vs authorisation; 401 vs 403
- [ ] App registration vs service principal vs managed identity
- [ ] Resource ID vs client ID vs object ID
- [ ] Why the Function Apps use user-assigned identities
- [ ] Why keys are off, and what replaces them
- [ ] Role assignment = who + what + where; managing vs using a resource
- [ ] Why officers have no Azure roles
- [ ] The five-step method for picking a role (verb, managing vs using, smallest built-in, narrowest scope, temporary)
- [ ] For each software identity: its role, the next-bigger option, and why we didn't take it
- [ ] Why Contributor can't call a model or query an index
- [ ] Why the platform owner is read-only; why SQL uses our own roles, not `db_datareader`
- [ ] Take a brief statement (e.g. "officers see only their department's cases") and name every place that enforces it, and what's built
- [ ] SQL's two locks; breaking inheritance in SharePoint
- [ ] What Bicep, idempotent and what-if mean; why removing from Bicep doesn't delete
- [ ] Each resource's job and the brief section behind it
- [ ] Where data is stored vs processed, and our two residency exceptions
- [ ] How `az login` also signs in our Python code; how to check which tenant and subscription you're acting on
- [ ] Read a command: group, subgroup, verb; what `--query` and `-o tsv` do
- [ ] Which commands only read and which change things; why what-if is safe
- [ ] SKU vs quota vs resource provider; how we checked South India before deploying
- [ ] Soft delete vs purge, and why a deleted name can stay taken
- [ ] Table vs view vs schema; login vs contained user
- [ ] The five steps that built `sqldb-permits-dev`, and why Bicep made only the empty database
- [ ] Roles, views, masking, ledger: which risk each one answers
- [ ] App registration → consent → site grant → signed-in user: the four checks for `Sites.Selected`, and where each is stored
- [ ] Index vs search service; searchable vs filterable vs retrievable; why indexes aren't in Bicep
- [ ] Keyword vs vector vs hybrid vs semantic: what each is good at, and what our baseline showed
- [ ] Why the date filter goes in the query, not after retrieval, and who applies it
- [ ] recall@5, precision@5, MRR: what each counts; why precision tops out near 0.2 for us
- [ ] What the model actually sees of a tool, and who runs it
- [ ] Function App vs function; function key vs Entra token; why `ANONYMOUS` isn't open
- [ ] Why a tool takes a case ID and looks up the date itself (D-052); what changes after Part B
- [ ] Which tool errors are retried and which go to a person (A8)
- [ ] Why the OpenAPI file is generated, and what the version guard stops
- [ ] Why precedent search is weak, and why we didn't tune it
- [ ] `actions` vs `dataActions`: why Owner can define an index but can't load documents
- [ ] Why `department` and `case_id` aren't in an intake request; what the fingerprint decides (201 / 200 / 409)
- [ ] What intake checks and what it leaves to the Intake agent (scenario A2)
- [ ] App registration vs managed identity; why version-2 tokens need both audience forms
- [ ] 401 vs 403: which part of the system answers each, and why both checks exist
- [ ] The two layers of SharePoint access for an app, and what "breaking inheritance" changed
- [ ] Why the drop timer writes the status before deleting files, and why officers use grid view
- [ ] Ledger refusal (37359) vs permission refusal (229): which comes first, and how C3 showed each
- [ ] Why a tool call writes a "started" row before it runs, and what `call_id` pairs
- [ ] What may go into the ledger, and why it can't hold applicant data (D-071)
- [ ] `actor_id` vs `committed_by`: claim vs evidence
- [ ] Why the digest is kept outside the database, and who can verify it (D-077)
- [ ] For `func-tools`: what the Function App, the app registration and the managed identity each do, and which direction each works in
- [ ] Walk one tool call from a hosted agent: who gives the token, who answers 401, 403 and 400, and as whom the tool reads SQL
- [ ] The hosted agent's four grants: where each lives, and which two Bicep gives (and why only after the first deploy)
- [ ] Agent identity vs project identity: who pulls the image, who calls the model and writes the ledger
- [ ] Why Compliance looks rules up by number but searches once for the activity (D-090, D-091)
- [ ] Which run gets a decision pack, an RFI letter or nothing, and why A5 still gets a pack (D-106)
- [ ] Template vs example; what `fill()` refuses, and why the version goes into `work.drafts`
- [ ] Why an activity no rule covers gets no recommendation, and how the scope lists made it decidable (D-094, D-095)
- [ ] Why the agents are a fixed workflow with models only inside some steps (D-080, D-082)
- [ ] The four checks on the AI's summary, and what the pack says when one fails (D-102)
- [ ] Why the tool doesn't write `work.drafts`, and who does
- [ ] Who can open `Drafts/air_industrial`, and why the folders were made before any draft (D-105)
- [ ] Why the PDF copy can't fail a run, and how we found out the narrow grant allows it (D-104, DR-001)

- [ ] Trial licence vs trial environment; why the admin needed a licence first (Part F)
- [ ] Environment vs solution vs publisher; the two meanings of "managed"
- [ ] Why only the flows write Dataverse, and why the flow reads a SQL view instead of being triggered by the agent (D-109, D-110)
- [ ] What `work.v_review_queue` shows for A1 (re-run), A2, A5 and A8, and why it needs no "picked up" marker
- [ ] Connector vs connection vs connection reference; whose identity a flow's step runs as (11b)
- [ ] The running order from intake to the sent letter, and why the copilot reaches the approval through a small wrapper flow (11b §1.3, §5)
- [ ] How the officer's token becomes a token for the tools API (on-behalf-of), and which two places refuse another department (12 §4, §6)
- [ ] Why the model answers questions but a fixed topic submits, and two times the model overstepped (12 §6, BF-G11, BF-G24)
- [ ] Walk one case from intake to the sent letter, naming the identity that commits each step, and say what isn't automatic yet (13 §2, §5)
- [ ] Why A8 ending with no decision is a pass (13 §3)
- [ ] What our GitHub workflow runs, why it needs no Azure secret, and why a clean clone found 45 failures the laptop never showed (13 §6, BF-V01)
- [ ] Why DI-002 met every target and still had to be fixed, and how the ink check tells a signed form from an empty signature box (14 §3)
- [ ] Why the evaluation saves the service's answers before scoring, and what that saved us (14 §2)
- [ ] When the applicant's declared document type is used, and why that can't let a bad document pass (14 §3, D-128)
- [ ] Why `Case ready` skips a case with the same run ID, and why the flow stays off except during sessions (D-115, R-17)
- [ ] How the approver and the escalation contact are found from Entra groups, and what happens if nobody is in both (D-116)
- [ ] Why the approval flow replies "submitted" before the approval is answered (D-117)
- [ ] What the applicant receives, and how it differs from the agent's draft (D-120)
- [ ] What goes into the ledger for an approval and for a return, and why the comment is a hash (D-118)
- [ ] Why we didn't set concurrency 1 on the approval flow (R-19)
- [ ] What the solution export contains, and why it has placeholders

Older, longer versions of these notes are in `archive/`. How new notes are written: [[WRITING-GUIDE]].
