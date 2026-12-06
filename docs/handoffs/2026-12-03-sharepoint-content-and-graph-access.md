---
status: Done
created: 2026-12-03
drafted_by: Claude Code, at the user's request (split out of Part E of handoff 2026-11-30-data-load-and-index)
decisions: [D-033, D-037, D-040, D-048 (accepted 2026-12-04: option 1)]
brief: [§2.4 principle 3, §2.6, §3.9, §3.10, BR-1.7, FR-1.7, FR-1.18, §5.2]
blocks: Parts C, D, F of handoff 2026-11-30-data-load-and-index (rule ingestion reads the documents from SharePoint)
---

# Handoff: SharePoint content and Microsoft Graph access for build scripts

## Background: why SharePoint is in the path at all

**What the brief says.** The brief (§3.9, "Data and knowledge sources") names a store for each kind of data:

| Data | Store the brief names | What the brief adds |
|---|---|---|
| Rule corpus (regulations, guidelines, standards) | **SharePoint, indexed to AI Search** | Chunk by clause; keep version and effective-date metadata; exclude superseded versions by filter |
| Application packs | **SharePoint** | Scanned items included; treat content as untrusted |
| Decision-pack and letter templates | **SharePoint** | Versioned |
| Precedents | AI Search | Context only |
| Registry | Azure SQL | Read-only views for agents (done, handoff Part B) |

Further requirements built on that:
- **§3.10 Integration:** SharePoint Online, read and write, "Microsoft Graph or connector", with "site permissions by department; sensitivity labels honoured".
- **BR-1.7** (§3.6, Should): "Policy owners must be able to publish and supersede rule documents **without developer help**."
- **FR-1.18** (§3.7, Should): an admin view to upload, version, supersede and re-index rule documents; "a new version is searchable within 15 minutes; the old version is excluded".
- **§3.9 RAG requirements:** the pipeline must handle new, updated and superseded documents and **show index freshness**.

**What that means for the design.**
- **SharePoint is the system of record for rules; AI Search is a copy built from it.** A policy owner (`policy.owner`, in `grp-role-policy`) publishes a new rule version in the SharePoint **Rules** library, where they already have Contribute rights (D-033; 07 §5.2). Ingestion then reads the library and updates the index. That is how BR-1.7 ("without developer help") and FR-1.18 can work at all.
- If the index were built from the laptop's `data/output/` files instead, the demo would skip the brief's data flow, and there would be nothing to measure freshness against (§3.9 RAG).
- Templates must be **versioned** (§3.9). SharePoint libraries keep version history.
- Application packs arrive later through the intake API into SharePoint (FR-1.1, Phase 3). They are **not** part of this handoff.

**Why a build script needs its own Entra identity (an app registration).**
- Code reaches SharePoint files through **Microsoft Graph**, Microsoft's single API for Microsoft 365 data (§3.10 names it).
- Graph only accepts a token issued to a **registered application** that holds a SharePoint (Sites) permission.
- **Managed identities** (what our Function Apps use, D-037) exist only for code running *inside* Azure. The upload and ingestion scripts run on the builder's laptop, so they need an **app registration**: an Entra record that describes the app and the permissions it may ask for (learning note 02 §3).
- No secret is needed. The app is a "public client": the script shows a **device code**, the builder signs in in a browser, and the script acts **as the builder** (delegated permission). Whatever the app may do is intersected with what the signed-in user may do.

**Why not upload by hand?** A manual upload works once, but Part C0 (ingestion) still needs code to *read* the library through Graph, and FR-1.18 re-indexing needs it again. Doing it by script also keeps the environment rebuildable from the repo (§5.2). The user chose the script route (handoff 2026-11-30, E2 = (a), 2026-12-03).

## Decision needed (proposed D-048): how much SharePoint the app can reach

| | Option | Reach | Setup |
|---|---|---|---|
| **1 (recommended)** | Delegated **`Sites.Selected`** + a **write** grant for this app on the `Permits` site only | Only `Permits`, and never more than the signed-in user. Microsoft: "the application can never exceed the user's permissions" (Learn, "Overview of Selected permissions in OneDrive and SharePoint") | One-off grant via `POST /sites/{site-id}/permissions`, which needs **`Sites.FullControl.All`** and a SharePoint Administrator or higher who is a member of the site (Learn, "Create permission"). Add that scope temporarily, grant, then remove it and revoke its consent |
| 2 | Delegated **`Sites.ReadWrite.All`** | Every site the signed-in user can reach. The builder is Global Admin, so effectively the whole tenant | Create, consent, done |

