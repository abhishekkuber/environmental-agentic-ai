---
tags: [projects/tm-assessment, learning, azure/sql, data]
aliases: [Data and search, Azure SQL, sqldb-permits-dev]
created: 2026-12-04
updated: 2026-12-04
---

# Data and Search

> **TL;DR:** Our synthetic data lives in three places in the end: **Azure SQL** for records (registry, config, the agents' working tables, the audit log), **SharePoint** for documents, and **AI Search** for the searchable copy of the rules. Built so far: the SQL database (what's in it, how it got there, how it protects the data) and the documents in SharePoint (§8). AI Search (§9) is added when the indexes are built.

Prerequisites: [[02 Identity and Access]] §8 (SQL's two locks), [[03 Infrastructure and Core Resources]] §4, [[04 Azure CLI and Command Line]].

---

## 1. Where each piece of synthetic data ends up

All data was generated on the laptop with Faker (`data/`, see [[UC1 Data Preparation]]). It moves to Azure in stages.

| Data | Final home | Why there (brief §3.9) | Status |
|---|---|---|---|
| Registry: applicants, sites, licences, prior decisions, open cases, protected areas | **Azure SQL**, `registry` | Structured records the records agent looks up; "read-only views for agents" | ✅ Loaded 2026-12-03 |
| Config: checklists, risk factors, tiers, thresholds | **Azure SQL**, `config` | Rules the code applies; owned by policy, versioned with the data | ✅ Loaded |
| Rule documents (DOCX, PDF) and templates | **SharePoint** `Rules`, `Templates` | System of record for documents; policy owners publish there (BR-1.7) | ✅ Uploaded 2026-12-06 (25 files) |
| Rule chunks and precedents | **AI Search** `rules-dev`, `precedents-dev` | Searchable copy for retrieval (FR-1.7, FR-1.8) | Part C |
| Application packs (105) | **SharePoint** `Applications/<dept>` | Arrive through the intake API (FR-1.1) | Phase 3 |
| Evaluation sets and labels | Stay in the repo's `data/output/` | Read by the evaluation harness, never by the agents | Local |

The live status is in [[03 Data Record]] ("Where it lives now").

---

## 2. Azure SQL in plain words

**Azure SQL Database** is Microsoft's SQL Server, run for you. You get a database; Microsoft runs the machine, patches and backups.

| Term | Plain words | Ours |
|---|---|---|
| **Logical server** | Not a machine: a named front door that holds the admin, the firewall rules and sign-in settings for its databases | `sql-permits-dev-…` (`….database.windows.net`) |
| **Database** | Where the tables live. Billed and sized on its own | `sqldb-permits-dev` |
| **Serverless** | Compute grows and shrinks with load, and **pauses** when idle | 0.5–2 vCores; pauses after 60 min idle |
| **Free offer** | A monthly free allowance of compute and up to 32 GB storage | On. When the allowance runs out, it **pauses until next month** instead of billing (D-031) |
| **Entra-only** | No SQL usernames or passwords at all; everyone signs in with an Entra token | `azureADOnlyAuthentication: true` (D-037). You are the Entra admin |

**Why Azure SQL for the registry** (not Dataverse or files): the brief names it for applicant, site and licence lookups, accessed by a Function with managed identity and parameterised queries (§3.10, FR-1.11). SQL also gives us views, masking and a tamper-proof ledger without extra services.

> [!tip] A paused database is normal
> The first query after an hour of quiet takes up to a minute while it wakes (error 40613, "database is resuming"). Our loader waits and retries. Waking uses a little of the free allowance, nothing more.

---

## 3. The building blocks inside a database

| Object | Plain words | Example in ours |
|---|---|---|
| **Schema** | A named folder of tables inside the database. Permissions can be given per folder | `registry`, `config`, `work`, `audit` |
| **Table** | Rows and columns of stored data | `registry.applicants` |
| **View** | A **saved query** with a name. Stores nothing; runs against the tables each time you read it | `registry.v_applicant_history` |
| **Foreign key** | A rule that a value must exist in another table (a site's `applicant_id` must be a real applicant) | `sites → applicants` |
| **Index** | A lookup structure that makes common searches fast | Sites by applicant; audit lines by case |
| **Role** | A named set of permissions inside the database | `agent_reader` |
| **User** | Who connects. Ours are **contained users**: they exist only in this database and point to an Entra identity, with no password | The tools app's identity |

Pairs that confuse people:

| | A | B |
|---|---|---|
| **Table vs view** | Holds the data | A window onto the data, showing only chosen columns and rows |
| **Schema vs database** | A folder inside one database | The whole container |
| **Role vs user** | The permissions | Who receives them (a user is *added to* a role) |
| **Login vs contained user** | Lives on the server, usually with a password (we have none) | Lives in the database, signs in with an Entra token |

---

## 4. What's inside `sqldb-permits-dev`

```mermaid
flowchart LR
  subgraph registry["registry (loaded)"]
    T["6 tables"] --> V["4 views"]
  end
  subgraph config["config (loaded)"]
    C["checklists, risk, thresholds"]
  end
  subgraph work["work (empty until Phase 3)"]
    W["13 working tables"]
  end
  subgraph audit["audit (empty)"]
    A["agent_steps: append-only ledger"]
  end
  Tools["tools app (agent_reader)"] -->|read| V
  Tools -->|read| C
  Agents["agents (agent_writer)"] -->|read, write| W
  Agents -->|add only| A
  Intake["intake app (intake_api)"] -->|add| W
  Intake -->|add only| A
  Platform["platform group (auditor)"] -->|read| A
```

### `registry`: the Authority's existing records

| Table | Rows | What it is |
|---|---|---|
| `applicants` | 300 | Companies and people who apply. Email, national ID and phone are masked (§6) |
| `sites` | 500 | Plots, with coordinates |
| `licences` | 540 | Trade and other licences, with expiry dates (source of the "expired licence" defects) |
| `prior_decisions` | 150 | Past decisions: outcome, reasons, clauses cited |
| `open_cases` | 40 | Ongoing cases, including enforcement |
| `protected_areas` | 12 | Zones that `buffer_check` measures distance to |

| View | Shows | Leaves out |
|---|---|---|
| `v_applicant_history` | Name, language, counts of refusals, decisions, open and enforcement cases | Email, national ID, phone, nationality |
| `v_site_licences` | Each site with its owner's licences | — |
| `v_prior_decisions` | Past decisions: outcome, reasons, clauses cited | One internal flag (`has_precedent_summary`) |
| `v_open_cases` | Cases whose status is open | Closed cases |

### `config`: the rules the code applies

| Table | Rows | Used for |
|---|---|---|
| `checklist_items` | 11 | What "complete" means per permit type (FR-1.5) |
| `risk_factors` | 7 | Factors and weights behind the risk tier (FR-1.13) |
| `risk_tiers` | 3 | Low, medium, high score ranges |
| `thresholds` | 14 | e.g. confidence cut-offs, buffer distances |
| `prompt_versions` | 0 | Which prompt version ran (§2.6 versioned prompts) |

### `work`: the agents' working store (empty)
- **The run:** `submissions`, `case_runs`.
- **What the agents produce:** `documents`, `extracted_fields`, `completeness_items`, `findings`, `citations`, `risk_scores`, `drafts`, `case_outcomes`.
- **Safety and people:** `work_queue` (failures handed to a person, §3.11 Resilience), `injection_events` (suspected prompt injection, A4), `officer_feedback` (edits and reasons, FR-1.16).

### `audit`: the replay record (empty)
- `agent_steps`: one line per step, with prompt version, model, retrieved passages, tool calls, outputs and human actions (FR-1.19, BR-1.5).

**Why separate schemas:** each has a different owner and a different rule. Registry and config are read by agents; work is written by agents; audit is only ever added to. Granting per schema keeps the roles short (§7).

---

## 5. How the data got there

| # | Step | What it does | Why this way |
|---|---|---|---|
| 1 | **Bicep deploy** (30 Nov) | Creates the server and an **empty** database, Entra-only, firewall rules | Infrastructure as code (D-035). Bicep makes the container, not the contents |
| 2 | **`make registry`, `make rules`** | Writes 6 CSVs and `config_seed.sql` (INSERT statements) on the laptop | Same seed → byte-identical data, so results are reproducible (§2.4 principle 8) |
| 3 | **`make sql-allow-my-ip`** | Points firewall rule `BuilderMachine` at your current IP | Only your machine may reach SQL from outside Azure |
| 4 | **`make sql-load-azure`** | ① Gets an Entra token from your `az login` ② waits if the database is paused ③ **stops if tables already exist** ④ runs `docs/schema.sql` in 15 chunks: schemas → tables → views → indexes → roles ⑤ inserts the CSVs, parents first (applicants before sites) ⑥ runs `config_seed.sql` ⑦ runs **22 checks** | One script rebuilds the database from the repo (§5.2). It never drops anything, so it can't wipe real work |
| 5 | **`make sql-identities`** | Runs `infra/sql/identities.sql`: one contained user per identity, added to its role | Lock 2 (note 02 §8). Safe to re-run: it skips what already exists |

A few details worth knowing:
- **"15 chunks":** `schema.sql` separates its parts with lines saying `GO`. `GO` isn't SQL; it's a signal to SQL tools to send what came before. Our Python driver can't read it, so the loader splits the file there.
- **Parameterised inserts:** each row is sent as `INSERT … VALUES (?, ?, …)` with values passed separately, never pasted into the SQL text. That's the rule for all our SQL (CLAUDE.md conventions), and it's what blocks SQL injection.
- **The 22 checks:** row counts match the CSVs, the 4 views return sensible rows, masking works for a user without UNMASK, config counts match the seed, and `agent_steps` is an append-only ledger. `make sql-verify-azure` re-runs them any time.
- **Why not import in the portal?** It would work once, but nothing in the repo would show how, and the assessor couldn't rebuild it.

---

## 6. How the database protects the data

Four separate mechanisms, each answering a different risk:

| Mechanism | What it does | Risk it answers |
|---|---|---|
| **Roles** (lock 2) | Each identity can touch only its schemas or views | An agent or tool doing more than its job (§2.4 principle 3). Details: [[02 Identity and Access]] §8, §10.4 |
| **Views** | Agents read a curated window, never the raw tables | Personal data reaching the model (§3.11 Personal data: minimise what's sent) |
| **Dynamic data masking** | Email, national ID and phone come back as `aXXX@XXXX.com`, `XXXX1234`, `xxxx` for anyone without the UNMASK permission | Personal data showing up in results or logs (§2.6 "logs free of personal identifiers") |
| **Ledger table, append-only** | SQL itself refuses UPDATE and DELETE on `audit.agent_steps`, even for the admin, and keeps a cryptographic hash chain that shows tampering | Someone rewriting history after a decision (§2.6 Audit "immutable"; §3.11 Human accountability) |

> [!warning] Masking is not encryption
> The real values are stored as normal; masking only changes what a query *returns*. The admin and anyone with UNMASK see real values. That's why it's combined with views and roles, and why nobody has UNMASK.

---

## 7. Connecting, and looking yourself

**How a program connects** (the loader today, the tools later):
1. Pass the firewall: from outside Azure, only `BuilderMachine` (your IP). Azure services pass through the `AllowAzureServices` rule until private endpoints come (D-046).
2. Get an Entra token for `https://database.windows.net/` with `DefaultAzureCredential`: your `az login` on the laptop, the managed identity in Azure.
3. Hand the token to the ODBC driver instead of a password.
4. SQL maps the token to a contained user and applies that user's role.

**Look yourself:** run `make sql-allow-my-ip`, then in the portal open `sqldb-permits-dev` → **Query editor (preview)** → sign in with Entra. Run only `SELECT` queries: as admin, nothing stops you changing data.

---

## 8. SharePoint: the documents

**What's there:** `Rules` has 16 files (RD-01 to RD-07 as DOCX and PDF, including RD-01 **v1 and v2**). `Templates` has 9 (three examples as DOCX, PDF and the JSON content behind them). They were uploaded by `src/sharepoint/upload.py` through Microsoft Graph, as the build-script app with access to `Permits` only ([[02 Identity and Access]] §3, §8).

**In Graph, a document library is a "drive"** and each file a "drive item". Uploading is one call: `PUT /drives/{library}/root:/RD-01_v1.pdf:/content` with the file's bytes.

Two kinds of "version" that are easy to mix up:

|              | Rule versions                                                                                   | SharePoint file versions                                              |
| ------------ | ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| What         | A new **edition of a regulation**: RD-01 v1 was superseded by v2                                | The **edit history of one file**: 1.0, 2.0, … each time it's saved    |
| Stored as    | Separate files, each with its own effective dates                                               | Inside one file, under *Version history*                              |
| Who needs it | The agents: cite only the version **in force** on the application date (FR-1.7, D-012, test A3) | Audit: who changed a template, and when (§3.9 "Templates: versioned") |

> [!warning] SharePoint changes Word files when it stores them
> It writes its own metadata into a `.docx` (Microsoft calls this "property promotion": new `customXml/` and `docProps/` parts). The text is untouched, but the file's bytes and fingerprint change. PDFs and JSON are stored byte-for-byte. So our upload script compares Word files by their content (`word/` parts) and other files by their exact bytes; otherwise every re-run would upload every DOCX again and add a meaningless new version.

## 9. AI Search (Part 2, not built yet)

Written when the indexes are built (data-load handoff, Part C): index, fields and filters, vector and keyword search, semantic ranker, the in-force date filter, and how SharePoint feeds the index (D-044, D-047).

---

## 10. Common confusions

- **"Are views created automatically?"** No. We wrote them in `schema.sql`; the loader created them.
- **"Does a view copy the data?"** No. It's a saved query that runs each time; change a table and the view shows it at once.
- **"Did Bicep create the tables?"** No. Bicep created the empty database. The tables come from `schema.sql`, run by the loader.
- **"Masked = safe?"** Only against people without UNMASK. It's a display rule, not encryption.
- **"`AllowAzureServices` lets anyone in?"** It lets traffic from Azure reach the server; every connection still needs an Entra token and a database user. It goes away with private endpoints.
- **"Why are `work` and `audit` empty?"** The agents haven't run yet. They fill from Phase 3.
- **"Why does my first query hang?"** The database was paused. Wait about a minute.
- **"RD-01 v2 and SharePoint version 2.0: same thing?"** No. v2 is a new edition of the regulation (a separate file); 2.0 is a save in one file's history (§8).
- **"The downloaded .docx has a different hash, so is it corrupted?"** No. SharePoint added its metadata; the document content is identical (§8).

## Related
- [[02 Identity and Access]] §8 (two locks), §10.4 (why our own SQL roles) · [[02b Access Reference]]
- Evidence: [[03 Data Record]], [[02 Environment and Setup Log]]; code: `docs/schema.sql`, `data/loaders/`, `infra/sql/identities.sql`
