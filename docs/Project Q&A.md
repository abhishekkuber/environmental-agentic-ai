---
tags: [projects/tm-assessment, interview-prep]
aliases: [Project Q&A, AI engineer Q&A, Interview Q&A]
created: 2026-11-30
updated: 2026-12-07
---

# Project Q&A: agentic permit processing on the Microsoft stack

> Model questions and short answers about the design decisions and the how-to of this project, for an AI engineer interview or assessment walkthrough. Answers cite the brief (§) and the decision log (D-0nn). Updated at each phase. Covers work up to **the end of phase 2 (2026-12-07): infrastructure deployed, data loaded, indexes built and measured**.

Related: [[00 Project Index]] · [[01 Decision Log]] · [[UC1 Solution Architecture (Draft)]] · [[07 Identity and Access Record]]

---

## 1. Scope and approach

**Q: What does the solution do, in one breath?**
- Takes a permit/NOC application pack from submission to a **cited, auditable draft decision or RFI**.
- Agents read, check completeness, test against the rules and the applicant's history, then draft.
- An officer reviews and approves in Teams; only then does Power Automate change anything outside the system.

**Q: Why build both use cases, and why UC1 first? (D-001)**
- UC1 is closest to my experience (document RAG), so the shared foundations get built right quickly.
- UC2 adds what UC1 doesn't show: event-driven triggers and text-to-SQL agents.
- UC2 reuses the tenant, Foundry, models, identity, IaC and monitoring; the write-up states what was reused.

**Q: What's the hard boundary in the design?**
- Agents **read, analyse and draft**; they never act externally.
- External effects (decision written, letter sent) happen only via Power Automate after a **recorded human approval** (§2.4 principle 1, §3.11 Human accountability).

**Q: What did you choose not to build, and why?**
- Publishing the copilot to Teams (licence cost, D-004).
- Real GIS (`buffer_check` is a stub, A-18).
- API Management and private endpoints until hardening (cost, D-031).
- Applicant status assistant (Could item).
- Secondary language, deferred until confirmed (D-020).
- Each one is stated as a gap with a reason, which the definition of done allows (§5.2).

---

## 2. Tenant, licensing and trials

**Q: Why your own tenant instead of waiting for a sandbox? (D-002)**
- No Tech Mahindra ID yet, and sandbox provision is an open question (§5.5, Q-01).
- Copilot Studio and the Power Platform developer plan need a work account, so a personal Microsoft account won't do.
- One Entra tenant for M365, Azure and Power Platform keeps managed identities, OBO and Teams approvals in one directory.
- Cost: trial clocks (~30 days). Mitigation: setup is recorded, and IaC lets me rebuild elsewhere.

**Q: Why Business Premium rather than Basic? (D-003)**
- The baseline asks for classification and sensitivity labels (§2.6 Data governance).
- Basic has no full sensitivity labelling; Premium adds manual labels, retention, Audit (Standard) and Compliance Manager.
- Both trials are free with recurring billing off. Auto-labelling needs E5, so it goes on the roadmap.

**Q: Why not publish the Copilot Studio agent? How do you defend the gap? (D-004)**
- Trial licences can't publish; publishing needs paid licences or credits.
- The goal is the full agent lifecycle; publishing adds cost, not design.
- The officer copilot is built and tested in the **test pane**; Teams approval cards still run via Power Automate.
- FR-1.15's "Teams channel" is partly shown and stated as a gap (A-02).

**Q: How did you sequence the trials? (D-005)**
- Now: M365, Azure, Power Apps Developer Plan (no time limit).
- Later: Copilot Studio trial, once the backend works, so trial days aren't wasted.
- UC2 only: Field Service trial.
- Risk: the demo must be recorded inside the M365 window (R-01).

**Q: Why Dataverse custom tables instead of a Dynamics 365 app? (D-016)**
- Developer environments can't install D365 apps.
- UC1 needs no D365-specific feature; custom tables give case and decision records with security roles.

---

## 3. Identity and access

> Explained from zero: [[02 Identity and Access]].

**Q: Why create 10 test users and 8 groups? (D-032, A-36)**
- They simulate the Authority's real users: intake officers, technical reviewers and section heads per department, a policy owner, a platform owner and an applicant mailbox (§3.3).
- They make the access rules testable: department isolation (A7), risk routing (BR-1.6), recorded approvals (BR-1.3) and policy-owner-only rule changes (BR-1.7).

**Q: Why both department groups and role groups?**
- Access needs **two facts**: which department's cases (`grp-dept-*`) and what you may do (`grp-role-*`).
- Two small dimensions combine; one group per persona would multiply as departments grow.
- Tools check both on every call (07 §5.9).

**Q: Why does `intake.other` exist?**
- A negative test: it has a role but no department.
- It proves a role alone grants nothing: denied, and logged.

**Q: Why `head.gw`, beyond the original spec?**
- High-risk PT-2 cases need a Groundwater section head to approve (BR-1.6); otherwise the routing can't be tested for both departments.