**Why option 1:** least privilege (§2.4 principle 3). It matches the plan in 07 §5.2 and the learning note, and the intake Function App will later use the same `Sites.Selected` pattern (application mode, managed identity).

**Not verified yet (check in step G1):** the Sites.Selected row of the Graph permissions reference (the delegated column), and whether a device-code public client can upload with it. If either fails, STOP and report; option 2 becomes the fallback, as a recorded decision.

## Goal
1. An app registration for build scripts (`app-permits-ingest-dev`), no secret, created by a script in the repo.
2. Its SharePoint access limited per D-048.
3. Rule documents (DOCX + PDF) and template examples in the **Rules** and **Templates** libraries of the `Permits` site, with versioning on.
4. Evidence that department permissions (D-033) are unchanged.

## Before you start
- Read `docs/logs/00 Project Index.md` and handoff 2026-11-30-data-load-and-index (Result section: state of Azure as of 2026-12-03).
- `az login` as the admin; `.venv` with requirements.
- `data/output/` exists (`make all` if not; seed 20261125, byte-identical rebuild).
- ~~**STOP: ask the user for D-048 (option 1 or 2)** and record it in 01.~~ Done 2026-12-04: **option 1**, recorded in 01.

## Steps

### G. App registration and Graph access (D-048)
**G1. Verify on Microsoft Learn:** delegated `Sites.Selected` (permissions reference); device code flow for a public client.

