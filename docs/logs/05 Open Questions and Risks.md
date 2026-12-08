---
tags: [projects/tm-assessment, project-record]
aliases: [Open questions, Risk register]
created: 2026-11-30
---

# Open Questions and Risks

Related: [[00 Project Index]] · [[UC1 Assumption Log]]

## Questions for the assessment owner
| # | Question | Affects | Status |
|---|---|---|---|
| Q-01 | Does TM provide a sandbox tenant or a Copilot Studio licence / guest account? | D-002, D-004 | Open |
| Q-02 | Is demoing in the Copilot Studio test pane (publishing stated as a gap) acceptable? | D-004, A-02 | Open |
| Q-03 | Azure budget or credits from TM? | D-031 | Open |
| Q-04 | Dynamics 365 Field Service trial expected for UC2, or is a Dataverse stand-in acceptable? | UC2 | Open |
| Q-05 | Deadline and demo format (live or recorded)? | Plan | Open |
| Q-06 | Both use cases at the same depth, or one fully and one partially? | D-001 | Open |
| Q-07 | Secondary language: Must or Should, and **which language**? | A-06, A-07, D-020 | Open |
| Q-08 | Approved Azure region and residency rules? Specifically: is GlobalStandard model processing (data at rest in India) acceptable for a demo, and Document Intelligence in Central India? | A-08, D-030, D-042 | Open |
| Q-09 | Models other than Azure OpenAI allowed? | A-09 | Open |
| Q-10 | Was LLM help allowed for synthetic data? (Not used; Faker only) | D-021 | Open, low priority |
| Q-11 | Submission format (repo access, document formats)? | Delivery | Open |
| Q-12 | **Brief vs decision conflict:** brief §2.6 ("private endpoints for data and AI services") and §3.10 (AI Search "Private endpoint") vs D-031 (deferred to hardening for cost). Options (a) build now, (b) stated exception + roadmap, (c) partial. To be decided as D-046 before the data-load handoff's Part A | D-031, A-08, R-05; handoff 2026-11-30-data-load-and-index | **Closed 2026-12-03:** (b) stated exception + roadmap (D-046) |
| Q-13 | Brief §3.3 says the platform owner "operates monitoring, access control and cost", but `grp-role-platform` is read-only (Reader, Monitoring Reader, Log Analytics Reader). Options: (a) keep read-only and state that access changes go through Bicep by the builder, (b) add a narrow role to manage access, e.g. User Access Administrator limited by a condition. Found while writing learning note 02 §10 | D-037; learning note 02 §10.3, §11 | **Closed 2026-12-04:** (a) read-only, access changes through Bicep (D-049) |
| Q-14 | The brief gives the intake agent "SharePoint read" for application documents (§3.8), but no identity is designed to read packs from SharePoint: 07 plans only intake **write** (`id-func-intake-dev`) and the build-script app (proposed D-048). Options: (a) give `id-func-tools-dev` read on `Applications` via `Sites.Selected`, so `extract_document` fetches the file itself; (b) the intake API passes the file to the run, so no agent-side SharePoint read is needed (state as a deviation from §3.8). Found while tracing the brief to permissions (learning note 02b §1, row 13) | D-033, D-037, proposed D-048; 07 §5.2 | **Closed 2026-12-08:** (a), the tools' managed identity reads SharePoint; list-level scope if supported, else site-level with an accepted risk (D-058) |
| Q-15 | How do rule changes reach the index without a developer (BR-1.7; FR-1.18 *Should*: "SharePoint library + re-index flow + index health view", architecture doc)? Today `src/search/build_indexes.py` is run by hand from the laptop; a policy owner's edit in `Rules` stays out of the index (shown as `stale` in the freshness report) until then. Options: (a) Power Automate flow on file change or a button → HTTP Function that runs the same ingest code; (b) timer Function that re-indexes stale files; (c) AI Search's SharePoint indexer (rejected: our clause parsing and in-force metadata wouldn't run). Whatever is chosen also needs: a service identity instead of the admin (`Sites.Selected` read on `Permits` in application mode + Search Index Data Contributor; D-045, D-050 say so); validation that rejects a badly structured rule document and tells the policy owner; and "publish, not save" (only index major versions or a Published status). Raised by the user after Part C | D-044, D-045, D-050; learning note 05 §9.4 | Open: decide in the Phase 3 tools handoff |
| Q-16 | Precedent retrieval is weak on the proxy measure: only 30% of the 20 gold cases get ≥ 2 of the 3 expected precedents (PB-001; FR-1.12 asks for 80% judged relevant by reviewers). Causes: the query matches the district, which the gold rule ignores; the gold rule rewards the same outcome driver, which a facts-only query can't say; numeric closeness (distance band, quantity within 25%) isn't what text or vector search measures. Options: (a) query from what the agent knows *after* the rule check: activity + the issue found (e.g. "abstraction above the limit"), no district; (b) add structured fields to `precedents-dev` (main quantity, distance band, outcome driver) and rank with filters or a scoring profile, as officers judge similarity; (c) keep and rely on reviewer judgement in UAT (the written rule may be stricter than reviewers). Not tuned now: tuning on 20 cases would overfit | D-044, A-26; 06 PB-001 | **Closed 2026-12-08:** (a) + (b), ties broken on the same outcome reason (D-057) |

## Risks
| # | Risk | Likelihood / impact | Mitigation | Status |
|---|---|---|---|---|
| R-01 | M365 trial ends before the demo is recorded | Medium / High | Trial sequencing (D-005); backend first; record the demo early | Open |
| R-02 | Indian sign-up requires a GSTIN, not just a PAN | Medium / High | Tenant was created; if a later service asks, use the organiser sandbox (Q-01) | Watch |
| R-03 | Foundry hosted agents not available in the chosen region | Medium / Medium | Fallback: Azure Container Apps (D-011). Not checked by the core deploy (2026-11-30): check when the agent is built | Open |
| R-04 | Model quota too low in the chosen region | Medium / High | Check quota before committing to a region (D-030). **Materialised 2026-11-30:** Standard chat quota 0 in South India; no large model with any quota. Mitigated by GlobalStandard `gpt-4.1-mini` / `gpt-5-mini` (D-042); Standard quota request to file. Residual: `gpt-5-mini` as the large tier may score lower; check in the first evaluation | Mitigated (watch) |
| R-05 | Azure cost beyond credits | Low / Medium | Budget alert; free tiers; one resource group (D-031) | Open |
| R-06 | Publishing gap judged harshly | Low / Medium | State it clearly; show Teams approvals working (D-004) | Open |
| R-07 | Synthetic data makes scores optimistic | High / Medium | Report it honestly ([[UC1 Data Preparation]] §8) | Accepted |
| R-08 | Single Faker locale weakens the fairness test | Medium / Low | State it; widen locales when the second language is added | Accepted |
| R-09 | A service or free tier isn't available in South India (Flex Consumption, Document Intelligence, Content Safety F0, AI Search Free capacity), or a free tier is already used in the subscription | Medium / Medium | Pre-deploy checks; `aiLocation` / `functionLocation` parameters; record any move as a residency exception (D-036, D-039). **Materialised 2026-11-30 for Document Intelligence only** (not offered in South India): deployed in Central India via `docIntelLocation` (D-042). Flex, Content Safety F0 and Search Free all available and unused. **Materialised again 2026-12-03:** semantic ranker not offered in South India; AI Search moved to Central India (D-047) | Closed (2026-12-03) |
| R-10 | AI Search Free can't use a managed identity for outbound calls, so with keys off (D-037) its built-in vectorizer can't call the Foundry embedding model. Query vectors must be computed by our own code | Medium / Low | Load-time embeddings computed by our scripts (D-044); runtime query vectorisation designed in the tools handoff (the tool embeds the question with its identity) | Open |
| R-11 | `buffer_check` reads the buffer limit from the clause text with a pattern (D-056). A new rule version worded differently ("three hundred metres", two distances in one article, a unit other than m) would not be read | Low / Medium | The tool never guesses: none or several distances → `rule_unreadable` error → human work queue with context (A8 behaviour), so a wording change stops cases instead of deciding them wrongly. Tests read the limit from every RD-01 Art. 6 version in the index; re-run them after each re-index (Q-15) | **Accepted** (2026-12-07): no extra maintenance for policy owners |