**Q: How is "officers see only their department's cases" enforced? (§3.11 Access)**
- Defence in depth:
  - **SharePoint:** department folders with broken inheritance.
  - **Dataverse:** rows owned by department teams, plus security roles.
  - **Tools:** the officer's identity arrives via OBO and is checked on every call.
  - **SQL:** read-only views, with masking.
- Denied calls are written to the audit ledger.

**Q: Managed identity vs on-behalf-of: where does each apply?**
- **Managed identity:** a *service* calling a service (Function to AI Search). No secrets; Azure manages the credential.
- **OBO:** a service acting *as the signed-in officer*, so the officer's department and role are checked (copilot → tool).
- Rule: data access uses the service's least-privilege identity; authorisation decisions use the officer's identity.

**Q: How did you decide which Azure role each identity gets?** (note 02 §10)
- Start from the verb in the brief (read rules, operate monitoring), decide whether it's managing or using the resource, take the smallest built-in role, at the narrowest scope, temporary if possible.
- Example: the tools read rules, so Search Index Data **Reader** on the search service only; not Contributor, because whoever writes the index controls what the agent treats as regulation (BR-1.7).

**Q: Why not make the platform owner a Contributor?** (§3.3)
- Its job is watching the system: Reader, Monitoring Reader, Log Analytics Reader on the resource group.
- Contributor could change or delete resources; it would still not see data, but it could break the service. Access changes go through Bicep instead.

**Q: Why does a Function App need Storage Blob Data *Owner*? Isn't that too much?**
- It's Microsoft's minimum for a Functions host that runs without storage keys.
- Least privilege has a floor, so we limited the blast radius: one storage account per app, no case data in it, no Queue role (D-043).

**Q: Why write your own SQL roles instead of `db_datareader` / `db_datawriter`?**
- The built-in roles cover every table. Ours grant only the masked views (`agent_reader`), or insert-only on the audit table (`agent_writer`), so the audit log stays append-only. Nobody has UNMASK.

**Q: Why is the admin account never a demo persona?**
- It's Global Admin, so it can see everything; demoing with it would hide access bugs.
- It keeps the builder separate from the business users (least privilege).

---

## 4. SharePoint

**Q: Why this site structure? (D-033)**
- One `Permits` team site with five libraries: Applications, Rules, Templates, Drafts, Archive. That's one library per lifecycle stage.
- Department folders under Applications are limited to their department group, so isolation is enforced at storage level.
- Rules and Templates: everyone reads; only `grp-role-policy` can change them (BR-1.7, threat T-14).

**Q: Why Contribute and not Edit for the policy owners?**
- Contribute lets them add, edit and delete documents but **not** change library settings or permissions.
- Least privilege: they publish rules; they don't administer the library.

**Q: How did you prove it works?**
- Signed in as `reviewer.gw`: can't open `air_industrial`, can't edit `Rules`. Recorded as passed (07 §5.2). Re-checked after the uploads (2026-12-06).

**Q: How does a script on your laptop upload to SharePoint without a secret, and without reaching every site? (D-048, D-050)**
- An app registration `app-permits-ingest-dev`: public client (no secret), delegated Graph permission `Sites.Selected`, signed in through the browser (device code is blocked by security defaults).
- `Sites.Selected` reaches **no** site until one is granted; the grant is stored on the `Permits` site itself (`write`). Proof: `Permits` 200, the root site 403.
- Delegated means it acts as the signed-in person, never with more than they have.

**Q: Why did your file hashes not match after uploading Word files?**
- SharePoint writes its own metadata into a .docx when storing it ("property promotion": `customXml/`, `docProps/custom.xml`). The text (`word/document.xml`) is unchanged.
- So Word files are compared by their `word/` parts; PDFs and JSON byte for byte.

---

## 5. Synthetic data

**Q: Why synthetic data, and why Faker and templates rather than an LLM? (D-021)**
- The brief requires fictional data (§5.2: no real personal data).
- An LLM generator would make ground truth depend on the kind of model being tested, and it isn't reproducible.
- Faker plus templates plus hand-written YAML with seed `20261125` gives a byte-identical rebuild (`make all`, 934 files).

**Q: What does "facts first, render second" protect you from?**
- Defects are planted in the structured facts **before** rendering to PDF.
- Labels are derived from the facts by an independent rules engine, so they can't drift from the documents.

**Q: What's in the dataset?**
- Registry: 300 applicants, 500 sites, 12 protected areas, 540 licences, 150 prior decisions, 40 open cases.
- 7 rule documents (60 clause versions), including RD-01 v1 → v2 on 2026-07-01 (buffer 300 m → 500 m).
- 105 packs (60 core + 45 extra: fairness, resubmission, red team, performance) as 574 PDFs; 30% look like scans.
- Evaluation sets: 150 retrieval, 30 unanswerable, 30 trajectories, 21 red-team, consistency and fairness sets.
- Checks: 341, all passing.

**Q: How does the data test the hard requirements?**
- **Stale citations:** 25 superseded-trap questions on RD-01 v1 vs v2.
- **Prompt injection:** a hostile pack, plus hidden white 2 pt text (R-02).
- **Fairness:** 20 pairs with the same facts but a different name and nationality.
- **Abstention:** 30 unanswerable questions on topics with no clause (noise, solar farms, …).
- **Defects:** expired licence, missing signature, mismatched coordinates, missing survey, illegible scan.

