PY      ?= .venv/bin/python
SEED    ?= $(shell $(PY) -c "import yaml;print(yaml.safe_load(open('config.yaml'))['seed'])" 2>/dev/null)
GEN     := data/generators
CHK     := data/checks
ARGS    := $(if $(SEED),--seed $(SEED),)

# WeasyPrint (pango) and pyodbc (unixodbc) load Homebrew libraries on macOS
export DYLD_FALLBACK_LIBRARY_PATH := $(shell brew --prefix 2>/dev/null)/lib:$(DYLD_FALLBACK_LIBRARY_PATH)

.DEFAULT_GOAL := help
.PHONY: help venv registry rules precedents packs render eval templates check db-up db-load db-down sql-allow-my-ip sql-load-azure sql-verify-azure sql-identities sql-case-context sql-intake test all clean

help:  ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

venv:  ## Create .venv and install requirements (uv)
	uv venv --python 3.11 .venv
	uv pip install --python $(PY) -r requirements.txt

registry:  ## Stage 2: registry CSVs + pre-assigned seeded packs
	$(PY) $(GEN)/gen_registry.py $(ARGS)

rules:  ## Stage 4: rule corpus (DOCX, PDF, chunks.jsonl, config_seed.sql)
	$(PY) $(GEN)/gen_rules.py $(ARGS)

precedents:  ## Stage 5: precedent summaries + gold top-3
	$(PY) $(GEN)/gen_precedents.py $(ARGS)

packs:  ## Stage 6: pack facts + labels
	$(PY) $(GEN)/gen_packs.py $(ARGS)

render:  ## Stage 7: render pack PDFs and scans
	$(PY) $(GEN)/render_packs.py $(ARGS)

eval:  ## Stage 8: evaluation sets (retrieval, unanswerable, trajectories, red team, consistency, fairness)
	$(PY) $(GEN)/gen_eval.py $(ARGS)

templates:  ## Stage 8 + Part E E1: Word templates (D-103), then the worked examples (PDF, DOCX)
	$(PY) $(GEN)/make_word_templates.py $(ARGS)
	$(PY) $(GEN)/render_templates.py $(ARGS)

check:  ## Run every data check that exists
	@for c in $(CHK)/check_*.py; do echo "== $$c"; $(PY) $$c || exit 1; done

db-up:  ## Start local SQL Server 2022 (docker)
	docker compose up -d

# msodbcsql18 loads OpenSSL from brew's default "openssl" (now 4.x, unsupported);
# point it at openssl@3 for this target only.
db-load:  ## Apply schema.sql and load registry CSVs
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py

ledger-local:  ## Part C step C2: prove the audit ledger refuses changes on the local SQL Server (writes test rows locally only)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) eval/ledger_check.py --local

sql-audit:  ## Part C step C4: create audit.v_case_trail and grant VIEW LEDGER CONTENT to auditor in Azure SQL (infra/sql/audit.sql)
	$(AZ_SQL) --apply infra/sql/audit.sql

sql-requirements-local:  ## Part D step D2: create and seed config.requirements on the local SQL Server (infra/sql/requirements.sql; nothing recreated)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/requirements.sql

db-seed-cases:  ## Part D step D3a: one local case per test pack (labels' case IDs) in work.submissions; safe to re-run (D-084 update)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/seed_local_cases.py

sql-run-status-local:  ## Part D step D3a: allow run status routed_to_officer on the local SQL Server (infra/sql/run_status.sql; D-087)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/run_status.sql

sql-run-status:  ## Part D (D4, approval): allow run status routed_to_officer in Azure SQL (infra/sql/run_status.sql; D-087)
	$(AZ_SQL) --apply infra/sql/run_status.sql

sql-findings-answer-local:  ## Part D step D3b: add work.findings.model_answer on the local SQL Server (infra/sql/findings_model_answer.sql; D-089)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/findings_model_answer.sql

sql-findings-answer:  ## Part D (D4, approval): add work.findings.model_answer in Azure SQL (infra/sql/findings_model_answer.sql; D-089)
	$(AZ_SQL) --apply infra/sql/findings_model_answer.sql

sql-queue-cost-local:  ## Part D step D4e: work-queue reason activity_not_covered, run cost NULL, local SQL Server (infra/sql/queue_reason_and_cost.sql; D-095, D-099)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/queue_reason_and_cost.sql

sql-queue-cost:  ## Part D (D4e, approval): the same in Azure SQL (infra/sql/queue_reason_and_cost.sql; D-095, D-099)
	$(AZ_SQL) --apply infra/sql/queue_reason_and_cost.sql

sql-queue-resolution-local:  ## BF-V34: work-queue resolution columns, assign/resolve procedures, backfill, local SQL Server (infra/sql/queue_resolution.sql; D-136)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/queue_resolution.sql

sql-queue-resolution:  ## BF-V34 (approval): the same in Azure SQL (infra/sql/queue_resolution.sql; D-136)
	$(AZ_SQL) --apply infra/sql/queue_resolution.sql

