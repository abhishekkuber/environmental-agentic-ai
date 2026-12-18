# Operating UC1: start here

For the engineer who takes over the permit system (UC1). These notes cover running it, watching it, fixing it and knowing what isn't finished. Together they are the operations pack the brief asks for (§5.1 item 8).

This is a development environment with fictional data. No real applicant is affected by anything here.

## What the system does

An applicant's document pack arrives. An AI agent reads it, checks it against the rules and drafts either a decision pack or a letter asking for missing items (a request for information, RFI). An officer reviews the draft with a copilot, then a named person approves it in Teams. Only after that approval does the applicant receive anything.

The agent never approves. If it can't finish, or shouldn't judge, the case goes to a person.

## The parts

| Step | Part | Where it runs |
|---|---|---|
| 1. Receive the pack | Intake API, `func-intake-permits-dev-…` | Azure Functions |
| 2. Read, check, draft | Agent `uc1-agent` | Foundry hosted agent |
| 3. Give the agent data and documents | Tools, `func-tools-permits-dev-…` | Azure Functions |
| 4. Tell the officer a case is ready | Flow **Case ready** | Power Automate |
| 5. Review the draft | **Permits officer copilot** | Copilot Studio, test pane only (decision D-004) |
| 6. Approve, escalate, send the letter | Flows **Send to approval** and **Review and approval** | Power Automate, Teams |
| Records | Case data and the audit ledger | Azure SQL |
| Records | Packs, drafts and sent letters | SharePoint site `Permits` |
| Records | Case status and decisions | Dataverse |

Two steps don't start on their own:

- **The agent (step 2).** A script starts each run. A pack that has only been received waits until someone runs it.
- **Case ready (step 4).** It stays off except during a session, because it would use up the month's free database time (decision D-115).

## The notes

| Note | Use it when |
|---|---|
| [01 Runbook](01%20Runbook.md) | You need to do something: start a session, run a case, stop the agent |
| [02 Monitoring and Alerts](02%20Monitoring%20and%20Alerts.md) | You're checking health, or an alert email arrived |
| [03 Troubleshooting](03%20Troubleshooting.md) | Something failed and you know the symptom |
| [04 Cost Model](04%20Cost%20Model.md) | You need the cost per application or the monthly cost |
| [05 Known Gaps](05%20Known%20Gaps.md) | Before you promise anything about the system |

Already written elsewhere:

| Topic | Where |
|---|---|
| Releasing a change, rolling it back | [UC1 Release and Rollback](06%20Release%20and%20Rollback.md) |
| Building the Azure resources | [infra/README](../../infra/README.md) |
| Rebuilding the flows and copilot | [powerplatform/README](../../powerplatform/README.md) |
| Every user, group, role and permission | [07 Identity and Access Record](../../docs/logs/07%20Identity%20and%20Access%20Record.md) |
| Why each choice was made (D- numbers) | [01 Decision Log](../../docs/logs/01%20Decision%20Log.md) |
| Risks (R- numbers) and open questions (Q- numbers) | [05 Open Questions and Risks](../../docs/logs/05%20Open%20Questions%20and%20Risks.md) |
| Every problem found while building (BF- numbers) | [08 Build Findings](../../docs/logs/08%20Build%20Findings.md) |

## Who does what

| Role | Account | Can | Can't |
|---|---|---|---|
| Builder and admin | `admin` | Deploy, run cases, change flows, read everything | Act as an officer in a test or demo |
| Platform owner | `platform.ops` | Receive alerts, read the dashboard, logs and audit ledger | Read case data, change resources |
| Officers | `reviewer.air`, `head.air`, `reviewer.gw`, `head.gw` | Review and approve their own department's cases | See the other department's cases |
| Policy owner | `policy.owner` | Publish and replace rule documents | See cases |

The platform owner can see that something is wrong, but the admin has to fix it.

## Dates that stop the system

| Date | What ends | Effect |
|---|---|---|
| 2026-12-26 | Microsoft 365 trial (R-20) | Teams, SharePoint, email and officer sign-in |
| About 2026-12-27 | Azure trial (R-22) | Everything in Azure is disabled unless the subscription is upgraded |
| 2027-01-09 | Power Automate Premium trial (R-20) | The approval flows |
| 2027-01-10 | Power Platform environment (R-20) | Flows, copilot and Dataverse data are deleted |
| 2027-01-12 | Copilot Studio trials (R-20) | The copilot |
| About 2027-01-13 | The copilot connector's secret (R-21) | Officers can't sign in to the tools |

Export the Power Platform solution before 2026-12-26. The copy in the repo is older than the last flow fix.

## Setting up your machine

1. Get a sign-in with the admin's access, and clone the repo.
2. Run `make venv`. It creates the Python environment.
3. Run `az login --tenant <tenant domain>`.
4. Create `.env` from `.env.example`, and `infra/env.sh` as described in [infra/README](../../infra/README.md). Both stay on your machine and are never committed.
5. Run `make sql-allow-my-ip`. The database accepts only known addresses.
6. Do the [session start](01%20Runbook.md#start-a-session) in the runbook. If all its checks pass, your setup works.

*Exercise content: fictional data.*