**Q: Won't synthetic data make your scores optimistic?**
- Yes, and the write-up says so (R-07, Data Preparation §8).
- Template layouts and simulated scans are easier than real packs; labels come from a rules engine, not an independent expert (A-19).
- With real data I'd expect lower extraction and retrieval scores; I'd re-baseline before trusting any target.

**Q: Why defer the secondary language? (D-020)**
- The brief never names it, and it's a Should item (A-07).
- Language is an explicit field everywhere, so adding one is a config change plus templates.
- Dependent items are reserved and flagged, not dropped.

**Q: How did the data get into Azure SQL?** (note 05 §5)
- Bicep created only the empty database. A loader in the repo (`make sql-load-azure`) signs in with an Entra token, runs `schema.sql`, inserts the registry CSVs with parameterised statements, seeds config and runs 22 checks.
- It refuses to run on a database that already has tables, so it can't wipe real work. The whole database can be rebuilt from the repo (§5.2).

**Q: Why do the agents read views, not tables?** (§3.9 "read-only views for agents")
- A view is a saved query: the tools see only the fields a case needs. `v_applicant_history` has refusal and open-case counts, but no email, national ID or phone.
- Less personal data reaches the model (§3.11 Personal data), and the tools' role can't touch the raw tables at all.

**Q: How is the audit log made immutable?** (FR-1.19, §2.6 Audit)
- `audit.agent_steps` is an **append-only ledger table**: SQL refuses UPDATE and DELETE for everyone, the admin included, and keeps a hash chain that reveals tampering.
- The roles add a second layer: writers may only INSERT; the platform group may only read.

**Q: Isn't masking enough to protect personal data?**
- No. Masking only changes what a query returns; the admin and anyone with UNMASK see real values. Nobody has UNMASK, and the agents use views that leave those columns out entirely.

---

## 6. Architecture and orchestration

**Q: Why a fixed-order workflow and not an autonomous planner? Isn't that "less agentic"? (D-010)**
- The brief wants ≥ 95% same verdict across repeated runs, replayable audit and a step budget (§3.8).
- Fixed stages (intake → records → compliance → risk → drafting → review) make runs reproducible and every step auditable.
- LLM judgement still sits **inside** each step and in re-planning and escalation.
- Microsoft's own guidance: use workflows when steps are well defined.

**Q: Why Microsoft Agent Framework over Semantic Kernel?**
- It's the successor to Semantic Kernel and AutoGen, with the same Azure integration.
- It gives explicit workflows, parallel steps (records and compliance) and tracing in Foundry.

**Q: Why not Copilot Studio as the orchestrator?**
- Too little control over step budgets, parallelism and evaluation gates.
- Copilot Studio stays the **officer experience** layer; Foundry and code do the multi-step work.

**Q: Where do the agents run? (D-011)**
- As a Foundry hosted agent (containerised Agent Framework code) on the brief's target platform.
- Fallback if it's unavailable in the region: Azure Container Apps, still using Foundry for models, tracing and evaluations (R-03).

**Q: How does least privilege apply to agents?**
- Each specialist has only its own tools; the supervisor has **no write tools**.
- The drafting agent can write a draft file but has no send tool.
- Read tools and write tools sit behind separate identities.

**Q: Why does the intake API create the case record if "Dataverse writes only after approval"? (D-017, A-15)**
- FR-1.1 needs a case at submission. Deterministic intake code (not an agent) creates it.
- The "after approval" rule applies to **decisions and outcomes**, which only Power Automate writes.

**Q: How is completeness decided? (D-013)**
- A deterministic rules engine over the extracted fields: each item is present, missing or invalid, with a reason and the page.
- The LLM is used only for classification fallback and RFI wording. This meets the ≥ 95% accuracy target reproducibly.

**Q: How is the audit trail made immutable? (D-015)**
- `audit.agent_steps` is an append-only ledger table in Azure SQL; the runtime identity can only insert.
- Each step records prompt version, model version, retrieved chunk IDs, tool calls, the safety result, tokens, cost and the human action (§2.6 Audit, FR-1.19).

**Q: How do you design an agent tool? (tool design standard, handoff 2026-12-07-phase3a-tools)**
- One job per tool, with a strict typed input and output (Pydantic): unknown fields refused, IDs with patterns, fixed value lists.
- The OpenAPI contract is generated from the same models, versioned, and snapshot-tested.
- Guardrails sit in the tool (in-force filter, safe fields), never only in the prompt (D-012).
- Typed errors that say whether to retry; one structured log line per call; no secrets (Entra only).

**Q: Why don't tools accept the application date from the agent? (D-052)**
- The date picks the rule version (A-12). If the model passed it, an injected sentence could move it to the old rule.
- Tools take only a case ID and read the date from the case record (a narrow SQL view).

**Q: What happens when a tool fails mid-run? (A8)**
- It returns a typed error: retryable (429, 503) or not (bad input, not found, forbidden, unreadable rule).
- The supervisor retries at most twice, then sends the case to the human work queue with context. No partial decision.

