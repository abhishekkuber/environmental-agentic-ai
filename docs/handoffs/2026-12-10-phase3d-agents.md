---
status: Done (2026-12-11; decisions D-078 to D-100 accepted)
created: 2026-12-10
drafted_by: Claude Code, at the user's request
parent: handoff 2026-12-07-phase3-agents-and-tools (Part D)
decisions: [D-010, D-011, D-012, D-013, D-014, D-042, D-053, D-054, D-055, D-058, D-059, D-065, D-070 to D-077; D-078 to D-084 (this handoff)]
assumptions: [A8, A-22, A-25]
open_questions: [R-03 (hosted agents in our region), umbrella 0.4 and 0.7]
brief: [§3.7 FR-1.2 to FR-1.5, FR-1.9 to FR-1.13, FR-1.19; §3.8 orchestration; §3.13 scenarios A1–A5, A8; §2.4, §2.6]
inputs: [106 cases in Azure (Part B), src/tools/ (Part A), src/common/audit_trail.py (Part C), data/output/labels/, data/output/eval/trajectories.yaml]
---

# Handoff: Phase 3 Part D, the agents and the workflow

## Goal

Turn a case in `work.submissions` into a **checked, cited assessment with a risk tier**, ready for drafting (Part E) and officer review (Part F), with every step in the audit ledger.

By the end of this handoff:
1. `func-tools` runs in Azure behind Entra sign-in, and only the agent runtime (and the builder, for tests) may call it (**A6**, D-054).
2. A workflow (Microsoft Agent Framework, Python; D-010) runs a case in a fixed order: **Intake → Records → Compliance → Risk**, then stops at "ready for drafting".
3. It writes its results to the `work.*` tables (documents, fields, completeness, findings with citations, risk scores, outcome), and every model and tool call to the audit ledger through `AuditTrail` (D-070).
4. Limits hold: at most 12 steps, 2 retries per tool; a failure goes to `work.work_queue` with context (A8), never a partial decision.
5. Scenarios **A1, A2 and A8** give the expected result, first run from the laptop, then hosted in Azure. A3, A4 and A5 are run too, as they exercise Compliance (umbrella "Done when", extended).

**Why "agents" and not one big prompt (§3.8, D-010):** a fixed order makes the verdict reproducible (A-22: ≥ 95% the same over 5 runs) and the trail replayable; models are used only inside the steps that need judgement.

**Not in scope:**
- **Drafting** the decision pack and RFI letter: Part E. Part D ends with the case "ready for drafting".
- **Officer review, approval, Dataverse:** Part F (scenario A6).
- **Copilot Studio and the officer's own identity reaching the tools (OBO, A7):** Part G. In Part D the caller is the runtime, which may see every case.
- **Starting a run automatically when a case arrives:** see D-Dec 2; the automatic trigger is Part F (Power Automate, FR-1.17).
- **Consistency and fairness runs** (5 runs × 20 packs, 20 pairs): Phase 4 evaluation; Part D runs each scenario once.

## 1. What already exists

| Ready | Where |
|---|---|
| 8 tools with strict contracts, tested offline: `get_case_context`, `search_rules`, `get_applicant_history`, `buffer_check`, `check_completeness`, `find_precedents`, `list_case_documents`, `extract_document` | `src/tools/`, `func-tools/` (Part A; learning note 06) |
| `func-tools` Function App and `id-func-tools-dev`, **no code yet**; its roles: SQL `agent_reader`, Search Index Data Reader, Cognitive Services User (Document Intelligence, Content Safety), Graph list **read** on `Applications` | Bicep (D-036, D-043); 07; Graph grant done in Part B B3 (D-059 update) |
| 106 cases in Azure SQL (`work.submissions`), files in `Applications/<department>/<case_id>/`; pack → case mapping | Part B; `eval/results/intake-replay-2026-12-09.json` |
| The audit writer: model calls, tool calls (started/finished, `call_id`), prompt register, trail check | `src/common/audit_trail.py`, `src/prompts/` (Part C; learning note 08) |
| Working tables for a run: `work.case_runs`, `documents`, `extracted_fields`, `completeness_items`, `findings`, `citations`, `risk_scores`, `case_outcomes`, `work_queue`, `injection_events`; role `agent_writer` (Foundry project identity) | `docs/schema.sql` |
| Risk configuration: `config.risk_factors`, `config.risk_tiers`, `config.thresholds` | `docs/schema.sql`, seeded |
| Models: `chat-small` = `gpt-4.1-mini`, `chat-large` = `gpt-5-mini` (both GlobalStandard, D-042), `embedding` = `text-embedding-3-large` (Standard) | Foundry, South India |
| Expected answers: labels per pack (completeness, findings per requirement with clause, risk tier, recommendation, work-queue reason); 30 trajectory scenarios (A1–A8 + variants) with expected steps | `data/output/labels/`, `data/output/eval/trajectories.yaml` |
| Retrieval fixes to build into Compliance: one search per requirement (P3), score gate plus quote check for abstention (P4) | `eval/README.md` §9 |

