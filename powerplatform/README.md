# powerplatform/

The Power Platform part of UC1 (Part F; D-016, D-068, D-109 to D-120): Dataverse tables, the two approval flows, and the exported solution that holds them.

| File | What it does | Why |
|---|---|---|
| `dataverse_tables.py` | Creates the publisher `tmpermits` (prefix `tm`), the solution `PermitsUC1` and the tables `tm_permitcase`, `tm_reviewdecision`, `tm_reviewfeedback` through the Dataverse Web API; `plan` reads, `--apply` creates what's missing | Case management lives in Dataverse and is written only by the workflow after approval (brief data table; D-017, D-110). A script, so the tables can be rebuilt and reviewed (§5.2) |
| `solution.py` | `unpack`: exports `PermitsUC1` with `pac`, unpacks it, and swaps every tenant-specific value for a placeholder (`{{TENANT_NAME}}`, `{{SQL_SERVER}}`, `{{GROUP_DEPT_AIR}}`…); the real values go to `.env` as `PP_*`. `pack`: puts the values back from `.env` and builds a zip to import | §5.1 item 3 (Power Platform export) and §5.2 (rebuildable): the flows exist only in the environment until exported. Tenant values stay out of the repo (CLAUDE.md), and the same files import into another tenant with that tenant's `.env` |
| `PermitsUC1/` | The unpacked solution, with placeholders: `Workflows/` (the flows **Case ready** and **Review and approval** as JSON), `Entities/` (the three tables, their forms and views), `Other/` (solution manifest, relationships) | The flows as built and tested (WF-001), under version control |

**Environment:** a Power Platform trial environment with Dataverse (D-068, R-12; expires about 9 Jan 2027), India; its address is in the local `.env` as `POWERPLATFORM_ENV_URL`. Sign-in: the Azure CLI (`az login`) for the scripts, `pac auth create` for `pac`. No secrets anywhere.

## Refresh the export (after changing a flow in the portal)

```bash
python -m powerplatform.solution unpack      # export → placeholders → powerplatform/PermitsUC1/; values → .env (PP_*)
pytest tests/test_solution_placeholders.py   # nothing tenant-specific left
```

On this laptop `pac` needs `DOTNET_ROOT=/opt/homebrew/opt/dotnet/libexec` (the script sets it if missing).

## Rebuild in a clean environment

1. **Prerequisites** (each recorded in `docs/logs/02` and `07`): a Power Platform environment with Dataverse; a Power Automate Premium licence for the flow owner (Approvals, Word Online, SQL are premium connectors); the Azure resources from `infra/` (Azure SQL with `infra/sql/review_queue.sql` and `record_decision.sql` applied); the SharePoint site `Permits` with the libraries `Drafts`, `Archive`, `Templates`, the folder `Drafts/_work` (owners only) holding a sample `letter.docx` (any decision letter v1.1), and the department folders; the Entra groups `grp-dept-air`, `grp-dept-groundwater`, `grp-role-reviewer`, `grp-role-sectionhead` (`infra/entra/`).
2. **Values:** fill the `PP_*` keys in `.env` (names in `.env.example`) for the new tenant: tenant name, admin user, SQL server, the four group object IDs, the site's `<site collection id>,<web id>`, the Graph drive IDs of `Drafts` and `Archive`, and the item ID of `Drafts/_work/letter.docx`.
3. **Pack:** `python -m powerplatform.solution pack --out PermitsUC1.zip`.
4. **Import:** `pac auth create --environment <env url>`, then `pac solution import --path PermitsUC1.zip` (or make.powerapps.com → Solutions → Import solution). Import asks for a **connection** for each connector (Dataverse, SQL Server with Microsoft Entra sign-in, SharePoint, Teams, Approvals, Office 365 Outlook, Microsoft Entra ID, Word Online): create each signed in as the flow owner (D-109).
5. **After import:** leave **Case ready** off except during sessions (D-115, R-17); **Review and approval** stays on (it only runs when started). Run Test 1 from `docs/learning/11b Power Automate.md` §4 to check.

Exercise content: fictional data.