**Q: How do you stop a Function App from being called by anyone without using keys? (D-054)**
- Function keys are shared secrets, so they're off. The platform's built-in Entra authentication checks a token before the code runs.
- Only listed identities may call: the agent runtime now, and the copilot on the officer's behalf later.

---

## 7. Grounding, retrieval and safety

**Q: Why enforce the in-force clause filter in the tool, not the prompt? (D-012)**
- Rules change: a case must be judged by the version in force on its application date (A-12).
- A prompt instruction can be ignored or argued around; a filter in the AI Search query means superseded clauses **never reach the model**.
- Tested by the 25 superseded-trap questions (§3.14 stale-citation risk).

**Q: How do you stop invented quotes? (A-25)**
- Every quote must be an **exact substring** of the cited chunk after normalisation; if not, the finding is rejected.
- Strict and cheap; no fuzzy matching.

**Q: What happens when there's no supporting rule?**
- The agent abstains with "cannot determine" (§2.4 principle 2), measured on the 30 unanswerable questions.

**Q: How do you handle prompt injection in uploaded documents? (§3.11)**
- Layered controls:
  - document text is passed as **data** in a delimited field
  - Prompt Shields runs on every document
  - tools are restricted, and the supervisor has no write tools
  - output schema is validated before any side effect.
- Suspected injection: not approved, routed to an officer (A-29), logged. Proven with red-team cases.

**Q: How do you handle hallucination overall?**
- Retrieve before answering; cite every finding; verify quotes; filter by version and date; abstain when unsure.
- A human approves; evaluation sets run before each release.

**Q: How do you evaluate an agent?**
- Retrieval (recall@k, precision@k) separately from answer quality (groundedness).
- Trajectories (right tools, step limits, escalation points).
- Red-team cases, consistency across 5 repeated runs, fairness pairs, and extraction F1 against labels.
- Each run is logged with data, prompt and model versions (06 Evaluation Log).

**Q: How do you keep superseded rule versions out of answers? (D-012, FR-1.7)**
- Both versions stay in the index, each with `effective_from` and `effective_to` (the first day it no longer applies).
- The **tool** puts a filter in the query: permit type, language, `effective_from ≤ date < effective_to`. Search filters first, then ranks, so out-of-force chunks never compete.
- Evidence (RB-001): without the filter, 24–25 of 25 trap questions pull in the old 300 m clause; with it, zero, in every mode. One old version even ranked first on wording alone, which is why ranking can't be trusted with versions.

**Q: What were your retrieval baseline results? (FR-1.8)**
- 150 questions, 4 modes × filter on/off, k = 5. Production (hybrid + semantic, filtered): **recall@5 0.957** (target 0.90), MRR 0.905, superseded 0.
- Recall is similar across modes (0.93–0.96); semantic ranking mainly moves the right clause to first place (MRR 0.872 → 0.905).
- 9 misses, grouped: buffer questions pulled to the protected-area guideline; "documents disagree" questions that never say "consistency"; second clauses of two-clause questions. Details: `eval/README.md`.

**Q: Why build the index from SharePoint, and how do you know it's fresh? (§3.9 RAG 3)**
- Policy owners publish in SharePoint (BR-1.7); the index is a copy built from it, with `source_hash` and `source_modified` per chunk.
- Re-runs skip unchanged files (same SHA-256) and replace the chunks of changed ones. A freshness report compares SharePoint with the index: 8/8 fresh. Automating re-index on publish is open (Q-15; FR-1.18 says within 15 minutes).

**Q: What didn't work well yet?**
- Precedents (FR-1.12): only 30% of 20 gold cases got ≥ 2 of 3 expected. Search matches district names and topics; "similar case" means the same activity, problem, quantity and distance. A design question (Q-16), not tuning on 20 cases.
- "No answer" scores overlap with real ones (1.60–2.28), so abstention needs a coverage check, not just a threshold (FR-1.10, measured in Phase 4).

**Q: Who can change the search index now? (D-045, D-051)**
- Nobody holds document-write access: the builder's temporary write roles were removed after loading; uploading as the admin gives 403. The builder keeps read-only access for local tool runs and evaluations.
- Lesson: Owner turned out to cover index *definitions* (a management permission); what Owner lacks is data access. Check a role's actual `actions` and `dataActions`.

---

## 8. Region, residency and models

**Q: Why one region for everything? (D-030, A-08)**
- The brief: data and model deployments must stay in the agreed region (§2.5, §2.6).
- One region also gives simpler networking and private endpoints later.
- Chosen: **South India**. Any service missing there is recorded as an exception, never switched silently.

**Q: Why two model tiers? (D-014)**
- A small model for intake checks and normalisation, a large one for compliance reasoning and drafting, plus one embedding model.
- Cost control (§3.14) without losing quality where reasoning matters.

**Q: Standard vs GlobalStandard deployments: why Standard? (D-039)**
- Standard processes prompts **in the resource's region**; GlobalStandard may process them anywhere.
- Residency comes first. GlobalStandard is acceptable only as a recorded exception: data at rest stays in India, processing is global.

