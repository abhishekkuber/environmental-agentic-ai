# powerplatform/

The Power Platform part of UC1: Dataverse tables, the approval flows (Part F; D-016, D-068, D-109 to D-120), the officer copilot in Copilot Studio with its connector and its flow to the approval (Part G; D-121 to D-127), and the exported solution that holds them all.

| File | What it does | Why |
|---|---|---|
| `dataverse_tables.py` | Creates the publisher `tmpermits` (prefix `tm`), the solution `PermitsUC1` and the tables `tm_permitcase`, `tm_reviewdecision`, `tm_reviewfeedback` through the Dataverse Web API; `plan` reads, `--apply` creates what's missing | Case management lives in Dataverse and is written only by the workflow after approval (brief data table; D-017, D-110). A script, so the tables can be rebuilt and reviewed (§5.2) |
| `solution.py` | `unpack`: exports `PermitsUC1` with `pac`, unpacks it, and swaps every tenant-specific value for a placeholder (`{{TENANT_NAME}}`, `{{SQL_SERVER}}`, `{{GROUP_DEPT_AIR}}`…); the real values go to `.env` as `PP_*`. `pack`: puts the values back from `.env` and builds a zip to import | §5.1 item 3 (Power Platform export) and §5.2 (rebuildable): the flows exist only in the environment until exported. Tenant values stay out of the repo (CLAUDE.md), and the same files import into another tenant with that tenant's `.env` |
| `PermitsUC1/` | The unpacked solution, with placeholders: `Workflows/` (the flows **Case ready**, **Review and approval** with the department guard, and **Send to approval**, as JSON), `Entities/` (the three tables, their forms and views), `bots/` and `botcomponents/` (the agent **Permits officer copilot**: settings, instructions, its three tools, the topics), `Connectors/` (the custom connector **Permits copilot tools**: definition and sign-in settings, **no secret**), `Other/` (solution manifest, relationships) | Everything as built and tested (WF-001, TS-006, CP-001), under version control |
| `evidence.py` | `dataverse`: every row of the three tables; `runs`: the flows' 28-day run history; both to `eval/results/` as JSON, sign-in names cut at "@", web addresses reduced to their path (read-only) | Keeps what only the environment holds once the trial ends (R-20, BF-V38) |
| `copilot_openapi.py` | Generates the connector's Swagger 2.0 description from the copilot tools' contracts (`--write`, `--check`, `--import-copy`) | The connector describes exactly what `func-tools` accepts (D-121); generated, so it can't drift from the code |
| `copilot/` | The readable sources of the agent: `instructions.md` (1.0.4; the agent runs the pasted copy, and the export in `PermitsUC1/` is refreshed at the next solution export), `review-and-submit.topic.yaml` and `on-error.topic.yaml` (the topics' code view), `topics.md` (the design with traced cases), `tools-connector.swagger.json` | Reviewable outside the export; the export's `botcomponents/` holds the same text as stored (checked at each export) |

**Environment:** a Power Platform trial environment with Dataverse (D-068, R-12; expires about 9 Jan 2027), India; its address is in the local `.env` as `POWERPLATFORM_ENV_URL`. Sign-in: the Azure CLI (`az login`) for the scripts, `pac auth create` for `pac`. No secrets anywhere.

## Refresh the export (after changing a flow in the portal)

```bash
python -m powerplatform.solution unpack      # export → placeholders → powerplatform/PermitsUC1/; values → .env (PP_*)
pytest tests/test_solution_placeholders.py   # nothing tenant-specific left
```

On this laptop `pac` needs `DOTNET_ROOT=/opt/homebrew/opt/dotnet/libexec` (the script sets it if missing).

## Rebuild in a clean environment

Steps 1 to 5 rebuild the approval (Part F); steps 6 to 9 add the copilot (Part G).


1. **Prerequisites** (each recorded in `docs/logs/02` and `07`): a Power Platform environment with Dataverse; a Power Automate Premium licence for the flow owner (Approvals, Word Online, SQL are premium connectors); the Azure resources from `infra/` (Azure SQL with `infra/sql/review_queue.sql` and `record_decision.sql` applied); the SharePoint site `Permits` with the libraries `Drafts`, `Archive`, `Templates`, the folder `Drafts/_work` (owners only) holding a sample `letter.docx` (any decision letter v1.1), and the department folders; the Entra groups `grp-dept-air`, `grp-dept-groundwater`, `grp-role-reviewer`, `grp-role-sectionhead` (`infra/entra/`).
2. **Values:** fill the `PP_*` keys in `.env` (names in `.env.example`) for the new tenant: tenant name, admin user, SQL server, the four group object IDs, the site's `<site collection id>,<web id>`, the Graph drive IDs of `Drafts` and `Archive`, the item ID of `Drafts/_work/letter.docx`, and for the copilot: the tenant ID, the client IDs of `app-permits-copilot-connector-dev` and `app-permits-tools-api-dev`, and the `func-tools` app name.
3. **Pack:** `python -m powerplatform.solution pack --out PermitsUC1.zip`.
4. **Import:** `pac auth create --environment <env url>`, then `pac solution import --path PermitsUC1.zip` (or make.powerapps.com → Solutions → Import solution). Import asks for a **connection** for each connector (Dataverse, SQL Server with Microsoft Entra sign-in, SharePoint, Teams, Approvals, Office 365 Outlook, Microsoft Entra ID, Word Online): create each signed in as the flow owner (D-109).
5. **After import:** leave **Case ready** off except during sessions (D-115, R-17); **Review and approval** and **Send to approval** stay on (they only run when started). In **Review and approval** → details → **Run only users** → **Edit**, set every connection to **Use this connection** (a child flow can't ask its caller for connections). Run Test 1 from `docs/learning/11b Power Automate.md` §4 to check.
6. **Copilot prerequisites** (02, 07): a **Copilot Studio** tenant trial and **User License** trial, with a User License for the admin and each officer; `func-tools` deployed (0.13.3 or later: instructions 1.0.4 need `work_queue_message`); `make sql-copilot` (views, `audit.record_copilot_event`, role `copilot_reader`); the tools API's app roles and group assignments (`infra/entra/app-tools-api.sh roles`, `assign-groups`); the connector app (`infra/entra/app-copilot-connector.sh create`, `consent`).
7. **Connector secret (the admin, in the portal; never in the repo, D-122):** Entra admin center → **App registrations** → `app-permits-copilot-connector-dev` → **Certificates & secrets** → **New client secret** (30 days). Then make.powerautomate.com → **Custom connectors** → **Permits copilot tools** → **Edit** → **Security** → paste it into **Client secret** → **Update connector**. Copy the **Redirect URL** shown there and run `infra/entra/app-copilot-connector.sh redirect <url>`. Share the connector with the officers as **Can view** (BF-G10).
8. **Agent:** in Copilot Studio open **Permits officer copilot** with **Open classic experience** (the standard harness; the new one has no topics, BF-G08). Check: model **GPT chat latest**, generative orchestration on, web search and general knowledge off, **Authenticate with Microsoft**; the three tools present, **Submit review** set to "only when referenced by topics". Add the officers as **editors** (the test pane is the only channel, D-004). If a tool's inputs look wrong, delete and re-add the tool rather than adding inputs by hand (BF-G17).
9. **Check:** as `reviewer.air`, run CP-001's steps (`docs/logs/06`): a summary, then Review and submit on a case with a decision letter → "Submitted. Approval sent to …". After any change by another editor, reload and start a new test session (BF-G23).

## After the trial

The Microsoft 365 trial ended on 2026-12-26 (Teams, Outlook, the officers' sign-ins), and the environment's own trial ends about 2027-01-09 (R-20). What remains: this export (checked against the live environment on 2026-12-25: only the platform version differed, and `Case ready` was on live but is kept off here, D-115), the Dataverse rows and flow runs in `eval/results/dataverse-2026-12-25.json` and `flow-runs-2026-12-25.json`, and the summary in `submission/Appendix/Power Platform.md`. To run it again, rebuild in a new tenant with the steps above.

Known difference: the live connector's output schema shows a default `tool_version` of 0.10.1, the generated one 0.11.0 (display only; the connector is not re-uploaded for it, BF-G15; 0.11.0 changed `extract_document` only, not the copilot tools).

Exercise content: fictional data.
