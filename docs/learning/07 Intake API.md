---
tags:
  [projects/tm-assessment, learning, azure/functions, intake, sharepoint, entra]
aliases: [Intake API, func-intake, Front desk, Part B]
created: 2026-12-09
updated: 2026-12-23
---

# Intake API

> **TL;DR:** The intake API is the front desk. It turns an application pack into a **case**: one SQL row, the files in SharePoint, and the first audit line. Packs arrive by REST from the portal or through a SharePoint drop folder filled by an officer, and both go through the same code. It's plain code with no model (D-017), running in the Function App `func-intake` behind Entra sign-in. **Part B is complete (2026-12-09):** both ways in work in Azure, and all 105 test packs are loaded as cases (IN-001, 0 problems).

Prerequisites: [[02 Identity and Access]] §3–4 (app registrations, managed identities), [[05 Data and Search]] (Azure SQL, SharePoint libraries), [[06 Tools]] §2–4 (Function Apps, strict contracts, typed errors).

---

## 1. What it is and where it sits

- **What:** brief §3.7 **FR-1.1** (Must): "accept a pack by REST with OpenAPI **or** by a SharePoint drop folder, and create a case".
- **In the building analogy** ([[01 Microsoft Cloud Basics]]): reception. It checks the envelope, stamps a case number on it, files the papers in the right department's cabinet and writes one line in the register. **It doesn't read the papers:** that's the agents' job, from Part D.
- **Why plain code, not an agent (D-017):** creating a case is a fixed procedure. Nothing in it needs judgement, so no model is involved, and nothing written inside a PDF can change what happens.

| Way in            | Who                                                                              | What triggers the intake code                                                                           |
| ----------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| **Portal** (REST) | The applicant, through the Authority's website (simulated by our scripts, A-14)  | `POST /api/submissions` on `func-intake`                                                                |
| **Drop folder**   | An intake officer (e.g. `intake.air`) with a pack that came by email or on paper | A timer in `func-intake` that checks `Applications/<department>/_drop/` every 10 minutes (D-063, D-067) |

Both end in the **same function**, `submit()` in `src/intake/submit.py`, so every pack gets the same checks, numbering, storage and audit, whichever way it came.

```mermaid
flowchart LR
  P[Portal] -->|POST /api/submissions + Entra token| S["submit()"]
  D[Officer: _drop folder + columns] -->|timer, every 10 min| S
  S --> C[checks + fingerprint]
  C --> N[case number from a SQL sequence]
  N --> F[files to SharePoint Applications/dept/case]
  F --> R[case row + audit row, one transaction]
```

**What happens next:** the case waits in SQL. A run starts when the hosted agent is called with the case ID; the agent creates the "case run" itself (D-065). Intake never starts the agents. In this sandbox the call is made by hand or by a script (`eval/agent_runs.py`, `eval/acceptance.py`), to control cost; an automatic start through a queue is on the roadmap (Service Bus).

## 2. What a request looks like

The portal sends JSON: the application's details plus each PDF as **base64** (file bytes written as plain text so they can travel inside JSON, about a third bigger than the file).

```json
{
  "submission_id": "SUB-P1-001",
  "permit_type": "PT-1",
  "applicant_id": "APP-0233",
  "site_id": "SITE-0292",
  "application_date": "2026-07-20",
  "language": "en",
  "parent_case_id": null,
  "documents": [
    {
      "file_name": "application_form.pdf",
      "declared_type": "C1",
      "content_base64": "JVBERi0x…"
    }
  ]
}
```

What is **not** an input, on purpose:

| Not sent        | Why                                                                                                                                             |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| `department`    | Derived from the permit type: PT-1 → `air_industrial`, PT-2 → `groundwater` (D-018). Nobody can file a PT-1 pack under Groundwater              |
| `case_id`       | Taken from a SQL sequence (D-061): a caller can never pick or guess a case's key                                                                |
| `contact_email` | Intake doesn't need it; the registry has the applicant's details (least privilege). The contract refuses unknown fields, so sending it is a 400 |

- **`submission_id`** is the **idempotency key**: sending the same thing twice has the same effect as sending it once (§4).
- **`application_date`** comes from the portal and is checked (not in the future; a resubmission not before its parent). It decides which rule version applies (FR-1.7, D-060). The real arrival time is stored beside it as `received_at`.
- **`parent_case_id`** is set only for a **resubmission**, the applicant's answer to a request for information (RFI).