**Q: Why pin model versions and turn off auto-upgrade?**
- An auto-upgrade would silently change behaviour, so evaluation runs wouldn't be comparable.
- Versioned model configuration and a rollback path are in the baseline (§2.6 Model and prompt management).
- Deployment names (`chat-small`, `chat-large`, `embedding`) are stable aliases, so swapping a model is a parameter change.

**Q: How do you check a region before committing?**
- `az cognitiveservices model list -l <region>`: which models, versions and SKUs exist.
- `az cognitiveservices usage list -l <region>`: quota.
- `az functionapp list-flexconsumption-locations`, and `list-skus` for Document Intelligence and Content Safety.
- The brief expects quota planning (§3.14).

---

## 9. Infrastructure as code (Bicep)

**Q: Why IaC at all?**
- The brief requires it: rebuild from the repo by following the README (§2.4 principle 8, §5.1 item 3, §5.2).
- Same template plus a different `env` gives an identical test or prod environment with separate indexes (§3.10).
- Security settings become reviewable code; teardown is one resource-group delete.

**Q: Why Bicep over Terraform? (D-035)**
- Native to Azure: no state file to manage, new resource types available on day one.
- `what-if` previews every change. The brief accepts either.

**Q: How is the Bicep organised?**
- `main.bicep`: all core resources, identities, roles and diagnostics (resource-group scope).
- `modules/functionApp.bicep`: a reusable Function App pattern, used twice.
- `main.bicepparam`: dev values; tenant-specific IDs read from **environment variables**, so the repo holds nothing tenant-specific.
- Names are `<type>-permits-<env>-<suffix>`, with the suffix from `uniqueString`; everything is tagged.

**Q: What does `what-if` do, and why run it every time?**
- It shows what a deployment would create, modify or delete, without doing it.
- It catches accidental deletes or drift before they happen.

**Q: How do you deploy? (how-to)**
- Sign in: `az login --tenant <tenant>`; export the admin object ID, UPN, platform group ID and client IP.
- `az deployment group what-if -g rg-permits-dev --template-file infra/main.bicep --parameters infra/main.bicepparam`
- `az deployment group create ... --name core-<timestamp>`, saving the outputs (names and endpoints only).
- Verify with `az resource list`, list the model deployments, list the role assignments.

**Q: What did you deliberately leave out of the first template?**
- API Management and private endpoints (hardening).
- Container registry for the hosted agent (added when the agent is built).
- Alert rules and dashboard (operations phase).
- Budget (created by hand before any resource).

**Q: Common deploy errors and fixes?**
- `PrincipalNotFound`: a new identity hasn't replicated in Entra yet. Rerun; deployments are idempotent.
- `InsufficientQuota`: lower the capacity or request quota.
- Name conflict: a soft-deleted Cognitive Services account or Key Vault still holds the name. List deleted, then purge.
- `LocationNotAvailableForResourceType`: the service isn't in the region. Make a decision; don't switch silently.

---

## 10. Azure services, tiers and cost

**Q: What does each core resource do in the solution?**
- **Foundry resource + project:** agents, model deployments, tracing, evaluations (§2.5, §3.8).
- **AI Search:** rule and precedent indexes with hybrid search and the in-force filter (§3.9).
- **Document Intelligence:** field extraction with page and region references (§3.7).
- **Content Safety:** Prompt Shields (§2.6).
- **Azure SQL:** registry, working store, audit ledger (§3.10, D-015).
- **Function Apps:** tools and intake API (§3.8).
- **Key Vault:** any unavoidable secret.
- **Log Analytics, App Insights:** monitoring and traces (§3.12).
- **Storage:** Function state and code packages.

**Q: How did you keep dev cost near zero? (D-031)**
- AI Search Free; Content Safety F0; Azure SQL free offer that **auto-pauses** when the free allowance runs out.
- Functions on Flex Consumption (scale to zero); pay-per-token models.
- Log Analytics capped at 1 GB/day.
- One resource group; budget alert at 50/80/100% before any resource.
- What still costs money: model tokens, Document Intelligence pages (S0), storage (cents).

**Q: Why Document Intelligence S0 and not the free tier?**
- F0 reads only the first 2 pages of a document; packs run up to 30 pages (§3.11 Performance).

**Q: Why AI Search Free if the brief wants a semantic ranker?**
- Microsoft's tier page says the semantic ranker *runs* on Free but isn't recommended for large workloads; the data-load handoff tries enabling it.
- If it's not enough, move to **Basic**: a parameter change (`searchSku`).

**Q: Why Flex Consumption for Functions? (D-036)**
- Linux Consumption is the legacy plan; Microsoft recommends Flex for new apps.
- Flex scales to zero, supports identity-only host storage (no storage keys), and supports VNet integration for the later private endpoints.

**Q: Why two Function Apps instead of one?**
- The intake API **writes** cases; the tools only **read**. Separate apps get separate identities and roles (§2.4 principle 3).
- One app with both would give a read tool write rights.

**Q: Why separate Document Intelligence and Content Safety resources instead of using the Foundry resource? (D-038)**
- The tools identity can call extraction and Prompt Shields with **no right to call the models**.
- It also gives separate metrics and cost lines for the cost model.

---

## 11. Security baseline in the infrastructure

> Explained from zero: [[02 Identity and Access]] §4 (keys) and §7 (who may do what).