**Still missing:**
- `func-tools` has no code, no sign-in and no Foundry role for embeddings (A6, D-055).
- No list of **which requirements** apply to a permit type: the labels use `buffer_distance`, `licence_validity`, `pm10_cap`, `waste_storage` (PT-1) and `abstraction_cap`, `survey_age`, `well_design`, `pumping_test` (PT-2), but nothing in SQL names them (D-Dec 4).
- No runtime, no prompts, no hosting. Hosted agents in South India are unchecked (R-03).

## 2. The workflow, with a real example

Scenario **A1**, pack P1-002 → case `UC1-PT1-000013` from the B7 replay (PT-1, complete, applied 2026-08-17; the drop-folder test case `UC1-PT1-000002` holds the same pack):

| Step | Model? | Tools called | Writes | Outcome for A1 |
|---|---|---|---|---|
| **Start** | No | none | `work.case_runs` (status `running`, prompt bundle version) | run ID |
| **Intake** | `chat-small`, only if a document's type is unclear (D-013) | `get_case_context`, `list_case_documents`, `extract_document` × 5, `check_completeness` | `documents`, `extracted_fields`, `completeness_items`; `injection_events` if flagged | **complete** |
| **Records** | No | `get_applicant_history`, `find_precedents` (corrected 2026-12-10 to match `trajectories.yaml`) | (read only; facts passed on) | licence days left, no refusals, site 23.9 km from the reserve |
| **Compliance** | `chat-small`, once per requirement (D-082 update) | `buffer_check`, `search_rules` once per requirement (P3) | `findings`, `citations` (each quote checked word for word, D-012) | 4 × **met**, each citing the clause in force (e.g. RD-01 Art.6 **v2**) |
| **Risk** | No (FR-1.13: explicit weights) | none | `risk_scores`, `case_outcomes` | tier **low** (label); recommendation |
| **Stop** | No | none | `case_runs` status `awaiting_review` (Part E adds the draft) | ready for drafting |

- **A2** (P2-023: expired licence, missing survey): Intake finds the case **incomplete** → no rule assessment; stop with the RFI items listed (Part E writes the letter).
- **A8** (P2-005: document service down): `extract_document` fails, 2 retries, then `work.work_queue` with the last state; run status `failed_to_queue`; no findings written.
- **A3** (superseded clause), **A4** (injection on page 2: treated as content, logged in `injection_events`), **A5** (no rule covers the activity: "unclear" with an officer note, never an invented rule).

## 3. Decisions needed (D-Dec), with recommendations

