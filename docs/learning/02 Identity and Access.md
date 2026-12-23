---
tags: [projects/tm-assessment, learning, azure/identity]
aliases: [Identity and access, Access management, Entra ID, RBAC]
created: 2026-11-30
updated: 2026-12-23
---

# Identity and Access

> **TL;DR:** Everyone and everything that touches the system has an identity in Entra ID: people, groups and software. Entra ID only proves *who* you are. Each service then decides *what* you may do, using its own permission rules. We turned keys off, so a named identity with a permission is the only way in.

Prerequisite: [[01 Microsoft Cloud Basics]].

---

## 1. Three questions every access system answers

| Question | Name | In our stack |
|---|---|---|
| Who are you? | **Authentication** | You sign in to Entra ID; it gives you a **token**: a short-lived signed note saying "this is `intake.air`, valid for service X, until 14:05" |
| What may you do *here*? | **Authorisation** | Each service checks its own rules: may this identity *read* the index? *write* to it? |
| Can we prove it later? | **Audit** | Sign-in logs, Azure activity logs, service logs, our `audit.agent_steps` table |

- Authorisation is finer than "can you use this service". It's **which actions on which things**. The tools app may *read* the search index but not *change* it.
- Debugging hint: **401** = authentication failed (no or bad token). **403** = you're known but not allowed.

---

## 2. Entra ID and the tenant

- **Entra ID** is Microsoft's directory and sign-in service (it used to be called Azure Active Directory).
- A **tenant** is one organisation's copy of it. Ours, `PersonalProject447`, stands in for the Authority.
- Every Microsoft cloud product trusts the same tenant. That's why one account works in Teams, SharePoint, Azure and Copilot Studio, and why we kept everything in one tenant (D-002).

### What can have an identity

| Kind                  | What it is                                                                                        | Ours                                                                                                                                 |
| --------------------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| **User**              | A person                                                                                          | Admin + 10 fictional staff (`intake.air`, `reviewer.gw`, …)                                                                          |
| **Group**             | A set of users, given permissions once                                                            | 8 security groups: `grp-dept-*` (which department), `grp-role-*` (what job)                                                          |
| **Software identity** | A program that signs in by itself (details in §3)                                                 | The two Function Apps' identities, the Foundry project's identity; 3 app registrations (build scripts, tools API, copilot connector) |
| **Agent identity**    | An identity Entra makes for one AI agent. Foundry creates it the first time the agent is deployed | `uc1-agent`'s own identity (since 2026-12-11, D-086): calls the model, writes the case in SQL, calls the tools (§7)                  |