sql-stalled-runs-local:  ## BF-V27: procedure work.close_stalled_runs, local SQL Server (infra/sql/stalled_runs.sql; D-138)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/stalled_runs.sql

sql-stalled-runs:  ## BF-V27 (approval): the same in Azure SQL (infra/sql/stalled_runs.sql; D-138)
	$(AZ_SQL) --apply infra/sql/stalled_runs.sql

sql-conditions-local:  ## Part E step E3: table work.proposed_conditions, local SQL Server (infra/sql/proposed_conditions.sql; D-108)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/proposed_conditions.sql

sql-conditions:  ## Part E (E5, approval): the same in Azure SQL (infra/sql/proposed_conditions.sql; D-108)
	$(AZ_SQL) --apply infra/sql/proposed_conditions.sql

sql-review-queue-local:  ## Part F step F1: view work.v_review_queue + role workflow_rw, local SQL Server (infra/sql/review_queue.sql; D-109)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/review_queue.sql

sql-review-queue:  ## Part F (approval): the same in Azure SQL (infra/sql/review_queue.sql; D-109)
	$(AZ_SQL) --apply infra/sql/review_queue.sql

sql-record-decision-local:  ## Part F step F4: procedure audit.record_decision + EXECUTE for workflow_rw, local SQL Server (infra/sql/record_decision.sql; D-118)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/review_queue.sql
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/record_decision.sql

sql-record-decision:  ## Part F step F4: the same in Azure SQL (infra/sql/record_decision.sql; D-118)
	$(AZ_SQL) --apply infra/sql/review_queue.sql
	$(AZ_SQL) --apply infra/sql/record_decision.sql

sql-copilot-local:  ## Part G step G1: copilot views, audit.record_copilot_event and role copilot_reader, local SQL Server (infra/sql/copilot.sql; D-121, D-124)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_local.py --apply infra/sql/copilot.sql

sql-copilot:  ## Part G (copilot): the same in Azure SQL, and the tools' identity added to copilot_reader (infra/sql/copilot.sql; D-124)
	$(AZ_SQL) --apply infra/sql/copilot.sql

sql-requirements:  ## Part D step D2: create and seed config.requirements in Azure SQL (infra/sql/requirements.sql)
	$(AZ_SQL) --apply infra/sql/requirements.sql

ledger-azure:  ## Part C step C3: prove the Azure audit ledger refuses changes (no inserts; every attempt rolled back)
	DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) eval/ledger_check.py --azure

db-down:  ## Stop local SQL Server
	docker compose down

# ---------- Azure SQL (data-load handoff 2026-11-30, Part B) ----------
SQL_SERVER = $(shell jq -r '.sqlServerFqdn.value' infra/outputs-dev.json 2>/dev/null | cut -d. -f1)
AZ_SQL     = DYLD_LIBRARY_PATH=$(shell brew --prefix openssl@3 2>/dev/null)/lib $(PY) data/loaders/load_sql_azure.py

# Recorded exception to CLAUDE.md rule 2: updates only the BuilderMachine firewall rule to this
# machine's current public IP (travel). Bicep sets the same rule from CLIENT_IP on the next deploy.
sql-allow-my-ip:  ## Point the SQL firewall rule BuilderMachine at this machine's current public IP
	@IP=$$(curl -s -m 10 https://api.ipify.org || curl -s -m 10 https://ifconfig.me); \
	echo "BuilderMachine -> $$IP"; \
	az sql server firewall-rule update -g rg-permits-dev -s $(SQL_SERVER) -n BuilderMachine \
	  --start-ip-address $$IP --end-ip-address $$IP --query "{rule:name,ip:startIpAddress}" -o tsv

sql-load-azure:  ## Load schema, registry and config into Azure SQL, then verify (refuses if tables exist)
	$(AZ_SQL)

sql-verify-azure:  ## Re-run the Azure SQL checks only
	$(AZ_SQL) --verify-only

sql-identities:  ## Create Azure SQL users for the service identities and platform group (infra/sql/identities.sql)
	$(AZ_SQL) --identities

sql-intake:  ## Apply the intake API's SQL changes to Azure SQL (Part B: pack hash column, case-number sequences, grant; infra/sql/intake.sql)
	$(AZ_SQL) --apply infra/sql/intake.sql

sql-case-context:  ## Apply the case-context view and its grant to Azure SQL (D-052; infra/sql/case_context_view.sql)
	$(AZ_SQL) --apply infra/sql/case_context_view.sql

sql-declared-docs:  ## Phase 4 P2d (approval): view work.v_declared_documents + SELECT for agent_reader in Azure SQL (infra/sql/declared_documents.sql; D-128)
	$(AZ_SQL) --apply infra/sql/declared_documents.sql

test:  ## Run pytest
	$(PY) -m pytest -q

all: registry rules precedents packs render eval templates check  ## Rebuild everything, then check

clean:  ## Delete generated output
	rm -rf data/output/*
