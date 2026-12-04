---
tags: [projects/tm-assessment, learning]
aliases: [Learning path, Learning index]
created: 2026-11-30
updated: 2026-11-30
---

# Learning Path: the Microsoft stack through this project

> The project's second purpose is to learn Microsoft's stack well enough to explain and defend it in interviews. These docs teach it from zero, using our real build as the example. Read them in order. Each later phase of the project adds a doc here.

Related: [[00 Project Index]] (project status) · [[Project Q&A]] (quick revision before an interview)

## How the docs fit together

| Layer | Doc | Use it for |
|---|---|---|
| **Map** | [[01 Microsoft Stack Concepts Explained]] | First read. The business-park analogy, every core term, glossary. Short sections |
| **Deep dives** | [[02 Identity and Access Deep Dive]], [[03 Core Infrastructure Walkthrough]] | Learning one area properly: how it works, why we chose what we chose, gotchas, labs, interview Q&A |
| **Revision** | [[Project Q&A]] (`docs/`) | The night before an interview: short answers that point back to the deep dives |
| **Evidence** | `docs/logs/` (decisions, setup log, identity record) | What we actually did, when, and why: the facts to quote |

## Reading order

| # | Doc | Status | Time |
|---|---|---|---|
| 1 | [[01 Microsoft Stack Concepts Explained]] | Ready | ~30 min |
| 2 | [[02 Identity and Access Deep Dive]] | Ready | ~3 h (do the labs) |
| 3 | [[03 Core Infrastructure Walkthrough]]: Bicep crash course, every resource and setting, the deployment story | Ready | ~2.5 h (do the labs) |
| 4 | Later: data loading and SQL identities; AI Search indexing; Foundry agents; Power Automate; Copilot Studio | As each phase is built | |

## Can I explain this without notes? (self-check)

Tick each when you can say it out loud in under two minutes.

**Identity and access (doc 02)**
- [ ] Authentication vs authorisation, and what 401 vs 403 tells you
- [ ] Tenant vs subscription; why our badge works in Azure, SharePoint and Power Apps
- [ ] App registration vs service principal vs managed identity
- [ ] Object ID vs client ID vs resource ID, and the mix-up we had
- [ ] System-assigned vs user-assigned identity, and why the Function Apps use user-assigned
- [ ] What's inside a token, and what the audience is for
- [ ] The four permission systems, and why Global Administrator ≠ Owner
- [ ] Role assignment = principal + role + scope; `actions` vs `dataActions`
- [ ] Control plane vs data plane, and why Owner can't query our index
- [ ] The listKeys loophole, and how `disableLocalAuth` closes it
- [ ] The ten problems with keys, and our proof that keys are off
- [ ] Each of our 20 role assignments: what it allows, what it doesn't, why not broader
- [ ] Why SQL data access isn't Azure RBAC
- [ ] `Sites.Selected` vs `Sites.ReadWrite.All`; delegated vs application permissions
- [ ] OBO, and why our tools need the officer's identity
- [ ] Three dimensions of least privilege; what production adds (PIM, Conditional Access, Azure Policy)
- [ ] Two things you'd tighten in our current design

**Core infrastructure (doc 03)**
- [ ] What ARM is; Bicep vs ARM JSON vs Terraform
- [ ] Parameters, decorators, variables, resources, `parent`, modules, outputs; implicit vs explicit dependencies
- [ ] What-if; incremental vs complete mode; why removing from Bicep doesn't delete
- [ ] `uniqueString` and `guid`: deterministic names and idempotency
- [ ] Data residency: storage region vs processing location (Standard vs GlobalStandard)
- [ ] Each resource's purpose, tier and two key settings, and the brief section it serves
- [ ] Why Flex Consumption; how Functions run with storage keys off
- [ ] Why the SQL database can't surprise-bill you, and the trade-off
- [ ] Free-tier limits that could hurt us (Search, Content Safety, SQL, Flex quota)
- [ ] How the deploy went: checks → STOP → D-042 → what-if → partial failure → fix → verify
- [ ] Your production-hardening list

## Conventions in every deep dive
- **Edge:** details that set you apart from other candidates.
- **Gotcha:** mistakes, including ours.
- **Check it yourself:** portal paths or read-only commands.
- **Sources:** Microsoft Learn pages checked; anything unverified is marked.