**G2. `infra/entra/app-ingest.sh`** (idempotent, in the repo; Entra objects can't be created by our Bicep):
- `az ad app create --display-name app-permits-ingest-dev --is-fallback-public-client true --sign-in-audience AzureADMyOrg` (no secret, no certificate).
- Required delegated Graph permission: `Sites.Selected` (option 1) or `Sites.ReadWrite.All` (option 2), looked up by name from the Graph service principal, not hard-coded.
- Create its service principal.
- **STOP: show the commands, wait for yes.** Then run, and grant admin consent (`az ad app permission admin-consent`), also after a yes.

**G3. Option 1 only: site grant.**
- Temporarily add delegated `Sites.FullControl.All`; **STOP, ask**; consent.
- Get the site ID (`GET /sites/{tenant}.sharepoint.com:/sites/Permits`).
- `POST /sites/{site-id}/permissions` with `roles: ["write"]` and the app's client ID.
- Remove `Sites.FullControl.All` from the app and revoke its consent grant. **STOP, ask** before each change.
- Verify: `GET /sites/{site-id}/permissions` lists the app with `write`, and the app's consented scopes no longer include FullControl.

**G4. `src/common/graph_client.py`:** a small helper that gets a delegated token with `azure-identity`'s `DeviceCodeCredential` (client ID from an environment variable or `infra/outputs-dev.json`-style config, never a secret), with a local token cache so the builder signs in once per session.

### E. SharePoint content (moved here from handoff 2026-11-30, Part E)
**E1. What goes where:**
- `data/output/rules/docx/*.docx` (8) and `data/output/rules/pdf/*.pdf` (8) → **Rules** library, matching `source_path` in `chunks.jsonl` (e.g. `Rules/RD-01_v1.docx`).
- `data/output/templates/examples/*` (9) → **Templates** library.

**E2. `src/sharepoint/upload.py`:** uploads through Graph (`PUT /drives/{drive-id}/root:/{path}:/content`; files are small, so no upload sessions are needed). Re-running with unchanged files is a no-op (compare SHA-256 with the SharePoint copy, or `size` + `file.hashes` if available).

**E3. Versioning** (brief §3.9 "Templates: versioned"; FR-1.18): confirm major versioning is on for Rules and Templates via Graph or library settings. If it's off, STOP and ask before turning it on; record in 02.

**E4. Verify:**
- The file list in each library matches the source folders (names; SHA-256 of downloaded copies).
- A rule PDF carries the footer "Exercise content: fictional data."
- Department permissions are unchanged: `reviewer.gw` still can't open `Applications/air_industrial` (D-033).

## Stop points
1. D-048 choice (before anything).
2. Creating the app registration; admin consent (G2).
3. Option 1: adding and removing `Sites.FullControl.All`; the site grant (G3).
4. Turning on library versioning, if it's off (E3).
5. Anything Microsoft Learn contradicts (G1).

## Done when
- D-048 recorded; `app-permits-ingest-dev` exists with no secret and only the chosen permission (verified).
- Option 1: the app has `write` on `Permits` only; no FullControl left.
- Rules (16 files) and Templates (9 files) uploaded, hashes match, versioning on.
- Department permissions unchanged.
- Then Parts C, D, F of handoff 2026-11-30-data-load-and-index can continue (C0 reads the Rules library with this app).

## Record
- **01:** D-048.
- **02:** app registration (name, client ID, no secret), consent, site grant, uploads, versioning.
- **07:** §5.1 (app registration and its Graph permission), §5.2 (service access row: Implemented for this app), change history.
- **03:** what was uploaded, with hashes.
- **04:** one line. **00:** next steps.
- `infra/README.md` (or `infra/entra/README.md`): what the app registration is and why.
- Learning note 02: a short "app registration in practice" addition (WRITING-GUIDE.md).

## Result (filled in by Claude Code)
**Status:** Done (2026-12-06). G1–G4 and E1–E4 done.

- **D-048:** option 1 (accepted 2026-12-04). **D-050** (new): browser sign-in instead of device code.
- **G1:** Learn confirmed delegated `Sites.Selected`, the intersect rule, and the site-grant requirements (`Sites.FullControl.All`, SharePoint admin or higher, site member: admin is owner of `Permits`). Graph in the tenant lists delegated `Sites.Selected` as user-consent and `Sites.FullControl.All` as admin-consent.
- **G2:** `infra/entra/app-ingest.sh create` + `consent`: `app-permits-ingest-dev`, client ID `b15c06b2-6470-44ef-9a22-3ae757f83e5b`, public client, 0 secrets, 0 certificates, delegated `Sites.Selected`, tenant consent. Fixed: `az ad app permission add` doesn't check for duplicates (script now checks first).
- **G3:** first try by device code blocked by **security defaults** (AADSTS530035, sign-in log) → D-050: redirect URI `http://localhost`, `InteractiveBrowserCredential`. Second try: `fullcontrol-on` → `src/sharepoint/grant_site.py` (grant `write` on `Permits`, before: no apps; after: our app, `write`) → `fullcontrol-off`. FullControl was switched off between attempts too.
- **Proof:** the cached token still carried `Sites.FullControl.All` (issued tokens keep their scopes until expiry, ~1 h), so the first check reached the root site. With a fresh token (`scp` = `Sites.Selected`): `Permits` 200, root site 403. `graph_client.py` now fetches a fresh token at the start of every run.
- **G4:** `src/common/graph_client.py` (browser sign-in, keychain token cache, account record in `~/.permits/`).
- **E1–E2:** `src/sharepoint/upload.py` (`--plan`, `--one`, all, `--verify`). `--one` proved that delegated `Sites.Selected` can **write**. 25 files uploaded: `Rules` 16, `Templates` 9, at library top level (matches `source_path` in `chunks.jsonl`).
- **Issue found and fixed:** SharePoint writes its own metadata into `.docx` files ("property promotion": `customXml/`, `docProps/`), so byte comparison failed for all 11 DOCX and the skip check re-uploaded `RD-01_v1.docx` (now SharePoint version 2.0, same content). Word files are now compared by their `word/` parts; PDF and JSON by exact bytes. Also fixed: the Graph helper parsed `.json` downloads as JSON (now `raw=True`).
- **Verify:** 25/25 match; footer "Exercise content: fictional data." present in a downloaded rule PDF; re-run uploads 0, skips 25.
- **E3:** versioning was already on: `Rules` and `Templates` both **Create major versions**, limit **500** (admin, Library settings). Nothing changed, so stop point 4 didn't arise.
- **E4 sign-in issue:** `reviewer.gw`'s first browser sign-in was blocked by security defaults (AADSTS530035, 4 attempts: SharePoint, admin portal, OfficeHome). Cause: no MFA registered, and the sign-in was judged unsafe, so even MFA registration (aka.ms/mysecurityinfo) was refused. `intake.air` and `reviewer.air` had registered without trouble. Resolved by the admin in Identity Protection (risky users); MFA then registered. Lesson in `docs/learning/02` §8.
- **Code:** inline teaching comments added to `graph_client.py`, `grant_site.py`, `upload.py` (no behaviour change; `--plan` re-run OK).
- **E4 department check:** as `reviewer.gw` (Groundwater), `Rules` opens and files are readable; `Applications/air_industrial` is refused (D-033). Department permissions unchanged by this handoff.