- **Every one of these has an object ID**: a permanent unique ID (a GUID) in the directory. Users have one, *each group* has one, each software identity has one.
- Permissions store that **object ID**, never the name. Renaming a user or group breaks nothing.
- **Why the agent has its own identity, not the project's:** we planned for the agent to run as the Foundry project's identity. A hosted agent gets its own instead (R-14, Open Questions and Risks), so its permissions were granted after its first deploy (`infra/agent/deploy_agent.py grant` for SQL and the tools; Bicep's `agentPrincipalId` for the model and tracing). It keeps the same identity across versions, so version 10 still holds the same 4 grants.
- Normally you give permissions to **groups**, not users. Someone joins or leaves → change one membership, not twenty permissions.

---

## 3. Identities for software

Programs need badges too. Three terms that confuse everyone:

| Term                  | What it is                                                                                                                       | Analogy                                         |
| --------------------- | -------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| **App registration**  | The *blueprint* of an app: its name, which permissions it asks for, and a secret or certificate **you** look after               | A class                                         |
| **Service principal** | The app as it exists in one tenant. This is what actually signs in and gets permissions                                          | An object (instance of the class)               |
| **Managed identity**  | A service principal that **Azure creates for an Azure resource**. Azure holds and rotates its credential. You never see a secret | An object Azure creates and looks after for you |

- **Code running inside Azure → managed identity.** No secret to leak or rotate. This is what we use (D-037).
- **Something outside Azure, or an API that people sign into → app registration.** Ours: `app-permits-ingest-dev` (laptop scripts reaching SharePoint, below); `app-permits-tools-api-dev` (the tools API: checks every caller's token and holds the app roles `Tools.Invoke` and `Review.Act`); `app-permits-copilot-connector-dev` (carries the officer's sign-in from Copilot Studio to the tools, §8, D-122).

### App registration in practice: `app-permits-ingest-dev`

**Why we needed one.** The upload and ingestion scripts run on the **laptop**, and reach SharePoint through **Microsoft Graph** (brief §3.10). Graph only accepts calls from a registered app. A managed identity isn't possible: those exist only for code running *inside* Azure.

**One name, two objects.** `app-permits-ingest-dev` is the display name of both:

| Object                                         | Holds                                                                                    | Where you see it (Entra admin centre) |
| ---------------------------------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------- |
| **App registration** (blueprint)               | What the app **asks for** (`Sites.Selected`), "Allow public client flows" on, no secrets | **App registrations**                 |
| **Service principal** (instance in our tenant) | What the app is **allowed**: the consent grant; who signs in through it; sign-in logs    | **Enterprise applications**           |

- **Asking isn't having.** The blueprint lists requested permissions; the approval (**consent**) is stored against the service principal.
- **IDs:** one **client ID** shared by both (`b15c06b2-…`, what our scripts send to say "I am this app"), plus a separate **object ID** for each object. The same pattern as the three IDs below.

**Two choices that make it safe** (D-048, Decision Log, Accepted):

| Choice | Means | Why |
|---|---|---|
| **Public client** | No secret or certificate at all. It proves itself through the **person** who signs in: the script opens the browser, you sign in with MFA, and the token comes back to `http://localhost` on your machine | A laptop script can't keep a secret safe, and there's nothing to leak (D-037) |
| **Delegated** permission (not *application*) | The app acts **as the signed-in user** and can never do more than they can. An *application* permission would let it act as itself, with no user present | Least privilege (§2.4 principle 3). Learn: "the application can never exceed the user's permissions" |

**How it was made:** `infra/entra/app-ingest.sh`, in steps you run one at a time (`create`, `consent`, …). Each step looks first and changes only what's missing, so it's safe to re-run. Entra objects aren't in our Bicep, so the script keeps them rebuildable (§5.2).

### System-assigned vs user-assigned managed identity

|                                                    | System-assigned                    | User-assigned                                              |
| -------------------------------------------------- | ---------------------------------- | ---------------------------------------------------------- |
| How it's made                                      | Switched on *inside* one resource  | Created as its own resource                                |
| Lives                                              | Exactly as long as that resource   | Independently; survives if the app is deleted or recreated |
| Can you grant it roles before the resource exists? | No                                 | Yes                                                        |
| Ours                                               | Foundry project `proj-permits-dev` | `id-func-tools-dev`, `id-func-intake-dev`                  |

- **Function Apps → user-assigned, because of a chicken-and-egg problem.** A Function App needs storage access **the moment it starts**. So the Bicep (1) creates the identity, (2) gives it storage roles, (3) only then creates the app. A system-assigned identity wouldn't exist until the app did, so the app would start without access and fail.
- **Foundry project → system-assigned.** Nothing needs access at creation, the identity belongs to that project alone, and its rights should vanish if the project is deleted.

### The three IDs of one identity

Take `id-func-tools-dev`:

| ID                                 | Value                                                       | Who uses it, and for what                                                                |
| ---------------------------------- | ----------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| **Resource ID**                    | `/subscriptions/…/userAssignedIdentities/id-func-tools-dev` | Bicep, to **attach** the identity to the Function App                                    |
| **Client ID**                      | `a2231183-…`                                                | Our code, to say **"use this badge"** when asking for a token (an app can carry several) |
| **Object ID** (= **principal ID**) | `403d5778-…`                                                | Role assignments: **"this one may read the index"**                                      |

- Why two directory IDs: the client ID comes from the blueprint (app registration side), the object ID from the instance in this tenant. A managed identity has both, made for you.
- **The "mismatch" we saw:** `az role assignment list` shows a software identity by its client ID; Bicep assigned roles using its object ID. Same identity, two numbers.
- Putting a client ID where an object ID belongs is the most common identity mistake in code.

---

## 4. Why we switched keys off

A **key** is a long password for a service. Anyone holding it gets in.

| Problem with keys                                                    | With identities and roles                                      |
| -------------------------------------------------------------------- | -------------------------------------------------------------- |
| Can leak (pasted in code, a notebook, a chat)                        | Nothing to leak: managed identities have no secret you can see |
| Must be rotated by hand                                              | Azure rotates managed-identity credentials itself              |
| Anonymous: you know the service was used, not **by whom**            | Every call carries a named identity; logs show who             |
| All-or-nothing: the Search admin key can read *and* delete           | A role can be "read documents only"                            |
| Revoking one user means rotating the key, which breaks everyone else | Remove one role assignment                                     |

- We set `disableLocalAuth: true` on Foundry, Document Intelligence, Content Safety and Search, turned storage keys off, and made SQL Entra-only (D-037).
- **Proof:** Azure now *refuses to hand out* the keys.
- Our code signs in with `DefaultAzureCredential`: it uses your `az login` on the laptop and the managed identity in Azure.
- **The cost:** every permission must be granted explicitly, even to the admin.

---

## 5. Azure RBAC: who may do what on which Azure resource

**A role assignment = WHO + WHAT + WHERE.**

| Part | Called | Example |
|---|---|---|
| WHO | Security principal: a user, group or software identity | `id-func-tools-dev` |
| WHAT | Role: a named bundle of permissions | Search Index Data Reader |
| WHERE | Scope: one resource, a resource group, or a subscription | Our search service |

- Permissions **add up**. Give a role at the resource-group scope and it applies to everything inside.

### Managing vs using (control plane vs data plane)
- **Control plane** = managing the resource: create it, resize it, delete it.
- **Data plane** = using what's inside it: search the index, call the model, read a secret.
- They are **separate permissions**. You are **Owner** of the subscription, so you can create and delete the search service, but Owner **can't** read documents in its index. That's why Bicep gives even you data roles (Search Index Data Contributor, Foundry User, …).
- Analogy: the facilities manager can move a filing cabinet; that doesn't mean they may read the files.

---

## 6. Four separate permission systems

Power in one gives nothing in another.

| System                         | Controls                                           | Examples in our project                                                     |
| ------------------------------ | -------------------------------------------------- | --------------------------------------------------------------------------- |
| **Entra directory roles**      | Managing the tenant itself (users, groups)         | Admin = Global Administrator                                                |
| **Azure RBAC**                 | Azure resources                                    | The 20 role assignments in `main.bicep`                                     |
| **Each app's own permissions** | Inside SharePoint, SQL, Dataverse, Microsoft Graph | SharePoint folder permissions, SQL database roles, Dataverse security roles |
| **Our own code checks**        | Business rules                                     | Tools check the officer's department **and** role groups on every call      |

> [!warning] Officers get no Azure roles at all
> Officers never touch Azure resources directly. Their access comes from SharePoint permissions, Dataverse roles, and our tools checking their groups. Only **you** (admin) and the **platform group** get Azure roles. The rest of the Azure roles belong to software.

---

## 7. Our identities and what each may do

```mermaid
flowchart LR
  A["Agent uc1-agent<br/>(runs as its own agent identity)"] -->|"call models"| F["chat-small / chat-large"]
  A -->|"write the run and ledger lines"| Q
  A -->|"call a tool (HTTP)"| T["func-tools<br/>(runs as id-func-tools-dev)"]
  T -->|read| S["AI Search"]
  T -->|use| D["Document Intelligence"]
  T -->|use| C["Content Safety"]
  T -->|"read views"| Q["Azure SQL"]
  P["Applicant portal"] --> I["func-intake<br/>(runs as id-func-intake-dev)"]
  I -->|"insert case"| Q
```

**Two Function Apps, many tools.** A Function App is a container for many small functions:
- **`func-tools`** hosts all the tools: 9 for the agents (`get_case_context`, `search_rules`, `get_applicant_history`, `buffer_check`, `check_completeness`, `find_precedents`, `list_case_documents`, `extract_document`, `generate_pack`) and 3 for the copilot (`get_case_summary`, `get_finding_evidence`, `submit_review`). They all share the app's **one** identity, so that identity's roles are what *all* those tools need together.
- **`func-intake`** hosts the submission API (`submit_application`): a pack arrives, a case is created.
- Loading rules *into* the search index is a one-off script **you** run, not a Function.

**Why tools live in a Function App at all**
- The LLM can't touch a database. It can only **ask** for a tool; the tool is real code that does the work safely: the in-force date filter (D-012), safe SQL, the officer check, the audit log.
- As web APIs, the same tools can be called by the Foundry agent, Copilot Studio and Power Automate (brief §2.5, §3.8).
- The tools have their own identity, so the agent never needs rights to Document Intelligence or SQL.

| Identity                                 | May do                                                                                                                                                                                                                                                                                                                                                                            | May NOT do (on purpose)                                                                                                             |
| ---------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| **`id-func-tools-dev`** (tools app)      | Read the search index; embed query text (*OpenAI User*, D-055); use Document Intelligence and Content Safety; read Key Vault secrets; read the SQL views (`agent_reader`, `copilot_reader`); SharePoint: read `Applications` and `Templates`, write `Drafts` (one library at a time). Plus 2 storage roles on its own storage account, which are just plumbing so the app can run | Change the index; write runs or ledger lines; manage any resource                                                                   |
| **`id-func-intake-dev`** (intake app)    | The same 2 storage roles, on its own storage account; insert new submissions in SQL (`intake_api`); write case files into the `Applications` library only (D-064)                                                                                                                                                                                                                 | Read rules; call any AI service                                                                                                     |
| **Foundry project** (`proj-permits-dev`) | Pull the agent's image from the registry (*AcrPull*); read the search index; send traces. It also still holds *OpenAI User*, from before we knew the agent has its own identity                                                                                                                                                                                                   | Reach Document Intelligence, Content Safety, storage, secrets                                                                       |
| **Hosted agent identity** (`uc1-agent`)  | Call the models (*OpenAI User*: call, not redeploy); read and write the case's working tables and add ledger lines (SQL `agent_writer`), including ending stalled runs (`work.close_stalled_runs`, D-138); call the tools (`Tools.Invoke`); send traces                                                                                                                           | Read the search index, documents or SharePoint; change or delete a ledger line. It must go through the tools                        |
| **You (admin)**                          | Owner of the subscription; data roles on Foundry, Document Intelligence, Content Safety, Key Vault; **read-only** on Search (D-051); SQL admin                                                                                                                                                                                                                                    | Change the search indexes (write roles removed 2026-12-07, D-045). Otherwise unrestricted, which is why you're never a demo persona |
| **`grp-role-platform`** (`platform.ops`) | See every resource's settings, metrics and logs                                                                                                                                                                                                                                                                                                                                   | Read any index, secret, file or case                                                                                                |

**An agent run, step by step**
1. The compliance agent needs rules → asks for the `search_rules` tool.
2. `func-tools` queries AI Search **as `id-func-tools-dev`**, with the date filter.
3. The clauses come back to the agent.
4. The agent calls `chat-large` **as the project** to reason over them.

---

## 8. Inside the apps: the second lock

### Azure SQL: two locks
- **Lock 1, getting in:** the firewall allows you, you bring an Entra token (there are no passwords), *and* a database user exists for you.
- **Lock 2, inside:** the database roles from `schema.sql` decide which tables and views you can use.

| Who | Lock 1 | Allowed inside | Denied inside |
|---|---|---|---|
| `id-func-tools-dev` (`agent_reader`) | ✅ | `SELECT` on the registry views (e.g. `registry.v_applicant_history`), which leave out email, national ID and phone altogether | The `registry.applicants` table directly; any `INSERT` |
| `id-func-intake-dev` (`intake_api`) | ✅ | `INSERT` new submissions and audit lines | Reading the registry; changing audit lines |
| Agent runtime (`agent_writer`) | ✅ | Write working tables; **add** audit lines | `UPDATE`/`DELETE` audit lines, so the log is append-only |
| `platform.ops` (`auditor`) | ✅ | Read the audit tables | Case and registry data |
| `intake.air` (an officer) | ❌ no database user, so "login failed" | — | Officers see data only through the copilot and tools |

- The locks are independent. An Azure role like "SQL Server Contributor" can change the server's firewall but can't read one row.
- Status: the four database users and roles are live (2026-12-03, `infra/sql/identities.sql`). Why we wrote our own roles: §10.4.

### SharePoint: breaking inheritance
- Permissions **flow down**: site → library → folder → file. By default each level copies its parent's list.
- All officers are site members, so by default everyone could open both department folders.
- **Breaking inheritance** on `Applications/air_industrial` means: "stop copying the parent's list; this folder keeps its own." We then removed the general members and added only `grp-dept-air`.
- New files inside that folder inherit from the folder, so they're protected automatically.
- **The cost:** each broken level is another list to maintain, so do it at folder level, not per file.
- Verified: `reviewer.gw` can't open `air_industrial`.
- Policy owners get **Contribute** on Rules (add and edit documents), not Edit (which can also change library settings).

### Programs reaching SharePoint: four checks
- Programs reach M365 data through **Microsoft Graph**. `Sites.ReadWrite.All` = every site the user can reach (far too much: our admin can reach all). `Sites.Selected` = **no site** until one is granted.
- Think of the build-script app as a contractor badge. All four checks must pass:

| # | Check | Plain words | Ours |
|---|---|---|---|
| 1 | The app exists | The badge is printed, with no password | `app-permits-ingest-dev` ✅ |
| 2 | **Consent** | Someone signs off on *what kind* of access it may ask for | `Sites.Selected` ✅ |
| 3 | **Site grant** | Someone names *which* door, and how much | `write` on `Permits` only ✅ (proved: `Permits` 200, root site 403) |
| 4 | The person using it | Delegated: never more than the signed-in user | You, signing in in the browser (once; then cached) |

- **Why check 3 needs a detour:** only someone holding `Sites.FullControl.All`, who is a SharePoint admin *and* a member of the site, may make a site grant (Learn, "Create permission"). So the app holds FullControl for a few minutes, makes the grant, and gives FullControl back.
- The two Function Apps use a narrower version with their managed identities (application mode, no person signed in): `Lists.SelectedOperations.Selected`, granted **one library** at a time. Intake: write on `Applications` (D-064). Tools: read `Applications` and `Templates`, write `Drafts` (D-058, D-105).

**Where each check lives, and what sets it:** the site is never named in Entra. It's named on the site itself.

| #   | Layer                                          | Stored in                             | Says                                                                 | Set by                                                                             |
| --- | ---------------------------------------------- | ------------------------------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| 1   | **Ask**: app registration                      | Entra                                 | "this app may ask for `Sites.Selected`" (a request on paper)         | `infra/entra/app-ingest.sh create`                                                 |
| 2   | **Approve**: service principal + consent grant | Entra                                 | "this tenant approves `Sites.Selected` for this app" (still no site) | `app-ingest.sh create` (makes the service principal) + `consent`                   |
| 3   | **Name**: site permission                      | **SharePoint**, on the `Permits` site | "`app-permits-ingest-dev` may `write` here"                          | `src/sharepoint/grant_site.py`, run between `fullcontrol-on` and `fullcontrol-off` |
| 4   | **Person**                                     | SharePoint site membership            | the signed-in user can reach `Permits` (admin is an owner)           | already in place                                                                   |

- Order we ran: `create` → `consent` → `fullcontrol-on` → `grant_site.py` → `fullcontrol-off`.
- In the badge picture: the form asks for "some rooms" (1); reception approves the form, and the badge opens no door yet (2); the `Permits` room adds the contractor to **its own door list** (3); and the contractor only goes where the person escorting them may go (4).

> [!warning] The service principal doesn't name the site
> An easy wrong model: "the app registration says *sites*, the service principal says *which site*". In fact both Entra objects only say `Sites.Selected`. Which site is decided in SharePoint (Graph `POST /sites/{id}/permissions`), and that's why the grant needs FullControl for a few minutes.

**How the scripts know it's `Permits`:** the word "Permits" isn't in `grant_site.py`. It's typed once in the shell script, saved to a small settings file, and every Python script reads it from there.

```text
app-ingest.sh create ── write_outputs() ──► infra/entra/outputs-entra.json
                                              "clientId": "b15c06b2-…"   (looked up from Entra)
                                              "siteHost": "personalproject447.sharepoint.com"
                                              "sitePath": "/sites/Permits"   (typed in the script)
grant_site.py   cfg = config()          ◄── reads the file
                site = g.site_id()      ──► GET /sites/personalproject447.sharepoint.com:/sites/Permits
                                         ◄── the site's ID: "<host>,<siteGuid>,<webGuid>"
                POST /sites/{site}/permissions   body: roles ["write"], application id = clientId
```

| Part of the grant call          | Answers                 | Value                                     |
| ------------------------------- | ----------------------- | ----------------------------------------- |
| URL `/sites/{site}/permissions` | Which site's door list? | the `Permits` site's ID, from `site_id()` |
| Body `roles`                    | How much?               | `write`                                   |
| Body `application.id`           | Who gets in?            | the client ID of `app-permits-ingest-dev` |

- **The URL names what you change; the body says what to add.** That's the usual REST pattern: `/sites/X/permissions` = "site X's permission list".
- **Graph wants an ID, not a name.** `site_id()` (in `graph_client.py`) turns the readable address into the ID the other calls need.
- **How the shell writes the file:** `write_outputs` (end of the `create` step) runs `cat > "$OUT" <<EOF … EOF`. That's a *heredoc*: the lines between the markers become the file's content, and `$APP_NAME` and `$aid` are filled in by the shell first. `>` overwrites the file each time, so re-running `create` writes the same file again. `$OUT` is `outputs-entra.json` next to the script (`$(dirname "$0")`).
- **Which values are looked up and which are typed:** only `clientId` is looked up (Entra assigns it when the app is created). The app name, tenant, site host and site path are fixed text in the script.
- **Why a file in between:** shell (for Entra, via `az`) and Python (for Graph) are different programs. A JSON file is the simplest hand-over, and with one place to change, `grant_site.py`, `upload.py` and `rules_ingest.py` all agree on the site. It holds IDs only, no secret, so it's committed (a client ID identifies an app; it isn't a password).