**The contract file.** `func-intake/openapi.json` describes all of this: fields, limits, status codes. It is **generated** from the Python models in `src/intake/contracts.py`, never written by hand, and a test fails if it's out of date. Our code doesn't read it; **callers** do: the portal's developers, and later any connector. That's the "with OpenAPI" in FR-1.1. Version **0.2.0** (0.1.0 plus the 401 and 403 answers from §7).

## 3. The checks: the envelope, not the contents

Every problem is reported at once as **400 `invalid_input`**, naming the field but never echoing the value (a document's content must not come back in an error or a log).

| Layer        | Checks                                                                                                                                                                                                                                                                     | Where                     |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------- |
| Shape        | Unknown fields refused; ID patterns (`SUB-…`, `APP-0000`, `SITE-0000`); PT-1/PT-2; `en` only (D-020); 1–15 documents; safe file names (no folders, no `..`, ends `.pdf`)                                                                                                   | `src/intake/contracts.py` |
| Content      | Valid base64; ≤ 20 MB per file, ≤ 100 MB per pack; starts with `%PDF-` (a real PDF, not a renamed file); no two files with the same name ignoring case (SharePoint ignores case); each declared type is on **this permit's checklist**; application date not in the future | `src/intake/validate.py`  |
| Resubmission | The parent case exists, has the same applicant and permit type, and isn't dated later                                                                                                                                                                                      | `src/intake/submit.py`    |

> [!warning] Passing intake doesn't mean the pack is complete
> Intake checks the envelope. Whether the trade licence has expired, a survey is missing, or a "site plan" is really something else is the **Intake agent**'s job in Part D (`extract_document`, `check_completeness`, [[06 Tools]]). Brief scenario A2 (expired licence plus missing survey) passes intake and is caught there.

The checklist comes from the same SQL table `check_completeness` reads, `config.checklist_items`, so a policy owner's change applies to both (BR-1.7, D-069).

## 4. The same pack twice: fingerprint and idempotency

- **Fingerprint** (`pack_sha256`): a SHA-256 over the request's fields plus every file's SHA-256, with files in name order (so the same files in another order are the same pack).
- On arrival, intake looks up the `submission_id`:

| Seen before? | Fingerprint | Answer                                                       | Stored again? |
| ------------ | ----------- | ------------------------------------------------------------ | ------------- |
| No           | n/a         | **201**, new case                                            | Yes           |
| Yes          | Same        | **200**, the same case, `duplicate: true`                    | No            |
| Yes          | Different   | **409 `conflict`**: a changed pack needs a new submission ID | No            |

- **Why it matters:** a portal that times out will resend. Without this, one application would become two cases.
- **Two identical requests at the same moment:** both pass the "seen before?" check; the second insert hits the table's primary key and is answered like a resend (200).
- **Refusals cost nothing:** the check runs before a case number is taken. After B5's duplicate and conflict tests, both sequences were still at 1.

## 5. Case numbers, storage and the commit point

The order inside `submit()` is designed so a failure never leaves a half-made case.

1. **Case number.** `NEXT VALUE FOR work.case_seq_pt1` → `UC1-PT1-000001`. A **sequence** is a SQL object that hands out the next number, like a ticket roll; one per permit type, so PT-1 and PT-2 count separately. Both ways in share the same roll: the API's first case was `000001`, the drop folder's `000002`.
2. **Storage.** Each file goes to `Applications/<department>/<case_id>/<file>` with Microsoft Graph (`PUT …/root:/air_industrial/UC1-PT1-000001/site_plan.pdf:/content`). The path rule lives in one place, `src/common/case_paths.py`, used by intake (the writer) and `extract_document` (the reader). A test proves both build the same address.
3. **Commit point.** The `work.submissions` row and its audit row are inserted in **one transaction** (both or neither). There's never a case without its first audit line (FR-1.19).

| If this fails                     | Result                           | Why it's safe                                                                       |
| --------------------------------- | -------------------------------- | ----------------------------------------------------------------------------------- |
| An upload                         | 503, no case row                 | The sender resends. The half-filled folder has no case row, so no tool can reach it |
| The audit insert                  | 503, the case row is rolled back | No case without an audit line                                                       |
| SQL unreachable (e.g. asleep, §9) | 503, retryable                   | Resending is idempotent (§4)                                                        |
| Graph says "not allowed"          | 500 `misconfigured`              | A missing grant is a platform fault, not the sender's                               |

## 6. The audit row

`src/common/audit.py` writes one row of `audit.agent_steps`, the append-only ledger (D-015): rows can be added, never changed. Built small in Part B (D-066); **Part C** extends it for the agents.

| Column                               | Intake's value                                                |
| ------------------------------------ | ------------------------------------------------------------- |
| `step_name`                          | `intake.received`                                             |
| `actor_type`, `actor_id`             | `system`, `func-intake`                                       |
| `input_hash`                         | The pack's fingerprint                                        |
| `output_ref`                         | Channel, department, each file's name, type, SHA-256 and size |
| `prompt_version`, `model_deployment` | Empty: no model                                               |

IDs and hashes only, no names or document text.

## 7. Who may call it: the door (B3a, B4)

Two pieces of Entra ID ([[02 Identity and Access]] §3) are easy to mix up:

|                   | App registration `app-permits-intake-api-dev` | Managed identity `id-func-intake-dev`                              |
| ----------------- | --------------------------------------------- | ------------------------------------------------------------------ |
| What it describes | The **API**: who may call it                  | The **Function App itself** when it calls others (SQL, SharePoint) |
| Analogy           | The sign and lock on the front desk's door    | The receptionist's own staff badge                                 |
| Section           | This one                                      | §8                                                                 |

**The app registration** (created by `infra/entra/app-intake-api.sh`) defines:

- an **app role**, `Submission.Submit`: a named permission that can be given to people or apps;
- **assignment required = yes**: Entra issues a token for this API only to people or apps that were given the role. Today only the admin has it, standing in for the portal;
- the Azure CLI pre-authorised, so our test scripts get tokens without a consent prompt.

A real token, decoded (a token is three base64 JSON parts; the middle one holds these "claims"):

| Claim   | Value                   | Meaning                                                                                                                                           |
| ------- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `aud`   | `2b2b24ec-…`            | Who the token is for: the API's client ID. **Bare**, not `api://2b2b24ec-…`: version-2 tokens use the bare ID, so the door must accept both forms |
| `azp`   | `04b07795-…`            | The app that asked: the Azure CLI                                                                                                                 |
| `roles` | `["Submission.Submit"]` | The app role                                                                                                                                      |

**Two checks at the door:**

| Check                                        | Done by                                                                                                              | Refuses                                                    | Answer                           |
| -------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | -------------------------------- |
| 1. A valid Entra token, issued for this API? | **Easy Auth**: App Service's built-in sign-in, switched on in Bicep (`authsettingsV2`), running in front of our code | No token, a fake or expired token, a token for another API | **401**, and our code never runs |
| 2. Does it carry `Submission.Submit`?        | **Our code**, `src/intake/caller.py`                                                                                 | A genuine token without the role                           | **403 `forbidden`**              |

- **Why two:** Easy Auth checks the token, not the role. Assignment-required already stops role-less callers getting a token, so check 2 matters only if that switch is ever turned off by mistake. That's defence in depth (D-069).
- **How the code knows the caller:** Easy Auth passes the token's claims to the app in a header, `X-MS-CLIENT-PRINCIPAL` (base64 JSON). The platform strips any copy a caller sends itself, so it can't be forged.
- **`ANONYMOUS` in `function_app.py`** means "no function keys" (shared secrets, banned by D-037). It doesn't mean open: Easy Auth stands in front.
- **On the laptop** there's no Easy Auth, so `INTAKE_REQUIRE_ROLE=false` turns check 2 off. In Azure the setting is absent, so it's on: secure by default.

### When do you create an app registration?

**When the thing you're protecting is your own code**, such as our intake API. For Microsoft's own services you never create one, because Microsoft already did.

| You want to…                                                       | You use                                                                                                     | In Part B                                                                   |
| ------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| **Protect your own API** (who may call it, with which permissions) | **Create an app registration** for it: the lock, and the list of roles                                      | `app-permits-intake-api-dev`, role `Submission.Submit`                      |
| **Get into a Microsoft service** (SQL, SharePoint, Storage)        | **Nothing to create.** The service already has its own lock; you **add your identity to its access list**   | SQL role `intake_api`; the Graph role plus the list grant on `Applications` |
| **Give your code a name** to show at those locks                   | A **managed identity** if the code runs in Azure; an app registration with a certificate if it runs outside | `id-func-intake-dev`                                                        |
| **Run your own code that nobody calls** (a timer, a file or a message starts it) | **No app registration.** There's no caller to check: Azure itself starts the function. It needs only the managed identity, plus a role on each service it calls | `drop_folder_tick` (timer, every 10 minutes): reads SharePoint and writes SQL as `id-func-intake-dev` |

- **What "nobody calls" covers:** timer triggers, and functions started by a file landing in Storage (blob trigger), a message arriving (queue or Service Bus trigger) or an Azure event (Event Grid trigger). Only HTTP-triggered functions have a front door to guard.
- **The same rule holds for `func-tools`:** its 8 tools are HTTP functions others call, so they have their own app registration, `app-permits-tools-api-dev`, with role `Tools.Invoke` ([[09 Agents]] §6). On the laptop the caller signs in as you (`az login`): managed identities exist only for code running in Azure.

**Analogy: a business park.**

- **Microsoft's buildings** (SQL, SharePoint) came with a reception desk and a list of room types. You never build their desks; you only **get your name onto their guest lists**.
- **Your new building** (the intake API) has no reception desk until you create one. **The app registration is that desk:** the building's name (`api://2b2b…`), the kinds of pass it accepts (`Submission.Submit`), and who has been given one. Easy Auth is the receptionist who checks passes at that desk.
- **The managed identity is the badge your staff wear** when they go to other buildings.

**"How do I protect X?" in three questions:**

1. **Is X my own code that others call?** Create an app registration for X, define its roles, set assignment required, and put a check in front (Easy Auth, plus a role check in code).
2. **Is X a Microsoft service?** Find its access list (Azure roles, SQL roles, Graph roles) and add the caller's identity.
3. **Who is the caller?** A separate question, answered by where the caller runs (third row of the first table).

**The portal doesn't change this.** Our API's app registration exists because we protect the API, not because the caller is a portal. We'd need it even if the only caller were another Function App in Azure. The portal's _own_ identity is a separate choice: its managed identity if it runs in Azure, or its own caller-kind app registration if it runs outside. Either way an admin gives it `Submission.Submit`. Without our app registration, the only ways to protect the API are ruled out: function keys and API Management keys are secrets (D-037; API Management also left out by D-062), and a network restriction says _where_ a call comes from, not _who_ makes it.

### Inbound and outbound: the subtle difference

A common shortcut is "managed identity for code in Azure, app registration for code outside". It's half true, and it misleads here. The real test is **which way the call goes**:

| Direction    | Question                             | Who answers it for `func-intake`                                                                                                                           | Checked by                                             |
| ------------ | ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| **Inbound**  | "Who may call me?"                   | App registration `app-permits-intake-api-dev`: it's the **destination** written in the caller's token (`aud`), and it defines the role `Submission.Submit` | Easy Auth (token), `caller.py` (role)                  |
| **Outbound** | "Who am I when I call someone else?" | Managed identity `id-func-intake-dev`: the Function App's own badge                                                                                        | Azure SQL (role `intake_api`), SharePoint (list grant) |

Four points that make it click:

1. **One REST call uses both.** The caller arrives with a token issued _for_ the app registration. Once inside, our code opens SQL and SharePoint _as_ the managed identity. The caller's identity never reaches SQL or SharePoint, so a caller can't do more there than intake itself may.
2. **The Function App never calls its own API.** The drop-folder timer is code in the same Function App. It calls the Python function `submit()` directly, not `POST /api/submissions`, so there's no HTTP request, no Easy Auth and no token for the API. It's already inside the door. Its "door" is SharePoint instead: only the department's group can put files in its `_drop` folder, and the department guard (§10) refuses the other department's permit types. It still uses the managed identity outbound, for SQL and SharePoint, exactly as the REST path does.
3. **An app registration can describe a caller or a destination.** The shortcut comes from the _caller_ kind: a program outside Azure has no managed identity, so it gets an app registration and signs in with a certificate. Ours is the _destination_ kind: it describes the API. A managed identity can't take its place, because a managed identity can't publish app roles for others to be given.
4. **Who the caller is.** Today: your own account, signed in with `az login` and given `Submission.Submit`, standing in for the portal (A-14). In production, a portal running in Azure would use **its own** managed identity. That would be _outbound_ for the portal and _inbound_ for us, and an admin would give it `Submission.Submit` the same way. A portal outside Azure would use its own caller-kind app registration.

```mermaid
flowchart LR
  C["Caller: your az login today; the portal's own identity later"] -->|"token: aud = intake API, roles = Submission.Submit"| E[Easy Auth + caller.py]
  T["drop_folder_tick (inside func-intake)"] -->|"direct Python call, no token"| S
  E --> S["submit()"]
  S -->|"as id-func-intake-dev"| Q[(Azure SQL)]
  S -->|"as id-func-intake-dev"| G[SharePoint via Graph]
```

**The happy paths in plain words:**

- **Drop folder:** an officer uploads a pack to their department's `_drop` folder and sets Ready → within 10 minutes `drop_folder_tick` finds it → `drop.py` reads the columns and the PDFs, runs its own checks (columns filled, department guard, every file typed) and builds the same request the portal would send → `submit()` checks it, takes a case number, uploads the files to `Applications/<department>/<case_id>/` and writes the case row and audit row (all as `id-func-intake-dev`) → `drop.py` writes "Submitted: <case_id>" on the folder, sets Ready to No and deletes the PDFs from `_drop`.
  - No token and no role check: SharePoint's folder permissions decide who could drop the pack. They replace the _identity_ check only; the content is checked as strictly as on the REST path.
- **REST API:** the caller gets an Entra token for the intake API → sends `POST /api/submissions` with the pack as JSON → Easy Auth checks the token (else 401) → `caller.py` checks the role `Submission.Submit` (else 403) → `contracts.py` checks the shape (else 400) → the same `submit()` does the same work → the caller gets 201 with the case ID (or 200 for a resend).
  - No copying step: the files arrive inside the request, and `submit()` stores them.

**The paths differ before `submit()`** (how the request is built and who vouches for the sender) **and after it** (an HTTP answer, or the status column and clearing the folder). `submit()` itself is identical.

## 8. What it may touch: least privilege (B1, B3b, B3c)

The Function App runs as `id-func-intake-dev`, and that identity may do very little:

| Where                         | Allowed                                                                                                                            | Not allowed                                            |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| Azure SQL (role `intake_api`) | Insert and read `work.submissions`; insert `audit.agent_steps`; take numbers from the two sequences; read `config.checklist_items` | Everything else: no update or delete, no other tables  |
| SharePoint                    | **Write on the `Applications` library only** (D-064)                                                                               | `Rules`, `Templates`, `Drafts`, `Archive`, other sites |

**SharePoint access for an app takes two layers.** Either one alone gives no access:

| Layer                                              | What we set                                                                          | Where it lives             | Analogy                                                                        |
| -------------------------------------------------- | ------------------------------------------------------------------------------------ | -------------------------- | ------------------------------------------------------------------------------ |
| Graph app role `Lists.SelectedOperations.Selected` | On each function identity (`infra/entra/grant-graph-mi.sh`)                          | Entra                      | A badge type that says "you may enter rooms you're listed for", but lists none |
| List grant                                         | Intake **write**, tools **read**, on `Applications` (`src/sharepoint/grant_list.py`) | SharePoint, on the library | The room's own guest list                                                      |

- **Granting needs more power than using.** Adding an app to a list's guest list needs full control of SharePoint, so our build app gets `Sites.FullControl.All` for a few minutes and loses it again (`infra/entra/app-ingest.sh fullcontrol-on/off`). It was opened three times in Part B: for these grants (B3), and for the drop-folder columns and their content-type links (B6).
- **Reading the guest list:** apps aren't listed by name. Each entry's `id` is base64 for `i:0i.t|ms.sp.ext|<client ID>@<tenant>`, so the script decodes it. The first version looked for a field Microsoft's example shows and printed "none" though the grants were there.
- **Breaking inheritance:** "inheritance" means a library simply follows the site's permissions. A list grant **breaks** it: the library gets its own copy of the site's permissions at that moment. Nobody's access changed, but later site-level changes no longer reach `Applications` by themselves.
- **The Visitors finding (B5):** reading the department folders back showed **Permits Visitors = read**, left over from the 30 November setup. The group was checked **empty**, so nobody gains access. But anyone added to it later could read both departments.
- **Department isolation held:** `reviewer.gw` was refused `air_industrial` (brief A7, at storage level). New case folders inherit their department folder's permissions, so isolation needs no code.

## 9. Running in Azure (B4)

**Settings** (environment variables) switch the same code between laptop and Azure:

| Setting                 | Laptop                                | Azure                                                                                |
| ----------------------- | ------------------------------------- | ------------------------------------------------------------------------------------ |
| `INTAKE_LEDGER`         | `memory` (no SQL touched)             | `sql`, as `intake_api`                                                               |
| `INTAKE_STORE`          | `local` (`data/output/intake_store/`) | `sharepoint`                                                                         |
| `CONFIG_SOURCE`         | `seed` (a file)                       | `sql`                                                                                |
| `APPLICATIONS_DRIVE_ID` | n/a                                   | The `Applications` library's Graph ID, looked up live (`src/sharepoint/drive_id.py`) |
| `INTAKE_REQUIRE_ROLE`   | `false`                               | absent, so the role check is on                                                      |

- **Infrastructure is Bicep** (D-035): Easy Auth and the settings are in `infra/modules/functionApp.bicep` and `infra/main.bicep`. The two IDs have **no default**, so a deploy without them stops instead of leaving the API without sign-in. Deploy `core-20261209-1836`, previewed with what-if first: 3 real changes among 31 "modify" lines; the rest were values the server fills in itself.
- **The code isn't in Bicep.** It's published as a package: `func-intake/` plus the `src/` folders it imports, built **remotely**, because `pyodbc` and pydantic contain compiled parts that must be built for Linux, not the Mac.
- **A sleeping database:** our Azure SQL is **serverless**: it pauses after an hour without use (it costs nothing paused) and takes about a minute to wake. The first call after a quiet hour may get a 503 "retry", and the resend works.
- **Watching it:** Application Insights collects the logs. Portal: Function App → a function → **Invocations**; or query `union AppRequests, AppTraces, AppExceptions | where OperationName == "drop_folder_tick"`. Each call writes one JSON log line with IDs only.
- **Cost (D-031):** pay per use. All of Part B, including the 105-pack replay, stayed inside the free monthly allowances (estimated, not metered: about 2,000 GB-seconds of 100,000, and 2–3% of the free SQL time).

## 10. The drop folder (B6, D-063, D-067)

For an officer with a paper or emailed pack, all in SharePoint:

```text
Applications/air_industrial/_drop/P1-002 drop test/      ← new folder, upload the 5 PDFs
  Edit in grid view: each file's Document type ("C1 Application form" …);
                     the folder's Permit type PT-1 · Applicant ID APP-0033 · Site ID SITE-0031 · Ready = Yes (last)
≤ 10 min later: Intake status "Submitted: UC1-PT1-000002 (5 files)", Ready = No, folder emptied
```

What the timer (`drop_folder_tick`, `src/intake/drop.py`) does every 10 minutes:

1. Lists each department's `_drop` folders with Ready = Yes. **None → stop**, in about a second, without touching SQL, so a sleeping database stays asleep (cost).
2. Reads the columns and refuses a pack whose permit type belongs to **another department**. The department comes from the permit type, so without this guard an air officer could create a Groundwater case (A7).
3. Builds the same request the portal sends and calls the same `submit()`, with `channel = sharepoint_drop`:
   - submission ID = `SUB-DROP-` + 16 characters derived from the folder's SharePoint ID, so a second tick on the same folder is a duplicate, not a second case;
   - application date = the day the folder was marked Ready (D-060).
4. Writes Intake status and sets Ready to No, **then** deletes the PDFs from the drop folder. The case folder holds the stored copies, and the empty folder stays as the officer's receipt ("copy, then clear").
   - **Why status first:** if the status write fails, the next tick resubmits the same files, gets "duplicate" and writes the status. Deleting first would change the pack, and the retry would be a 409.
5. A problem the officer can fix ("fill in Site ID", "site_plan.pdf has no Document type") becomes the status, with Ready set to No. A problem that may clear by itself (SharePoint or SQL busy) becomes "Waiting: … tried again in 10 minutes", with Ready kept at Yes.

### Both ways in, step by step (apps and code called)

**Way 1, REST** (the portal; today `send_packs.py` or `replay_intake.py` on the laptop), with case `UC1-PT2-000014`:

```text
Laptop: send_packs.py / replay_intake.py
  │  az account get-access-token --resource api://<intake API client ID>
  │  → Entra returns YOUR token (aud = client ID, roles = [Submission.Submit])
  ▼
HTTPS POST https://func-intake-…/api/submissions     (pack JSON + files as base64)
  ▼
Easy Auth (Azure, before our code)        no or invalid token → 401
  ▼
func-intake/function_app.py  submit_application
  ├─ caller.py check()                    token without the role → 403
  ├─ contracts.py parse                   malformed body → 400
  ▼
submit.py  submit()   ◄── the shared procedure
  ├─ validate.py                          file checks, pack fingerprint
  ├─ ledger.py (SQL, managed identity)    seen before? → 200 same case / 409 changed
  ├─ checklist (SQL)                      declared types allowed for this permit type
  ├─ SQL sequence                         → UC1-PT2-000014
  ├─ store.py (Graph, managed identity)   → Applications/groundwater/UC1-PT2-000014/*.pdf
  └─ ledger.py                            work.submissions row + audit row, one transaction
  ▼
201 {"case_id": "UC1-PT2-000014"}
```

**Way 2, drop folder** (an officer in SharePoint), with case `UC1-PT1-000002`:

```text
Officer intake.air, signed in to SharePoint
  │  uploads PDFs to Applications/air_industrial/_drop/<any folder>/
  │  grid view: PermitType, ApplicantID, SiteID, Document type, then Ready = Yes
  ▼
func-intake timer  drop_folder_tick      (every 10 min, same Function App)
  ▼
drop.py  run_once
  ├─ DropGraph (Graph, managed identity)  each department's _drop folders with Ready = Yes; none → stop
  ├─ build_request                        columns + files; department guard;
  │                                       submission_id = SUB-DROP-<hash of folder ID>
  ▼
submit.py  submit()   ◄── same procedure, called directly (no HTTP, no Easy Auth, no API token)
  │  (same steps as Way 1)                → UC1-PT1-000002
  ▼
drop.py  process_folder
  ├─ IntakeStatus = "Submitted: UC1-PT1-000002 (5 files)", Ready = No
  └─ deletes the PDFs from the drop folder (the folder stays; the copies are in the case folder)
```

The two ways differ only **before** `submit()`: how the pack arrives and who vouches for the sender (an Entra token, or SharePoint's folder permissions). Everything from `submit()` onwards is identical.

**Content types, and why officers use grid view.** SharePoint treats a folder as an item of the content type **Folder**, and a file as a **Document**. The **Properties** pane shows only columns linked to the item's content type. New library columns get linked to Document only, Graph refused to link ours to Folder (400), and Library settings doesn't list Folder. So officers fill in folder details in **Edit in grid view**, which shows every library column. Files show only Document type. The timer writes through the API, which ignores content types, so its writes work either way.

## 11. How we proved it

| Step         | Test                                                               | Result                                                                                                                                                                                                                            |
| ------------ | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| B2           | 45 offline tests; all 105 packs replayed against fakes             | 105 cases, files byte-identical, resubmissions linked                                                                                                                                                                             |
| B4           | Probe after the deploy                                             | No token → 401; fake token → 401; admin's token → `openapi.json` 200, identical to the repo; empty body → 400 (both checks passed, nothing stored)                                                                                |
| B5 (IN-000)  | First packs in Azure                                               | P1-001 → `UC1-PT1-000001`, P2-001 → `UC1-PT2-000001`; resend 200; one byte changed 409; no token 401; files byte-identical, "created by `id-func-intake-dev`"; row, view and audit present; `reviewer.gw` denied `air_industrial` |
| B6 (IN-000b) | You, as `intake.air`, dropped P1-002 through the SharePoint screen | First tick crashed (below); next tick: `UC1-PT1-000002`, files identical, channel `sharepoint_drop`                                                                                                                               |
| B7 (IN-001)  | All 105 packs through the live API, twice, then Azure read back    | Pass 1: 103 new + 2 duplicates; pass 2: 105 duplicates; 105/105 rows equal the generator's facts, 574/574 files identical, 0 orphan folders, 0 numbering gaps                                                                     |

**Resubmissions in the replay:** a resubmission names its parent by the generator's label (`UC1-P2-029`). The replay sends parents first, then swaps in the real number each parent got. For example, RS-005's parent P2-029 became `UC1-PT2-000039`, then RS-005 itself `UC1-PT2-000048`. Azure now holds **106 cases** (105 packs plus the drop case), mapped in `eval/results/intake-replay-2026-12-09.json`: Part D's working set.

**What only the live system revealed:**

1. **Microsoft Learn was silent on three things,** so each was proved live: a list grant covers uploads through `/drives` (yes, B5); Easy Auth works on Flex Consumption (yes, B4); the SQL driver exists in the Python image (yes, B5, which closed risk R-13).
2. **Version-2 tokens carry the bare client ID** as audience. Found by decoding a token before writing the Bicep; without it, every call would have been refused.
3. **The guest-list read printed "none"** although the grants existed (§8).
4. **The folder Properties pane showed only Name** (content types, §10).
5. **The first drop tick crashed:** the database was asleep, and the checklist reader raised the _tools'_ error type, which the drop code didn't expect. Fixed: `submit()` now turns it into "retry", one bad folder can't stop a tick, and two tests cover it.

## 12. Built, limited, not built

|                                       | Status                                                                                                        |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| REST API and drop folder in Azure     | **Built**, both proved                                                                                        |
| 105 test packs as cases               | **Done** (IN-001)                                                                                             |
| The 403 answer, live                  | **Unit-tested only.** No account holds a token without the role, because assignment-required stops it earlier |
| Resubmission through the drop folder  | **Not possible:** no "earlier case" column. Resubmissions come through the API                                |
| Folder details in the Properties pane | **Not possible** (§10). Use grid view                                                                         |
| A real portal                         | **Simulated** by `src/intake/send_packs.py` (A-14)                                                            |
| Starting the agents on a new case     | **Manual:** the hosted agent is called with the case ID (D-065). Automatic start: roadmap (queue in front of the agent) |

## 13. Common confusions

- **"Is the intake API an agent?"** → No. Plain code (D-017); the agents run after it, as a separate step.
- **"Intake checked the pack, so it's complete."** → It checked the envelope. Content and completeness are the Intake agent's job (scenario A2).
- **"The app registration is the Function App's identity."** → No. The registration describes the API (who may call it); the managed identity is what the Function App is when it calls others.
- **"The drop timer calls the API, so it needs a token."** → It calls `submit()` directly, inside the same Function App. No HTTP, no Easy Auth (§7, "Inbound and outbound").
- **"401 and 403 are the same."** → 401: "I don't know who you are" (the platform). 403: "I know who you are, and you may not" (our code).
- **"Who reads `openapi.json`?"** → Not our code. Callers do: the portal, and for the tools, the agents and the Copilot Studio connector.
- **"The drop folder was deleted."** → Only its PDFs are cleared, after they're copied into the case folder. The empty folder stays as the receipt.
- **"An empty Visitors group means no risk."** → Today, yes. The entry stays, so anyone added later inherits read on both departments.

## 14. Code reading order

Read each file's docstring first (WHAT, WHY, FLOW, TESTS), then the code. About 2 hours for all of it.

**The API itself, in the order a submission runs (B2)**

1. [case_paths.py](../../src/common/case_paths.py): one path rule for the writer (intake) and the reader (`extract_document`).
2. [contracts.py](../../src/intake/contracts.py): what the portal may send; department and case ID are not inputs.
3. [validate.py](../../src/intake/validate.py): content checks and the pack fingerprint.
4. [audit.py](../../src/common/audit.py): one audit row (D-066).
5. [ledger.py](../../src/intake/ledger.py): SQL: find, parent, next number, case + audit in one transaction.
6. [store.py](../../src/intake/store.py): SharePoint or a local folder.
7. [submit.py](../../src/intake/submit.py): the procedure both channels share (read its FLOW first).
8. [function_app.py](../../func-intake/function_app.py), then [test_intake.py](../../tests/intake/test_intake.py).

**The JSON files around it** (what each is for; skim, don't study)

9. A request body: one pack's `portal_payload` plus each file as base64 (§2).
10. [openapi.json](../../func-intake/openapi.json): the contract, generated by [openapi.py](../../src/intake/openapi.py). Look at `DocumentIn`: the limits and the allowed `declared_type` codes.
11. [host.json](../../func-intake/host.json): app-wide settings. Three matter: log levels, `routePrefix: api` (why URLs start `/api/`), `functionTimeout` 2 minutes (a hung upload stops instead of running up cost).
12. [local.settings.example.json](../../func-intake/local.settings.example.json): the laptop settings (§9); copy to `local.settings.json` (git-ignored).
13. [outputs-intake-api.json](../../infra/entra/outputs-intake-api.json): the app registration's IDs (client ID, role ID). IDs, not secrets.

**The database (B1)**

14. [intake.sql](../../infra/sql/intake.sql): the fingerprint column, the two sequences, the grants.

**Who may call it, and what it may touch (B3)**

15. [app-intake-api.sh](../../infra/entra/app-intake-api.sh): the API's app registration.
16. [grant-graph-mi.sh](../../infra/entra/grant-graph-mi.sh): the Graph badge type for a managed identity.
17. [grant_list.py](../../src/sharepoint/grant_list.py): the list grants, and decoding the guest list.

**Into Azure (B4)**

18. [caller.py](../../src/intake/caller.py): the role check behind Easy Auth.
19. [functionApp.bicep](../../infra/modules/functionApp.bicep): the `auth` resource at the end.
20. [main.bicep](../../infra/main.bicep): search `funcIntake` for the settings; the two new parameters at the top.
21. [main.bicepparam](../../infra/main.bicepparam): where those parameters come from.
22. [drive_id.py](../../src/sharepoint/drive_id.py): the library's ID lookup.

**Tests in Azure (B5, B7)**

23. [send_packs.py](../../src/intake/send_packs.py): sends a pack the way the portal would.
24. [replay_intake.py](../../eval/replay_intake.py): IN-001, all 105 packs, then Azure read back.

**The drop folder (B6)**

25. [drop.py](../../src/intake/drop.py): one timer tick. Read its WHY for the department guard and the order of writes.
26. [function_app.py](../../func-intake/function_app.py): `drop_folder_tick` at the bottom.
27. [test_drop.py](../../tests/intake/test_drop.py): the fake SharePoint built from real packs; each officer mistake as a test.
28. [drop_columns.py](../../src/sharepoint/drop_columns.py): the columns, the `_drop` folders, the content-type links.

Self-check: why are `department` and `case_id` **not** in the request? Why does an empty body with a valid token get 400, not 401? Why does the drop timer write the status **before** deleting the files?
