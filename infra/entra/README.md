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

Status and IDs: `docs/logs/02 Environment and Setup Log.md`, `docs/logs/07 Identity and Access Record.md` §5.1. Explained from zero: `docs/learning/02 Identity and Access.md` §3, §8.