> [!warning] Three lessons from making the grant and testing it
> - **Security defaults block device-code sign-in.** Security defaults are the free, on-or-off baseline protection of a tenant (MFA for admins, legacy sign-in blocked, …). Since July 2026 they also block **device code** sign-in, because attackers use it for phishing. Our first attempt failed with `AADSTS530035`, so the scripts sign in through the **browser** instead (D-050). Lesson: check the tenant's own sign-in rules, not just the API's documentation.
> - **A token keeps what it was issued with.** Removing `Sites.FullControl.All` from consent stops *new* tokens getting it, but a token issued earlier still carries it until it expires (about an hour). Our first test reached the root site for exactly this reason. The fix: our helper asks for a fresh token at the start of every run, and the retest showed `Permits` 200, root site 403.
> - **A new user must set up MFA before anything else.** Under security defaults every user registers MFA at first sign-in. If Entra also judges the sign-in unsafe, it refuses even the registration page, with the same `AADSTS530035`. `reviewer.gw` hit this after a few quick tries at different apps; the admin cleared it in **Entra admin centre → Identity Protection → Risky users**. Lesson: before testing as a persona, sign in once at `aka.ms/mysecurityinfo` and set up MFA. Same error code, different cause: always read the sign-in log (Entra → Sign-in logs, or search by the correlation ID on the error page).
> - **A VPN can trigger it too.** `platform.ops`' first CLI sign-in (2026-12-10) was blocked with `AADSTS530035` from a VPN exit IP; with the VPN off it worked. Third cause, same code. A VPN also changes your public IP, so the SQL firewall rule needs `make sql-allow-my-ip` again.