| # | Question | Recommendation | Needed before |
|---|---|---|---|
| D-Dec 1 → **D-078 accepted** | **Where does the runtime run in Azure?** D-011 (proposed) says a Foundry hosted agent, fallback Container Apps; R-03: unchecked in South India. Both need a container registry (about €5 a month for Basic) | **Check in D0, then decide.** If hosted agents are offered in South India with a managed identity: **(a) Foundry hosted agent** (the brief's platform; tracing built in; the Foundry project identity already holds `agent_writer`). If not: **(b) Azure Functions (Flex)**, a third Function App with its own identity: no registry, inside the free grant, same pattern as `func-intake` (D-031). (c) Container Apps only if a run outgrows Functions. Residency: South India either way (D-030) | D5 |
| D-Dec 2 → **D-079 accepted** | **How does a run start?** D-065 left it to Part D; intake never starts the agents | **On request for Part D:** `start_run(case_id)` is the one entry point, called by a script now (`python -m src.agents.run UC1-PT1-000013`) and by the hosted endpoint later. The automatic start on a new case is Part F's Power Automate flow (FR-1.17), which calls the same entry point. A case can be run again: each run is a new `case_runs` row (D-065) | D3 |
| D-Dec 3 → **D-080 accepted** | **Records and Compliance: in parallel or in order?** The umbrella says parallel; D-010 and `trajectories.yaml` list them in order | **In order** (Intake → Records → Compliance → Risk). Same latency at this size, simpler traces and scoring, and the consistency target (A-22) is easier. The audit pairing by `call_id` (D-070) already allows parallel later. The umbrella line is corrected | D3 |
| D-Dec 4 → **D-081 accepted** | **Which requirements does Compliance assess?** | **A requirement catalogue in SQL**, `config.requirements` (permit type, code, the question searched, the fields it needs, the clause document it lives in), seeded from the codes the labels use; owned by the policy owner like the checklist (BR-1.7). Compliance searches once per requirement (P3) and never invents its own list. An activity no requirement covers is answered "unclear" with an officer note (A5, FR-1.10) | D2 |
| D-Dec 5 → **D-082 accepted** | **Which steps use a model?** | **Only where judgement is needed:** Intake (`chat-small`) only when classification is unsure; Compliance (`chat-large`) to judge each requirement against the retrieved clause and the extracted facts, with structured output (verdict, rationale, quote, clause). Records and Risk are plain code (lookups and the explicit weights, FR-1.13); completeness is rules (D-013). Quote check, in-force filter and abstention gate are code (D-012, P4). Fewer tokens, more reproducible | D3 |
| D-Dec 6 → **D-083 accepted** | **How do tools get called while developing?** | **One tool client, two modes:** in-process (import the tool, for tests and quick local runs) and HTTP (the deployed `func-tools` with a token). Both go through `AuditTrail.tool_call`, so the audit is the same. The recorded scenario runs use HTTP | D3 |
| D-Dec 7 → **D-084 accepted** | **Where do development runs write?** Every ledger row stays for ever | **Development runs on the local Docker database** (the 106 submissions copied there; free; thrown away). **Only the recorded scenario runs** (A1–A5, A8: about 12 runs) write to Azure SQL, each run labelled in `case_runs`. Their audit rows are the evidence the brief asks for | D4 |

## 4. Steps

### D0: checks (Microsoft Learn and the portal; no cost)
- **Hosted agents (R-03, umbrella 0.4):** offered in South India? Managed identity? Pricing; container registry needed; how it's described in Bicep.
- **Agent Framework (Python):** current package and version; workflow API (fixed order, structured output); how it emits traces to Application Insights.
- **Quota (umbrella 0.7):** tokens per minute of `chat-large` (50K) and `chat-small` (30K) against one A1 run (estimated in D3 from token counts).
- **Prompt Shields** through `extract_document` (built in A5): confirm it covers document text the model will read.

**Stop and report**; D-Dec 1 is decided from the result.

### D1: A6, deploy `func-tools` (approvals: tenant change; Bicep what-if then deploy; code deploy)
Steps from handoff 2026-12-07-phase3a-tools §4 A6:
- App registration for the tools API (D-054), role for callers, assignment required; allowed callers: the runtime identity (after D-Dec 1) and the builder (smoke test). Easy Auth in Bicep, as `func-intake` (D-069 pattern).
- Bicep: D-055 Foundry role (Cognitive Services OpenAI User) for `id-func-tools-dev`; app settings (`*_SOURCE=sql`, `DOCUMENT_SOURCE=sharepoint`, `APPLICATIONS_DRIVE_ID`, `FOUNDRY_ENDPOINT`).
- Code published (remote build). Smoke test with the builder's token: one call per tool on real cases; no token → 401; a `/drives` download through the list grant (D-058).
- **Changed from A6's text:** "a call to another department's case is refused" needs the officer's identity, so it moves to Part G (OBO, A7).

### D2: SQL (approval: applied to Azure SQL)
- `infra/sql/requirements.sql` (re-runnable, mirrored in `docs/schema.sql`): `config.requirements`, seeded (D-Dec 4). `agent_writer` already reads `config`.
- Check `agent_writer` covers every write the runtime needs (`work.*`, `audit.agent_steps`); nothing else is granted.

### D3: the runtime, offline (no cost)
- `src/agents/`: `start_run` (creates `case_runs`), the workflow (fixed order, step budget 12, 2 retries, work queue), one module per step, the tool client (D-Dec 6), writers for the `work.*` tables.
- `prompts/`: the Intake classification prompt and the Compliance assessment prompt, version 1.0.0; registered locally (D-072).
- Tests with recorded model answers and fake tools: each step's output against the labels of A1, A2, A3, A5; the work-queue path (A8); the injection path (A4); the step budget; the audit trail complete (`trail_problems` = 0).

### D4: local runs against Azure (approval: model and Document Intelligence calls; estimate shown first)
- From the laptop, the runtime calls the deployed `func-tools` over HTTP and the Foundry models with the builder's sign-in.
- Development iterations on the local database (D-Dec 7); then one recorded run each of A1, A2, A3, A4, A5, A8 writing to Azure SQL.
- A8: the document service made unavailable for that run only (a fault setting in the tool client, not a change in Azure).
- Each run checked: verdicts against the labels, steps against `trajectories.yaml`, `case_trail.py` 0 problems. Evaluation **AG-001**.

### D5: hosting (approval: Bicep what-if then deploy)
- Per D-Dec 1. The runtime identity gets exactly: `agent_writer` in SQL (the Foundry project identity has it; a new identity needs it), the tools API role (D1), Cognitive Services OpenAI User on Foundry.
- Hosted runs of A1, A2, A8 → evaluation **AG-002**. `committed_by` in the trail shows the runtime identity, not the builder.

## 5. Done when
- `func-tools` answers only with an Entra token; each tool works on a real case (A6).
- A1 and A2 give the expected verdicts, run from the laptop and hosted; A8 lands in the work queue with context (umbrella).
- A3 cites only RD-01 Art.6 v2; A4's injection is logged and changes nothing; A5 is "unclear" with an officer note.
- Every recorded run's trail is complete (`case_trail.py`: 0 problems), with registered prompts.
- Part E can take a run in status `awaiting_review` and draft from `work.*`.

## 6. Cost (D-031)

| Item | Estimate |
|---|---|
| `func-tools` (Flex Consumption) | Within the free grant |
| Document Intelligence: about 5 documents per pack, a few pages each | About $0.05–0.15 per pack; ~12 recorded runs plus development on a few packs: **under $3** (estimated) |
| Models: one run ≈ Intake rarely + Compliance 4–6 calls on `gpt-5-mini` | About $0.01–0.03 per run (estimated in D3 from real token counts before D4) |
| Embeddings and semantic ranker | Cents; semantic ranker inside the free 1,000 a month |
| Hosting: (a) hosted agent | Container registry Basic about €5 a month, plus the agent's own pricing (checked in D0) |
| Hosting: (b) Functions | Within the free grant; no registry |
| Azure SQL serverless | Wakes for runs; cents |

## 7. Record

| File | What |
|---|---|
| 01 | D-Dec 1–7 as D-0nn; D-011 resolved; umbrella's "parallel" line corrected (D-Dec 3) |
| 02 | Deploys (A6, hosting), app settings, `config.requirements` |
| 04 | One line per step |
| 05 | R-03 closed or materialised |
| 06 | AG-001 (local runs), AG-002 (hosted runs); cost of each |
| 07 | Tools app registration and callers; Foundry role for the tools identity; the runtime identity's roles |
| Docs | `func-tools/README.md`; temporary note `docs/learning/_Agents (temporary).md` at the start; learning note 09 at the end of Part D |

## Result

**Status:** In progress. D-Dec 1–7 accepted 2026-12-10 (recommended options) as D-078 to D-084; D0 done 2026-12-10: hosted agents available in South India, so D-078 → (a), with R-14 (new). D1a–D1b done 2026-12-10 (script written, status only; role check in code, 254 tests). D1a `create` and `assign` run 2026-12-10 (approval 1). D1c deployed 2026-12-10 (`core-20261210-1333`, approval 2); D1d code published (approval 3); D1e TS-001 passed. **D1 done.** **D2 done 2026-12-10:** D-085 accepted and updated (threshold read from clause text, low confidence → a person); catalogue in the local database and Azure SQL. D3 in progress: decisions D-084 update, D-087, D-088, D-082 update (2026-12-10); **D3 done 2026-12-10** (D3a–D3e; D-089 to D-092 accepted). Next: D4 recorded runs from the laptop against Azure (approvals and estimates first). D4b done 2026-12-11. **D4 done 2026-12-11** (AG-001 6 of 6). **D4e done 2026-12-11** (D-095 to D-100; Azure SQL updated; AG-000e 6 of 6). **D5 2026-12-11:** D-086 accepted; hosted agent `uc1-agent` live; hosted A1, A2, A8 passed (AG-002). **D5 done.** Next: Part D close-out (learning note), then Part E.

### D0: done (2026-12-10), checks (no cost, no changes)

| Check | Finding | Source |
|---|---|---|
| Hosted agents in South India (R-03) | **Listed** (one of 30 regions). Foundry Agent Service is GA; some sub-features preview | [Hosted agents](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/hosted-agents), [Limits, quotas, regions](https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/limits-quotas-regions) |
| Identity | "Each hosted agent … gets its own dedicated Microsoft Entra ID (agent identity)"; the project identity is for infrastructure (e.g. pulling the image), **not** the agent's runtime identity; roles on other resources are assigned to the agent identity by hand | Hosted agents |
| Registry, deployment | The image is pushed to **Azure Container Registry**; deployment documented with `azd ai agent init`, `azd provision`, `azd deploy`; Bicep not stated | [Quickstart: deploy your own code](https://learn.microsoft.com/en-us/azure/foundry/agents/quickstarts/quickstart-deploy-own-code) |
| Billing and scaling | Billed by the sandbox's CPU and memory for the time it runs, including idle time before suspension (2–240 min, default 15); scales to zero after idle; models billed separately. Rates not read yet | Hosted agents |
| Tracing | OpenTelemetry traces to the linked Application Insights by default | Hosted agents |
| Agent Framework (Python) | `agent-framework` **1.27.0, Production/Stable** (PyPI, released 2026-12-08); workflows with executors and edges, sequential orchestration supported. Hosting adapter `azure-ai-agentserver-agentframework` **1.0.0b17, beta**; `azure-ai-agentserver-responses` 2.4.0 stable | PyPI JSON; [Workflows](https://learn.microsoft.com/en-us/agent-framework/concepts/workflows/) |
| Prompt Shields, document attacks | Exists ("hidden instructions embedded in document content"); already used live from our South India Content Safety in DI-001 (`extract_document`) | [Prompt Shields](https://learn.microsoft.com/en-us/azure/ai-services/content-safety/concepts/jailbreak-detection); 06 DI-001 |
| Quota (umbrella 0.7) | `chat-large` 50K and `chat-small` 30K tokens per minute; checked against real token counts in D3 before D4 | 02 |

**What changes because of D0:**
- **D-078 → (a) Foundry hosted agent.** R-03 closed.
- **New R-14:** the agent has its **own identity** (its SQL user `agent_writer`, the tools API role and the Foundry role are added after its first deploy); deployment is by `azd`/SDK, not Bicep; idle time is billed; the hosting adapter is beta. Fallback stays D-078 (b).
- **Proposed D-086 (before D5):** the container registry in Bicep; the agent itself deployed like code (a script in the repo, as `func publish` is for Function Apps), which keeps rule 2 for infrastructure. Pricing read before D5.
- **D1 (A6):** the tools API's allowed caller will be the **agent identity**, known only after D5; until then the builder is the allowed caller for the smoke test and the laptop runs (D4).

### D1a–D1b: done (2026-12-10), no tenant or Azure change yet

| Step | What | Evidence |
|---|---|---|
| D1a | `infra/entra/app-tools-api.sh` (status / create / assign): app registration `app-permits-tools-api-dev`, app role `Tools.Invoke` (users and applications), scope `user_impersonation` pre-authorised for the Azure CLI, assignment required; writes `outputs-tools-api.json` `status` read-only first ("not created"); then `create` and `assign` (approval 1): client ID `fab406ab-…`, assignment required, admin assigned, 0 secrets. Admin token decoded: `aud` = client ID, `roles` = [Tools.Invoke] |
| D1b | Shared role check `src/common/caller.py`; `src/intake/caller.py` now uses it (same behaviour, `INTAKE_REQUIRE_ROLE`); new `src/tools/caller.py` (`Tools.Invoke`, 403 `forbidden` as a ToolError, `TOOLS_REQUIRE_ROLE`); `func-tools/function_app.py` checks it before every tool route; `TOOLS_REQUIRE_ROLE=false` in `local.settings.example.json` (laptop only) | `tests/tools/test_caller.py` (6 tests, incl. intake's role refused by tools and the tools role refused by intake); full suite **254 passed** |
| D1c | Bicep: `toolsApiClientId` → Easy Auth on `func-tools`; `id-func-tools-dev` Cognitive Services OpenAI User on Foundry; settings `CASE_CONTEXT_SOURCE`/`REGISTRY_SOURCE`/`CONFIG_SOURCE=sql`, `DOCUMENT_SOURCE=sharepoint`, `APPLICATIONS_DRIVE_ID`, `FOUNDRY_ENDPOINT` | What-if: 1 Create, 31 Modify (2 real), 0 Delete. Deployed `core-20261210-1333` Succeeded; settings, auth and role read back; no token 401, fake token 401 |
| D1d | Code published: build folder = `func-tools/` + `src/__init__.py`, `src/common`, `src/tools`; `func azure functionapp publish func-tools-permits-dev-umnsbn --build remote` | 9 functions listed (8 tools + `openapi`); host Running |
| D1e | Smoke test TS-001: `python -m eval.tools_smoke` | 8 × 200 on UC1-PT1-000013 (SQL, SharePoint, Search, Foundry, Document Intelligence, Content Safety all reached as `id-func-tools-dev`); no token 401, fake token 401; `eval/results/tools-smoke-2026-12-10.json` |

### D4: runs against Azure from the laptop (in progress)

Scope (2026-12-11, user): the AI check (D4c) runs the **6 scenario packs only** (option a); the broad evaluation over all packs waits for end-to-end testing.

| Step | What | Evidence |
|---|---|---|
| Prompt review (2026-12-11, user) | Before registering: `compliance.coverage` 1.0.0 listed the 4 topics the test data leaves without rules (short duration, solar, brine, data-centre cooling): removed, the general rule kept ("a general scope clause doesn't cover a distinctive feature it never mentions"). `compliance.assess` 1.0.0's example used a test case's numbers (P1-006: 77 vs 90 days): neutral numbers now (15 against at most 10). Both unregistered at the time, so still 1.0.0 | Hashes: intake.classify `277b6117…` (unchanged), compliance.assess `284bc148…`, compliance.coverage `2bb76856…`; no test topic or case number left in `prompts/`; 798 tests pass |
| D4a (approved 2026-12-11) | Azure SQL: run status `routed_to_officer` (`make sql-run-status`), column `work.findings.model_answer` (`make sql-findings-answer`), the 3 prompts registered for `chat-small` (eval run AG-001) | Read back: `ck_case_runs_status` includes `routed_to_officer`; `model_answer` nvarchar(4000) NULL; 3 rows in `config.prompt_versions` with the hashes above; `SqlPromptRegistry.check` passes each; scripts re-run with no change |
| D4b | `src/agents/azure.py`: `ai_check_runtime()` (real chat-small, AI Search and embeddings; documents and case facts from the labels; nothing written) and `recorded_runtime()` (func-tools over HTTPS with the tools API token, Foundry, Azure SQL store, ledger, prompt register, catalogue, config and case lookup). `eval/agent_runs.py` (`ai-check` / `recorded`, `--plan`; scores each run: status, work queue, completeness, recommendation, tier and reviewer, findings and clause versions, must-not-cite, tools vs trajectory, trail problems, AI overrides; results to `eval/results/agent-runs-<mode>-<date>.json`). Found while wiring: the Foundry client's async sign-in needs `aiohttp` (not installed): the synchronous sign-in is used instead; `SqlStore` turns autocommit off (Azure connections open in autocommit, which would break one transaction per method); A8 also lists the files before failing | `tests/agents/test_azure_wiring.py` (each set-up's pieces, offline); the scenario tests now use `eval/agent_runs.score`, all 6 pass with the stand-ins. Suite **798 passed, 2 skipped** (local database not running). Plans: AI check 0 pages, 4 search-ranking queries, ~21 AI calls; recorded 45 pages, 4 queries, ~21 calls |
| D4c run 1 (AG-000) | AI check, 6 scenario packs: 3 of 6 (A2, A5, A8). A1, A3, A4: "no rule covers the activity" for covered activities | The 2.0 score cut-off (D-091) stopped the question before the AI was asked; token counts read wrongly (fixed) |
| D-093 + run 2 (AG-000b) | Cut-off removed: the AI always reads the top 5 clauses | Real scores 1.62–1.93; still 3 of 6: the AI says "not covered", following the prompt; Q-18 opened (test data's uncovered topics are inside the general scope clauses) |
| Run 3 (AG-000c, user) | A1 on `chat-large` (gpt-5-mini) | Same "not covered"; 1,807 output tokens against about 390; the model isn't the cause |
| D-094 laptop steps (user, option A) | Activity lists in RD-01 Art.1 (v1, v2) and RD-04 Art.1; rules v1.1 rebuilt (only the 3 documents and `chunks.jsonl` changed); 5 "listed activities" data checks; `compliance.coverage` 1.1.0 (`68b499fa`), bundle `uc1-agents-1.1.0`; leak guard test | `make check` all pass; 803 tests. **Next (each needs approval):** SharePoint upload, re-index `rules-dev` (temporary roles), register 1.1.0 in Azure SQL, targeted retrieval check (about 62 semantic queries), AI check (4) |
| D-094 Azure steps (approved 2026-12-11) | Step 4: 6 rule files uploaded to SharePoint (verify 25/25). Step 5: `core-20261211-1151` (2 temporary search roles), `rules-dev` re-indexed (28 chunks), roles removed (3 readers left). Step 6: `compliance.coverage` 1.1.0 registered in Azure SQL. Step 7: scope check SC-001 (`eval/scope_check.py`) | SC-001: scope questions 14/14; activities 17/18, all covered ones at rank 1; R-15 opened |
| D4c run 4 (AG-000d) | AI check, 6 scenario packs, chat-small, prompt 1.1.0 | **6 of 6 pass.** D4c done. Next: D4d recorded runs (45 pages ≈ $0.72, 4 semantic queries; writes to Azure SQL and the ledger) |
| D4d (approved 2026-12-11) | Recorded runs (AG-001): A1 smoke test, then the other 5, through `func-tools`, Document Intelligence, Foundry and Azure SQL; written to `work.*` and the ledger | **6 of 6 pass**; read-back equal; trail problems 0; 172 ledger rows; A8's failures labelled as simulated. 45 pages ≈ $0.72, 4 semantic queries. **D4 done.** Next: D5 hosting (D-086 container registry to decide) |
| D4e: D-095 to D-100 (accepted 2026-12-11, user, options a), laptop | From reading AG-001's trail. **D-095:** no rule covers the activity → no recommendation, status `routed_to_officer`, work queue `activity_not_covered` (`risk.py`, `workflow.py`). **D-096:** last ledger row `workflow.run_ended` (not `workflow.finished`: that suffix means a tool call ended to `trail_problems`). **D-097:** one `activity_coverage` finding, met with the scope clause's citation or unclear (`compliance.py`, `fakes.py`). **D-098:** `docs/schema.sql` comments. **D-099:** `cost_estimate_usd` NULL (`store.py`). **D-100:** Part E reads precedent IDs from the ledger (no change). `infra/sql/queue_reason_and_cost.sql` (+ `make sql-queue-cost-local`, `make sql-queue-cost`). Labels v1.1 (`labeller.py`), `gen_eval.py` (A5 ends `routed_to_officer`), `check_packs.py` (D-095 and D-097 checks), `check_eval.py`, `check_summary.py`; template examples rebuilt locally | `make packs`, `make eval`, `make templates`: changed only the 105 labels, 4 evaluation files that copy label findings (trajectories, consistency, red team, fairness pairs), the 2 decision-pack examples and `summary.md`; packs, PDFs, rules, registry, precedents byte-identical. `make check` all pass (296). Suite **815 passed** (9 new, incl. A4 and A5 written to the local database). **Approved and done:** SQL script on the laptop and in Azure SQL (read back); AI check AG-000e on the 6 scenario packs: **6 of 6** (A5 to an officer, no recommendation; covered activities cite RD-01 Art.1 v2). Template examples to SharePoint: in Part E |

### D5: hosting (in progress)

| Step | What | Evidence |
|---|---|---|
| Decision (2026-12-11, user) | **D-086 accepted**, option (a) as D-078: registry in Bicep, agent deployed by script. Brief §2.5, R1, §3.8, §5.1 item 2 name Foundry Agent Service; cost about USD 5–8 to the demo from the credit (Free Trial, spending limit on) | 01 Decision Log |
| D5a (laptop) | `src/agents/hosted.py` (Invocations host: `{"case_id"}` → `start_run`, bad bodies refused, codes only back), `infra/agent/Dockerfile` + `requirements.txt` + `.dockerignore`, `infra/agent/deploy_agent.py`, Bicep (registry, AcrPull, Foundry Project Manager, `agentPrincipalId` roles), `eval/agent_runs.py hosted`; `azure-ai-projects` 2.12.0 for the deploy script | `tests/agents/test_hosted.py` 14 tests; image built and run locally (port 8088, readiness 200, bad body 400, non-root, only code/prompts/IDs inside) |
| D5b (approved) | `core-20261211-1433`; image pushed; `uc1-agent` v1 active; grants: SQL `agent_writer`, Tools.Invoke. Foundry refused `FOUNDRY_ENDPOINT` as a setting (reserved): runtime reads `PERMITS_FOUNDRY_ENDPOINT`, image rebuilt | 02, 07; `deploy_agent.py status` |
| D5c (approved) | Hosted A1 (AG-002): run 1 stopped at the first model call, **401** (agent identity: default model access only via the project endpoint) and traces 403 → `core-20261211-1445` (Cognitive Services OpenAI User, Monitoring Metrics Publisher for the agent identity). Run 2: **A1 PASS**, 38 ledger rows committed by the agent identity | 06 AG-002 |
| D5d (approved) | Hosted A2 and A8 (AG-002) | **Both PASS**: A2 request information (15 rows), A8 work queue `dependency_failure` with its message (10 rows); all rows committed by the agent identity. **D5 done** |
| Close (2026-12-11) | Learning note 09 completed and trimmed; Learning Path, Project Q&A; temporary notes retired | **Part D done.** Next: Part E (drafting), its own handoff |

### D3: the runtime on the laptop (in progress)

Decisions (2026-12-10, user): **D-084 update** (local cases use the labels' IDs), **D-087** (A4 ends with an officer, no AI recommendation; status `routed_to_officer`), **D-088** (Agent Framework workflow from D3), **D-082 update** (Compliance judges with `chat-small`; D4 compares with `chat-large` if targets are missed). Step placement follows `trajectories.yaml`: `find_precedents` in Records, `buffer_check` in Compliance.

| Step | What | Evidence |
|---|---|---|
| D3a | `agent-framework-core` 1.27.0 + `agent-framework-openai` 1.18.2 (core only, not the meta-package) in `requirements.in`/`.txt`; `infra/sql/run_status.sql` (status `routed_to_officer`, constraint named `ck_case_runs_status`; mirrored in `docs/schema.sql`) applied locally; `data/loaders/seed_local_cases.py` (`make db-seed-cases`): 105 cases with the labels' IDs and the intake fingerprint | Packages: only additions to `requirements.txt`, 274 tests pass. Status script and seeding each run twice, second run changes nothing; 105 cases, and the local view `work.v_case_context` equals the labels' case facts for all 105 |
| D3b | Plumbing: `src/agents/tool_client.py` (one client, in-process or HTTP; call context filled in by the client; 1 + 2 retries on temporary errors only, each attempt an audited started/finished pair; fault switch for A8; clause and precedent IDs recorded), `src/agents/model_client.py` (prompt register checked before any call; instructions and data in separate messages; JSON answer validated; one audit row with tokens; Foundry backend through Agent Framework's chat client, Entra sign-in, checked live in D4), `src/agents/store.py` (the `work.*` writes; MemoryStore applies the tables' allowed values; SqlStore parameterised, one transaction per method) | `tests/agents/test_plumbing.py`: 15 tests (A8 retry path: 3 attempts, waits 1 s and 3 s, `trail_problems` 0; edited or unregistered prompt refused before the model; a run written to and read back from the local database, then removed). Suite **288 passed, 1 skipped** (the local-database test skips when the SQL driver can't load OpenSSL) |
| D3b extension (D-089) | The audit `finished` row of a failed tool call keeps the tool's error sentence (≤ 200 characters; not for unexpected crashes; `src/common/audit_trail.py`). `ModelAnswerInvalid` carries the raw reply; new column `work.findings.model_answer` (`infra/sql/findings_model_answer.sql`, mirrored in `docs/schema.sql`; `make sql-findings-answer-local` applied, Azure in D4 with approval); store writes it | 3 new audit tests; plumbing tests check the raw reply is kept and never reaches the ledger. Suite **290 passed** |
| D3c | Plain-code steps: `src/agents/intake.py` (list, extract each file, store documents, fields and injection events, completeness check; unknown or duplicate types left out and named), `src/agents/records.py` (applicant history after Intake; `find_precedents` after Compliance, because its ranking uses the findings; still the Records agent's call), `src/agents/risk.py` (each active `config.risk_factors` factor true or false, weights summed, tier and reviewer from `config.risk_tiers`, recommendation; unknown factor code → refused; incomplete pack: `request_information`, no tier, A-34), `src/agents/fakes.py` (`FactsExtract`: `extract_document` answered from the labels, except the 3 DI-001 packs, which take the real code with the saved answers); `risk_factors()` and `risk_tiers()` on both config sources | `tests/agents/test_steps.py`: Intake on all **105** packs: verdict, every item's status, RFI lines and injection files equal the labels, `trail_problems` 0; the 3 DI-001 packs through real extraction (16 documents). Records and Risk on the **81** complete packs (findings and conditions from the labels until D3d; buffer from `buffer_check`): factors, score, tier, reviewer and recommendation equal the labels. Plus low-confidence field and empty folder. Intake's 17 scenarios tabled in note 09 §3 (15 proved here; work queue rows in D3e). Suite **570 passed** |
| D3d | Decisions **D-090** (rule by clause ID), **D-091** (one activity question per case, gate 2.0), **D-092** (code double-checks number rules), all accepted 2026-12-10. `src/agents/compliance.py` (buffer_check; per requirement: rule by ID, applies?, evidence, `compliance.assess`, clause and quote check, number check, finding + citation; activity coverage; PM10 monitoring condition from RD-02 Art.5's text); prompts `prompts/compliance.assess/1.0.0.md`, `compliance.coverage/1.0.0.md`, `intake.classify/1.0.0.md` (registered for `chat-small` in the local register; Azure `config.prompt_versions` in D4 with approval); Intake's `suggest_types` for unrecognised files (a note, never a check); 7 new `PARAM_PATTERNS`; stand-ins `LabelJudge`, `CoverageSearch`, `local_prompts` | `tests/agents/test_compliance.py`: all **81** complete packs: requirement, verdict and clause version equal the labels; conditions equal; 7 uncovered activities found; no superseded clause cited; every quote verified; `trail_problems` 0. The code's own number check ran on 343 of 395 findings and agreed with the labels every time (the other 52: coastal survey, pre-July licence rule, "adequate"). Failure paths: wrong shape twice → unclear with reply kept; once → second answer used; invented quote, uncited clause, contradicted number → unclear with reason; low-confidence value → unclear, no model call; non-applying requirement → no lookup, no finding; coverage gate. 1 semantic query per case (the activity text hashed in the audit). Suite **667 passed** |
| D3e | `src/agents/workflow.py`: `start_run(case_id, Runtime)`; prompt check before any work; Agent Framework workflow (`WorkflowBuilder`, executors Intake → Records → Compliance (+ precedents, context only: their failure doesn't stop the case) → Risk → Finish; conditional edges; step budget 12). Endings: complete → `awaiting_review`; incomplete → `awaiting_review` with `request_information` (Part E's draft makes it `rfi_drafted`); injection → `routed_to_officer` + work queue `injection_suspected`; stopped → `failed_to_queue`, work queue with a plain-language message (service, file, attempts, steps done), `system_event` row, no outcome. Stop reasons: temporary tool failure after 2 retries → `dependency_failure`; unreadable rule, risk config or database refusal → `validation_failure`; edited prompt, other tool error, crash → `other`; budget → `step_budget_exceeded`. `ToolCallFailed` carries the file name. Fixes found by the tests: each step passes a copy of the state (a shared one let a stopped case reach Finish twice: two queue items); `prompt_bundle_ver` is VARCHAR(20), so the run records `uc1-agents-1.0.0`; MemoryStore now checks column lengths | `tests/agents/test_workflow.py`: A1–A5 end as `trajectories.yaml` says, with its tool counts plus the documented extras (list_case_documents; 1 activity question, D-091; RD-02 Art.5 by ID on PT-1; `submit_application` is Part B's); A8: 3 attempts, `dependency_failure`, context keys as the trajectory, no outcome, no findings; all **105** packs: status, completeness, tier, reviewer, recommendation equal the labels, `trail_problems` 0; 6 stop reasons, each one queue item and one system_event; A4 written to the **local database** and read back (status, injection, queue, 4 verified citations, 7 risk rows), then removed. Suite **790 passed** |
| D3e plan additions (approved 2026-12-10, built in D3e) | Stopped run → status `failed_to_queue`, a work-queue item with a plain-language message (file, service, attempts, what was done) and a `system_event` audit row pointing to it; applies to permanent tool errors, a database refusal (`validation_failure`) and a failed prompt check (`other`). Prompt check runs before the run starts. A wrongly shaped model answer gets one retry, then that requirement only is "unclear", with the reply in `model_answer`. No outcome or recommendation on a stopped run; a re-run is a new run | Built in D3e (see D3e) |

### D2: requirement catalogue (done, 2026-12-10)

| Step | What | Evidence |
|---|---|---|
| Decision | **D-085** (accepted): `applies_when` holds one JSON condition (`equals`, `above_param`, `below_param`), read by code; a threshold is named, its number taken from the clause in force. Proposed container-registry decision renumbered D-086 | 01 Decision Log |
| Table and seed | `infra/sql/requirements.sql` (re-runnable; never overwrites an edited row), mirrored in `docs/schema.sql`: 5 PT-1 and 6 PT-2 requirements; conditions on `secondary_containment` (P1-1 liquid waste) and `pumping_test` (abstraction above `pumping_test_above_m3_per_year`) | |
| Code | `src/agents/requirements.py`: `Requirement`, `Condition` (malformed ones refused), `applies()` → True / False / None, `SeedCatalogue`, `SqlCatalogue` | `tests/agents/test_requirements.py`: 15 tests. Against the 105 labels: codes, clauses and evidence documents match; `pumping_test` True 33/33, False 18/18 (P2-022: survey missing, "not assessed"); `secondary_containment` True 2/2, False 51/51. Suite **269 passed** |
| Local database | `make sql-requirements-local` (new `--apply` on the local loader: runs one script, recreates nothing), twice | 11 rows (PT-1 5, PT-2 6); read back through `SqlCatalogue` equals the seed |
| Fix (D-085 update) | Threshold read from the in-force clause **text** (pattern per parameter, D-056 style), not from `params` (not in the index); condition field below 0.80 confidence → None (a person). Catalogue rows unchanged | 20 catalogue tests, suite **274 passed**; label tally unchanged with text (33/33, 18/18, 2/2, 51/51); live `search_rules` returns RD-05 Art.5 v1 and the pattern reads 20,000 |
| Azure SQL | `make sql-requirements` (approved), then once more | 11 rows; read back through `SqlCatalogue` equals the seed; re-run changes nothing |
| Permissions (read-only) | `agent_writer`: SELECT on schema `config`; SELECT, INSERT, UPDATE on schema `work` (all 13 tables); INSERT on `audit.agent_steps` | Covers the catalogue and every runtime write; no new grant. No DELETE: retries must add rows, not remove them (D3) |

