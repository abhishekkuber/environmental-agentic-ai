---
tags: [projects/tm-assessment, learning]
created: 2026-12-14
updated: 2026-12-23
---

# 02c Identities Map: managed identities and app registrations

> **A permanent map** of every identity in the project, kept current as identities are added (UC1, then UC2). Note 02 explains the concepts; 02b traces the brief's access statements; this note puts every identity on one picture. State as of Part G G3 (2026-12-14); rechecked 2026-12-23 against 07: no identity added since, one grant added (D-138, below).

**TL;DR:** We have **4 app registrations**, **3 managed identities** and **1 agent identity**. Each one answers a single question: *when this piece of software knocks on that door, who does Entra ID say it is?* Managed identities (and the agent identity) are how **our own running code calls out** with no secret. App registrations are mostly **doors** (an API and who may call it); two of them are **callers that live outside our Azure resources** (your laptop, Power Platform), which can't have a managed identity.

---

## 1. The mental model

Your model, "app registration = incoming, managed identity = outgoing", is right for the common case. The full version:

| | Managed identity | App registration as a **door** | App registration as a **caller** |
|---|---|---|---|
| Direction | Outgoing | Incoming | Outgoing |
| Answers | "This call comes from *our* resource X" | "This is API Y; only these roles may come in" | "This call comes from app Z (often on behalf of a person)" |
| Lives on | One of our Azure resources | Entra ID only (a definition, no code runs "as" it) | Entra ID; used by software outside our Azure resources |
| Secret | None: Azure handles it | None needed | Ours: none (laptop) or one (connector, D-122) |
| Our examples | `id-func-tools-dev`, `id-func-intake-dev`, Foundry project identity | `app-permits-tools-api-dev`, `app-permits-intake-api-dev` | `app-permits-ingest-dev`, `app-permits-copilot-connector-dev` |

**Analogy:** a **managed identity** is a staff badge built into a desk: it works only at that desk, and it never needs a password. A **door** app registration is the sign on a door that says who may enter (the roles). A **caller** app registration is a visitor's pass for someone who doesn't sit at one of our desks.

**Three questions that place any identity:**
1. *Is the code running on one of our Azure resources?* Yes → managed identity. No → it needs an app registration to be the caller.
2. *Is it someone else calling into our API?* Then the API needs a door (an app registration with roles).
3. *Should the call be as the app, or as a person?* As a person → a caller app registration does an on-behalf-of swap (only the connector does this).

---

## 2. The big picture: where each identity sits

The case's journey, with the identity on each arrow. **Doors** are in brackets on the API; **badges** are on the caller.

```mermaid
flowchart LR
    AP[Applicant upload<br/>admin stands in, D-062] -->|token for door<br/>app-permits-intake-api-dev<br/>role Submission.Submit| FI[func-intake]
    FI -->|badge id-func-intake-dev| SP1[(SharePoint Applications)]
    FI -->|badge id-func-intake-dev| SQL[(Azure SQL)]
    AG[Hosted agent uc1-agent] -->|token for door<br/>app-permits-tools-api-dev<br/>role Tools.Invoke| FT[func-tools]
    AG -->|agent identity| M[Foundry models]
    AG -->|agent identity, agent_writer| SQL
    FT -->|badge id-func-tools-dev| SQL
    FT -->|badge id-func-tools-dev| SP2[(SharePoint packs, templates, Drafts)]
    FT -->|badge id-func-tools-dev| S[AI Search, models, Doc Intelligence]
    OF[Officer in Copilot Studio] -->|connector app-permits-copilot-connector-dev<br/>swaps to a token as the officer| FT
    LP[Build scripts on laptop] -->|caller app-permits-ingest-dev<br/>as the builder| SP3[(SharePoint Rules, Templates)]
```

**Read it in three layers:**
- **Who may come in** (doors): only two of our APIs are callable from outside, `func-intake` and `func-tools`. Each has a door app registration that lists the roles a caller must hold.
- **Who calls out** (badges): every piece of our code that reaches data does it with its own identity and only the rights it needs. The tools can *read* packs but only *write* to `Drafts`; intake can write `Applications` but can't touch `Rules` or `Drafts` (D-058, D-064).
- **Who is the person** (officer): only in Part G does a person's name travel all the way into our code, so the tools can check *their* department (§2.6, §3.10, A7).

**Why so many, not one?** One shared identity would mean any part could do what any other part can. With one each, a bug or a leak in intake can't write drafts, the agent can't approve anything, and the ledger shows which identity did each step (§3.12). This is least privilege made visible (D-037).

---

## 3. The inventory

