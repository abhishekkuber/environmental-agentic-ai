"""Connect to Azure SQL with an Entra token (no passwords, D-037), for code that runs as a service.

WHAT: `connect()` gets a token for Azure SQL from DefaultAzureCredential (your `az login` on the laptop,
      the Function App's managed identity in Azure) and hands it to the ODBC driver.
WHY:  the data loaders (`data/loaders/load_sql_azure.py`) wait up to 3 minutes for a paused database,
      which is right for a one-off load but wrong for a tool: a tool must answer quickly or report
      "unavailable" so the agent can retry or hand the case to a person (T12, A8). So this version
      tries once with a short timeout and lets the caller decide.
TESTS: no unit test (the code that uses it is tested with fake connections).
  Checked live in A2 (2026-12-07): the tools' SQL registry answered through it.
Exercise content: fictional data.
"""
from __future__ import annotations

import os
import struct

import pyodbc
from azure.identity import DefaultAzureCredential

SQL_COPT_SS_ACCESS_TOKEN = 1256   # ODBC "pre-connect attribute" number for passing an Entra access token
_cred = DefaultAzureCredential(exclude_interactive_browser_credential=True)


def connect(server: str | None = None, database: str | None = None, timeout_s: int = 15) -> pyodbc.Connection:
    """One connection attempt. Server and database default to the SQL_SERVER / SQL_DATABASE settings
    that Bicep puts on the Function Apps (infra/main.bicep, app settings)."""
    server = server or os.environ["SQL_SERVER"]
    database = database or os.environ["SQL_DATABASE"]
    token = _cred.get_token("https://database.windows.net/.default").token
    raw = token.encode("utf-16-le")                       # the driver wants the token as UTF-16 bytes ...
    token_struct = struct.pack(f"<I{len(raw)}s", len(raw), raw)   # ... prefixed with its length
    cs = (f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=tcp:{server},1433;DATABASE={database};"
          f"Encrypt=yes;TrustServerCertificate=no;Connection Timeout={timeout_s}")
    return pyodbc.connect(cs, attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct}, autocommit=True)
