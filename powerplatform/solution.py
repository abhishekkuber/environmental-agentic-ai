"""Export the PermitsUC1 solution into the repo with placeholders, and pack it back for import (Part F step F6).

WHAT: two commands around Microsoft's Power Platform CLI (`pac`):
        unpack   pac solution export (unmanaged) → pac solution unpack → every tenant-specific value in the files is
                 replaced by a named placeholder → powerplatform/PermitsUC1/ (replaced each time). The real values
                 are written to .env as PP_* keys (git-ignored), so `pack` can put them back.
        pack     copies powerplatform/PermitsUC1/ to a temporary folder, puts the PP_* values from .env back, and
                 runs pac solution pack → a zip ready for `pac solution import` (or the portal's Import).
      The placeholders and where unpack finds each real value:
        {{TENANT_NAME}}            infra/entra/outputs-entra.json `tenant` (e.g. <name>.onmicrosoft.com → <name>):
                                   the SharePoint host and the users' sign-in names (any letter case)
        {{ADMIN_USER}}             `az account show` (the admin who owns the flows; the overdue message goes there)
        {{SQL_SERVER}}             infra/outputs-dev.json `sqlServerFqdn`
        {{GROUP_DEPT_AIR}} …       `az ad group show` for grp-dept-air, grp-dept-groundwater, grp-role-reviewer,
                                   grp-role-sectionhead (D-116)
        {{SITE_IDS}}               the SharePoint site's "<site collection id>,<web id>" (Word Online steps)
        {{DRIVE_DRAFTS}}, {{DRIVE_ARCHIVE}}   the libraries' Graph drive IDs (Word Online steps)
        {{WORK_LETTER_ID}}         the item ID of Drafts/_work/letter.docx (D-120: the file Populate fills)
        {{TENANT_ID}}              `az account show` tenantId (Part G: the connector's sign-in settings)
        {{CONNECTOR_APP_ID}}       infra/entra/outputs-copilot-connector.json `clientId` (the connector's app, D-122)
        {{TOOLS_API_APP_ID}}       infra/entra/outputs-tools-api.json `clientId` (api://<id>/user_impersonation)
        {{TOOLS_FUNCTION_APP}}     infra/outputs-dev.json `toolsFunctionApp` (the connector's host, func-tools)
      SITE_IDS, the two drives and WORK_LETTER_ID are read with Microsoft Graph as app-permits-ingest-dev
      (site-scoped, D-048). The connector's client secret is never in the export (D-122): the admin pastes it
      into the connector after import (powerplatform/README.md).
      After replacing, unpack refuses to finish if any real value, or anything shaped like one (a tenant sign-in
      domain, a Graph drive ID, a SharePoint site ID pair), is still in the files.
WHY:  brief §5.1 item 3 (Power Platform export) and §5.2 (rebuildable from the repo): the flows and tables exist only
      in the trial environment (expires about 9 Jan 2027, R-12) until they are exported. CLAUDE.md keeps
      tenant-specific values out of the repo; placeholders also make the export importable into another tenant,
      whose values go in that tenant's .env. (Solution environment variables would be the Power Platform-native
      way; noted for later, not built.)

TESTS: tests/test_solution_placeholders.py (offline): replacing then restoring gives the original text; letter case
       of the tenant name is handled; the Part G values (tenant ID, app IDs, tools host) are replaced; anything left
       that looks tenant-specific is reported; the committed powerplatform/PermitsUC1/ holds no such value (and none
       of the PP_* values when .env has them), and holds the three flows, the agent and the connector.
       The live export is the check for `unpack` (recorded in 02).
Usage: python -m powerplatform.solution unpack | pack [--out <zip>]
       (pac needs DOTNET_ROOT=/opt/homebrew/opt/dotnet/libexec on this laptop; set here if missing)
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "powerplatform" / "PermitsUC1"
SOLUTION = "PermitsUC1"
GROUPS = {"GROUP_DEPT_AIR": "grp-dept-air", "GROUP_DEPT_GROUNDWATER": "grp-dept-groundwater",
          "GROUP_ROLE_REVIEWER": "grp-role-reviewer", "GROUP_ROLE_SECTIONHEAD": "grp-role-sectionhead"}
KEYS = ["TENANT_NAME", "ADMIN_USER", "SQL_SERVER", *GROUPS, "SITE_IDS", "DRIVE_DRAFTS", "DRIVE_ARCHIVE",
        "WORK_LETTER_ID", "TENANT_ID", "CONNECTOR_APP_ID", "TOOLS_API_APP_ID", "TOOLS_FUNCTION_APP"]
# Shapes that must never be left in the repo copy, whatever the values are.
SUSPECT = {"sign-in domain": re.compile(r"@(?!\{\{)[A-Za-z0-9-]+\.onmicrosoft\.com"),
           "SharePoint host": re.compile(r"//(?!\{\{)[A-Za-z0-9-]+\.sharepoint\.com"),
           "Graph drive ID": re.compile(r"\bb![A-Za-z0-9_-]{20,}"),
           "SharePoint site IDs": re.compile(r"sharepoint\.com,[0-9a-f-]{36},[0-9a-f-]{36}"),
           "Azure SQL server": re.compile(r"sql-permits-[a-z]+-[a-z0-9]{6,}\.database\.windows\.net")}


# ---------- pure functions (tested offline) ----------
def sanitize(text: str, values: dict[str, str]) -> str:
    """Real value → {{KEY}}. Longest values first; the tenant name in any letter case."""
    for key in sorted(values, key=lambda k: -len(values[k])):
        v = values[key]
        if v:
            text = re.sub(re.escape(v), "{{" + key + "}}", text, flags=re.IGNORECASE)
    return text


def restore(text: str, values: dict[str, str]) -> str:
    for key, v in values.items():
        text = text.replace("{{" + key + "}}", v)
    return text


def leftovers(text: str, values: dict[str, str]) -> list[str]:
    """What still looks tenant-specific: a known value, or a known shape."""
    found = [k for k, v in values.items() if v and v.lower() in text.lower()]
    return found + [name for name, rx in SUSPECT.items() if rx.search(text)]


def text_files(folder: Path):
    for p in sorted(folder.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".json", ".xml", ".txt", ".yml", ".yaml", ".html", ".msapp", ""}:
            try:
                yield p, p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


# ---------- live: values, pac ----------
def _env() -> dict[str, str]:
    from dotenv import dotenv_values
    return {k: v for k, v in dotenv_values(ROOT / ".env").items() if v is not None}


def _save_env(values: dict[str, str]) -> None:
    """Write PP_<KEY>=value into .env (git-ignored), replacing older PP_ lines for these keys."""
    path = ROOT / ".env"
    lines = [l for l in path.read_text().splitlines() if not any(l.startswith(f"PP_{k}=") for k in values)]
    lines += [f"PP_{k}={v}" for k, v in values.items()]
    path.write_text("\n".join(lines) + "\n")


def _run(cmd: list[str], **kw) -> str:
    env = {**os.environ}
    env.setdefault("DOTNET_ROOT", "/opt/homebrew/opt/dotnet/libexec")
    env["PATH"] = f"{Path.home() / '.dotnet/tools'}:{env.get('PATH', '')}"
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, **kw)
    if r.returncode != 0:
        raise SystemExit(f"{cmd[0]} {cmd[1]} failed:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r.stdout


def live_values() -> dict[str, str]:
    entra = json.loads((ROOT / "infra/entra/outputs-entra.json").read_text())
    dev = json.loads((ROOT / "infra/outputs-dev.json").read_text())
    v = {"TENANT_NAME": entra["tenant"].split(".")[0],
         "ADMIN_USER": _run(["az", "account", "show", "--query", "user.name", "-o", "tsv"]).strip().split("@")[0],
         "SQL_SERVER": dev["sqlServerFqdn"]["value"],
         "TENANT_ID": _run(["az", "account", "show", "--query", "tenantId", "-o", "tsv"]).strip(),
         "CONNECTOR_APP_ID": json.loads((ROOT / "infra/entra/outputs-copilot-connector.json").read_text())["clientId"],
         "TOOLS_API_APP_ID": json.loads((ROOT / "infra/entra/outputs-tools-api.json").read_text())["clientId"],
         "TOOLS_FUNCTION_APP": dev["toolsFunctionApp"]["value"]}
    for key, name in GROUPS.items():
        v[key] = _run(["az", "ad", "group", "show", "-g", name, "--query", "id", "-o", "tsv"]).strip()
    sys.path.insert(0, str(ROOT))
    from src.common.graph_client import Graph
    g = Graph(["Sites.Selected"])
    site = g.site_id()                                       # "<host>,<site collection id>,<web id>"
    v["SITE_IDS"] = site.split(",", 1)[1]
    drives = {d["name"]: d["id"] for d in g.request("GET", f"/sites/{site}/drives", params={"$select": "id,name"})["value"]}
    v["DRIVE_DRAFTS"], v["DRIVE_ARCHIVE"] = drives["Drafts"], drives["Archive"]
    v["WORK_LETTER_ID"] = g.request("GET", f"/drives/{drives['Drafts']}/root:/_work/letter.docx")["id"]
    return v


def unpack() -> int:
    values = live_values()
    with tempfile.TemporaryDirectory() as tmp:
        zip_ = Path(tmp) / f"{SOLUTION}.zip"
        _run(["pac", "solution", "export", "--name", SOLUTION, "--path", str(zip_), "--overwrite"], cwd=tmp)
        raw = Path(tmp) / SOLUTION
        _run(["pac", "solution", "unpack", "--zipfile", str(zip_), "--folder", str(raw), "--packagetype", "Unmanaged"],
             cwd=tmp)
        problems, counts = [], 0
        for p, text in text_files(raw):
            clean = sanitize(text, values)
            counts += clean != text
            p.write_text(clean, encoding="utf-8")
            problems += [f"{p.relative_to(raw)}: {x}" for x in leftovers(clean, values)]
        if problems:
            raise SystemExit("tenant-specific values left; nothing written to the repo:\n  " + "\n  ".join(problems))
        shutil.rmtree(DEST, ignore_errors=True)
        shutil.copytree(raw, DEST)
    _save_env(values)
    n = sum(1 for p in DEST.rglob("*") if p.is_file())
    print(f"unpacked {SOLUTION}: {n} files in {DEST.relative_to(ROOT)}, placeholders in {counts}; "
          f"values saved to .env as PP_* ({len(values)} keys)")
    return 0


def pack(out: Path) -> int:
    env = _env()
    values = {k: env.get(f"PP_{k}", "") for k in KEYS}
    missing = [k for k, v in values.items() if not v]
    if missing:
        raise SystemExit("missing in .env: " + ", ".join(f"PP_{k}" for k in missing))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / SOLUTION
        shutil.copytree(DEST, work)
        for p, text in text_files(work):
            p.write_text(restore(text, values), encoding="utf-8")
        _run(["pac", "solution", "pack", "--zipfile", str(out), "--folder", str(work), "--packagetype", "Unmanaged"],
             cwd=tmp)
    print(f"packed {out} (import with: pac solution import --path {out})")
    return 0


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["unpack", "pack"])
    ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / f"{SOLUTION}.zip")
    a = ap.parse_args(argv)
    return unpack() if a.command == "unpack" else pack(a.out)


if __name__ == "__main__":
    raise SystemExit(main())
