---
tags: [projects/tm-assessment, learning, interview-prep, identity, security]
aliases: [IAM deep dive, Identity and access explained, RBAC explained]
created: 2026-11-30
updated: 2026-11-30
---

# Identity and Access Deep Dive

> **Who this is for:** someone new to Microsoft's stack who needs to understand, explain and defend every identity and permission decision in this project, at interview depth.
> **How it's built:** every claim is either shown on our own deployment (commands and real output, run on 2026-11-30) or backed by a Microsoft Learn page (listed in §14). Anything not verified is marked as such.
> **Analogy used throughout:** the business park from [[01 Microsoft Stack Concepts Explained]]: the tenant is your lease and reception desk, identities are **badges**, permissions are **key-card rules**, logs are **CCTV**.

Related: [[07 Identity and Access Record]] (the live record of who has what) · [[01 Decision Log]] (D-032, D-033, D-037) · `infra/main.bicep` · [[Project Q&A]] (short revision answers)

**Markers used in this doc**
- **Edge:** a detail most candidates don't know. Use it in interviews.
- **Gotcha:** a mistake people make (several of which we made ourselves).
- **Check it yourself:** a click-path or read-only command so you see it rather than just read it.
- **Q:** a likely interview question. Full answers are in §12.

---

## Contents
0. [The one-page summary](#0-the-one-page-summary)
1. [Foundations: the three questions](#1-foundations-the-three-questions)
2. [Entra ID from zero](#2-entra-id-from-zero)
3. [How a call is actually authorised: tokens, step by step](#3-how-a-call-is-actually-authorised-tokens-step-by-step)
4. [The four separate permission systems](#4-the-four-separate-permission-systems)
5. [Azure RBAC in full detail](#5-azure-rbac-in-full-detail)
6. [Why the keys are off: the full argument](#6-why-the-keys-are-off-the-full-argument)
7. [Our 20 role assignments, one by one](#7-our-20-role-assignments-one-by-one)
8. [The other permission layers in this project](#8-the-other-permission-layers-in-this-project)
9. [Least privilege, and what production would add](#9-least-privilege-and-what-production-would-add)
10. [Gotchas: the ones we hit and the common ones](#10-gotchas-the-ones-we-hit-and-the-common-ones)
11. [Hands-on labs](#11-hands-on-labs)
12. [Interview questions and answers](#12-interview-questions-and-answers)
13. [Glossary](#13-glossary)
14. [Sources](#14-sources)

---

## 0. The one-page summary

If you remember nothing else:

1. **Every person and every program has an identity in Entra ID** (Microsoft's directory, formerly "Azure Active Directory"). People get **user accounts**; programs get **service principals**, and the easiest kind of service principal is a **managed identity**: a badge Azure issues to a resource, whose secret no human ever sees.
2. **Proving who you are (authentication) is separate from what you may do (authorisation).** Entra ID does the first: it hands out a short-lived signed **token**. Each service does the second: it reads the token and checks its own permission rules.
3. **Azure's main permission rule is a role assignment = WHO + WHAT + WHERE**: a security principal, a role definition, a scope. Permissions add up; there is no "deny" you can write yourself.
4. **Managing a resource (control plane) and using what's inside it (data plane) are different permissions.** Being **Owner** lets you create and delete a search service, but not read the documents in its index. That's why we gave even the admin explicit data roles.
5. **There are four separate permission systems,** and power in one gives nothing in another: Entra directory roles (e.g. Global Administrator), Azure RBAC (e.g. Owner), app permissions (Microsoft Graph, SharePoint, Dataverse, SQL roles), and our own checks in code.
6. **We turned keys off everywhere** (`disableLocalAuth`, `allowSharedKeyAccess: false`, SQL Entra-only). A key is a shared password with no name on it: it can't be traced to a person, can't be limited to "read only", never expires and leaks easily. With keys off, the *only* way in is a named identity with a role, so least privilege and audit are guaranteed by the platform, not by discipline. On our deployment, Azure even **refuses to hand out the key** (§6.4).
7. **Each service identity gets the smallest role that does its job,** on the smallest scope: the tools identity can *read* the search index but not change it, and can't call the language models at all. The intake identity can't read the search index. The monitoring group can see dashboards but no data.

---

## 1. Foundations: the three questions

Every access system, physical or digital, answers three questions:

| Question | Name | Business-park analogy | In Microsoft's stack |
|---|---|---|---|
| **Who are you?** | **Authentication** ("AuthN") | Reception checks your face against your badge photo | Entra ID signs you in (password + MFA for people; a certificate managed by Azure for managed identities) and issues a **token** |
| **What may you do?** | **Authorisation** ("AuthZ") | The door reader checks whether your badge is on that door's list | Each service checks its rules: Azure RBAC role assignments, SQL database roles, SharePoint permissions… |
| **Can we prove it afterwards?** | **Audit** (accounting) | CCTV and the door log | Entra sign-in logs, Azure Activity Log, service diagnostic logs → Log Analytics; our own `audit.agent_steps` ledger (D-015) |

Words you'll hear constantly:

| Term | Plain meaning |
|---|---|
| **Identity** | A record that says "this is X", with a way for X to prove it |
| **Security principal** ("principal") | Anything that can be given permissions: a user, a group, a service principal, a managed identity |
| **Credential** | The proof: password, certificate, client secret, key |
| **Token** | A short-lived signed note from Entra ID saying "the bearer is X, valid for service Y, until time Z" |
| **Permission** | One allowed operation, e.g. "read documents in an index" |
| **Role** | A named bundle of permissions, e.g. "Search Index Data Reader" |
| **Scope** | Where a permission applies: one resource, a resource group, a subscription |
| **Least privilege** | Give each principal the smallest permissions, on the smallest scope, for the shortest time |
| **Defence in depth** | Several independent locks, so one mistake isn't enough to cause a breach |

> **Edge:** "Authentication says who; authorisation says what." A **401 Unauthorized** HTTP error means authentication failed (no token, or a bad or expired one). A **403 Forbidden** means you were recognised but aren't allowed. When debugging Azure access, the code tells you which half to look at (§3.4).

---

## 2. Entra ID from zero

### 2.1 What Entra ID is (and isn't)

- **Microsoft Entra ID** is Microsoft's cloud identity service: the directory of users, groups and applications, plus the service that signs them in and issues tokens. It was called **Azure Active Directory (Azure AD)** until 2023. Older docs, SDKs and people still use the old name.
- It sits underneath **everything** Microsoft sells in the cloud. When you sign in to Teams, SharePoint, the Azure portal, Power Apps or Copilot Studio, it's Entra ID checking you. That's why one tenant gives one badge that works everywhere (D-002).

> **Edge:** Entra ID is **not** "Active Directory in the cloud". Classic **Active Directory Domain Services** (on-premises Windows Server AD) uses Kerberos, LDAP, domain controllers and organisational units. Entra ID uses web protocols (OAuth 2.0, OpenID Connect, SAML) and has no OUs or group policy. Companies often sync the two with Entra Connect. Saying "they're different products with different protocols" shows real understanding.

### 2.2 Tenant

- A **tenant** is one organisation's instance of Entra ID: its own users, groups, apps and settings, isolated from every other tenant.
- Ours: `PersonalProject447.onmicrosoft.com`, tenant ID `df4bcef0-…` (a GUID; the domain name is just a friendly alias).
- **One tenant can own many Azure subscriptions; each subscription trusts exactly one tenant.** Our "Azure subscription 1" trusts our tenant, which is why your tenant badge works in the Azure portal.

*Analogy:* the tenant is your organisation's lease plus its reception desk. The subscription is your account with the equipment-hire department, and the hire department only accepts badges from your reception.

### 2.3 Users

- A **user** is a person's identity. Key fields:
  - **UPN** (user principal name): the sign-in name, like an email address, e.g. `intake.air@PersonalProject447.onmicrosoft.com`
  - **Object ID**: the user's permanent GUID. Permissions are attached to the object ID, not the name, so renaming a user doesn't break anything.
- **Member vs guest:** members belong to the tenant. Guests (Entra B2B) are people from other tenants invited in, which is how an organiser might give you access (Q-01).
- Our 11 users are listed in [[07 Identity and Access Record]] §2: the admin plus 10 fictional personas (D-032).

### 2.4 Groups

- A **group** is a set of principals you can give permissions to once, instead of one by one.
- **Security group:** used for permissions. All 8 of ours are security groups (`grp-dept-*`, `grp-role-*`).
- **Microsoft 365 group:** comes with a shared mailbox, calendar, SharePoint site and Team. It's used for collaboration, not mainly for permissions.
- **Assigned vs dynamic membership:** ours are *assigned* (added by hand). *Dynamic* groups fill themselves from a rule (e.g. `department -eq "Groundwater"`) and need Entra ID P1 (included in M365 Business Premium).
- **"Microsoft Entra roles can be assigned to the group": No** on ours. A *role-assignable group* can hold admin roles like Global Administrator. Those groups are locked down (only privileged admins can change their membership) because adding someone to one makes them an admin. Ours don't need that, so we left it off.

> **Edge:** "Why give permissions to groups and not users?" Three reasons. When someone joins or leaves, you change one membership, not twenty permissions. Access reviews become "who's in this group?". And the token can carry the user's group memberships (the `groups` claim, §3.1), so an app can make decisions without calling the directory. Our tools will check department **and** role groups on every call (07 §5.9).

### 2.5 Identities for software: the confusing trio

Programs need identities too. Entra ID has three related things, and mixing them up is the most common beginner confusion:

| Thing | What it is | Analogy | In our project |
|---|---|---|---|
| **App registration** (the *application object*) | The **definition** of an application: its name, which permissions it asks for, its redirect URLs, its credentials. Lives in the tenant where the app was created | A job description filed at head office | None yet. Later possibly for the intake API, or for Copilot Studio's connection to our tools (OBO, §8.5) |
| **Service principal** (shown in the portal as an *Enterprise application*) | The **instance** of an application in one tenant: the thing that actually gets permissions and signs in | The actual staff badge issued to someone hired for that job, in this building | Created automatically for every app registration and every managed identity |
| **Managed identity** | A **service principal whose credential Azure creates, stores and rotates for you**, tied to an Azure resource | A badge issued to a machine, kept inside the machine; nobody ever holds it | `id-func-tools-dev`, `id-func-intake-dev`, the Foundry account's and project's system identities |

- One app registration can have **many** service principals: a multi-tenant app (e.g. a SaaS product) has one definition in its publisher's tenant and one service principal in each customer tenant that uses it.
- With an ordinary app registration, **you** must manage a credential (a client secret or certificate). That's a secret that can leak and that expires. With a managed identity there is **no secret for you to handle at all**. This is why D-037 uses managed identities for every Azure-to-Azure call.

> **Edge:** "How do you rotate a managed identity's secret?" **You don't, and you can't.** Azure manages the underlying certificate and rotates it itself. Your code never sees it; it just asks the platform's local identity endpoint for a token (§3.2). That's the whole point. If an interviewer asks this, they're checking whether you know managed identities are secret-less from your side.

### 2.6 The ID zoo: which ID is which

Every identity has several IDs. Our deployment shows why this matters:

| ID | Also called | What it identifies | Example from our deploy |
|---|---|---|---|
| **Tenant ID** | Directory ID | The organisation | `df4bcef0-…` |
| **Object ID** | **Principal ID** (in Azure RBAC) | This specific user, group or service principal **inside this tenant**. Role assignments attach to this | Tools identity: `403d5778-…` |
| **Client ID** | **Application (app) ID** | The application that this principal is an instance of. Used by code to say *which* identity it wants | Tools identity: `a2231183-…` |
| **Resource ID** | ARM ID | The Azure **resource** (not the identity): its full path | `/subscriptions/…/resourceGroups/rg-permits-dev/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-func-tools-dev` |

- **What happened to us:** when we listed role assignments, the tools identity appeared as `a2231183-…` (its **client ID**). But the Bicep grants roles to `idTools.properties.principalId` = `403d5778-…` (its **object/principal ID**). Same badge, two numbers. It looked like a mismatch until we matched them by client ID.
- **Which one goes where:**
  - **Role assignments** use the **object (principal) ID**.
  - **Code choosing a user-assigned identity** uses the **client ID** (`AZURE_CLIENT_ID`, `AzureWebJobsStorage__clientId`).
  - **Bicep attaching an identity to a resource** uses the **resource ID** (`userAssignedIdentities: { '<resource ID>': {} }`).

> **Gotcha:** putting a client ID where an object ID is expected gives "PrincipalNotFound" or a role assignment that never takes effect. It's the single most common identity mistake in IaC.

### 2.7 Managed identities: system-assigned vs user-assigned

| | **System-assigned** | **User-assigned** |
|---|---|---|
| Created | Switched on as a property of one resource (`identity: { type: 'SystemAssigned' }`) | Created as its own Azure resource (`Microsoft.ManagedIdentity/userAssignedIdentities`) |
| Lifetime | Tied to the resource: deleted when the resource is deleted | Independent: survives if the resource is deleted or recreated |
| Shared? | No, one resource only | Can be attached to several resources |
| Roles granted in advance? | **No.** It doesn't exist until the resource does | **Yes.** Create the identity, grant its roles, then create the resource |
| Ours | Foundry account `aif-permits-dev-…` and project `proj-permits-dev` | `id-func-tools-dev`, `id-func-intake-dev` (attached to the two Function Apps) |

**Why we chose user-assigned for the Function Apps.** Microsoft's guidance says user-assigned identities "and their role assignments can be configured in advance of the resources that require them". For system-assigned ones, "role assignments can't be created in advance". It also warns "a system-assigned identity may not be created in time". Our Function Apps need storage access **the moment they start**, because the Functions host keeps its state in storage. So the Bicep:
1. creates `id-func-tools-dev`
2. grants it the storage roles (`toolsStorageRoles`)
3. only then creates the Function App (`dependsOn: [toolsStorageRoles]`)

With a system-assigned identity, the app would start with no permissions and fail until the roles caught up.

**Why system-assigned for the Foundry project.** Its identity belongs to that project alone, and its permissions should disappear if the project is deleted. Microsoft lists exactly this ("permissions should be deleted with the resource") as the system-assigned use case.

> **Edge:** "Why not one shared identity for both Function Apps?" Sharing is allowed, but then the tools app would hold the intake app's write rights. Separate identities keep a bug or compromise in one app from reaching the other's permissions (§2.4 principle 3 of the brief; D-036).

### 2.8 Entra directory roles

- **Directory roles** (also called Entra roles) give power over **the directory itself**: creating users, resetting passwords, managing groups, consenting to app permissions.
- Examples: **Global Administrator** (everything in Entra and M365 admin), User Administrator, Application Administrator, Security Reader.
- You are **Global Administrator** (checked 2026-11-30 via Microsoft Graph `me/memberOf`). The 10 personas have **no** directory roles (07 §5.1).
- These are **not** Azure RBAC roles. See §4.

---

## 3. How a call is actually authorised: tokens, step by step

### 3.1 The protocol in five sentences

1. Entra ID uses **OAuth 2.0** (for authorisation) and **OpenID Connect** (sign-in built on top of OAuth).
2. A program that wants to call a service asks Entra ID for an **access token** for that service. The service is named by its **audience** (e.g. `https://search.azure.com`).
3. Entra ID checks the caller's credential and returns a **JWT** (JSON Web Token): base64-encoded JSON, digitally signed by Entra ID.
4. The caller sends it in an HTTP header: `Authorization: Bearer <token>`. "Bearer" means whoever holds it can use it, which is why tokens are short-lived and must never be logged.
5. The service verifies the signature, checks that the token is meant for *it* (audience) and from the right tenant, reads **who** the caller is, then checks its own permission rules.

**What's inside a token (our real one, 2026-11-30).** We decoded your token for Cognitive Services. Values not shown are personal; we printed only the claim names and safe values:

| Claim | Meaning | Our value |
|---|---|---|
| `aud` | Audience: which service this token is for | `https://cognitiveservices.azure.com` |
| `iss` | Issuer: which tenant's Entra ID signed it | `https://sts.windows.net/df4bcef0-…/` |
| `tid` | Tenant ID | (our tenant) |
| `oid` | **Object ID of the caller**. This is what RBAC looks up | (yours) |
| `upn`, `name` | Human-readable identity (users only) | (yours) |
| `groups` | Object IDs of groups you belong to | present |
| `wids` | Template IDs of your **directory roles** (e.g. Global Administrator) | present |
| `scp` | Delegated scopes ("user_impersonation"), present when a user signs in through an app | present |
| `roles` | App roles (present for application/managed-identity tokens with app roles) | absent |
| `iat`, `nbf`, `exp` | Issued at, not before, expires | lifetime **74 minutes** |

> **Edge:** access-token lifetime in Entra ID is randomised, typically between 60 and 90 minutes (ours: 74), so that millions of clients don't all refresh at the same moment. Tokens can't be "revoked" mid-life in most services. That's why short lifetimes matter, and why, after you remove a role, a caller holding an old token may keep working briefly.

### 3.2 The whole journey: the tools Function App queries AI Search

```
 func-tools (Python)                Entra ID                     AI Search (srch-permits-dev-…)
 ────────────────────               ────────                     ──────────────────────────────
 1. DefaultAzureCredential sees
    AZURE_CLIENT_ID=a2231183-… and
    asks the platform's local
    identity endpoint for a token
    for "https://search.azure.com"
            │
            ▼
 2. Platform proves the identity ──►  3. Issues a JWT:
    to Entra ID with the managed         aud = https://search.azure.com
    identity's certificate (you          oid = 403d5778-… (tools identity)
    never see it)                        tid = our tenant, exp = ~1h
            │  ◄────────────────────────────┘
            ▼
 4. GET /indexes/rules-dev/docs?search=…
    Authorization: Bearer <JWT>  ─────────────────────────────►  5. Verify signature (Entra's public keys),
                                                                    audience, tenant, expiry  → else 401
                                                                 6. Ask Azure RBAC: does oid 403d5778-…
                                                                    have a role at this scope (or above)
                                                                    whose dataActions include
                                                                    ".../indexes/documents/read"?
                                                                    → Search Index Data Reader: yes
                                                                 7. Return results (200), or 403 if no role
```

- **Step 1:** on Azure Functions and App Service, the platform exposes a local identity endpoint (its address is in the `IDENTITY_ENDPOINT` environment variable). On virtual machines it's the Instance Metadata Service at `169.254.169.254`. Either way, it's reachable only from inside the resource, which is why a stolen *code* file doesn't contain anything usable.
- **Step 6** is the moment where everything in §5 and §7 matters.

### 3.3 Audiences used in this project

| Service | Token audience (resource) |
|---|---|
| Azure Resource Manager (portal, `az`, Bicep deployments: the **control plane**) | `https://management.azure.com` |
| Foundry / Azure OpenAI / Document Intelligence / Content Safety | `https://cognitiveservices.azure.com` |
| Azure AI Search | `https://search.azure.com` |
| Azure SQL | `https://database.windows.net` |
| Key Vault | `https://vault.azure.net` |
| Storage | `https://storage.azure.com` |
| Microsoft Graph (users, groups, SharePoint via Graph) | `https://graph.microsoft.com` |

> **Edge:** the audience is what stops a token stolen from one service being replayed against another. A Search token is useless against Key Vault even for the same identity. That's also why the "control plane vs data plane" split (§5.3) is real: they're literally different endpoints with different audiences.

### 3.4 401 vs 403 when debugging

| You see | It means | Look at |
|---|---|---|
| **401** | The service didn't accept *who you are*: no token, expired, wrong audience, wrong tenant, or (with keys off) you sent a key | Credential, audience, tenant, `disableLocalAuth` |
| **403** | You're recognised, but no role grants this action at this scope | Role assignments (§7), scope, propagation delay (§5.8) |

### 3.5 Token caching, and why permission changes can take a while

- **Azure RBAC changes** can take **up to 10 minutes** to take effect (Microsoft troubleshooting page).
- **Managed identities are slower to notice group or role changes:** Microsoft says "it can take several hours", because "the back-end services for managed identities maintain a cache per resource URI for around 24 hours", and "it isn't possible to force a managed identity's token to be refreshed before its expiry".
- **Practical consequence:** after you change a managed identity's roles, a 403 for a while doesn't mean your change is wrong. And never test least privilege by removing a role and expecting an instant 403.

### 3.6 `DefaultAzureCredential`: how our code finds an identity

Our Python code will never contain a password. It uses `DefaultAzureCredential` from the `azure-identity` library, which tries credential sources **in order** until one works (Microsoft Learn, Python):

1. **Environment** (`EnvironmentCredential`): a service principal's secret or certificate in environment variables. *We don't use this.*
2. **Workload identity** (Kubernetes).
3. **Managed identity**: what our Function Apps use in Azure.
4. Shared token cache (Windows only).
5. VS Code's Azure Resources extension sign-in.
6. **Azure CLI** (`az login`): what your laptop uses when you run the same code locally.
7. Azure PowerShell.
8. Azure Developer CLI.
9. Brokered authentication (Windows/WSL).

- **Same code, two places:** on your laptop it signs in as **you** (step 6); in Azure it signs in as **the Function App's identity** (step 3). No code change and no secrets either way.
- **Picking the right user-assigned identity:** a resource can have several user-assigned identities, so the library needs to know which. It uses `managed_identity_client_id`, which "defaults to the value of the environment variable `AZURE_CLIENT_ID`". Our Bicep sets `AZURE_CLIENT_ID` to each app's own identity's **client ID** (`modules/functionApp.bicep`). The Functions host itself uses `AzureWebJobsStorage__clientId` for its storage connection.

> **Gotcha:** if `AZURE_CLIENT_ID` is missing on an app with only user-assigned identities, managed-identity sign-in looks for a system-assigned identity, doesn't find one, and fails. If someone sets `AZURE_TENANT_ID` + `AZURE_CLIENT_SECRET` env vars "just to test", step 1 wins silently and the app runs as that other identity. Know the order.

> **Gotcha:** on your laptop the code runs **as you**, a Global Administrator and Owner with broad data roles. Something that works locally can fail in Azure with 403, because the Function's identity is deliberately weaker. That's least privilege working, not a bug.

---

## 4. The four separate permission systems

This is the section that unlocks everything else. Microsoft's cloud has **several independent permission systems**. Each has its own roles, its own admin screens and its own rules. **Power in one gives you nothing in another** unless someone deliberately links them.

*Analogy:* the business park has separate locksmiths. Reception (Entra roles) can issue and cancel badges. The equipment-hire department (Azure RBAC) controls who may hire, move and use equipment. Each tenant business inside a unit (SharePoint, Dataverse, SQL) keeps its own lock list on its own filing cabinets. And your own staff (our code) can still check "are you in this department?" before handing a file over.

| # | System | Governs | Example roles | Where it's set | In our project |
|---|---|---|---|---|---|
| 1 | **Entra directory roles** | The directory: users, groups, app registrations, consent, tenant settings | Global Administrator, User Administrator, Application Administrator | Entra admin centre → Roles and administrators | You = Global Administrator; personas none (07 §5.1) |
| 2 | **Azure RBAC** | Azure resources: the control plane (create, configure, delete) **and** many data planes (Search documents, blobs, Key Vault secrets, model calls) | Owner, Contributor, Reader, Search Index Data Reader, Storage Blob Data Owner… | Azure portal → any resource → *Access control (IAM)*; `Microsoft.Authorization/roleAssignments` in Bicep | You = Owner on the subscription; 20 assignments in `rg-permits-dev` (§7) |
| 3 | **Application permissions inside services** | What a principal may do *inside* an app that has its own permission model | SharePoint: Read/Contribute/Edit; Dataverse: security roles, business units; SQL: database roles (`db_datareader`, our `agent_reader`…); Microsoft Graph: API permissions like `Sites.Selected` | In each app's own admin settings, or T-SQL, or app registrations' "API permissions" | SharePoint site permissions (07 §5.2, done); Dataverse roles (§5.4, planned); SQL roles (§5.8, planned); Graph `Sites.Selected` for intake (planned) |
| 4 | **Our own checks in code** | Business rules no platform knows about | "Caller must be in the case's department group **and** an officer role group" | Python in the tools (07 §5.9) | Planned; the officer's identity arrives via OBO (§8.5) |

**Proof that they're separate, from our own tenant:**
- You are **Global Administrator** (system 1). Microsoft states that by default a Global Administrator "doesn't have access to Azure resources". You have Azure access only because you're also **Owner on the subscription** (system 2). That came from creating the subscription, not from being Global Administrator.
- Being **Owner** (system 2, control plane) still didn't let you *use* Search, Document Intelligence or Key Vault secrets. We had to add data roles (also system 2, but data plane) in Bicep (§5.3).
- Being Owner won't let you log in to the database with an arbitrary account. SQL login is Entra-only and only the configured **SQL admin** (you, set by Bicep) gets in at first. Each service identity must be added as a database user with T-SQL (system 3, §8.1).
- Being Global Administrator doesn't put you in the Groundwater SharePoint folder automatically if inheritance is broken and you're not listed. (As a SharePoint admin you could *grant* yourself access. Admins can always change the locks, which is why admin actions are audited.)

> **Edge:** a Global Administrator **can** grant themselves Azure access, using the switch **"Access management for Azure resources"** in Entra ID → Properties. That gives them **User Access Administrator** across all subscriptions in the tenant, from which they can give themselves any role. Saying this shows you know the boundary is real but bridgeable by the highest admin, and that turning the switch back off afterwards is good practice.

> **Edge:** "Why so many systems? Isn't that a mess?" They protect different things with different granularity. Azure RBAC thinks in *resources*. SharePoint thinks in *sites, libraries, folders, items*. Dataverse thinks in *rows owned by teams*. SQL thinks in *schemas, tables, columns*. A single model couldn't express "this officer may update the review fields of rows owned by the Groundwater team" without becoming enormous. The cost is that you must design each layer deliberately. That's exactly what our 07 record does.

---

## 5. Azure RBAC in full detail

RBAC = **role-based access control**. It's Azure's main authorisation system (system 2 in §4).

### 5.1 A role assignment = WHO + WHAT + WHERE

Microsoft's definition: "A role assignment consists of three elements: security principal, role definition, and scope."

| Element | Question | Our example |
|---|---|---|
| **Security principal** | WHO? (user, group, service principal, managed identity, identified by **object ID**) | `id-func-tools-dev` (object ID `403d5778-…`) |
| **Role definition** | WHAT may they do? (a named list of permissions, identified by a **GUID**) | Search Index Data Reader (`1407120a-…`) |
| **Scope** | WHERE? (management group, subscription, resource group, or one resource) | the search service `srch-permits-dev-…` |

*Analogy:* a key-card rule that says "**this badge** (principal) may **open drawers read-only** (role) on **this one cabinet** (scope)."

The same principal can have many assignments; the same role can be assigned to many principals at many scopes.

### 5.2 Inside a role definition

A role definition is JSON with four permission lists. Real examples pulled from Azure on 2026-11-30 (`az role definition list --name "<role>"`):

| Field | Meaning |
|---|---|
| `actions` | **Control-plane** operations allowed (manage the resource through Azure Resource Manager) |
| `notActions` | Control-plane operations **subtracted** from `actions` |
| `dataActions` | **Data-plane** operations allowed (use the data inside the resource) |
| `notDataActions` | Data-plane operations subtracted from `dataActions` |
| `assignableScopes` | Where the role may be assigned (`/` for built-in roles = anywhere) |

Operation strings look like `Microsoft.Search/searchServices/indexes/documents/read`:
- `Microsoft.Search` is the **resource provider**
- `searchServices/indexes/documents` is the resource type path
- `read` is the operation

`*` is a wildcard.

**Four real definitions side by side:**

| Role | `actions` | `notActions` | `dataActions` |
|---|---|---|---|
| **Owner** | `*` | — | — (none!) |
| **Contributor** | `*` | 11 items, including `Microsoft.Authorization/*/Write`, `Microsoft.Authorization/*/Delete`, `Microsoft.Authorization/elevateAccess/Action` | — |
| **Reader** | `*/read` | — | — |
| **Search Index Data Reader** | — (none!) | — | `Microsoft.Search/searchServices/indexes/documents/read` |

Read that table slowly; it explains most of Azure security:
- **Owner can do every control-plane action, but has zero dataActions.**
- **Contributor = Owner minus the ability to change permissions** (`Microsoft.Authorization/*/Write` is removed). It can build anything but can't grant access to anyone.
- **Search Index Data Reader has no control-plane rights at all.** It can't even see the search service in the portal on its own, but it can read documents in the indexes.

**Note on `notActions`:** it is **not** a deny. It just means "this role doesn't include these". If another assignment grants the excluded action, the principal has it (RBAC is additive, §5.4).

### 5.3 Control plane vs data plane

| | **Control plane** (management plane) | **Data plane** |
|---|---|---|
| What | Create, configure, resize, delete the resource; read its settings | Use what's inside: query an index, read a blob, call a model, read a secret |
| Endpoint | Azure Resource Manager: `https://management.azure.com` | The service's own endpoint: `https://srch-….search.windows.net`, `https://kv-….vault.azure.net` … |
| Role fields | `actions` / `notActions` | `dataActions` / `notDataActions` |
| Typical roles | Owner, Contributor, Reader, "X Contributor" | "X Data Reader/Contributor/Owner", "X User", "Secrets User/Officer" |
| Analogy | The facilities manager who can install, move or remove a filing cabinet | The clerk with a key to open the drawers and read the files |

**What this meant for us.** Microsoft's Search documentation says the Owner role "Can't create search objects, load documents, query indexes". So even though you're Owner of the subscription, Bicep gives you **Search Index Data Contributor** to load the rules index, **Foundry User** to call models, **Cognitive Services User** on Document Intelligence and Content Safety, and **Key Vault Secrets Officer**. Without those, you could create everything and use nothing.

> **Edge (the listKeys loophole):** "If Owner has no dataActions, is Owner harmless to data?" **No, not when keys are enabled.** Listing a service's keys is a **control-plane action** (`Microsoft.CognitiveServices/accounts/listkeys/action`, `Microsoft.Search/searchServices/listAdminKeys/action`, `Microsoft.Storage/storageAccounts/listkeys/action`). Owner and Contributor have `*`, so they can read the key, and the key opens the data plane completely. Microsoft's Search page explicitly warns that Owner, Contributor and Search Service Contributor "can retrieve admin keys". Even our modest **Cognitive Services User** role includes `listkeys/action` (see its definition in §7.1). **Disabling local auth closes this loophole:** on our deployment Azure answers listKeys with *"Failed to list key. disableLocalAuth is set to be true"* (§6.4). Then the control/data split becomes real: managers manage, users use. Few candidates know this. It's the strongest single argument for keys-off.

### 5.4 Scope, inheritance and the additive rule

```
Management group      (groups of subscriptions; we don't use any)
  └─ Subscription     "Azure subscription 1"          ← you: Owner
       └─ Resource group  rg-permits-dev              ← grp-role-platform: Reader, Monitoring Reader, Log Analytics Reader
            └─ Resource   srch-permits-dev-…          ← tools, project: Search Index Data Reader; you: Search Index Data Contributor
```

- **Inheritance flows down:** a role at the subscription applies to every resource group and resource beneath it. Your Owner role covers `rg-permits-dev` and everything in it. The platform group's Reader at the resource group covers all 18 resources.
- **Additive:** "Azure RBAC is an additive model, so your effective permissions are the sum of your role assignments." There's no "minus" you can write in a role assignment.
- **Deny assignments** do exist and override allows, but you can't create them directly. Azure creates them for specific features (for example managed applications and deployment stacks). In normal design, least privilege comes from *not granting*, not from denying.
- **Smallest scope that works:** every role in our Bicep is at **resource** scope except the platform group's read-only roles (resource-group scope, so new resources are covered automatically). Nothing service-related is at subscription scope.

> **Edge:** "Why not just give the tools identity Reader on the resource group, plus the data roles at resource-group scope?" Because resource-group scope would also cover every *future* resource added to the group. A data role at resource-group scope on, say, Storage Blob Data Reader would silently grant read on any new storage account. Scoping to the individual resource means new resources start with no access, which is fail-safe.

### 5.5 The privileged trio: who can change permissions

| Role | Can manage resources | Can grant access | Why it matters |
|---|---|---|---|
| **Owner** | Yes | Yes | Full power, including making anyone else Owner |
| **Contributor** | Yes | **No** (`Microsoft.Authorization/*/Write` in `notActions`) | Common for builders/pipelines that shouldn't hand out access |
| **User Access Administrator** | No (`*/read` only) | **Yes** (`Microsoft.Authorization/*`) | Can't build anything, but can give anyone, including themselves, Owner |
| (newer) **Role Based Access Control Administrator** | No | Yes, and can be limited by **conditions** (e.g. "may only assign these 3 roles") | Lets you delegate access management safely |

> **Edge:** the ability to write role assignments (`Microsoft.Authorization/roleAssignments/write`) is the crown jewel. Whoever has it can escalate to anything. That's why attackers hunt for it, why "Contributor for pipelines" is the usual advice, and why **none of our service identities** has it. In production, a deployment pipeline that must create role assignments (as our Bicep does) would use a constrained RBAC Administrator role, or a person with just-in-time elevation (§9).

### 5.6 Built-in vs custom roles; names vs IDs

- **Built-in roles:** Microsoft maintains them (hundreds). All ours are built-in.
- **Custom roles:** your own JSON definition when no built-in fits. More precise, but you must maintain them as services add operations.
- **IDs are permanent; display names can change.** During our deploy, "Azure AI User" had been renamed **"Foundry User"**, with the same ID `53ca6127-…`. Our Bicep references role **IDs**, so the rename broke nothing.

> **Gotcha (ours):** our first deploy failed because one role ID in `main.bicep` was wrong (`…-2e87ef2f2bd3` instead of Cognitive Services User's real `…-2e87135dc908`). Azure said `RoleDefinitionDoesNotExist`. Always look IDs up from Azure (`az role definition list --name "<role>" --query "[0].name"`) rather than copying from memory or blogs.

### 5.7 How Azure decides, simplified

When a request arrives:
1. **Authenticate:** validate the token (signature, audience, tenant, expiry). Fail → 401.
2. **Collect** every role assignment for the caller's object ID **and the groups it belongs to**, at the target scope and every scope above it.
3. **Union** their `actions`/`dataActions`, minus each role's own `notActions`/`notDataActions`.
4. **Check deny assignments.** If one applies, block.
5. **Allowed if** the requested operation is in the union (and any role-assignment **condition** passes). Otherwise 403.

### 5.8 Timing, PrincipalNotFound and `principalType`

- **New assignments can take up to 10 minutes** to apply; managed-identity changes can take hours (§3.5).
- **PrincipalNotFound:** creating a role assignment for an identity created seconds earlier can fail because the new identity hasn't replicated across Entra ID yet. Microsoft's fix: **set `principalType`** (`User`, `Group` or `ServicePrincipal`) on the assignment, so Azure doesn't need to look the principal up first.
- **We did exactly that:** every role assignment in `main.bicep` sets `principalType`. That's why creating two identities and immediately granting them roles in the same deployment worked first time.

> **Edge:** if asked "how do you avoid race conditions when IaC creates an identity and its roles together?", the answer is `principalType` on the assignment, plus user-assigned identities created before the resource (§2.7). It's a small detail that signals hands-on experience.

### 5.9 A role assignment is itself a resource

- Type `Microsoft.Authorization/roleAssignments`. Its **name must be a GUID**, unique at its scope.
- Our Bicep names each one `guid(scope, principal, role)`. `guid()` is deterministic: the same inputs always give the same GUID. On a redeploy, Azure finds the existing assignment by name and leaves it alone instead of creating a duplicate. This is why our second deploy created only the 4 missing assignments.
- Because they're resources, creating them shows in the **Activity Log** (`Microsoft.Authorization/roleAssignments/write`), with who did it and when. That's audit for permission changes (Lab L7).

---

## 6. Why the keys are off: the full argument

### 6.1 What "keys" are

Many Azure services were built with a simple option: a **key**, a long random string, sent with each request.

| Service | Key form | What it unlocks |
|---|---|---|
| Foundry / Azure OpenAI / Document Intelligence / Content Safety | `api-key` or `Ocp-Apim-Subscription-Key` header; two keys per account | **Everything** on that account's data plane |
| AI Search | **Admin keys** (full control of indexes) and **query keys** (read-only search) | Admin: create, change, delete indexes and data. Query: search everything |
| Storage | Two **account keys**; **SAS tokens** signed with them | Account key = full control of all data in the account |
| Azure SQL | SQL logins (username + password) | Whatever that login can do |
| Log Analytics | Workspace shared keys (legacy agents) | Send data into the workspace |

*Analogy:* a key is a **metal key to a door**. Anyone holding a copy gets in. The lock doesn't know who turned it, copies can't be told apart, and to stop one person you must change the lock for everyone.

### 6.2 The ten problems with keys

| # | Problem | Why it matters here |
|---|---|---|
| 1 | **No identity.** Logs show "a key was used", not *who* used it | Brief §2.6 Audit and our replayable audit (D-015) need *who* |
| 2 | **All-or-nothing.** A Cognitive Services key can call every model and feature on the account; a Search admin key can delete indexes | You can't express "tools may read the index but not change it" |
| 3 | **Never expire** unless you rotate them by hand | A key leaked a year ago still works |
| 4 | **Shared.** Every app and person using the service holds the same key | Revoking one user means rotating for everyone |
| 5 | **Rotation is painful.** Every consumer must be updated, usually via the two-key swap dance | People postpone it, so keys live for years |
| 6 | **Leak easily**: pasted into code, `.env` files, notebooks, chat, screenshots, CI logs | Bots scan public repositories for cloud keys continuously |
| 7 | **Bypass identity controls:** MFA, Conditional Access, sign-in risk and Entra sign-in logs don't apply to a key | All the protection on your badge is skipped |
| 8 | **Re-open the listKeys loophole** (§5.3): anyone with a management role can read the key and get data access | Control/data separation collapses |
| 9 | **Must be stored somewhere** (Key Vault at best), so you now protect the vault and the path to it | More moving parts, more to misconfigure |
| 10 | **Compliance:** "no shared secrets in code" is our brief's baseline (§2.6 Identity, §5.2) and a standard control in Microsoft's cloud security benchmark | Keys-off makes compliance a platform fact, not a promise |

### 6.3 What an attacker could do with our keys (if they existed)

Imagine a key ends up in a public repo:

| Leaked key | Damage |
|---|---|
| **Foundry** account key | Run unlimited model calls on our bill (attackers resell stolen model access, sometimes called "LLMjacking"); read our deployments' configuration |
| **Search admin** key | **Poison the rules index:** insert a fake clause or delete a real one. Our agents cite the index, so they would cite fabricated law. That's exactly the "invented or stale citation" risk the brief flags (§3.14), caused by a security failure instead of a model failure |
| **Storage account** key | Replace the Function App's **code package** in `deploy-func-tools`. The next start runs the attacker's code **as `id-func-tools-dev`**, with all its roles. Key leak becomes code execution |
| **SQL** password | Read the registry with applicants' (fictional) personal data; tamper with working records |
| **Document Intelligence / Content Safety** key | Burn quota or bill; switch off injection checking by exhausting the F0 rate limit |

### 6.4 What we did, and the proof

| Service | Setting in `main.bicep` | Effect |
|---|---|---|
| Foundry, Document Intelligence, Content Safety | `disableLocalAuth: true` | Keys rejected; Entra tokens only |
| AI Search | `disableLocalAuth: true` | Role-based access only (our service shows `authOptions: null`, `disableLocalAuth: true`) |
| Storage | `allowSharedKeyAccess: false` | Account keys and key-signed SAS rejected; the Functions host uses its identity (`AzureWebJobsStorage__credential = managedidentity`) |
| Azure SQL | `azureADOnlyAuthentication: true` | No SQL logins at all; Entra identities only |
| Key Vault | `enableRbacAuthorization: true` | Azure RBAC instead of the legacy "access policies" model |

**Proof on our deployment (Lab L4, 2026-11-30):**
- **Asking for the Content Safety key** as a user who holds Cognitive Services User (a role that *includes* `listkeys/action`): `ERROR: (BadRequest) Failed to list key. disableLocalAuth is set to be true`. The platform won't even hand out the key.
- **Calling Content Safety with an Entra token** (`aud = https://cognitiveservices.azure.com`): `HTTP 200`, with a normal analysis result.

> **Edge:** at organisation scale this isn't left to each team. **Azure Policy** can audit or *deny* resources that allow keys. Microsoft documents a built-in policy, **"Azure AI Services resources should have key access disabled (disable local authentication)"**, assignable at subscription or resource-group scope, and similar built-ins exist for Storage, Search and others. Saying "in production I'd enforce this with Azure Policy so nobody can create a key-enabled resource" moves the answer from project-level to platform-level.

### 6.5 What keys-off costs (be honest about trade-offs)

| Cost | How we handle it |
|---|---|
| **Everyone needs explicit data roles, even the admin** | Bicep grants the admin's data roles (§7.4). One-time effort, and documented |
| **Role propagation delays** (minutes; hours for managed identities) | Expect it after deploys; don't panic at an early 403 (§3.5) |
| **Local development needs `az login`** with a user who has data roles | That's you; `DefaultAzureCredential` handles it (§3.6) |
| **Some tools, samples and connectors assume keys** | Check each integration (Power Platform connectors, Foundry connections, Copilot Studio actions) for Entra/managed-identity support when we reach them; record any exception as a decision |
| **Turning `disableLocalAuth` on can take time to propagate** ("up to several hours", per Microsoft) | Ours was set at creation, so there was no transition period |

### 6.6 The decision trail

- **The brief** sets the baseline: no shared keys or secrets in code (§2.6 Identity, §3.11 Access, §5.2 rebuildable with no secrets in the repo).
- **D-037** turns it into a design: identity-only access to every service; managed identities for services; explicit data roles for the admin.
- **`main.bicep`** makes it a platform fact: `disableLocalAuth`, `allowSharedKeyAccess: false`, `azureADOnlyAuthentication`, `enableRbacAuthorization`.
- **Verified** after deploy (02 Setup Log; Lab L4).

*Interview framing:* "We didn't just avoid keys in our code. We made keys **unusable**, so even a mistake, a copied sample or a compromised admin role can't reintroduce them."

---

## 7. Our 20 role assignments, one by one

All defined in `infra/main.bicep`, verified 2026-11-30 (`core-20261130-1213`). The full permission lists are real output from `az role definition list`.

### 7.0 The picture

```
                          ┌──────────────── rg-permits-dev ─────────────────────────────────────────┐
 id-func-tools-dev ──────►│ Search: Index Data READER     DocIntel: CogSvc User   ContentSafety: CogSvc User │
   (7 roles)              │ KeyVault: Secrets USER        Storage: Blob Owner + Queue Contrib + Table Contrib│
 id-func-intake-dev ─────►│ Storage: Blob Owner + Queue Contrib + Table Contrib                              │
   (3 roles)              │                                                                                  │
 proj-permits-dev ───────►│ Foundry: CogSvc OpenAI User   Search: Index Data READER                          │
   (system identity, 2)   │                                                                                  │
 admin (you, 5 + Owner) ─►│ Foundry: Foundry User   Search: Index Data CONTRIBUTOR (temporary)               │
                          │ DocIntel + ContentSafety: CogSvc User   KeyVault: Secrets OFFICER                │
 grp-role-platform (3) ──►│ whole RG: Reader + Monitoring Reader + Log Analytics Reader                      │
                          └──────────────────────────────────────────────────────────────────────────────────┘
 Not RBAC but also access: you = Entra-only SQL admin (server property); you = Owner on the subscription.
```

### 7.1 Tools identity, `id-func-tools-dev` (7 assignments)

The tools Function App runs the agents' tools: `search_rules`, `find_precedents`, `extract_document`, the Prompt Shields check, and registry lookups.

| # | Role | Scope | Exactly what it grants | Used by | Without it |
|---|---|---|---|---|---|
| 1 | **Search Index Data Reader** | Search service | dataActions: `indexes/documents/read` only | `search_rules`, `find_precedents` | 403 on every search; agents can't ground answers |
| 2 | **Cognitive Services User** | Document Intelligence | actions: read the account + `listkeys` (blocked by keys-off); dataActions: `Microsoft.CognitiveServices/*` on that account | `extract_document` | 403 on analysing packs |
| 3 | **Cognitive Services User** | Content Safety | Same, on the Content Safety account | Prompt Shields on uploads and questions | 403; injection checking off. Our code must treat that as "block", not "pass" |
| 4 | **Key Vault Secrets User** | Key Vault | dataActions: `secrets/getSecret`, `secrets/readMetadata`. Read only, no listing via management, no writing | Reading any unavoidable secret (none planned) | Can't read secrets |
| 5 | **Storage Blob Data Owner** | Storage account | actions: manage containers + `generateUserDelegationKey`; dataActions: `blobs/*` | Functions host state + reading its own code package | App can't start |
| 6 | **Storage Queue Data Contributor** | Storage account | queues + messages read/write/delete/process | Queue- or blob-triggered functions (not used yet) | Nothing today (see honesty note) |
| 7 | **Storage Table Data Contributor** | Storage account | tables + entities read/write/delete | Host diagnostic events | Host diagnostics fail |

**What the tools identity can NOT do, by design:**
- **Call the language models.** It has no role on the Foundry account. Tools fetch evidence; the *agent* reasons. A compromised tool can't use our model quota.
- **Change the search index.** Reader only, so it can't poison the rules it reads (§6.3).
- **Write secrets, manage any resource, or grant any access.**
- **Reach the intake app's data** beyond the shared storage account (see below).

> **Edge (why Cognitive Services *User* rather than *OpenAI User* or *Contributor*):** Document Intelligence and Content Safety aren't OpenAI services, so the OpenAI roles don't cover them. Cognitive Services User gives data-plane use without control-plane write. **Cognitive Services Contributor** would let the identity reconfigure or delete the account, so it's never appropriate for a runtime identity. Because the role is scoped to the Document Intelligence and Content Safety *accounts* only, its broad `Microsoft.CognitiveServices/*` dataActions don't reach the Foundry account. Scope is doing half the least-privilege work here.

> **Honesty note (a good interview story):** Microsoft's Functions documentation says **Storage Blob Data Owner** "provides the minimum storage account permissions for the host-required AzureWebJobsStorage connection", and that the host also needs **Storage Table Data Contributor** for diagnostic events. It doesn't list a Queue role for the host itself; queue roles are needed for queue or blob *triggers*. We added **Storage Queue Data Contributor** pre-emptively, and our apps don't use queue triggers yet. It's a **candidate for removal** until a function needs it, which would be a tightening, not a fix. Also, Blob Data Owner sounds broad because it can manage containers and POSIX ACLs, but Microsoft names it as the minimum for the host. Knowing *why* the "Owner" in its name is acceptable here is better than avoiding it blindly.

> **Edge (the shared storage account):** both apps' identities have Blob Data Owner on the **same** storage account. That means the tools identity could, in principle, overwrite the intake app's code package in `deploy-func-intake` (and vice versa). A hardened design gives each app its **own storage account**, or scopes the roles to individual **containers** (role assignments can be scoped down to a blob container). It's a cost/complexity trade-off we accepted for dev, and a good answer to "what would you tighten?".

### 7.2 Intake identity, `id-func-intake-dev` (3 assignments)

| # | Role | Scope | Purpose |
|---|---|---|---|
| 8 | Storage Blob Data Owner | Storage account | Host state + own code package |
| 9 | Storage Queue Data Contributor | Storage account | Same note as #6 |
| 10 | Storage Table Data Contributor | Storage account | Host diagnostics |

**Deliberately missing:** it can't read the search index, call Document Intelligence, Content Safety or the models, or read Key Vault. Its *business* rights come later, outside Azure RBAC:
- **SQL** role `intake_api` (INSERT a submission + INSERT audit), via T-SQL (§8.1)
- **SharePoint** write to the Applications library via a Microsoft Graph `Sites.Selected` grant (§8.2)

So the identity that can **write** cases can't **read** rules, and the identity that reads rules can't write cases (D-017, D-036).

### 7.3 Foundry project identity, `proj-permits-dev` (system-assigned, 2 assignments)

When the agent runs as a Foundry hosted agent (D-011), it acts as the project's identity.

| # | Role | Scope | Exactly what it grants | Why this and not more |
|---|---|---|---|---|
| 11 | **Cognitive Services OpenAI User** | Foundry account | dataActions: chat completions, completions, embeddings, read deployments/files (16 ops, minus reading stored completions); actions: read only | Can **call** `chat-small`, `chat-large`, `embedding`; **can't** create or change deployments (that would need OpenAI Contributor), so a prompt-injected agent can't redeploy models |
| 12 | **Search Index Data Reader** | Search service | `indexes/documents/read` | The agent can search directly if it uses Foundry's built-in search grounding. It can't edit the index |

| 12b | **Monitoring Metrics Publisher** (added 2026-11-30) | App Insights `appi-permits-dev` | Send telemetry with Entra auth | The Tracing connection uses **Project managed identity**, so the project sends traces as itself, not with the instrumentation key. **Granted by the portal**, to be moved into Bicep |

> **Gotcha (configuration drift):** connecting Tracing in the Foundry portal **silently created a role assignment** with a random name. If Bicep then declares the same principal + role + scope under its own `guid()` name, Azure rejects it (`RoleAssignmentExists`). The fix is to delete the portal-made one and let the template own it. Lesson: portal actions can change IAM behind your back. Check `az role assignment list` after any portal wizard.

> **Edge:** the connection's metadata still contains the App Insights connection string, including the instrumentation key, even with managed-identity auth. The string tells the SDK *where* to send. The *token* proves *who* is sending. If Application Insights is later set to Entra-only ingestion, the key alone stops working, and only identities with Monitoring Metrics Publisher can send.

**Deliberately missing:** storage, Key Vault, Document Intelligence and Content Safety. The agent reaches those only *through* the tools, where our code adds checks (07 §5.9) and logs every call.

### 7.4 You, the admin (5 assignments + Owner + SQL admin)

| # | Role | Scope | Why you need it although you're Owner |
|---|---|---|---|
| 13 | **Foundry User** (formerly Azure AI User) | Foundry account | Owner has no dataActions. This gives `Microsoft.CognitiveServices/*` data access: playground, building agents, running evaluations |
| 14 | **Search Index Data Contributor** | Search service | Create and load `rules-dev` / `precedents-dev`. **Temporary: remove after the indexes are built** (07 §5.7), then re-add only for re-indexing |
| 15 | **Cognitive Services User** | Document Intelligence | Run the extraction baseline from your laptop (06 Evaluation Log) |
| 16 | **Cognitive Services User** | Content Safety | Test Prompt Shields locally (used in Lab L4) |
| 17 | **Key Vault Secrets Officer** | Key Vault | Create/update the few secrets we can't avoid. "Officer" = manage secrets; it *can't* manage the vault's permissions |
| — | **Owner** | Subscription | Build and manage everything (control plane), including creating role assignments, which Bicep needs |
| — | **Entra-only SQL administrator** | SQL server (a server property, **not** RBAC) | First login to SQL, to create database users for the service identities |

> **Edge:** "Why is the index-writer role temporary?" Standing write access to the rule corpus is the most dangerous permission in a grounded-AI system: whoever has it controls what the agent believes. Granting it only while loading, then removing it, is **least privilege in time**, not just in scope. Production does this with Privileged Identity Management (§9).

> **Gotcha:** you are both the builder and the most powerful account. That's why the admin is **never used as a demo persona** (07 §1). It would see everything and hide access bugs.

### 7.5 Platform group, `grp-role-platform` (3 assignments, resource-group scope)

| # | Role | Grants | Why |
|---|---|---|---|
| 18 | **Reader** | `*/read` (control plane only) | See every resource and its configuration in `rg-permits-dev` |
| 19 | **Monitoring Reader** | `*/read` + `workspaces/search/action` | Read metrics, alerts, monitoring data |
| 20 | **Log Analytics Reader** | `*/read`, run queries; **notActions: `workspaces/sharedKeys/read`**; dataActions: export jobs | Query logs and traces; can't read the workspace's shared keys |

**What `platform.ops` can NOT do:** read any index, blob, secret or case. The roles have no relevant dataActions, keys are off, and none of them includes `listkeys` (Reader's `*/read` doesn't cover `list…/action` operations, which are POST actions, not reads).

> **Edge:** Log Analytics Reader is a real example of `notActions` in a built-in role. Microsoft subtracted `sharedKeys/read` so that a reader can't obtain the keys used to *send* data into the workspace. Pointing at a real `notActions` line, rather than describing the concept abstractly, is memorable in an interview.

> **Edge (Reader isn't harmless everywhere):** Reader shows *configuration*, which can include names, endpoints and network settings, useful reconnaissance for an attacker. That's acceptable for our platform owner, but it's why Reader is given to a specific group, not "everyone".

### 7.6 The matrix

| Identity ↓ / Resource → | Foundry models | Search index | Doc Intelligence | Content Safety | Key Vault secrets | Storage | SQL data | Manage resources | Grant access |
|---|---|---|---|---|---|---|---|---|---|
| Tools identity | — | **read** | **use** | **use** | **read** | host | later: read views (`agent_reader`) | — | — |
| Intake identity | — | — | — | — | — | host | later: insert (`intake_api`) | — | — |
| Foundry project | **call** | **read** | — | — | — | — | later: `agent_writer` | — | — |
| Admin (you) | **use** | **write** (temp) | **use** | **use** | **manage** | (via Owner, control plane only) | SQL admin | **all** | **yes** |
| `grp-role-platform` | — | — | — | — | — | — | later: `auditor` (audit schema) | read config | — |


---

## 8. The other permission layers in this project

Azure RBAC gets a principal **to** a service. Several services then apply **their own** permission model inside (system 3 in §4). Most of these are planned, not built yet. This section explains the design so the build steps make sense when we reach them.

### 8.1 Azure SQL: two locks, not one

*Analogy:* the building's key card gets you into the records room (Azure RBAC and the firewall). The cabinet in that room has its **own** list of who may open which drawer (database users and roles).

| Layer | What controls it | Ours |
|---|---|---|
| Network | Server firewall rules | `AllowAzureServices` (0.0.0.0) + your machine's IP. Private endpoint in hardening |
| Who may log in at all | Server authentication mode | **Entra-only** (`azureADOnlyAuthentication: true`): no SQL usernames or passwords exist |
| The first admin | Server's **Entra admin** (a server property, not an RBAC role) | You (`adminUpn` / `adminObjectId` from `env.sh`) |
| Managing the server | Azure RBAC (e.g. SQL Server Contributor) | You via Owner. Note: SQL Server Contributor can manage the server but **can't read data**, the same control/data split |
| Who may use the database | **Database users**, created in T-SQL | Planned: `CREATE USER [id-func-tools-dev] FROM EXTERNAL PROVIDER;` (one per identity) |
| What each user may do | **Database roles** + `GRANT` on schemas, tables, views | `agent_reader`, `agent_writer`, `intake_api`, `auditor` from `schema.sql` (07 §5.8) |
| Column-level protection | **Dynamic data masking**; `UNMASK` permission | PII masked; nobody gets `UNMASK` |

- **How the identity logs in:** the Function App gets a token with audience `https://database.windows.net`, and the SQL driver sends it instead of a password. SQL maps the token's identity to the database user created with `FROM EXTERNAL PROVIDER`.
- **Why the audit ledger is append-only:** the runtime identity's role can `INSERT` into `audit.agent_steps` but not `UPDATE` or `DELETE` (D-015). Even a compromised agent can't rewrite history.

> **Edge:** "If the Function's identity has no Azure role on the SQL server, how can it read data?" Because SQL data access is **not** Azure RBAC. It's a database user plus database roles. Conversely, giving an identity Contributor on the SQL server would let it reconfigure the server (firewall!) but still not read a row. Many candidates assume "Azure role = database access"; it isn't.

### 8.2 SharePoint and Microsoft Graph

**People (done, D-033):** SharePoint has its own permission levels (Read, Contribute, Edit, Full Control) on sites, libraries, folders and items.
- **Breaking inheritance** on `Applications/air_industrial` and `Applications/groundwater` lets each department folder have its own list. That's how "officers see only their department" is enforced *in storage*, not only in the app.
- `grp-role-policy` has **Contribute** (not Edit) on Rules and Templates. Contribute can add and change documents; Edit can also change the library's settings. That's least privilege at the SharePoint level (07 change history).
- **Verified:** `reviewer.gw` can't open `air_industrial` and can't edit `Rules`.

**Programs (planned):** the intake Function must save uploaded packs into SharePoint. Programs reach SharePoint through **Microsoft Graph** (Microsoft's single API for M365 data). That needs a **Graph API permission**, and here two concepts appear:

| Concept | Meaning |
|---|---|
| **Delegated permission** | The app acts **on behalf of a signed-in user**, and can only do what *both* the app is allowed **and** the user is allowed. Token has `scp` (scopes) |
| **Application permission** | The app acts **as itself**, with no user. Token has `roles`. Much more powerful, because no user's limits apply |
| **Admin consent** | Application permissions (and some delegated ones) must be approved by an administrator for the whole tenant |
| **`Sites.ReadWrite.All`** (application) | Read and write **every** SharePoint site in the tenant |
| **`Sites.Selected`** (application) | **No access by default**; an admin then grants the app access to **specific sites** with a specific level |

**Our plan:** `Sites.Selected` for the intake identity, granted write on the `Permits` site only (07 §5.7).

> **Edge:** asking for `Sites.ReadWrite.All` for one upload feature is the classic over-permission in M365 projects: one leaked app credential would expose every site, including HR and finance. `Sites.Selected` is Microsoft's answer and a strong talking point. (Managed identities can be granted Graph application permissions too, but only by script or API, not in the portal's normal UI. Worth knowing for when we build it.)

### 8.3 Dataverse (planned, 07 §5.4)

Dataverse, the Power Platform database, has the richest model:
- **Business units** and **teams:** we'll link one Dataverse team to each Entra department group.
- **Security roles:** Permit Officer, Permit Reviewer, Section Head. Each grants privileges (Create, Read, Write…) at an **access level**: User, Business Unit, Parent-child BU, or Organisation.
- **Row ownership:** each `permit_case` row is owned by its department's team, so a role with "team-level Read" sees only its own department's rows automatically.
- **Writes to decisions** happen only through the Power Automate connection, after a recorded approval (D-017).

*Analogy:* each row of the case register has a department sticker. Your role says which stickers you may read or edit.

### 8.4 Power Automate connections (planned, 07 §5.5)

- A flow acts through **connections**, and a connection is **someone's sign-in**, often the maker's.
- So a flow can do whatever **that account** can do, regardless of who triggered it.

> **Gotcha:** a flow built with the admin's connection runs with Global Administrator–level reach. Our plan is to document which identity each flow's connections use, prefer a dedicated service account or managed connection where supported, and keep decision writes in one flow only (D-017). Interviewers like this point because it's a real-world Power Platform weakness.

### 8.5 Copilot Studio, tools and on-behalf-of (OBO) (planned)

The officer asks the copilot a question. The tool must answer **as that officer**, scoped to their department. Two options:

| Option | How | Problem |
|---|---|---|
| Tool uses only its managed identity | Simple | The tool sees *all* departments. It would have to trust a "department" value sent by the caller, which can be faked |
| **On-behalf-of (OBO)** | Copilot sends the officer's token to our API; our API exchanges it with Entra ID for a token **still representing the officer** | Needs an app registration and more setup, but the tool *knows* the real user and their `groups` |

**Our design (07 §1, Project Q&A §3):**
- **Authorisation decisions** use the officer's identity: department group + role group, checked on every call (§8.6).
- **Data access** uses the service's least-privilege managed identity: read-only views in SQL, reader on Search.

### 8.6 Our own code checks (planned, 07 §5.9)

The last lock is in our Python:

| Tool | Check on every call |
|---|---|
| `get_case_summary`, `get_finding_evidence` | Caller in the case's department group **and** in an officer role group |
| `submit_review` (low/medium) | Department group **and** reviewer or section head |
| `submit_review` (high) | Department group **and** section head, **reason required** |
| Any denial | Written to the audit ledger with identity and reason (test A7) |

> **Edge:** this is **defence in depth**. For an officer to see another department's case, *all* of these would have to fail: SharePoint folder permissions, Dataverse row ownership, the tool's group check, and the SQL views. That's the answer to "how do you enforce department isolation?", and it's why the negative-test user `intake.other` (a role with no department) exists: to prove a role alone grants nothing.

---

## 9. Least privilege, and what production would add

**What we apply now:**

| Principle | Where |
|---|---|
| Separate identity per workload | Tools vs intake vs agent runtime (§7) |
| Smallest role | Reader not Contributor; OpenAI User not Contributor; Secrets User not Officer for runtime |
| Smallest scope | Every service role at resource scope (§5.4) |
| Smallest time | Admin's Search Contributor removed after indexing (§7.4) |
| No standing secrets | Keys disabled; managed identities (§6) |
| Separation of builder and users | Admin never a demo persona |
| Audit | Activity Log for permission changes; service diagnostic logs; our ledger |

**What a production design adds** (roadmap; not built, so say "I would", not "I did"):

| Control | What it does | Why |
|---|---|---|
| **Privileged Identity Management (PIM)** | Admin roles are *eligible*, not permanent; you activate them for a few hours with a reason, optionally with approval | No one holds Owner or Global Administrator all the time. Needs Entra ID P2 |
| **Conditional Access** | Sign-in rules: require MFA, compliant device, allowed locations; block legacy auth | Protects the badge itself. Needs P1 (we use the simpler "security defaults") |
| **Break-glass accounts** | Two emergency Global Administrator accounts excluded from Conditional Access, monitored | So a misconfigured policy can't lock everyone out |
| **Access reviews** | Group owners periodically confirm members | Stops permission creep |
| **Azure Policy** | Deny key-enabled resources, public network access, wrong regions | Guardrails at organisation scale (§6.4) |
| **Private endpoints** | Services reachable only inside a virtual network | Identity *and* network must both be satisfied (D-031 hardening) |
| **Separate subscriptions** per environment, **management groups** | Blast-radius control; policies applied once at the top | Dev mistakes can't touch prod |
| **Workload identity federation for CI/CD** | GitHub Actions signs in to Azure **without a stored secret** (OIDC trust) | Our pipeline (brief §5.1 item 3) should use this, not a client secret |
| **Microsoft Defender for Cloud** | Flags risky configurations and identities | Continuous checking |

> **Edge:** "Least privilege" has **three** dimensions: *what* (role), *where* (scope), *when* (time). Most people only mention the first. Our temporary Search Contributor role and the PIM plan cover the third.

---

## 10. Gotchas: the ones we hit and the common ones

**Hit on this project (2026-11-30):**

| # | What happened | Lesson |
|---|---|---|
| 1 | First deploy failed: `RoleDefinitionDoesNotExist` for Cognitive Services User (wrong GUID in `main.bicep`) | Look role IDs up from Azure; never trust a remembered GUID |
| 2 | A role showed as "Foundry User" where we expected "Azure AI User" | Names change, IDs don't; reference IDs in code |
| 3 | The tools identity appeared as `a2231183-…` (client ID) in the role list, but Bicep granted to `403d5778-…` (object ID) | Know which ID each tool displays (§2.6) |
| 4 | `az role assignment list -g … --all` was rejected ("group or scope are not required when --all is used") | `-g` alone shows only resource-group-scope assignments; use `--all` and filter |
| 5 | Filtering by `contains(scope,'/resourceGroups/…')` found nothing | Azure stores scopes in lower case (`resourcegroups`); filter case-insensitively |
| 6 | Activity Log queries returned nothing right after the deploy | Activity Log events can take time to become queryable; check again later |

**Common mistakes elsewhere:**
- Granting **Contributor** to an app "so it works", which gives control-plane power and, with keys on, data via listKeys.
- Assigning data roles at **subscription** scope for convenience.
- Using a **client secret** in an app setting when a managed identity would do.
- Forgetting `AZURE_CLIENT_ID` with user-assigned identities (§3.6).
- Expecting role changes to apply instantly, especially for managed identities (§3.5).
- Testing as the admin and concluding access control "works".
- Asking for Graph `*.All` application permissions instead of `Sites.Selected`.
- Leaving a Power Automate flow on the maker's personal connection.

---

## 11. Hands-on labs

All are **read-only or harmless**. Run them from the repo root after `az login`. Never paste tokens or keys into files or chat.

**L1. See all your Azure roles, at every scope**
```bash
az role assignment list --assignee "$(az ad signed-in-user show --query id -o tsv)" \
  --all --include-inherited --query "[].{role:roleDefinitionName, scope:scope}" -o table
```
Expect: Owner at the subscription, plus your 5 data roles on individual resources (§7.4).

**L2. Read a role's real permission list**
```bash
az role definition list --name "Search Index Data Reader" \
  --query "[0].permissions[0]" -o json
az role definition list --name "Contributor" --query "[0].permissions[0].notActions" -o json
```
Notice: the first has only `dataActions`; the second removes `Microsoft.Authorization/*/Write` (§5.2).

**L3. "Check access" in the portal**
Azure portal → `srch-permits-dev-…` → **Access control (IAM)** → **Check access** → search `id-func-tools-dev`. You'll see *Search Index Data Reader*. Then check `id-func-intake-dev`: **no** role. Try the same on the Foundry account: the tools identity has nothing there.

**L4. Prove keys are off (done 2026-11-30)**
```bash
az cognitiveservices account keys list -g rg-permits-dev -n <cs-permits-dev-…>
# Expected: "Failed to list key. disableLocalAuth is set to be true"
```
Then call Content Safety with a token (free on F0):
```bash
TOK=$(az account get-access-token --resource https://cognitiveservices.azure.com --query accessToken -o tsv)
curl -s -o /dev/null -w "%{http_code}\n" -X POST \
  "https://<cs-permits-dev-…>.cognitiveservices.azure.com/contentsafety/text:analyze?api-version=2024-09-01" \
  -H "Authorization: Bearer $TOK" -H "Content-Type: application/json" \
  -d '{"text":"Exercise content: fictional data."}'
unset TOK
# Expected: 200
```

**L5. Look inside your own token (prints claim names and safe values only)**
```bash
TOK=$(az account get-access-token --resource https://search.azure.com --query accessToken -o tsv)
python3 - "$TOK" <<'PY'
import sys, json, base64
p = sys.argv[1].split('.')[1]; p += '=' * (-len(p) % 4)
c = json.loads(base64.urlsafe_b64decode(p))
print("claims:", sorted(c)); print("aud:", c["aud"]); print("lifetime min:", (c["exp"]-c["iat"])//60)
PY
unset TOK
```
Compare `aud` with the Cognitive Services token from L4: different audience, same you (§3.3).

**L6. See a 401 and a 403** (after the `rules-dev` index exists)
- **401:** call the Search endpoint with no `Authorization` header.
- **403:** sign in as a persona without a Search role (e.g. `reviewer.air`, in a separate browser profile) and query through the portal's Search explorer.

**L7. Who changed permissions? (audit)**
```bash
az monitor activity-log list --resource-group rg-permits-dev --start-time <yyyy-mm-dd>T00:00:00Z \
  --query "[?operationName.value=='Microsoft.Authorization/roleAssignments/write'].{when:eventTimestamp, who:caller, status:status.value}" -o table
```
Expect: role-assignment writes by your account during each deployment. (On 2026-11-30 this was still empty right after the deploy. Try it a day later.) Portal: resource group → **Activity log**.

**L8. Your Entra directory roles vs your Azure roles**
Entra admin centre → **Users** → you → **Assigned roles**: *Global Administrator*. Azure portal → **Subscriptions** → your subscription → **Access control (IAM)** → **Role assignments**: *Owner*. Two systems, two screens (§4).

---

## 12. Interview questions and answers

### Basic

**Q1. What's the difference between authentication and authorisation?**
Authentication proves who you are; Entra ID does it and issues a token. Authorisation decides what you may do; each service does it by checking its rules (Azure RBAC, SQL roles, SharePoint permissions). A 401 means authentication failed; a 403 means authorisation failed.

**Q2. What is Microsoft Entra ID?**
Microsoft's cloud identity service, formerly Azure Active Directory. It holds users, groups and applications, signs them in using OAuth 2.0 / OpenID Connect / SAML, and issues tokens that every Microsoft cloud service trusts. It isn't the same as on-premises Active Directory Domain Services.

**Q3. What's a tenant, and how does it relate to a subscription?**
A tenant is one organisation's Entra ID directory. A subscription is a billing and management container for Azure resources. A tenant can have many subscriptions; each subscription trusts exactly one tenant for sign-in.

**Q4. What's a managed identity, and why use one?**
An identity in Entra ID for an Azure resource, whose credential Azure creates and rotates. Code gets tokens from a local platform endpoint, so there's no secret in code, config or Key Vault, and nothing to rotate or leak.

**Q5. System-assigned vs user-assigned managed identity?**
System-assigned is tied to one resource and deleted with it. User-assigned is a standalone resource that can be created and granted roles *before* the resource that uses it, and survives that resource's deletion. We used user-assigned for the Function Apps so their storage roles exist before the app first starts, and system-assigned for the Foundry project, whose permissions should die with it.

**Q6. What three parts make up an Azure role assignment?**
Security principal (who), role definition (what), scope (where).

**Q7. What scopes can a role be assigned at?**
Management group, subscription, resource group, resource (and, for some services, sub-resources such as a blob container). Assignments inherit downwards.

**Q8. Owner vs Contributor vs Reader?**
Owner: everything on the control plane, including granting access. Contributor: everything except granting access (`Microsoft.Authorization/*/Write` is in its `notActions`). Reader: view only (`*/read`). None of the three has dataActions.

### Intermediate

**Q9. What's the difference between control plane and data plane?**
The control plane manages resources through Azure Resource Manager (`management.azure.com`): create, configure, delete. The data plane uses what's inside, through the service's own endpoint: query an index, read a blob, call a model. Roles express them separately (`actions` vs `dataActions`). Owner has no dataActions, so it can't query a search index with keys disabled.

**Q10. You're subscription Owner. Why did you still need extra roles to use Search?**
Owner is control plane only. Loading and querying an index are data-plane operations that need Search Index Data Contributor/Reader. With keys disabled there's no shortcut through admin keys.

**Q11. Why did you disable keys everywhere?**
A key carries no identity, so logs can't say who used it. It can't be limited to read-only. It never expires, is shared, is painful to rotate, bypasses MFA and Conditional Access, and leaks easily. It also lets anyone with a management role read it via `listKeys` and get full data access. With `disableLocalAuth`, the only way in is a named identity with a scoped role, so least privilege and audit are enforced by the platform. On our deployment, Azure even refuses to return the key.

**Q12. What's the listKeys loophole?**
Listing keys is a control-plane action, included in Owner, Contributor and even Cognitive Services User. With keys enabled, a management role therefore converts into full data access. Disabling local auth closes it.

**Q13. How does a Function App get a token for AI Search without a secret?**
`DefaultAzureCredential` reads `AZURE_CLIENT_ID`, asks the platform's local identity endpoint for a token with audience `https://search.azure.com`, and the platform authenticates to Entra ID with the managed identity's hidden certificate. Entra returns a JWT containing the identity's object ID. Search validates it and checks RBAC for a role with `indexes/documents/read`.

**Q14. What's in an Entra access token?**
A signed JWT with claims such as `aud` (which service), `iss`/`tid` (which tenant), `oid` (the caller's object ID), `exp` (expiry), `scp` (delegated scopes) or `roles` (application roles), and for users `groups` and `wids` (directory roles). Lifetime is typically 60–90 minutes; ours was 74.

**Q15. What's the token audience for, and why does it matter?**
It names the one service the token is valid for, so a token stolen from one service can't be replayed against another, even for the same identity.

**Q16. Which IDs does a managed identity have, and where is each used?**
Object (principal) ID: used in role assignments. Client (application) ID: used by code to choose the identity (`AZURE_CLIENT_ID`). Resource ID: used to attach the identity to a resource. Confusing them is the most common identity IaC bug. We saw the client ID in role listings while Bicep used the principal ID.

**Q17. A role assignment was just created but the app still gets 403. Why?**
Propagation: up to about 10 minutes for RBAC, and potentially hours for managed identities, because their tokens are cached around 24 hours per resource and can't be force-refreshed. Also check the scope, that the role has the right dataAction, and that the identity the code uses is the one you granted.

**Q18. How do you avoid PrincipalNotFound when IaC creates an identity and its role assignment together?**
Set `principalType` on the role assignment, so Azure doesn't look up the just-created principal before replication completes. Pre-create user-assigned identities. We did both.

**Q19. Is `notActions` a deny?**
No. It subtracts from that role only. Another role can still grant the action, because RBAC is additive. Real denies are deny assignments, which Azure creates for specific features; you can't author them directly.

**Q20. Why give permissions to groups rather than users?**
Joiners and leavers change one membership; access reviews are simpler; the token can carry group IDs for app-level checks. Our department and role groups drive SharePoint, Dataverse and tool checks.

### Advanced / tricky

**Q21. How do you rotate a managed identity's credential?**
You don't. Azure manages and rotates it, and you never see it. If you suspect misuse, remove its role assignments or delete and recreate the identity.

**Q22. Global Administrator vs Owner?**
Different systems. Global Administrator is an Entra directory role (users, groups, apps, tenant settings) and by default has no Azure resource access. Owner is an Azure RBAC role on resources. A Global Administrator can elevate to User Access Administrator over all subscriptions via "Access management for Azure resources", then grant themselves anything, which is why that switch should be turned off after use and monitored.

**Q23. Which Azure permission is most dangerous, and why?**
`Microsoft.Authorization/roleAssignments/write` (in Owner, User Access Administrator, RBAC Administrator). Whoever holds it can grant themselves anything. Pipelines usually get Contributor, or an RBAC Administrator role constrained by conditions to specific roles.

**Q24. Your tools identity has Cognitive Services User, whose dataActions are `Microsoft.CognitiveServices/*`. Isn't that broad?**
Its *scope* is only the Document Intelligence and Content Safety accounts, so it can't touch the Foundry account's models. Its `listkeys` action is neutralised by `disableLocalAuth`. Breadth is limited by scope and by keys-off together.

**Q25. Why can't the tools identity call the language models?**
Separation of duties: tools fetch evidence; the agent (Foundry project identity) reasons. A compromised or prompt-injected tool can't spend our model quota or impersonate the agent.

**Q26. Why is your Search Index Data Contributor role temporary?**
Write access to the rule corpus decides what the agent believes. Granting it only during loading is least privilege in **time**. In production, PIM would make it an eligible role, activated on demand.

**Q27. How would you tighten your current design?**
- Remove Storage Queue Data Contributor until a queue or blob trigger needs it.
- Give each Function App its own storage account, or scope Blob roles to its own container, so one app can't overwrite the other's code package.
- Replace the SQL "allow Azure services" firewall rule with private endpoints.
- Remove the admin's Search Contributor role after indexing.
- Enforce keys-off with Azure Policy.
- Add PIM for Owner and Global Administrator.

**Q28. How do you give a Function App access to only one SharePoint site?**
Microsoft Graph application permission `Sites.Selected` (no access by default), then an admin grants the app write on that one site, instead of `Sites.ReadWrite.All`, which covers every site in the tenant.

**Q29. Delegated vs application permissions?**
Delegated: the app acts on behalf of a signed-in user and is limited by both the app's and the user's rights; token has `scp`. Application: the app acts as itself, with no user limits; token has `roles`; needs admin consent. Prefer delegated (or OBO) when the user's own rights should apply.

**Q30. What is on-behalf-of, and why use it for the copilot's tools?**
The middle-tier API exchanges the user's token for a new token that still represents the user. Our tools then know the real officer and their groups, so department and role checks are made on a verified identity, not on a value the caller could fake.

**Q31. How does a Function App log in to Azure SQL with no password?**
The server is Entra-only. The identity is created as a database user (`CREATE USER … FROM EXTERNAL PROVIDER`) and added to a database role. The app gets a token for `https://database.windows.net` and the driver presents it. Azure RBAC on the server doesn't grant data access at all.

**Q32. Why is the audit ledger trustworthy if the agent writes to it?**
The agent's database role can only `INSERT` into `audit.agent_steps`, not `UPDATE` or `DELETE`. Permission changes in Azure are separately logged in the Activity Log.

**Q33. What's a common Power Platform permission risk?**
Flows run with their **connection owner's** rights. A flow built on an admin's connection runs as admin for anyone who triggers it. Use dedicated service connections and document each flow's identity.

**Q34. How would a CI/CD pipeline deploy your Bicep without storing a secret?**
Workload identity federation: Entra trusts tokens issued by GitHub Actions (OIDC) for a specific repo and branch, so the pipeline signs in with no client secret. Give it Contributor plus a constrained RBAC Administrator role for the role assignments our template creates.

**Q35. Why do you set every service role at resource scope instead of resource-group scope?**
So new resources added to the group get no access by default (fail-safe), and so each grant names exactly what it covers. Only the read-only monitoring roles sit at resource-group scope, where automatic coverage of new resources is the point.

**Q36. If you could only explain one thing about Azure security, what would it be?**
Identity plus role plus scope, with keys off. Every caller is a named identity, each has the smallest role on the smallest scope, and the platform refuses any other way in. Everything else builds on that.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| Access token | Short-lived signed JWT from Entra ID that a caller presents to a service |
| `actions` / `dataActions` | Control-plane / data-plane permissions in a role definition |
| Admin consent | A tenant administrator approving an app's permissions for everyone |
| Application permission | App acts as itself, with no user; token has `roles` |
| App registration | The definition of an application in Entra ID (application object) |
| Audience (`aud`) | The service a token is valid for |
| Authentication / authorisation | Proving who / deciding what |
| Bearer token | Usable by whoever holds it, hence short lifetimes |
| Break-glass account | Emergency admin account excluded from normal sign-in policies |
| Client ID (application ID) | Identifies the application; used by code to pick an identity |
| Conditional Access | Entra ID sign-in policies (MFA, device, location) |
| Control plane / data plane | Managing resources via Azure Resource Manager / using their contents via the service endpoint |
| `DefaultAzureCredential` | Library class that tries credential sources in order (environment, managed identity, Azure CLI, …) |
| Delegated permission | App acts on behalf of a user, limited by the user's rights; token has `scp` |
| Deny assignment | Overrides role assignments; created by Azure features, not authored directly |
| Directory role (Entra role) | Power over the directory: e.g. Global Administrator |
| `disableLocalAuth` | Setting that makes a service reject keys; Entra tokens only |
| Entra ID | Microsoft's cloud identity service (formerly Azure AD) |
| Group | A set of principals given permissions together |
| JWT | JSON Web Token: base64 header.payload.signature |
| Least privilege | Smallest role, smallest scope, shortest time |
| `listKeys` | Control-plane action that returns a service's keys |
| Managed identity | Service principal for an Azure resource with an Azure-managed credential |
| `notActions` / `notDataActions` | Permissions subtracted from a role (not a deny) |
| Object ID (principal ID) | A principal's ID inside a tenant; used in role assignments |
| OBO (on-behalf-of) | Exchanging a user's token for a downstream token that still represents the user |
| OAuth 2.0 / OpenID Connect | The authorisation / sign-in protocols Entra ID uses |
| PIM | Privileged Identity Management: just-in-time, time-bound admin roles |
| `principalType` | Field on a role assignment (User/Group/ServicePrincipal) that avoids replication-delay errors |
| RBAC | Role-based access control: Azure's authorisation system |
| Role assignment | Principal + role definition + scope |
| Role definition | Named list of permissions, identified by a permanent GUID |
| Scope | Where an assignment applies: management group, subscription, resource group, resource |
| Security principal | Anything that can be granted access: user, group, service principal, managed identity |
| Service principal | An application's identity instance in a tenant (shown as an Enterprise application) |
| `Sites.Selected` | Graph permission granting access only to SharePoint sites an admin selects |
| Tenant | One organisation's Entra ID directory |
| UPN | User principal name: the sign-in name |
| User Access Administrator | Azure role that can grant access but not manage resources |
| Workload identity federation | Secret-less sign-in for external workloads (e.g. GitHub Actions) via OIDC trust |

---

## 14. Sources

Microsoft Learn pages used to verify this doc (read 2026-11-30):
- Azure RBAC overview: https://learn.microsoft.com/en-us/azure/role-based-access-control/overview
- Azure roles vs Entra roles, and Global Administrator elevation: https://learn.microsoft.com/en-us/azure/role-based-access-control/rbac-and-directory-admin-roles
- RBAC troubleshooting (propagation, managed-identity caching, PrincipalNotFound): https://learn.microsoft.com/en-us/azure/role-based-access-control/troubleshooting
- Managed identity best practices (system vs user-assigned, pre-authorisation, caching): https://learn.microsoft.com/en-us/entra/identity/managed-identities-azure-resources/managed-identity-best-practice-recommendations
- Functions identity-based connections (`AzureWebJobsStorage__*`, minimum storage roles): https://learn.microsoft.com/en-us/azure/azure-functions/manage-connections?pivots=functions-auth-identity&tabs=host
- `DefaultAzureCredential` (Python): https://learn.microsoft.com/en-us/python/api/azure-identity/azure.identity.defaultazurecredential?view=azure-python
- Disable local authentication (Foundry Tools / AI Services) and the built-in policy: https://learn.microsoft.com/en-us/azure/ai-services/disable-local-auth
- Azure AI Search RBAC (Owner can't query; admin-key retrieval warning): https://learn.microsoft.com/en-us/azure/search/search-security-rbac

**From our own deployment (2026-11-30):** role definitions (`az role definition list`); your role assignments and Entra directory role; Search `authOptions`/`disableLocalAuth`; managed identity types; Lab L4 results (key listing refused; token call 200); decoded token claims (names and safe values only).

**Stated from general knowledge, not re-verified for this doc** (check before quoting precisely): Entra access-token lifetime range (60–90 minutes); `Sites.Selected` behaviour; PIM needing Entra ID P2 and Conditional Access needing P1; deny assignments being created only by Azure features; Reader not covering `list…/action` operations.
