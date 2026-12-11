"""Build, deploy and grant the Foundry hosted agent (Part D step D5; D-078 (a), D-086). Run from the repo root.

WHAT: one command per step, each one an approved step and safe to re-run:
        push      build the image for linux/amd64 (infra/agent/Dockerfile) and push it to the registry from Bicep
                  (crpermitsdev…; you sign in to it with Entra, `az acr login`). Tag = the git commit.
        deploy    create a new VERSION of the hosted agent `uc1-agent` in project proj-permits-dev
                  (azure-ai-projects: agents.create_version + HostedAgentDefinition): the image, 0.5 vCPU / 1 GiB,
                  the Invocations protocol, idle timeout 120 s (the minimum: billing stops 2 minutes after the last
                  request, D-086), settings (SQL server and database; names only. FOUNDRY_* and AGENT_* names are reserved by the platform). Waits until
                  the version is `active`, then records the agent identity's IDs in infra/agent/outputs-agent.json.
        grant     gives the AGENT IDENTITY (its own Entra service principal, created by Foundry at the first deploy)
                  exactly what the runtime needs, and nothing more (07 Identity and Access Record):
                    1. an Azure SQL database user in role agent_writer (work.* read/write, audit INSERT only,
                       config read), as the Foundry project identity had for D3 (docs/schema.sql);
                    2. the app role Tools.Invoke on app-permits-tools-api-dev, so Entra gives it a token for the
                       tools API (inbound guest list, D1). Models: allowed by default through the project.
        status    the agent, its versions and the identity (read-only)
        disable / enable   take the endpoint offline or back (no new requests; nothing deleted)
WHY:  the brief's agent runtime is Foundry Agent Service (§2.5, R1, §3.8, §5.1 item 2). Infrastructure (registry,
      pull role, the builder's deploy role) is Bicep (rule 2, D-035); the agent itself is deployed like code, as
      `func publish` is for the Function Apps (D-086). The agent identity exists only after the first deploy, so
      its roles can't be in Bicep: `grant` is the scripted, recorded step instead (R-14). No secrets (D-037).
TESTS: no automated test (it changes Azure). Live checks: `status` after each step; AG-002 hosted runs.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))                         # src.agents.azure for the SQL sign-in (grant)
AGENT = "uc1-agent"
REPO = "uc1-agent"
OUT = ROOT / "infra" / "agent" / "outputs-agent.json"
SQL_USER_ROLE = "agent_writer"
GRAPH = "https://graph.microsoft.com/v1.0"


def outputs() -> dict:
    return {k: v["value"] for k, v in json.loads((ROOT / "infra" / "outputs-dev.json").read_text()).items()}


def tools_app() -> dict:
    return json.loads((ROOT / "infra" / "entra" / "outputs-tools-api.json").read_text())


def project_endpoint(o: dict) -> str:
    return f"https://{o['foundryName']}.services.ai.azure.com/api/projects/{o['projectName']}"


def sh(*cmd: str, capture: bool = False) -> str:
    print("$", " ".join(cmd))
    r = subprocess.run(cmd, check=True, text=True, capture_output=capture)
    return (r.stdout or "").strip()


def client():
    from azure.ai.projects import AIProjectClient
    from azure.identity import AzureCliCredential
    return AIProjectClient(endpoint=project_endpoint(outputs()), credential=AzureCliCredential())


def image_ref() -> str:
    o = outputs()
    tag = sh("git", "rev-parse", "--short", "HEAD", capture=True)
    dirty = sh("git", "status", "--porcelain", "--", "src", "prompts", "infra/agent", capture=True)
    return f"{o['acrLoginServer']}/{REPO}:{tag}{'-dirty' if dirty else ''}"


def push() -> None:
    o, ref = outputs(), image_ref()
    sh("az", "acr", "login", "--name", o["acrName"])
    sh("docker", "buildx", "build", "--platform", "linux/amd64", "-f", "infra/agent/Dockerfile", "-t", ref, "--push", ".")
    print(f"pushed {ref}")


def deploy(image: str | None) -> None:
    from azure.ai.projects.models import (AgentEndpointProtocol, ContainerConfiguration, HostedAgentDefinition,
                                          ProtocolVersionRecord, SessionConfiguration)
    o, image = outputs(), image or image_ref()
    definition = HostedAgentDefinition(
        cpu="0.5", memory="1Gi",
        protocol_versions=[ProtocolVersionRecord(protocol=AgentEndpointProtocol.INVOCATIONS, version="2.0.0")],
        container_configuration=ContainerConfiguration(image=image),
        session_configuration=SessionConfiguration(idle_timeout_seconds=timedelta(seconds=120)),
        environment_variables={"SQL_SERVER": o["sqlServerFqdn"], "SQL_DATABASE": o["sqlDatabaseName"],
                               "PYTHONNOUSERSITE": "1"})   # FOUNDRY_* and AGENT_* are reserved by the platform
    c = client()
    v = c.agents.create_version(agent_name=AGENT, definition=definition,
                                description="UC1 permit case runtime (Agent Framework workflow), D-078 (a)")
    print(f"version {v.version}: {image}")
    for _ in range(90):                                   # up to 15 minutes
        info = c.agents.get_version(agent_name=AGENT, agent_version=v.version)
        state = info["status"] if isinstance(info, dict) or hasattr(info, "__getitem__") else info.status
        print("status:", state)
        if state in ("active", "failed"):
            break
        time.sleep(10)
    if state != "active":
        raise SystemExit(f"version {v.version} is {state}: {info.get('error') if hasattr(info, 'get') else ''}")
    record_identity(c, v.version, image)


def record_identity(c, version, image) -> dict:
    agent = c.agents.get(agent_name=AGENT)
    ident = agent["instance_identity"]
    out = {"agentName": AGENT, "version": str(version), "image": image,
           "identityPrincipalId": ident.get("principal_id"), "identityClientId": ident.get("client_id")}
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    return out


def grant() -> None:
    from src.agents.azure import sql_connect
    ident = json.loads(OUT.read_text())
    sp = ident["identityPrincipalId"]
    name = sh("az", "rest", "--url", f"{GRAPH}/servicePrincipals/{sp}", "--query", "displayName", "-o", "tsv",
              capture=True)
    # 1. SQL: a contained user for the agent identity, in agent_writer (lock 2: which tables it may use)
    conn = sql_connect()()
    cur = conn.cursor()
    cur.execute(f"IF USER_ID(?) IS NULL CREATE USER [{name.replace(']', ']]')}] FROM EXTERNAL PROVIDER", name)
    cur.execute(f"IF NOT EXISTS (SELECT 1 FROM sys.database_role_members m JOIN sys.database_principals r "
                f"ON r.principal_id = m.role_principal_id JOIN sys.database_principals u "
                f"ON u.principal_id = m.member_principal_id WHERE r.name = ? AND u.name = ?) "
                f"ALTER ROLE {SQL_USER_ROLE} ADD MEMBER [{name.replace(']', ']]')}]", SQL_USER_ROLE, name)
    cur.execute("SELECT r.name FROM sys.database_role_members m JOIN sys.database_principals r "
                "ON r.principal_id = m.role_principal_id JOIN sys.database_principals u "
                "ON u.principal_id = m.member_principal_id WHERE u.name = ?", name)
    print(f"SQL user {name!r}: roles {[r[0] for r in cur.fetchall()]}")
    # 2. Tools API: the app role Tools.Invoke (the API's guest list, D1)
    app = tools_app()
    have = json.loads(sh("az", "rest", "--url", f"{GRAPH}/servicePrincipals/{app['servicePrincipalId']}/appRoleAssignedTo",
                         "--query", f"value[?principalId=='{sp}'].appRoleId", "-o", "json", capture=True))
    if app["appRoleId"] not in have:
        body = json.dumps({"principalId": sp, "resourceId": app["servicePrincipalId"], "appRoleId": app["appRoleId"]})
        sh("az", "rest", "--method", "POST", "--url", f"{GRAPH}/servicePrincipals/{app['servicePrincipalId']}/appRoleAssignedTo",
           "--headers", "Content-Type=application/json", "--body", body, "-o", "none")
    print(f"{app['appRole']} on {app['appName']}: assigned")


def status() -> None:
    c = client()
    agent = c.agents.get(agent_name=AGENT)
    print(json.dumps({k: agent.get(k) for k in ("name", "instance_identity", "state", "versions")}, indent=2, default=str))
    for v in c.agents.list_versions(agent_name=AGENT):
        print(v.get("version"), v.get("status"), (v.get("definition") or {}).get("container_configuration"))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("command", choices=["push", "deploy", "grant", "status", "disable", "enable"])
    p.add_argument("--image", help="deploy: an image already pushed (default: this commit's tag)")
    a = p.parse_args(argv)
    if a.command == "push":
        push()
    elif a.command == "deploy":
        deploy(a.image)
    elif a.command == "grant":
        grant()
    elif a.command == "status":
        status()
    else:
        getattr(client().agents, a.command)(agent_name=AGENT)
        print(f"{AGENT}: {a.command}d")
    return 0


if __name__ == "__main__":
    sys.exit(main())
