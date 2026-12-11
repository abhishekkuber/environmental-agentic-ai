# infra/entra: Entra ID objects that Bicep doesn't create

Our Bicep (`infra/main.bicep`) builds the Azure resources. App registrations and their Microsoft Graph permissions live in Entra ID, outside the resource group, so they're scripted here instead. That keeps them rebuildable from the repo (brief §5.2). Exercise content: fictional data.

## `app-ingest.sh`: the build-script app (D-048)

**What it is:** `app-permits-ingest-dev`, an app registration the laptop scripts use to upload to and read from SharePoint through Microsoft Graph (brief §3.10). The scripts are `src/sharepoint/upload.py`, and later rule ingestion (data-load handoff, Part C).

**Why an app registration:** Graph only accepts calls from a registered app. Managed identities exist only for code running inside Azure, and these scripts run on the builder's laptop.

**Why it's safe (least privilege, §2.4 principle 3):**
- **Public client:** no secret or certificate. It proves itself through the person who signs in, in the browser; the token can only return to `http://localhost` on the same machine (D-050: device code is blocked by the tenant's security defaults).
- **Delegated `Sites.Selected`:** the app acts as the signed-in user, never with more than they have, and reaches **no site** until one is granted.
- **Site grant:** `write` on the `Permits` site only.

**Steps** (each looks first and changes only what's missing, so all are safe to re-run):

| Step | What it does | Changes |
|---|---|---|
| `status` | Shows the app, its secrets (0), requested permissions and consent | Nothing |
| `create` | Creates the app registration (public client, this tenant only, redirect `http://localhost`), requests `Sites.Selected`, creates the service principal, writes `outputs-entra.json` | Entra |
| `consent` | Approves `Sites.Selected` for the tenant (a consent grant) | Entra |
| `fullcontrol-on` | **Temporary:** also approves `Sites.FullControl.All`, which is required to make the site grant | Entra |
| `fullcontrol-off` | Removes `Sites.FullControl.All` again; consent back to `Sites.Selected` only | Entra |

**The site grant** (`src/sharepoint/grant_site.py`) runs between `fullcontrol-on` and `fullcontrol-off` and adds `write` on `Permits` for this app. Verified: with `Sites.Selected` only, `Permits` answers 200 and the root site 403.

**`outputs-entra.json`** holds the client ID, tenant and site address. A client ID identifies the app; it isn't a credential.

**Undo everything:** `az ad app delete --id <clientId>` removes the app, its service principal and its consent.

## `app-intake-api.sh`: the intake API's registration (Part B B3a, D-062)

**What it is:** `app-permits-intake-api-dev`, the "door" Entra checks callers against before `func-intake` sees a request (brief §3.7 FR-1.1). It exposes app role `Submission.Submit` (for people and apps) and scope `user_impersonation`.

**Why:** the API takes no function keys (D-037). Only a token carrying `Submission.Submit` is let in, and **assignment required** means Entra refuses to issue one to anyone not assigned. Today only the admin is assigned, standing in for the portal.

| Step | What it does | Changes |
|---|---|---|
| `status` | Shows the app, its role, scope, assignments | Nothing |
| `create` | Creates the registration and service principal, sets identifier `api://<client ID>`, the role and scope, pre-authorises the Azure CLI, writes `outputs-intake-api.json` | Entra |
| `assign` | Turns on assignment required; assigns the signed-in admin the role | Entra |

Note: tokens are version 2, so their `aud` is the bare client ID, not `api://…`. Easy Auth in B4 accepts both.

## `app-tools-api.sh`: the tools API's registration (Part D D1a, D-054)

**What it is:** `app-permits-tools-api-dev`, the tools' door and guest list: Entra checks callers against it before `func-tools` sees a request. It exposes app role `Tools.Invoke` (for people and apps) and scope `user_impersonation`.

**Why:** the tools read case data, registry records and documents, so only the agents and the platform team may call them (brief §2.6, §3.10, §3.11). No function keys (D-037). With **assignment required**, Entra issues a token only to identities assigned `Tools.Invoke`: today the admin (smoke tests), from D5 the hosted agents' own identities. This is the **inbound** side. The **outbound** side (who the tools are when they call SQL, Search, SharePoint, Foundry) is the managed identity `id-func-tools-dev`, made by Bicep.

| Step | What it does | Changes |
|---|---|---|
| `status` | Shows the app, its role, scope, assignments | Nothing |
| `create` | Creates the registration and service principal, sets identifier `api://<client ID>`, the role and scope, pre-authorises the Azure CLI, turns on assignment required, writes `outputs-tools-api.json` | Entra |
| `assign` | Assigns the signed-in admin the role | Entra |

## `grant-graph-mi.sh`: a Graph role for a managed identity (Part B B3b)

**What it does:** `grant-graph-mi.sh <identity> status|grant|revoke` gives a function's managed identity the Microsoft Graph application role `Lists.SelectedOperations.Selected`. That role opens **no list** until one is granted by name (`src/sharepoint/grant_list.py`, run inside the `app-ingest.sh fullcontrol-on/off` window). Used for `id-func-intake-dev` (write on `Applications`, D-064) and `id-func-tools-dev` (read, D-058).

**Undo:** `grant-graph-mi.sh <identity> revoke`; `az ad app delete --id <clientId>` for the registration.

Status and IDs: `docs/logs/02 Environment and Setup Log.md`, `docs/logs/07 Identity and Access Record.md` §5.1. Explained from zero: `docs/learning/02 Identity and Access.md` §3, §8.

## `group-env.sh` (Part F, F0)
Creates `grp-env-permits`, the required security group of the Power Platform trial environment (D-068): the admin, intake officers, reviewers and section heads, so approvers can answer Teams approvals there. Re-runnable; looks up the tenant domain live. Department access stays in SQL, SharePoint and the tools.
