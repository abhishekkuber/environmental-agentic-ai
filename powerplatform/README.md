# powerplatform/

The Power Platform part of UC1 (Part F; D-016, D-068, D-109 to D-114): Dataverse tables, approval flows, and the exported solution.

| File | What it does | Why |
|---|---|---|
| `dataverse_tables.py` | Creates the publisher `tmpermits` (prefix `tm`), the solution `PermitsUC1` and the tables `tm_permitcase`, `tm_reviewdecision`, `tm_reviewfeedback` through the Dataverse Web API; `plan` reads, `--apply` creates what's missing | Case management lives in Dataverse and is written only by the workflow after approval (brief data table; D-017, D-110). A script, so the tables can be rebuilt and reviewed (§5.2) |
| `PermitsUC1/` (F6) | The solution exported and unpacked with `pac` | §5.1 item 3: the Power Platform export in the repo |

**Environment:** a Power Platform trial environment with Dataverse (D-068, R-12), India; its address is in the local `.env` as `POWERPLATFORM_ENV_URL`. Sign-in: the Azure CLI (`az login`) for the script, `pac auth create` for `pac`. No secrets.

**Run:** `python -m powerplatform.dataverse_tables` (plan), then `--apply`.

Exercise content: fictional data.