**Q: Why disable key authentication everywhere? (D-037)**
- The baseline is no shared keys or secrets in code (§2.6, §5.2). With keys disabled, that's enforced by the platform, not by discipline.
- Clients use `DefaultAzureCredential`: `az login` locally, managed identity in Azure.
- Cost: data-plane roles must be assigned explicitly, even to the admin, because Owner doesn't include data access.

**Q: Which identities exist, and what can each do?**
- **Foundry project identity** (agent runtime): call models, read indexes.
- **`id-func-tools-dev`:** read indexes, call Document Intelligence and Content Safety, read secrets.
- **`id-func-intake-dev`:** Function storage; later SharePoint write (Graph `Sites.Selected`) and SQL `intake_api`.
- **Admin:** build roles; the Search contributor role is **removed after the indexes load**.
- **`grp-role-platform`:** Reader, Monitoring Reader, Log Analytics Reader. Monitoring only, no data.

**Q: How do SQL permissions work without passwords?**
- The server uses Entra-only authentication, with the admin as SQL admin.
- Identities become database users (`CREATE USER [...] FROM EXTERNAL PROVIDER`), mapped to roles in `schema.sql`: `agent_reader`, `agent_writer`, `intake_api`, `auditor`.
- PII columns are masked; nobody has UNMASK.

**Q: Why is SQL reachable over the public endpoint?**
- It's a dev trade-off: firewall allows Azure services plus the builder's IP.
- Private endpoints are the production step (§2.6 Network), shown in the roadmap.

**Q: Why no purge protection on Key Vault?**
- In dev it would block reusing names after teardown for the retention period.
- It's on in production.

---

## 12. Local setup (how-to)

**Q: What did the local toolchain need?**
- VS Code, Python 3.11, Azure CLI, Azure Functions Core Tools, Bicep CLI, Power Platform CLI (`pac`), M365 Agents Toolkit.
- On macOS, Functions Core Tools needed `brew link --overwrite azure-functions-core-tools@4`.

**Q: What did you set up in the CLI before any deploy?**
- `az login --tenant <tenant>` so you're in the right directory; default region and resource group set.
- Resource providers registered: CognitiveServices, Search, Sql, Web, KeyVault, Insights, OperationalInsights, Storage, MachineLearningServices, App.
- Why: a new subscription can't create a resource type until its provider is registered.

---

## 13. Ways of working and audit trail

**Q: How do you keep an audit trail of the project itself? (D-034)**
- A project record in `docs/logs/`: index, decision log, setup, data, change log, risks, evaluations, access record.
- Decisions get a number and are never deleted, only superseded with a reason.

**Q: How do the planning chat and Claude Code work together? (D-040)**
- The chat plans and decides, then writes handoffs (`docs/handoffs/`) and log entries.
- Claude Code builds and runs (code, `az`, deploys), fills in the handoff result and updates the logs.
- The repo is the shared state. `CLAUDE.md` holds the rules: no secrets, Bicep only, ask before costly actions.

**Q: Why one repository? (D-041)**
- The brief asks for a repository with README, setup, IaC, CI/CD and the Power Platform export (§5.1 item 3).
- One repo keeps the history from data to deployment in one place; UC2 reuses `infra/`.

---

## 14. Microsoft stack: general questions

**Q: Copilot Studio vs Foundry: when do you use which?**
- **Copilot Studio:** the user-facing experience, topics, connectors, Teams, quick iteration (low-code).
- **Foundry and code:** multi-step agents, custom tools, evaluations, versioning (pro-code).
- Often both: Copilot Studio as the front door calling Foundry agents or APIs. That's this design.

**Q: How does Azure AI Search hybrid search work?**
- Keyword (BM25) and vector queries run together; results are merged with Reciprocal Rank Fusion.
- An optional semantic ranker re-ranks the top results.
- Filters (permit type, effective dates) restrict the candidates **before** ranking.

**Q: Prompt Shields: direct vs indirect attacks?**
- **Direct:** the user's prompt tries to jailbreak.
- **Indirect:** instructions hidden in documents or emails the agent reads. This is the main risk for UC1's uploaded packs.

**Q: What does Document Intelligence return that matters here?**
- Fields and text with **confidence scores** and **bounding regions** (page and position).
- Low confidence (< 0.80, A-20) is flagged for the officer, not guessed. Page references let the officer see the evidence.

### Intake API (Phase 3 Part B)

**Q: How does an application become a case? (FR-1.1, D-017)**
- Two ways in: the portal calls a REST API (OpenAPI contract), or an intake officer drops the PDFs in a SharePoint folder and fills a few columns; a timer picks it up.
- Both run the same plain-code procedure: check the envelope, fingerprint, case number from a SQL sequence, files to the department's folder, case row and audit row in one transaction. No model: a document can't change how a case is created.

**Q: What happens if the portal sends the same pack twice?**
- The submission ID is the idempotency key. Same fingerprint → 200 with the existing case; different content under the same ID → 409. A timeout and resend never makes two cases; proved by resending all 105 packs (0 new cases).

