# Permits and NOC processing on the Microsoft stack (UC1)

An agentic solution for a **fictional** environmental regulator. Applicants submit a permit or no-objection-certificate (NOC) pack. Agents then read the documents, check completeness, assess compliance against the rules in force with cited clauses, score risk, and draft a decision pack. An officer reviews it in a Copilot Studio copilot, and nothing leaves the Authority until a named person approves it in Teams.

Built for the Tech Mahindra AI Engineer assessment. **UC1 (permit and NOC processing) is built; UC2 (monitoring-to-action) is not**, and the production roadmap says why. Every document and record is synthetic and carries "Exercise content: fictional data."

**Where to start:**

| You want | Go to |
|---|---|
| The deliverables (§5.1), one per file | [`submission/`](submission/README.md) |
| The architecture | [`submission/01 Solution Architecture.md`](submission/01%20Solution%20Architecture.md) |
| Results against every target | [`submission/06 Evaluation Report.md`](submission/06%20Evaluation%20Report.md) |
| How to run and support it | [`submission/08 Operations Pack/`](submission/08%20Operations%20Pack/README.md) |
| To rebuild it | [Rebuild](#rebuild) below |
| Why each choice was made | [`submission/Appendix/01 Decision Log.md`](submission/Appendix/01%20Decision%20Log.md) (D-001 onwards) |

## How it works

```text
Applicant ──► Intake API (Functions) ──► SharePoint "Applications" + Azure SQL case
                                                │  run started by a script today (no automatic start yet)
                    Hosted agent in Microsoft Foundry (one run per case)
       Intake ► Records ► Compliance ► Precedents ► Risk (code) ► Drafting
                                                │   calls tools over HTTPS with its own identity
                    Tools API (Functions): Document Intelligence, Prompt Shields,
                    AI Search (rules, precedents), Azure SQL registry, Word drafts
                                                │
     Officer ◄── Copilot Studio copilot (asks why, which clause, which evidence; submits a review)
                                                │
                    Power Automate: approval in Teams ► Dataverse decision ► letter emailed and archived
                                                │
              Every step: an append-only ledger in Azure SQL; telemetry in Application Insights
```

| Layer | Service | Folder |
|---|---|---|
| Intake | Azure Functions (Flex Consumption), OpenAPI | [`func-intake/`](func-intake/README.md), `src/intake/` |
| Agents | Microsoft Foundry hosted agent, Agent Framework, `gpt-4.1-mini` and `gpt-5-mini` | `src/agents/`, `prompts/`, `infra/agent/` |
| Tools | Azure Functions, OpenAPI contract, one route per tool | [`func-tools/`](func-tools/README.md), `src/tools/` |
| Knowledge | Azure AI Search (hybrid, semantic ranker, filtered to the version in force), SharePoint | `src/search/`, `src/ingest/`, `src/sharepoint/` |
| Data and audit | Azure SQL (registry, working tables, ledger table) | `docs/schema.sql`, `infra/sql/` |
| Officer and approval | Copilot Studio, Power Automate, Dataverse, Teams | [`powerplatform/`](powerplatform/README.md) |
| Infrastructure | Bicep, one resource group | [`infra/`](infra/README.md) |
| Evaluation | Scripts, results, regression gate | [`eval/`](eval/README.md), `eval/results/` |
| Synthetic data | Generators and checks, seeded, rebuilt byte-identical | [`data/`](data/README.md) |

**Design rules that run through it:**
- **The agents recommend; a person decides.** Approval is a recorded human action (§3.11).
- **No keys.** Every service signs in with Entra ID or a managed identity (D-037).
- **Every claim is grounded.** Each finding cites the clause version in force on the application date, with a word-for-word quote that code checks.
- **Anything the agent can't settle goes to a person.** An unclear rule, a suspected injection or a failed dependency goes to a work queue with the reason.

## Repository layout

```text
README.md          this file
submission/        the §5.1 deliverables, one file each
docs/              design notes, evaluation report, operations pack, schema.sql
docs/logs/         project record: decisions, setup, changes, evaluations, identity, build findings
docs/handoffs/     build tasks, one file each, with results
docs/learning/     plain-language notes on each part as built
infra/             Bicep, SQL scripts, Entra scripts, agent image and deploy script, workbook
src/               agents, tools, intake, search, SharePoint, prompt registry
func-tools/        Functions host for the tools API
func-intake/       Functions host for the intake API
powerplatform/     solution export (flows, Dataverse tables, copilot), pack and unpack script
prompts/           prompt files, one per version
data/              synthetic data generators (output git-ignored, rebuilt from the seed)
eval/              evaluation scripts, results, regression gate
tests/             pytest (offline; some use a local SQL Server)
.github/workflows/ CI: rebuild the data, run the tests, run the gate
```

## Run it offline (no Azure)

The data, tests and regression gate need no cloud account. CI does exactly this on every push (`.github/workflows/tests.yml`).

```bash
make venv                 # Python 3.11 virtual environment
make all                  # rebuild all synthetic data from the seed, then 54 data checks (about 40 s)
.venv/bin/pytest -q       # tests; the local-database ones skip without SQL Server
.venv/bin/python -m eval.gate   # compare the latest results with the targets and the accepted baseline
```

For the tests that use a database, start a local SQL Server 2022 in Docker. This needs `MSSQL_SA_PASSWORD` in a local `.env`, copied from `.env.example`:

```bash
make db-up && make db-load
```

## Rebuild

Rebuilding the cloud solution takes an Azure subscription and a Microsoft 365 tenant with Power Platform and Copilot Studio trials. Each step below points to the README holding its exact commands and what it does.

**Rules that apply throughout:**
- Run `what-if` before every deploy.
- No secret goes in the repo. Tenant-specific values come from `infra/env.sh` and `.env`, both git-ignored.
- Everything goes in South India, except Document Intelligence and AI Search in Central India (D-042, D-047) and the GlobalStandard chat models (D-042).

| # | Step | Commands | Detail |
|---|---|---|---|
| 1 | **Tools on your machine** | Azure CLI, Azure Functions Core Tools, Power Platform CLI (`pac`), Docker, Python 3.11, ODBC Driver 18 | `infra/README.md` |
| 2 | **Synthetic data** | `make venv && make all` | [`data/README.md`](data/README.md) |
| 3 | **Entra objects Bicep can't create**: test users and groups; app registrations for the intake API, tools API, build scripts and copilot connector | `infra/entra/*.sh` | [`infra/entra/README.md`](infra/entra/README.md), `docs/logs/07 Identity and Access Record.md` |
| 4 | **Azure resources** | `source infra/env.sh`; `az deployment group what-if …`; then `create`, which saves `infra/outputs-dev.json` | [`infra/README.md`](infra/README.md) "Deploy" |
| 5 | **Azure SQL**: schema, registry, identities, then the later scripts | `make sql-allow-my-ip`, `make sql-load-azure`, `make sql-identities`, `make sql-case-context`, `make sql-intake`, `make sql-audit`, `make sql-requirements`, `make sql-run-status`, `make sql-findings-answer`, `make sql-queue-cost`, `make sql-conditions`, `make sql-review-queue`, `make sql-record-decision`, `make sql-copilot`, `make sql-declared-docs`, `make sql-queue-resolution` | `infra/README.md` "Load Azure SQL"; `make help` |
| 6 | **SharePoint**: site `Permits`, with libraries `Applications`, `Rules`, `Templates`, `Drafts` and `Archive`, and department permissions | `python -m src.sharepoint.grant_site`, `upload`, `grant_list`, `drafts_folders` | each script's header |
| 7 | **Search indexes** (rules from SharePoint, precedents) | `python -m src.search.build_indexes` | [`src/search/README.md`](src/search/README.md) |
| 8 | **Prompts**: register each version before use | `python -m src.prompts.register <id> <version> --model <deployment> --apply` | `docs/UC1 Release and Rollback.md` |
| 9 | **Tools and intake APIs** | `func azure functionapp publish … --build remote --python`, from a build folder | [`func-tools/README.md`](func-tools/README.md), [`func-intake/README.md`](func-intake/README.md) |
| 10 | **Hosted agent** | `python infra/agent/deploy_agent.py push`, `deploy`, `grant`; then redeploy Bicep for the agent identity's roles | `infra/README.md` "Hosted agent" |
| 11 | **Power Platform**: Dataverse tables, flows, copilot | `python -m powerplatform.solution pack`, `pac solution import`; connections; connector secret (portal only) | [`powerplatform/README.md`](powerplatform/README.md) "Rebuild in a clean environment" |
| 12 | **Check** | `python -m eval.tools_smoke`; `python -m eval.agent_runs hosted --scenarios A1`; one copilot review in the test pane | `submission/08 Operations Pack/01 Runbook.md` |

The order follows the dependencies: the SQL identities need the managed identities from step 4, the indexes need the rules in SharePoint, and the agent needs the tools API's address. The detailed record of how this environment was actually built, with every deployment and its what-if summary, is in `docs/logs/02 Environment and Setup Log.md`.

**Teardown:** delete the resource group, then purge soft-deleted AI accounts and the key vault (`infra/README.md` "Teardown"). Delete the Power Platform environment separately.

## Status

| | |
|---|---|
| UC1 | Built and evaluated. Of 17 objectives and quality areas (§3.2, §3.11): 10 met, 5 met in part or with a stated weakness, 2 not measurable on synthetic data. See the evaluation report |
| UC2 | Not built (D-137, stated gap) |
| Secondary language | Deferred (D-020, A-06) |
| Copilot | Test pane only, not published (D-004) |
| Tests | 1,199 (offline suite in CI; 39 need the local SQL Server) |

Plain-language progress: [`STATUS.md`](STATUS.md). Phase and next steps: [`docs/logs/00 Project Index.md`](docs/logs/00%20Project%20Index.md).

*Exercise content: fictional data.*
