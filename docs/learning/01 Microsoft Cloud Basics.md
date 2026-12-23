---
tags: [projects/tm-assessment, learning, azure/basics]
aliases: [Cloud basics, Microsoft stack basics, Azure basics]
created: 2026-11-30
updated: 2026-12-23
---

# Microsoft Cloud Basics

> **TL;DR:** Microsoft's cloud has one sign-in system (Entra ID) and three families of products on top of it: Microsoft 365 (ready-made office tools), Power Platform (low-code apps and workflows) and Azure (building blocks you rent). This note is the map. Read it first; the other notes zoom in.

## The one analogy we use everywhere
Think of a **serviced office building**:
- **Reception** keeps the list of everyone in the organisation and hands out **badges** → *Entra ID*.
- Some rooms come **furnished** (filing rooms, meeting rooms, post room) → *Microsoft 365*.
- There's a **workshop floor** where staff build simple tools themselves → *Power Platform*.
- For anything specialised you **rent equipment** from the building's hire desk → *Azure*.
- Every door has a **badge reader** that decides who may enter → *permissions*.

## How it's organised (top to bottom)

```mermaid
flowchart TB
  T["Tenant (Entra ID)<br/>PersonalProject447 = 'the Authority'"]
  T --> M365["Microsoft 365<br/>SharePoint, Teams, Outlook"]
  T --> PP["Power Platform environment<br/>Dataverse, Power Automate, Copilot Studio"]
  T --> S["Azure subscription<br/>(billing account)"]
  S --> RG["Resource group rg-permits-dev"]
  RG --> R["Resources: Foundry, AI Search, SQL,<br/>Function Apps, Key Vault, ..."]
```

| Level              | What it is                                                                                                                     | Ours                                                         |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------ |
| **Tenant**         | The organisation's own directory: its users, groups and app identities. Every Microsoft cloud product checks badges against it | `PersonalProject447.onmicrosoft.com`. It plays the Authority |
| **Subscription**   | The Azure billing account. Every Azure resource belongs to one. It trusts exactly one tenant                                   | "Azure subscription 1", with USD 200 credit                  |
| **Resource group** | A folder for resources that live and die together. Delete it and everything inside goes                                        | `rg-permits-dev`                                             |
| **Resource**       | One thing you rented, with a name, a region, a size and its own bill                                                           | e.g. `srch-permits-dev-…` (our search service)               |

- **Service vs resource:** "Azure AI Search" is the catalogue item; `srch-permits-dev-…` is *our* rented unit of it. You could rent three (dev, test, prod) from the same catalogue page.
- **Why one tenant matters:** Teams, SharePoint, the Azure portal and Copilot Studio don't keep their own user lists. They all send you to the same Microsoft sign-in and trust what Entra ID says. So `intake.air` is created once and works everywhere, and an Azure service's identity can later be given access to SharePoint. More in [[02 Identity and Access]].

## The three product families in our project

**Microsoft 365: ready-made office tools**

| Product | What it does for the Authority |
|---|---|
| SharePoint | Stores application packs, rule documents, templates, drafts, archive (site `Permits`) |
| Teams | Where officers get approval requests |
| Outlook | Sends RFI and decision letters to the (simulated) applicant |

**Power Platform: low-code apps and workflows**

| Product | What it does for the Authority |
|---|---|
| Environment | A container for Power Platform work, like a resource group. Ours: `permits-dev-trial`, India, with Dataverse (D-068; the first developer environment was left to lapse) |
| Dataverse | A managed database with tables and security roles. Holds cases and decisions |
| Power Automate | Workflows: "case ready → ask the section head in Teams → on approval, record the decision and send the letter". The only thing allowed to write decisions |
| Copilot Studio | Builds the chat assistant officers talk to. Test pane only (D-004) |

**Azure: building blocks you rent.** See [[03 Infrastructure and Core Resources]] for each one.

| Resource                    | Its job in one line                                           |
| --------------------------- | ------------------------------------------------------------- |
| Foundry (account + project) | Home of the AI agents and the language models                 |
| AI Search                   | Finds the right rule clauses quickly                          |
| Document Intelligence       | Reads the PDFs and pulls out fields                           |
| Content Safety              | Spots hidden "ignore your instructions" attacks in documents  |
| Azure SQL                   | Registry of applicants and licences, working data, audit log  |
| Function Apps               | Run our Python code: the agents' tools and the submission API |
| Key Vault                   | A safe for secrets (ideally empty)                            |
| Log Analytics, App Insights | Logs, traces, monitoring                                      |

## Words you'll meet constantly

| Word | Plain meaning | Example |
|---|---|---|
| **Region** | Which data-centre location a resource sits in | `southindia` (Chennai); Document Intelligence and AI Search in `centralindia` (Pune), because South India doesn't offer them (Search: no semantic ranker there, D-047) |
| **SKU / tier** | The size and price plan | `free`, `F0` (free), `S0` (standard, pay per use) |
| **Quota** | The most of something your subscription may use in a region | South India gave us 0 quota for "Standard" chat models, which is why we needed D-042 |
| **Endpoint** | The web address a service is called at | `https://aif-….cognitiveservices.azure.com/`. An address, not a key: the door still checks your badge |
| **Child resource** | Something that only exists inside a parent | A model deployment inside Foundry; a database inside a SQL server |
| **Tags** | Labels on every resource | `project`, `env`, `managedBy: bicep` |
| **Soft delete / purge** | Deleted but recoverable for a while / gone for good | Needed before reusing a Key Vault or AI service name |

## Who pays for what

| Item | How it's charged | Paid by |
|---|---|---|
| M365 Business Premium trial | Free for 30 days | Nothing |
| Power Platform trial environment; Power Automate Premium and Copilot Studio trials | Free for 30 days (environment expires about 2027-01-10) | Nothing (D-068; replaced the Developer Plan, whose environment Microsoft suspended) |
| Azure resources | Per resource: by tier and by use | USD 200 Azure credit, then pay-as-you-go |
| AI models | Per token (bits of text in and out). Idle = 0 | Azure credit. No OpenAI account or key needed |

- Most of our Azure setup costs **nothing when idle**: free tiers, pay-per-use, and a SQL database that pauses instead of billing (D-031).
- The one thing that can surprise you: **model tokens** during load tests or agent loops.

## Related
- [[02 Identity and Access]]: badges and doors in detail
- [[03 Infrastructure and Core Resources]]: every Azure resource and how we built it
- [[Project Q&A]]: short answers for revision