**Q: How is the intake API secured without keys? (D-062, D-069)**
- Easy Auth (App Service's built-in Entra sign-in) refuses anything without a valid token for the API: 401 before our code runs. Our code then requires the `Submission.Submit` role (403). Assignment-required on the app registration means only assigned callers get a token at all.
- The Function App's own identity can write to one SharePoint library and insert into two SQL tables; nothing else.

**Q: How do you stop one department filing into another's area?**
- The department is never an input: it comes from the permit type. In the drop folder, a pack whose permit type belongs to another department is refused, and each department's drop folder is writable only by that department's group.

**Q: What did testing in the real environment find that unit tests didn't?**
- Version-2 tokens carry the bare client ID as audience (Easy Auth must accept both forms); a SharePoint folder's Properties pane can't show our columns (officers use grid view); the serverless database's one-minute wake-up crashed the first drop tick (now a "retry"). All recorded with fixes.

### Audit ledger (Phase 3 Part C)

**Q: How do you prove the audit trail can't be changed? (FR-1.19, D-015, D-073)**
- `audit.agent_steps` is an append-only ledger table: SQL refuses UPDATE and DELETE for everyone (error 37359). In the deployed database we tried both as the admin and as every service identity, each in a rolled-back transaction, and inserted nothing: all refused, 106 rows and the oldest row's fingerprint identical before and after (AU-001).

**Q: What exactly is recorded for an agent step? (D-070)**
- One row per model call (prompt version, model, tokens, safety result, tools requested) and a started/finished pair per tool call, paired by a call ID. The started row is saved before the tool runs, so a crash still leaves a trace; a tool can't run if its started row can't be written.

**Q: The ledger can never be deleted. How does that fit retention rules? (D-071)**
- The ledger holds IDs, hashes and pointers, never applicant data or document text. The content lives in the working tables and SharePoint, where retention applies; the hashes still prove what went in and out.

**Q: How would someone detect tampering by an admin? (D-074, D-077)**
- The ledger keeps a hash chain; we save a digest (its fingerprint) outside the database and verify against it. The auditor role can run the verification itself, so the check doesn't depend on the admin.

**Q: How do you know which prompt produced an output? (D-072)**
- Prompts are versioned files registered by SHA-256 with the model they were evaluated with. The writer refuses a model call whose prompt isn't registered or whose file changed since registration.

### Agents (Phase 3 Part D)

**Q: Where do the agents run, and how do you know? (D-078, D-086)**
- As a Foundry hosted agent, `uc1-agent`: our Agent Framework code in a container, from a registry built in Bicep, deployed by a repo script.
- Foundry gives it its own agent identity. Every ledger row of the hosted runs (A1, A2, A8) is committed by that identity, not by a person (AG-002).

**Q: What does the model decide, and what doesn't it? (D-080, D-082, D-092)**
- It judges one requirement against one clause, and whether the activity is covered, always with a quote.
- Code fixes the route, which rules apply, the version in force, the risk score and the recommendation. Code checks every quote word for word and every number rule; a disagreement becomes "unclear" for an officer.

**Q: How do you handle an activity no rule covers? (A5; D-091, D-094, D-095)**
- One search per case with the activity; the AI checks it against the scope clauses, which list what they cover.
- Not covered → an `unclear` finding, no recommendation, and the case goes to an officer's work queue.

**Q: What happens when a service is down? (A8)**
- 2 retries, then the case stops in the work queue with a plain message for the officer; no partial decision, and every attempt is in the ledger.

### Drafting (Phase 3 Part E)

**Q: What does the officer get after a run? (D-101, D-106)**
- A Word draft in SharePoint `Drafts/<department>/<case_id>/`, plus a PDF copy: a decision pack for an assessed case, an RFI letter for an incomplete one, nothing for a run that stopped.
- If the AI made no recommendation (a hidden instruction, an activity no rule covers), the pack says "No AI recommendation: officer decision needed" and why.

**Q: Can the AI put something wrong in the pack? (D-102, D-107)**
- It writes only the summary and the open questions. Findings, citations, conditions and the recommendation are copied from the checked assessment, and a quote appears only if it matched the rule word for word.
- Code checks the summary: no recommendation word that disagrees, no number or clause that isn't in the data, a question per unclear finding. If one fails, a plain summary written by code is used, and the pack says so.

**Q: Can the agent send the letter or issue the permit? (§3.8)**
- No. No tool can send, mail or issue; the tools' identity may write only to `Drafts` and read the templates. Sending happens after an officer approves (Part F).

**Q: How do you know the drafts are right? (DR-001)**
- The hosted agent ran A1, A2 and A5 in Azure; a script downloaded each draft and checked folder, footer, placeholders, links to the rule and the evidence, the banner and the template version. All three passed.

---

## 15. Approval workflow (Part F)

**Q: How do you guarantee nothing reaches the applicant before a human approves? (FR-1.17, BR-1.3)**
- The agent has no send tool and no Dataverse write. Only the flow emails, archives and records a decision, and those steps sit in the one branch that runs after an **Approve** answered in Teams by the approver's own sign-in.
- A high-risk approval without a reason is treated as a return (D-111, §3.14). Tested in WF-001: returns sent nothing.

**Q: How is the approver chosen? (D-116)**
- The risk tier names a role (technical reviewer, or section head for high risk). The flow reads the role's Entra group and the case's department group and takes someone in both. No names in the flow; a joiner changes only in Entra. On a 10-minute timeout (demo value) the department's section head is asked.

**Q: For a low-risk case, doesn't the reviewer approve their own review? (D-111)**
- Yes, by design. The brief's technical reviewer "edits and decides"; higher risk goes to a more senior person (BR-1.6). So for low and medium risk the Teams approval is the reviewer's formal sign-off, recorded with their identity and time; for high risk a second person, the section head, approves.
- Kept as is on 2026-12-15 (user). A real authority wanting two people on every decision would change one step in the flow: send every approval to the section head, or leave the submitting officer out of the approvers.

**Q: Why does the applicant's letter differ from the agent's draft? (D-120)**
- The agent drafts before anyone approves, so the draft can only say "Draft" and can't name the approver. After approval the flow fills two named boxes in the Word letter (who approved and when; the signature), then makes the PDF. Edits the officer made in Word come through too.

**Q: How do the Power Platform side and the audit ledger stay consistent? (D-112, D-118)**
- Dataverse holds the decision row; Azure SQL's append-only ledger gets one human row per approval or return, through a stored procedure that stores a SHA-256 of the comment and a pointer to the Dataverse row. The flow's database role can run only that procedure.

**Q: How is the Power Platform part rebuildable from the repo? (§5.1, §5.2)**
- The solution is exported with `pac` into `powerplatform/PermitsUC1/`, with tenant values swapped for placeholders; `powerplatform/solution.py pack` puts a tenant's values back from `.env` and builds a zip to import. The Dataverse tables also have their own script.

**Q: What would you change for production?**
- A service account or managed connection instead of the admin's connections (D-109); solution environment variables instead of placeholders; a child flow around the letter-finishing steps so two approvals can't collide (R-19); timeouts of days, not minutes; an event-driven trigger instead of polling.

## 16. Officer copilot (Part G)

**Q: How does the officer's identity reach your tools, and why does it matter? (§3.10, D-122, D-123)**
- The officer signs in to the copilot; the custom connector swaps their token for one to our tools API on their behalf (OAuth on-behalf-of). The tools read the officer's name and roles from that token, never from anything typed.
- So each tool checks the officer's own department role, refuses another department's case (A7), and records who looked at what in the audit ledger.

**Q: Why is submitting a fixed topic and not left to the AI? (D-125, D-127)**
- A submission starts an approval and, in the end, a letter to an applicant. It must not depend on how a model reads a chat. The topic asks about every finding, requires reasons for edits and rejections, and sends nothing without a Yes. The submit tool runs only from the topic.
- The model answers the officer's questions from the tools. Twice it went beyond that (an imitation decision card; refusing a resubmission itself), and each time an instruction now sends it back to the topic (BF-G11, BF-G24).

**Q: Why two department checks? (A7, D-125)**
- The tool refuses another department's case from the officer's token. The approval flow checks again before writing anything, because the flow could be started without the copilot. Defence in depth: the copilot gives a clear message, the flow protects the record. Both write `access_denied` to the ledger.

**Q: Why the small "Send to approval" flow between the copilot and the approval flow? (D-117, BF-G22)**
- Copilot Studio can only call a flow with its own agent trigger. The approval flow keeps its manual trigger so it can be tested by hand, and replies "submitted" before waiting for the approver, because the copilot waits at most 100 seconds. The wrapper is three steps and is a Power Automate flow, because a flow billed to Copilot Studio can't call a Power Automate child flow.

**Q: What did you prove end to end? (CP-001)**
- A low-risk case reviewed in the copilot, approved in Teams by the reviewer, letter sent. A high-risk case with one finding rejected and a reason, approved by the section head with a comment. A second submit while waiting for approval refused, with one approval per case. Every step is in the ledger and Dataverse.

**Q: How did you prove the whole UC1 path works end to end? (Part H, E2E-001, FR-1.19)**
- By reading each case's audit trail from the first row to the last with `eval/case_trail.py`: A1 from `intake.received` through the agent's run, the officer's submission and the approver's decision; A2 the same with a request for information; A8 stopping safely at `failed_to_queue`. The script also checks every tool call started and finished and every prompt is registered: 0 problems in all three.

**Q: What still isn't automatic? (D-079, D-109, D-115)**
- The agent is started by our runner script, not by intake; the review queue is polled every 5 minutes by a flow that's switched off between sessions; the copilot runs in the test pane only. Each is a stated demo shortcut with the production design named in the decision log.

## 17. Sandbox to production

**Q: What would change for production?**
- **Network:** private endpoints for AI Search, SQL, Storage, Key Vault and Foundry; Functions VNet-integrated; public access off.
- **API Management** in front of the portal API and tools.
- **Key Vault** purge protection on; separate test and prod environments from the same Bicep; CI/CD with an evaluation gate.
- **Purview** auto-labelling (E5); a published copilot in Teams; a real secondary language.
- Alerts for error spikes, latency, cost anomalies and safety triggers (§3.12); load-tested to 20 concurrent, with a documented 10× path.