### Passing the officer's identity to a tool: on-behalf-of (built 2026-12-15, D-122)
- When an officer asks the copilot "show case P2-014", the tool must check **that officer's** department, not the tool's own rights.
- **On-behalf-of (OBO):** the officer signs in to the copilot's connector. The connector swaps that sign-in for a token for the tools API, on the officer's behalf, so every call carries **the officer's** token, not the admin's.
- The tool reads two things from that token: the role `Review.Act` (may act on reviews) and a department role (`Dept.AirIndustrial` or `Dept.Groundwater`), all given through groups (D-123). If `reviewer.gw` asks for a PT-1 case, the tool sees a Groundwater officer and refuses (TS-005).
- The tool then reaches SQL with **its own** managed identity. There is no second hop, so the Function holds no secret.
- Two app registrations make it work (§3): the tools API and the connector. The connector's one client secret is the only secret in the system (an exception to D-037, expires about 2027-01-13, R-21).

---

## 9. How we designed access (the method)

1. **Brief → personas.** Who exists, what each may and may not do, in business words (brief §3.3, 07 §4).
2. **Architecture → components.** Which part touches which data.
3. **Identities.** People (users and groups) **and software**: one identity per component that needs its own rights. Most Azure role assignments are for software.
4. **Map to the right permission system.** Azure RBAC only covers Azure resources; SharePoint, SQL, Dataverse and our tools have their own.
5. **Implement.** Bicep for Azure roles; scripts or by hand for SharePoint, SQL, Dataverse.
6. **Test, including "should fail" cases** (`reviewer.gw` denied), and record the results ([[07 Identity and Access Record]]).

