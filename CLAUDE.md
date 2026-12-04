# CLAUDE.md: Tech Mahindra E2E assessment (permits UC1, monitoring UC2)

## What this repo is

An end-to-end agentic solution on the Microsoft stack (Copilot Studio, Microsoft Foundry, Agent Framework, Azure AI Search, Document Intelligence, Power Automate, Dataverse, SharePoint, Azure SQL, Functions) for a **fictional** environmental regulator. UC1 (permit/NOC processing) is built first; UC2 (monitoring-to-action) reuses the foundations.

This repo started as the data-preparation repo. It is now the **single repository for the whole submission** (brief §5.1 item 3: README, setup steps, Bicep, CI/CD, Power Platform export; §5.2: rebuildable from the repo), covering both use cases (D-041).

## How work is split

- **Claude chat** (planning): design, decisions, trade-offs, portal walkthroughs. It writes decisions to `docs/logs/` and build tasks to `docs/handoffs/`.
- **Claude Code** (you, building): write code and IaC, run `az` / `func` / `pac` / tests / deploys, fix errors, and record what happened.
- **Start every session by reading** `docs/logs/00 Project Index.md` (status and next steps), then any **open** handoff in `docs/handoffs/` (status `Open` or `In progress`). If asked to "do the latest handoff", take the newest open one.

## Source documents

- `docs/Frictional_UseCase_v1.0.pdf`: **the brief, the highest authority.** Confidential and git-ignored: never commit, copy, upload or quote it outside this repo. If anything disagrees with it, the brief wins; flag the conflict.
- `docs/logs/01 Decision Log.md`: follow the **Accepted** decisions. Don't contradict one silently: if a task needs a different choice, stop and say so.
- `docs/UC1 Solution Architecture (Draft).md`, `docs/UC1 Assumption Log.md`, `docs/schema.sql`, `docs/UC1 Data Preparation.md`.
- `data/CLAUDE.md`: rules for the synthetic data build (complete).

## Explain what and why, every time

For every step, file, resource, command or setting you create or ask me to run, give a short plain-language explanation of **what it does** and **why we're doing it**, tied to the brief (cite the section) or to a decision (D-0nn). Example: "Creating the 10 test users simulates the Authority's real users (intake officers, reviewers, section heads, policy owner, platform owner, applicant) so we can prove role- and department-based access (§3.3, §3.11 Access, §2.6 Identity)." Keep it to one or two lines per item. Put the same what-and-why in the README of the folder you're working in (e.g. `infra/README.md`), so the repo explains itself to the assessors (§5.3 Communication).

## Learning notes

Whenever you write or update a note in `docs/learning/`, follow `docs/WRITING-GUIDE.md` (reader level, depth, structure, what to leave out). A new learning note is due at the end of each build phase.

## Hard rules

1. **No secrets anywhere in the repo or logs**: no keys, passwords, connection strings with credentials, tokens, card or tax details. Services use Entra ID and managed identities (D-037). `.env` is git-ignored and stays local.
2. **Infrastructure is Bicep** in `infra/` (brief §2.4, §5.1 item 3, §5.2; D-035). Don't create or change Azure resources in the portal or with ad-hoc `az ... create`; change the template and redeploy. Always run `what-if` first and show me the summary.
3. **Ask before anything that costs money or is hard to undo**: `az deployment group create`, deleting or purging resources, raising SKUs or capacity, starting trials. Show the command and wait for my yes.
4. **Keep costs low** (D-031): free tiers where they exist, pay-per-use, nothing always-on.
5. **Residency** (D-030, D-039): everything in `southindia` unless a decision records an exception. If a service or model isn't available there, stop and report the options; don't switch region on your own.
6. **Copilot Studio is not published** (D-004): test pane only.
7. **Fictional data only.** Every generated document keeps the footer `Exercise content: fictional data.`

## Keep the project record current (`docs/logs/`)

After each meaningful step, update the record in the same session:

| File                               | When to update                                                                                    |
| ---------------------------------- | ------------------------------------------------------------------------------------------------- |
| `00 Project Index.md`              | Phase or next steps change                                                                        |
| `01 Decision Log.md`               | A new choice: next `D-0nn`; never delete, supersede with a new entry                              |
| `02 Environment and Setup Log.md`  | Any resource or setting created or changed; each deployment (name, date, what-if summary, result) |
| `03 Data Record.md`                | Data loaded, rebuilt or changed                                                                   |
| `04 Change Log.md`                 | One dated line per major step, with files and decisions                                           |
| `05 Open Questions and Risks.md`   | New question, risk, or a risk that materialised                                                   |
| `06 Evaluation Log.md`             | Every evaluation run (data, prompt and model versions, results)                                   |
| `07 Identity and Access Record.md` | Any user, group, role or permission change; flip statuses to Implemented after checking           |

Then fill in the **Result** section of the handoff you worked on and set its status to `Done` (or `Blocked`, with why).

## Repo layout

```text
infra/            Bicep (main.bicep, modules/, main.bicepparam, README.md)
data/             synthetic data generators, checks, loaders (see data/CLAUDE.md); output git-ignored
docs/             design docs, schema.sql, brief (git-ignored)
docs/logs/        project record (00–07)
docs/handoffs/    build tasks from the planning chat, one file each
tests/            pytest
```

## Conventions

- Azure: resource group `rg-permits-dev`, region `southindia`, names `<type>-permits-<env>-<suffix>`, tags from `main.bicep`.
- Python 3.11; clients use `DefaultAzureCredential`; parameterised SQL only.
- Commits: small, with a message that names the decision or handoff (e.g. `infra: core resources (D-035, handoff 2026-11-30)`). Commit only when I ask.
