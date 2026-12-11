# The agent runtime as a Foundry hosted agent (Part D D5; D-078 (a), D-086). Build from the repo root:
#   docker buildx build --platform linux/amd64 -f infra/agent/Dockerfile -t <registry>/uc1-agent:<tag> .
# WHAT: Python 3.11 + Microsoft's ODBC Driver 18 (Azure SQL) + the pinned runtime packages + only the code the
#       runtime uses (src/agents, src/common, src/tools, src/prompts), the prompt files (their hashes are checked
#       against the register, D-072) and the two deploy-output files (names and IDs, no secrets).
# WHY:  Foundry runs hosted agents from a linux/amd64 image in Azure Container Registry, serving port 8088.
#       No secret is baked in: the agent signs in with its own Entra agent identity at run time (D-037).
# Exercise content: fictional data.
FROM python:3.11-slim-bookworm

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl gnupg ca-certificates unixodbc \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" \
      > /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
 && apt-get purge -y curl gnupg && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

ENV PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY infra/agent/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY src/__init__.py src/__init__.py
COPY src/agents src/agents
COPY src/common src/common
COPY src/tools src/tools
COPY src/prompts src/prompts
COPY prompts prompts
COPY infra/outputs-dev.json infra/outputs-dev.json
COPY infra/entra/outputs-tools-api.json infra/entra/outputs-tools-api.json

RUN useradd --create-home --uid 10001 agent
USER agent
EXPOSE 8088
CMD ["python", "-m", "src.agents.hosted"]