> [!example] One persona end to end
> The brief says the platform owner "operates monitoring, access and cost", and says nothing about reading cases. So `grp-role-platform` gets Reader, Monitoring Reader and Log Analytics Reader on the resource group, and no data roles.

---

## 10. How we chose each role

> The full list of who has what today is in [[02b Access Reference]]. This section is the *why*.

**The method, for any role in any system**
1. Start from the **verb** in the brief: *read* rules, *operate* monitoring, *publish* rules.
2. Is it **managing** the resource or **using** what's inside it (§5)? Those are different roles.
3. Pick the **smallest built-in role** that covers the verb. Write your own role only if none fits.
4. Give it at the **narrowest scope**: one resource, not the whole resource group.
5. If it's needed only for a while, make it **temporary**.

Each "ladder" below lists the real options, roughly from least to most power. **Bold** = our pick.

> [!warning] A bigger-sounding name isn't more access
> **Contributor** and **Cognitive Services Contributor** can change or delete a resource, but they have **no data permissions**: they can't call the model, query the index or run an extraction. **Cognitive Services User** sounds smaller, yet it's the one that can call the API. Checked with `az role definition list`.

### 10.1 The tenant (Entra directory roles)
- Options: no role · a narrow admin role (User Administrator, Groups Administrator, SharePoint Administrator) · **Global Administrator**.
- **Admin → Global Administrator.** One person sets up the whole trial tenant: users, groups, licences, SharePoint, Power Platform. In a real organisation these would be split across narrower admin roles.
- **The 10 test users → no role.** Their access comes from groups and each app's own permissions, never from running the tenant.