| Name | Kind | Direction | Why it exists (plain language) | Without it | Built |
|---|---|---|---|---|---|
| `app-permits-intake-api-dev` | App registration, door | In | The sign on `func-intake`: only callers holding `Submission.Submit` (today the admin, standing in for the portal) can submit an application | Anyone with any token from our tenant could create cases | Part B |
| `app-permits-tools-api-dev` | App registration, door | In | The sign on `func-tools`. Holds four roles: `Tools.Invoke` (the agent and the admin may use the agent tools), `Review.Act` (officers may use the copilot tools), `Dept.AirIndustrial` / `Dept.Groundwater` (which department's cases) | No way to tell the agent from an officer, or one department from another | Part D; copilot roles G2 |
| `app-permits-ingest-dev` | App registration, caller | Out | Our scripts on your laptop upload rules and templates to SharePoint. The laptop isn't an Azure resource, so it can't have a badge; this pass acts **as you** (delegated `Sites.Selected`), never more, and has no secret | Scripts would need a secret, or broad tenant-wide rights | Phase 2 (D-048, D-050) |
| `app-permits-copilot-connector-dev` | App registration, caller | Out | The Power Platform connector calls `func-tools` **as the officer** (on-behalf-of). Power Platform isn't our Azure resource, and the call must name a person, so it needs a pass with one secret | The tools couldn't know which officer asks, so couldn't refuse another department's case | G2, G3 (D-122) |
| `id-func-intake-dev` | Managed identity (user-assigned) | Out | `func-intake`'s badge: store the uploaded pack in SharePoint `Applications`, write the submission row in SQL (role `intake_api`) | Intake would need a secret to reach SharePoint and SQL | Phase 1; grants Part B |
| `id-func-tools-dev` | Managed identity (user-assigned) | Out | `func-tools`' badge: read SQL (`agent_reader`, `copilot_reader`), read packs and templates, write `Drafts`, query Search, call models, Document Intelligence and Content Safety | Same: secrets everywhere, one per service | Phase 1; grants A–G |
| Foundry project identity (`proj-permits-dev`) | Managed identity (system-assigned) | Out | The Foundry project's own badge: pull the agent's container image (AcrPull), read Search, send traces. Infrastructure only, not the agent's brain | The hosted agent's image couldn't be pulled | Phase 1; AcrPull Part D |
| `uc1-agent` agent identity | Entra agent identity (made by Foundry) | Out | The running agent's badge: call `chat-small`, write its run and ledger rows (`agent_writer`), end runs that went silent (`work.close_stalled_runs`, D-138, 2026-12-19), call the tools (`Tools.Invoke`), send traces | The ledger couldn't show that the agent, not a person, made a recommendation | Part D (R-14) |

**User-assigned vs system-assigned:** a *user-assigned* managed identity (`id-func-…`) is created on its own in Bicep and attached to the Function App, so its grants exist before the app does. A *system-assigned* one (Foundry project) is born and dies with its resource.

**The agent identity** behaves like a managed identity (no secret, usable only by that agent), but Foundry creates it at the first deploy, so its roles are added afterwards by `infra/agent/deploy_agent.py` (R-14).

---

## 4. The three "who is asking" moments

Most confusion comes from mixing these up:

| Moment | Who the token names | Where in our project | Example |
|---|---|---|---|
| **An app calls as itself** | The app (a badge) | Agent → `func-tools`; `func-tools` → SQL; intake → SharePoint | Ledger row "committed by `uc1-agent` identity" |
| **An app calls as a person** (on-behalf-of) | The person, via a caller app | Copilot connector → `func-tools` | Token says `reviewer.air`, roles `Review.Act`, `Dept.AirIndustrial` |
| **A person signs in directly** | The person | You in the portal; officers in Teams approvals, Copilot Studio; your laptop scripts (through `app-permits-ingest-dev`) | Approval card answered by `reviewer.air` |

Note the copilot path uses **two** moments in a row: the officer's token reaches `func-tools` (as a person), then `func-tools` reads SQL with its own badge (as itself). The person decides *what may be asked*; the badge decides *what the code can read*. No second swap (note 12 §4.2).

---

## 5. How roles reach people

People never get roles one by one. Roles on a **door** are assigned to **groups**, and people are members of groups:

`reviewer.air` → member of `grp-role-reviewer` + `grp-dept-air` → those groups hold `Review.Act` + `Dept.AirIndustrial` on `app-permits-tools-api-dev` → the token carries both roles → `func-tools` lets them read air cases only.

Moving an officer to another department is a group change, no code or config (D-123 as updated in G1).

---

## 6. Common confusions

- **"Isn't `app-permits-tools-api-dev` what `func-tools` signs in with?"** No. It's the door's sign. `func-tools` signs in to other services with `id-func-tools-dev`. One app has a door (incoming) and a badge (outgoing), and they are different objects.
- **"Why does the agent have its own identity, not `id-func-tools-dev`?"** The agent runs on Foundry, not on `func-tools`. Separate identities let the ledger tell agent steps from tool steps, and let us give the agent write on its run tables but not on SharePoint.
- **"Why does the connector need a secret when D-037 says no secrets?"** It runs on Power Platform, not on our Azure resources, so no badge is possible; and it must act as the officer. D-122 records the exception; the secret only works while an officer is signed in, with that officer's rights.
- **"What do the Power Automate flows run as?"** The admin's connections (Part F), not an app registration of ours. Listed in 07 as a documented connection.
- **"Is the door app registration secret?"** No secret exists for either door; its IDs (like `api://fab406ab-…`) are addresses, not keys.

---

## Read next

- `docs/logs/07 Identity and Access Record.md`: every grant, with status.
- [[02 Identity and Access]]: tokens, app roles, Entra basics.
- [[12 Copilot Studio]] §4: the on-behalf-of swap in detail.
- Scripts: `infra/entra/` (one per app registration), `infra/modules/*.bicep` (managed identities and their Azure roles).