### 10.2 Software identities on Azure

**Hosted agent identity → models** (the agent's own identity)
- Options: **Cognitive Services OpenAI User** (call models) · OpenAI Contributor (also deploy and fine-tune) · Foundry User (also build agents and run evaluations, across all AI services in the account) · Foundry Owner (also manage projects and grant access).
- Why: at run time the agents only *call* `chat-small` and `chat-large`. Nothing they do should change which models exist.

**Tools app → rules index (AI Search)**
- Options: **Search Index Data Reader** (query documents) · Search Index Data Contributor (also add, change, delete documents) · Search Service Contributor (manage the service and index definitions, but no documents).
- Why: whoever can write the index decides what the agent treats as regulation (BR-1.7). The tools only read.

**Tools app → Document Intelligence and Content Safety**
- Options: **Cognitive Services User** (call the API) · Cognitive Services Contributor (manage the resource; can't call it, see the warning above).
- Why: the tools send documents and text to these services; they never change the services.

**Tools app → Key Vault**
- Options: **Key Vault Secrets User** (read secrets) · Key Vault Secrets Officer (also create and delete them; the admin has this) · Key Vault Administrator (also keys and certificates).
- Why: an app only needs to read a secret. Only the builder manages them. None are stored yet.

**Each Function App → its own storage account**
- Options: Storage Blob Data Reader · Storage Blob Data Contributor · **Storage Blob Data Owner**, plus **Storage Table Data Contributor**.
- Why: least privilege has a floor. Microsoft's minimum for a Functions host without keys is Blob Data Owner (host state, code package) and Table Data Contributor (host events). We can't shrink the role, so we shrink the **blast radius**: one storage account per app, no case data in it, and no Queue role, because we have no queue triggers (D-043, Decision Log, Accepted).

### 10.3 People on Azure

**Admin**
- Owner of the subscription came with it. Owner manages resources but has **no data permissions** (§5), so the admin also gets a data role per service: Foundry User (build and evaluate agents), Cognitive Services User (test extraction from the laptop), Key Vault Secrets Officer and Entra SQL administrator.
- Search: building the indexes needed write access, given **temporarily** through a Bicep parameter (D-045, Decision Log, Accepted): **Search Index Data Contributor** to load documents, and **Search Service Contributor** to create index definitions. Both were **removed on 2026-12-07** (data-load handoff, Part F), so no person can change what the agent reads as regulation.
- What stays: **Search Index Data Reader**, read-only, for running the tools locally and re-running evaluations (D-051, Decision Log, Accepted). It can query the rules, never change them.

> [!warning] Owner *can* manage index definitions (we had it wrong)
> We assumed Owner couldn't create indexes, so D-045 added Search Service Contributor. Testing after the removal showed otherwise: an index *definition* is a management permission (`Microsoft.Search/searchServices/*`), and Owner holds `*`, every management permission. Search Service Contributor added nothing for an Owner. What Owner really lacks is **data**: loading or reading documents (`dataActions`). So the protection that matters still holds: after Part F, uploading a document as the admin returns **403**. Owner can still change or delete an index *definition*, just as it can delete the whole search service. Lesson: read the role's actual permissions (`az role definition list --name "<role>"`) rather than trusting a summary.

**How the removal went (Part F)**, and why in that order:

| Step | What | Why |
|---|---|---|
| 1 | Add the reader role first (Bicep, deploy `core-20261207-1245`) | No gap: read access exists before write access goes |
| 2 | `indexBuilderAccess = false` in `main.bicepparam` | Future deploys won't re-create the write roles |
| 3 | `az role assignment delete` for the two write roles (approved) | Bicep's incremental mode never deletes; a parameter switch alone leaves them live |
| 4 | Check: query **200**, document write **403** | Proves read stays and write is gone |

- To rebuild the indexes later: set `indexBuilderAccess = true`, deploy, build, then repeat steps 2–4 (until Q-15 gives re-indexing a service identity).

**Platform owner (`grp-role-platform`)**: the brief says this role "operates monitoring, access control and cost" (§3.3)
- Options: **Reader** (see every resource's settings, and cost) · **Monitoring Reader** (metrics and alerts) · **Log Analytics Reader** (search logs) · Monitoring Contributor (also change alerts and log settings) · Contributor (change or delete resources) · User Access Administrator (grant roles) · Owner (all of it).
- Why: the three read roles cover watching the system run. Contributor could delete the database, and User Access Administrator could give itself access to the data.
- "Access control" in the brief could justify more. We decided against it: Reader already lets them *review* every role assignment, and changes go through Bicep, made by the builder, so each one is reviewed and recorded. Whoever monitors doesn't also hold the keys (D-049, Decision Log, Accepted).

### 10.4 Inside the apps

**SharePoint** (D-033, Decision Log, Accepted)
- Options: **Read** · **Contribute** (add, edit, delete documents) · **Edit** (also create and delete libraries and change their settings) · Full Control (also change permissions).
- Picks: everyone **Reads** `Rules` and `Templates`; `grp-role-policy` gets **Contribute** on them (publishes rules, doesn't administer libraries); each department group gets **Edit** on its own `Applications` folder only.

**Azure SQL**
- Options: built-in **db_datareader** (read every table) · **db_datawriter** (write every table) · **db_owner** (everything, including seeing masked columns unmasked) · **our own roles**, each granted only the views or schema it needs (`docs/schema.sql`).
- Why our own: the built-in roles are all tables or nothing. `db_datareader` would let the tools read `registry.applicants` directly instead of the masked view. `db_datawriter` would let the agent edit audit lines, which must be append-only.
- Ours: `agent_reader` (views and config) · `agent_writer` (working tables, add audit lines) · `intake_api` (insert submissions) · `auditor` (audit schema only). Nobody gets UNMASK.

---

## 11. Open points to tighten

| Item | Why it matters | Status |
|---|---|---|
| Foundry project can read the search index directly | It bypasses the in-force date filter we put in `search_rules` (D-012). Remove unless we use Foundry's built-in search | Still open. Smaller than it looked: the agent runs as its own identity, which has **no** search role, so the agent can't skip the filter; only the project's identity can read the index |
| ~~Your two Search roles (write documents, create indexes)~~ | Whoever can write the rules controls what the agent believes | Done: removed 2026-12-07 (D-045); read-only kept (D-051). Document write → 403 verified (§10.3) |
| ~~Platform owner can't change access, though the brief says it "operates … access control" (§3.3)~~ | An assessor may ask why it's read-only | Done: read-only by decision (D-049, 2026-12-04) |
| ~~Both Function Apps share one storage account~~ | Each could overwrite the other's code | Done: one account each (D-043, 2026-12-03) |
| ~~Queue storage role on both apps~~ | Not used | Done: removed (2026-12-03) |
| ~~Tracing role added by the portal~~ | Setup differed from Bicep (drift) | Done: now in Bicep (2026-12-03) |

---

## 12. Common confusions

- **"Authorisation = can a signed-in user use the service?"** Close, but it's finer: which *actions* on which *things* (read vs write).
- **"The service principal is where we name the `Permits` site."** No: both Entra objects only say `Sites.Selected`. The site is named on the site's own permission list in SharePoint (§8, `grant_site.py`).
- **"Is the object ID only for users?"** No: users, groups and software identities each have one.
- **"Is an app registration like a Hugging Face model card?"** Half right. Both describe something, but an app registration is a working definition Entra ID enforces. Think class (registration) → object (service principal).
- **"Two Function Apps = two tools?"** No: two *hosts*. `func-tools` hosts many tools; `func-intake` hosts the submission API.
- **"Does the Function App have the permissions built in?"** No. Its **identity** has them, granted by role assignments in Bicep.
- **"Is a security principal the 'user' of a resource?"** Yes: whoever receives a role. A person, a group, or a software identity. Not "the function", but the Function App's identity.
- **"End users get Azure roles?"** No. Officers get SharePoint, Dataverse and tool-level access only.
- **"I removed a permission; why does it still work?"** Tokens already issued keep their permissions until they expire (about an hour). New tokens follow the new consent (§8).
- **"App registration vs service principal: which one gets the permission?"** The registration *asks*; the service principal is *approved* (consent), and the site grant names the client ID (§3).
- **"Contributor is bigger than Cognitive Services User, so it covers it?"** No. Contributor manages the resource; calling the API is a data permission it doesn't have (§10).
- **"Why not just give the tools `db_datareader`?"** It reads every table, raw ones included. Our role reads only the masked views it needs.
- **"Owner can't touch a search index?"** It can change index *definitions* (management); it can't load or read *documents* (data). That's why removing your data write role is what protects the rules (§10.3).
- **"Least privilege = always the smallest role?"** The smallest that still works. Functions need Blob Data *Owner*, so we limited the scope instead (one storage account per app).

## Related
- [[01 Microsoft Cloud Basics]] · [[02b Access Reference]] (who has what, today) · [[03 Infrastructure and Core Resources]]
- Evidence: [[07 Identity and Access Record]] (every user, group and permission, with status), [[01 Decision Log]] (D-002, D-032, D-033, D-037)
- Revision: [[Project Q&A]] §3, §11
