---
tags: [projects/tm-assessment, learning, azure/sql, azure/search, data]
aliases: [Data and search, Azure SQL, sqldb-permits-dev]
created: 2026-12-04
updated: 2026-12-23
---
[[]]
# Data and Search

> **TL;DR:** Our synthetic data lives in three places in the end: **Azure SQL** for records (registry, config, the agents' working tables, the audit log), **SharePoint** for documents, and **AI Search** for the searchable copy of the rules. Built so far: the SQL database (what's in it, how it got there, how it protects the data) and the documents in SharePoint (§8). AI Search (§9): the two indexes, how search works, and the in-force filter.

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

| Term               | Plain words                                                                                                       | Ours                                                                                       |
| ------------------ | ----------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| **Logical server** | Not a machine: a named front door that holds the admin, the firewall rules and sign-in settings for its databases | `sql-permits-dev-…` (`….database.windows.net`)                                             |
| **Database**       | Where the tables live. Billed and sized on its own                                                                | `sqldb-permits-dev`                                                                        |
| **Serverless**     | Compute grows and shrinks with load, and **pauses** when idle                                                     | 0.5–2 vCores; pauses after 60 min idle                                                     |
| **Free offer**     | A monthly free allowance of compute and up to 32 GB storage                                                       | On. When the allowance runs out, it **pauses until next month** instead of billing (D-031) |
| **Entra-only**     | No SQL usernames or passwords at all; everyone signs in with an Entra token                                       | `azureADOnlyAuthentication: true` (D-037). You are the Entra admin                         |

**Why Azure SQL for the registry** (not Dataverse or files): the brief names it for applicant, site and licence lookups, accessed by a Function with managed identity and parameterised queries (§3.10, FR-1.11). SQL also gives us views, masking and a tamper-proof ledger without extra services.

> [!tip] A paused database is normal
> The first query after an hour of quiet takes up to a minute while it wakes (error 40613, "database is resuming"). Our loader waits and retries. Waking uses a little of the free allowance, nothing more.

---

## 3. The building blocks inside a database

| Object          | Plain words                                                                                                                   | Example in ours                         |
| --------------- | ----------------------------------------------------------------------------------------------------------------------------- | --------------------------------------- |
| **Schema**      | A named folder of tables inside the database. Permissions can be given per folder                                             | `registry`, `config`, `work`, `audit`   |
| **Table**       | Rows and columns of stored data                                                                                               | `registry.applicants`                   |
| **View**        | A **saved query** with a name. Stores nothing; runs against the tables each time you read it                                  | `registry.v_applicant_history`          |
| **Foreign key** | A rule that a value must exist in another table (a site's `applicant_id` must be a real applicant)                            | `sites → applicants`                    |
| **Index**       | A lookup structure that makes common searches fast                                                                            | Sites by applicant; audit lines by case |
| **Role**        | A named set of permissions inside the database                                                                                | `agent_reader`                          |
| **User**        | Who connects. Ours are **contained users**: they exist only in this database and point to an Entra identity, with no password | The tools app's identity                |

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

| #   | Step                              | What it does                                                                                                                                                                                                                                                                                                 | Why this way                                                                                               |
| --- | --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| 1   | **Bicep deploy** (30 Nov)         | Creates the server and an **empty** database, Entra-only, firewall rules                                                                                                                                                                                                                                     | Infrastructure as code (D-035). Bicep makes the container, not the contents                                |
| 2   | **`make registry`, `make rules`** | Writes 6 CSVs and `config_seed.sql` (INSERT statements) on the laptop                                                                                                                                                                                                                                        | Same seed → byte-identical data, so results are reproducible (§2.4 principle 8)                            |
| 3   | **`make sql-allow-my-ip`**        | Points firewall rule `BuilderMachine` at your current IP                                                                                                                                                                                                                                                     | Only your machine may reach SQL from outside Azure                                                         |
| 4   | **`make sql-load-azure`**         | ① Gets an Entra token from your `az login` ② waits if the database is paused ③ **stops if tables already exist** ④ runs `docs/schema.sql` in 15 chunks: schemas → tables → views → indexes → roles ⑤ inserts the CSVs, parents first (applicants before sites) ⑥ runs `config_seed.sql` ⑦ runs **22 checks** | One script rebuilds the database from the repo (§5.2). It never drops anything, so it can't wipe real work |
| 5   | **`make sql-identities`**         | Runs `infra/sql/identities.sql`: one contained user per identity, added to its role                                                                                                                                                                                                                          | Lock 2 (note 02 §8). Safe to re-run: it skips what already exists                                          |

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

**How a program connects** (the loader and the tools):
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

## 9. AI Search: the searchable copy of the rules

**Why it exists:** the agent may only answer from rule clauses it retrieved, never from memory (§3.9). AI Search is where it looks them up. It's a **copy**: SharePoint stays the source of truth, and the index is rebuilt from it.

### 9.1 The words

| Term                   | Plain words                                                                                                     | Ours                                                                                     |
| ---------------------- | --------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| **Search service**     | The rented search engine (an Azure resource, made by Bicep)                                                     | `srch-permits-dev-…`, Free tier, Central India (D-047)                                   |
| **Index**              | One searchable table inside the service. Not an Azure resource: our script creates it with an API call          | `rules-dev`, `precedents-dev` (Free allows 3)                                            |
| **Document**           | One row of the index                                                                                            | one clause, e.g. `RD-01-v1-Art6`                                                         |
| **Field attributes**   | Per column: *searchable* (words matched), *filterable* (exact conditions), *retrievable* (returned), *sortable* | `text` searchable; `effective_from` filterable and sortable                              |
| **Analyzer**           | How text is split into searchable words (lower-case, stems: "stored" ≈ "storage")                               | `en.microsoft` (English only, D-020)                                                     |
| **Embedding / vector** | A list of numbers capturing meaning, from an AI model. Similar meaning → nearby vectors                         | 3,072 numbers per clause, from `text-embedding-3-large` (Foundry deployment `embedding`) |
| **HNSW, cosine**       | The vector "map" that finds nearest neighbours fast, and the distance it uses                                   | as D-044                                                                                 |

The index definition is code: `src/search/indexes/rules.json`. Rebuilding the index from it is one command (§5.2).

### 9.2 Three ways to search, plus a re-ranker

| Mode                  | How it scores                                                                                                            | Good at                                                       | Misses                                                             |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------- | ------------------------------------------------------------------ |
| **Keyword** (BM25)    | Shared words, rarer words count more                                                                                     | Exact terms, IDs: "RD-03 Art.3"                               | Same idea in other words                                           |
| **Vector**            | Distance between the question's vector and each clause's                                                                 | Meaning: "how long can waste sit on site" → the 60-day clause | Exact IDs and numbers                                              |
| **Hybrid**            | Runs both and merges the two ranked lists (RRF, *reciprocal rank fusion*: being near the top of either list scores well) | Both                                                          | Can't tell which of two good matches really *answers* the question |
| **+ Semantic ranker** | A Microsoft language model re-reads the top 50 hybrid results with the question and re-orders them                       | Picking the clause that answers, not just mentions            | Costs a query from the monthly allowance (Free: 1,000/month)       |

The brief asks for hybrid plus semantic (FR-1.8). Part D measured all four modes on 150 test questions (§9.8).

### 9.3 The in-force filter: how v1 and v2 live side by side
- Both versions of RD-01 stay in the index. Deleting the old one would break cases filed before 1 July 2026 (§3.9).
- A **filter** runs before ranking and removes what doesn't qualify. For an application dated D:

```text
permit_types/any(p: p eq 'PT-1')
and effective_from le D
and (effective_to eq null or effective_to gt D)
```
- `effective_to` is the first day a version **no longer** applies (the document says "until 30 June 2026"; we store 2026-07-01). So 30 June → v1 (300 m), 1 July → v2 (500 m).
- Later the tool `search_rules` adds this filter itself, so the agent can't forget it (D-012).
- **The filter is part of the query, not a step after it.** Search applies it first, then ranks only what's left (for vectors this is `vectorFilterMode: preFilter`, the default). Filtering *after* retrieving the top 5 loses slots. Same question, PT-1, 30 June 2026:

| Approach                                      | Result                                                                              |
| --------------------------------------------- | ----------------------------------------------------------------------------------- |
| No date filter                                | `RD-01-v1-Art6`, `RD-01-v2-Art6`, `RD-06-v1-Art4`, `RD-06-v1-Art2`, `RD-01-v2-Art2` |
| Retrieve top 5, then drop what's not in force | **3 left**: `v1-Art6`, `RD-06 Art4`, `RD-06 Art2` (two slots taken by v2 chunks)    |
| Filter inside the query (ours)                | **5**: `v1-Art6`, `RD-06 Art4`, `RD-06 Art2`, `RD-01 v1 Art2`, `RD-06 Art3`         |

**What AI Search does with one request, in order.** The filter is one more field (`"filter": "…"`) in the same JSON body as the search text and the vector. When the request arrives, AI Search:
1. **Filters.** It checks each row's stored `permit_types`, `language`, `effective_from` and `effective_to` (written at build time, §9.6) against the condition. Rows that fail are left out of everything that follows.
2. **Searches** only the rows that passed. The keyword search (BM25) gives one ranked list. The vector search gives another (its 50 nearest neighbours, all already in force, because it pre-filters).
3. **Merges** the two lists into one (RRF, §9.2).
4. **Re-ranks** the merged top results with the semantic ranker (score 0–4) and returns the top 5.

The date D in the condition is the application's submission date. In the end product, the intake code records it when the pack arrives (`work.submissions.application_date`, A-12), and `search_rules` reads it from there. It is never taken from the pack's text, which is untrusted (§3.9). In the retrieval baseline, each test question carries its own `application_date`.

> [!example] What the first check taught us
> Question: "minimum buffer distance from a protected area", PT-1.
> - **Hybrid only**, top hit on both dates: `RD-06-v1-Art2` "Measuring the distance" ("…the buffer distance that applies is the one set in RD-01 Art. 6…"). It mentions the buffer, but it doesn't *answer* the question. RD-01 Art.6 came second.
> - **Hybrid + semantic**: `RD-01-v1-Art6` (30 June) and `RD-01-v2-Art6` (1 July) on top.
> - **The filter never failed:** on each date only the right version appeared at all. The check now tests both things separately: the right version is first, and the wrong version is absent from the top 5.
>
> Lesson: the filter guarantees *which version*; the ranker decides *which clause*. They're tested separately.

### 9.4 From SharePoint to the index, and keeping it fresh
```text
SharePoint Rules ─Graph─► rules_ingest.py ─► 60 records ─► embed ─► upload ─► rules-dev
(8 DOCX + 8 PDF)          (one record per article)          (Foundry)  (REST, Entra token)
```
- Each chunk remembers its source: `source_file`, `source_item_id`, `source_modified`, `source_hash` (SHA-256 of the file), `indexed_at`.
- **Re-runs change only what changed (§3.9 RAG 3).** Same hash → skip the file (no embedding cost). Different hash → delete that file's old chunks, upload the new ones. A new version file → new chunks; the old version stays, kept out by the date filter.
- **Freshness report:** each SharePoint file vs the index: `fresh`, `stale` (changed since), `missing`, or `orphaned` (file removed). Saved to `eval/results/freshness-rules-dev.json`. Today: 8/8 fresh.
- Proved: the second run said "8 files unchanged, 0 uploads".

### 9.5 Who may do what on the index
- **Index definitions** are management: Search Service Contributor, or Owner (which has every management permission). **Documents** are data: Search Index Data Contributor to load them, Search Index Data Reader to query them. Owner has no data permissions ([[02 Identity and Access]] §5, §10.3).
- The admin had both write roles **temporarily** (D-045) for the build; they were **removed on 2026-12-07** (Part F). Now the admin is read-only (D-051): queries work, uploading a document gives 403.
- The tools app and the Foundry project also have only **Search Index Data Reader**. Nobody holds write access until the next rebuild.
- Keys are off on the service, so every call carries an Entra token (D-037).

### 9.6 Inside the build: what the code actually does
**Where `rules.json` comes from:** it's written by hand (by Claude Code, from the field list in the data-load handoff C1 and decision D-044), and kept in the repo as the single definition of the index. No script generates it. To change the index, edit the JSON and re-run the build. It has three parts:

| Part of `rules.json` | Says                                                 | Example                                                                                                                                                      |
| -------------------- | ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `fields`             | Each column: name, type, and what you may do with it | `effective_to`: `Edm.DateTimeOffset`, filterable, sortable · `text`: searchable with `en.microsoft`, retrievable · `id`: `key: true` (the row's unique name) |
| `vectorSearch`       | How vectors are stored and compared                  | algorithm `hnsw` with metric `cosine`; `text_vector` has 3,072 dimensions and uses profile `hnsw-cosine`                                                     |
| `semantic`           | What the semantic ranker reads                       | title `title`, content `text`, keywords `doc_title`, `article`                                                                                               |

`"name": "rules-{env}"` is a template: the script fills in `dev`, so the same file can make `rules-test` later.

**Where each field's value comes from.** The JSON only names the columns; it holds no values. The values come from two places:
- **Rules:** our own Python parser, `src/ingest/rules_ingest.py`. It reads the Word file with `python-docx` and its PDF twin with `pymupdf`. Then `build_indexes.py` adds three fields.
- **Precedents:** a JSON file.

**No Document Intelligence is involved.** The rule documents are Word files the Authority writes itself, always in the same layout:
- a **Title**;
- a small **metadata table**;
- one **Heading 2** per article;
- an "Applies to:" line;
- the article's text.

Reading a known layout is plain code: cheap, exact and repeatable. Document Intelligence is for the **application packs** in Phase 3 (`extract_document`): scanned forms and certificates from applicants, in layouts we don't control, where text has to be recognised in images.

What the parser reads, using RD-01 v1 as the example:

```text
Title paragraph   RD-01: Environmental NOC Regulation
Metadata table    Version        | v1
                  In force from  | 1 January 2023
                  In force until | 30 June 2026
                  Status         | Superseded
Heading 2         Article 6. Buffer from protected areas
Normal            Applies to: PT-1 Environmental NOC, PT-2 Groundwater well permit
Normal            No activity subject to this Regulation shall be located within 300 m of …
```

`rules-{env}`, field by field:

| Field                                              | Value for RD-01 v1 Art. 6                                          | Where it comes from                                                                                                                                             |
| -------------------------------------------------- | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `doc_id`, `doc_title`                              | `RD-01`, `Environmental NOC Regulation`                            | The Title paragraph, split at ": "                                                                                                                              |
| `version`                                          | `v1`                                                               | Metadata table, "Version"                                                                                                                                       |
| `effective_from`                                   | `2023-01-01`                                                       | Metadata table, "In force from" (`long_date()` turns "1 January 2023" into a date)                                                                              |
| `effective_to`                                     | `2026-07-01`                                                       | Metadata table, "In force until" **+ 1 day**: the first day it no longer applies, so the filter is `from ≤ day < to`. "until replaced" → empty (still in force) |
| `status`                                           | `superseded`                                                       | Metadata table, "Status", lower-cased. For display only: the filter uses the dates, because "current" is only true on today's date                              |
| `article`, `title`                                 | `6`, `Buffer from protected areas`                                 | The Heading 2 "Article N. Title", matched with `Article (\d+)\. (.+)`                                                                                           |
| `permit_types`                                     | `["PT-1", "PT-2"]`                                                 | The "Applies to:" line under the heading: every `PT-<number>` in it                                                                                             |
| `text`                                             | "No activity … within 300 m …"                                     | The paragraphs after "Applies to:" up to the next heading, joined **word for word** (quotes can be checked)                                                     |
| `clause_id`, `clause_ref`                          | `RD-01 Art.6`, `RD-01 Art.6 v1`                                    | Built from `doc_id`, `article`, `version`: what a citation shows                                                                                                |
| `id` (key)                                         | `RD-01-v1-Art6`                                                    | Built the same way; one row per article per version                                                                                                             |
| `language`                                         | `en`                                                               | Fixed: the corpus is English only (D-020)                                                                                                                       |
| `page`                                             | `2`                                                                | The PDF twin: the first page whose text contains the heading                                                                                                    |
| `source_path`                                      | `Rules/RD-01_v1.pdf`                                               | The PDF a citation links to                                                                                                                                     |
| `source_file`, `source_item_id`, `source_modified` | `Rules/RD-01_v1.docx`, SharePoint's item ID, its last-changed time | The Graph listing of the `Rules` library                                                                                                                        |
| `source_hash`                                      | SHA-256 of the .docx bytes                                         | Computed: "has this file changed since we indexed it?" (freshness, skip on re-run)                                                                              |
| `text_vector`                                      | 3,072 numbers                                                      | Added by `build_indexes.py`: the Foundry `embedding` model on "`doc_title`. `title`. `text`"                                                                    |
| `indexed_at`                                       | `2026-12-06T10:55:34Z`                                             | Added by `build_indexes.py`: when this row was uploaded                                                                                                         |
| (date format)                                      | `2023-01-01T00:00:00Z`                                             | `build_indexes.py` adds the time and zone: Search stores dates as moments in time                                                                               |

The metadata table is the policy owner's job: they fill in "In force until" on the old version and "In force from" on the new one when they publish (BR-1.7). If they get a date wrong, the filter is wrong, so a proposal for Q-15 is that the automatic re-index step rejects a document whose table is missing or whose dates overlap another version.

`precedents-{env}` comes from a different place. The 60 past decisions are a JSON file, `data/output/precedents/precedents.jsonl`, written by the synthetic data generator (`data/generators/gen_precedents.py`). `build_precedents.py` copies the fields across:

| Field                                | Example (PREC-0001)                                                                                | Where it comes from                                                                                      |
| ------------------------------------ | -------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| `id`, `decision_id`                  | `PREC-0001`, `DEC-0001`                                                                            | Copied                                                                                                   |
| `permit_type`, `outcome`, `activity` | `PT-1`, `approved`, `metal fabrication workshop`                                                   | Copied                                                                                                   |
| `decision_date`                      | `2026-01-27T00:00:00Z`                                                                             | Copied; time and zone added                                                                              |
| `district`                           | `Harrow Basin`                                                                                     | **Lifted** out of the nested `site_characteristics`, because a filter can't reach inside a nested object |
| `clauses_cited`, `key_factors`       | `["RD-02 Art.3 v1", …]`, `["PM10 3.5 t/yr", …]`                                                    | Copied                                                                                                   |
| `cites_superseded`                   | `false` (true for 5 of 60)                                                                         | Copied: the decision cited a rule version that has since been replaced                                   |
| `usage`                              | `context_only_not_a_rule` (all 60)                                                                 | Copied: the label that tells the agent never to cite a precedent as a rule (FR-1.12)                     |
| `language`                           | `en`                                                                                               | Copied                                                                                                   |
| `summary`                            | "This Environmental NOC application for a metal fabrication workshop in Harrow Basin was decided…" | Copied: the text that is searched                                                                        |
| `summary_vector`                     | 3,072 numbers                                                                                      | Added by `build_indexes.py`: the embedding of `summary`                                                  |

In a real authority, precedents would come from the decision records (here `registry.prior_decisions` in Azure SQL, or Dataverse once Phase 3 records decisions), not from a generator file. How `find_precedents` should use these fields is open: Q-16.

**What `build_indexes.py` does, step by step:**

| Step | Code | What happens | Azure call |
|---|---|---|---|
| Load the definition | `definition()` | Reads the JSON and fills in the name: `rules-dev` | none |
| 1. Create the index | `Search.put_index()` in `src/common/azure_ai.py` | Sends the whole JSON. `PUT` = create, or update if it exists. Adding fields later is allowed; changing a field's type isn't (drop and rebuild) | `PUT /indexes/rules-dev` |
| 2a. Read the documents | `rules_ingest.load("sharepoint")` | Downloads the 8 DOCX + 8 PDF through Graph and parses them into 60 records | Graph `GET …/content` |
| 2b. What's already indexed | `indexed_by_file()` | Asks the index for every chunk's `source_item_id` and `source_hash`, grouped by file | `POST /indexes/rules-dev/docs/search` with `search: "*"` |
| 2c. Skip or replace, per file | `ingest_rules()` | Same hash and same chunk IDs → skip. Otherwise: delete the file's old chunks, then continue | `POST …/docs/index` with `@search.action: delete` |
| 2d. Make vectors | `embed()` | Sends "`<doc_title>. <title>. <text>`" for each chunk to the Foundry `embedding` deployment, 16 at a time; waits and retries on 429 (rate limit) | `POST {foundry}/openai/deployments/embedding/embeddings` |
| 2e. Upload | `Search.upload()` | Each record + its vector + `indexed_at`; dates turned into `2023-01-01T00:00:00Z` | `POST …/docs/index` with `@search.action: mergeOrUpload` |
| 3. Precedents | `ingest_precedents()` | Same pattern; skip when the stored `summary` is unchanged | same calls on `precedents-dev` |
| 4. Verify | `verify()` | Counts (waits up to 30 s, since indexing is asynchronous), storage, the in-force query, verbatim text | `$count`, `/servicestats`, `docs/search`, `GET docs/{id}` |
| 5. Freshness | `freshness()` | SharePoint's current hash per file vs the index's `source_hash` → `fresh`/`stale`/`missing`/`orphaned`; saves JSON | Graph + `docs/search` |

**Sign-in:** every Search call carries `Authorization: Bearer <token>` for scope `https://search.azure.com/.default`; embeddings use `https://cognitiveservices.azure.com/.default`. `DefaultAzureCredential` takes them from your `az login` on the laptop, and would use the managed identity inside Azure, with the same code (D-037).

One uploaded document as the index stores it (the vector is left out of answers: `retrievable: false`):
```json
{ "id": "RD-01-v1-Art6", "clause_ref": "RD-01 Art.6 v1", "status": "superseded",
  "effective_from": "2023-01-01T00:00:00Z", "effective_to": "2026-07-01T00:00:00Z",
  "permit_types": ["PT-1", "PT-2"], "page": 2, "source_path": "Rules/RD-01_v1.pdf",
  "text": "No activity subject to this Regulation shall be located within 300 m of the boundary of a protected area.",
  "source_hash": "5f8f2b7d…", "indexed_at": "2026-12-06T10:55:34Z" }
```

### 9.7 How it went
1. The parser matched the answer key 60/60 (from local files, then from SharePoint).
2. The first build: 60 + 60 documents, 4.8 MB of 50 MB.
3. The in-force check failed on ranking, not on the filter (example above). Corrected to the brief's query mode plus an absence check, not weakened.
4. The second run was a no-op: proof that updates only touch changed files.


### 9.8 Measuring retrieval (Part D)
**The exam:** 150 questions with known right clauses (`retrieval.jsonl`), including 25 **traps** that quote the old 300 m rule on a date when 500 m applies; 30 questions no rule answers; 20 applications with their 3 most similar past decisions. Scripts: `eval/retrieval_baseline.py`, `eval/precedent_baseline.py`. Results: log 06 (RB-001, RB-002, PB-001). **Full explanation with real examples (metrics worked through, every miss, the precedent case): [`eval/README.md`](../../eval/README.md).**

| Metric                               | Counts                                                                                    |
| ------------------------------------ | ----------------------------------------------------------------------------------------- |
| **recall@5** (target ≥ 0.90, FR-1.8) | Share of the right clauses that reach the top 5                                           |
| precision@5                          | Share of the top 5 that is right. With one right clause per question, 0.20 is the ceiling |
| MRR                                  | How high the first right clause sits (1st = 1, 2nd = 0.5, …)                              |
| superseded rate                      | Questions where any top-5 chunk wasn't in force on the question's date                    |
| trap rate                            | Traps whose old version reached the top 5                                                 |

**Results (k = 5):**

| Mode                               | recall@5 filtered | MRR filtered | superseded, no filter | traps, no filter |
| ---------------------------------- | ----------------- | ------------ | --------------------- | ---------------- |
| keyword                            | 0.930             | 0.842        | 0.607                 | 0.960            |
| vector                             | 0.960             | 0.851        | 0.473                 | 0.960            |
| hybrid                             | 0.953             | 0.872        | 0.547                 | 0.960            |
| **hybrid + semantic (production)** | **0.957**         | **0.905**    | 0.707                 | 1.000            |

With the filter on, every mode has superseded 0 and traps 0.

What it shows:
- **The filter does the version work.** Without it, almost every trap pulls in the 300 m clause; with it, none can. Ranking alone can't be trusted with versions (§9.3).
- **Semantic ranking helps ordering more than recall:** recall is about the same across modes; MRR rises from 0.87 (hybrid) to 0.905 (the right clause moves to first place more often), which matters because the agent reads the top results first.
- **The misses teach something.** Buffer questions phrased around "wetland" or "wildlife reserve" pull in RD-06 (protected-area categories and measuring distance) ahead of RD-01 Art.6; questions about two documents disagreeing never say "consistency", so RD-07 Art.5 is missed. Real users phrase things like this too.
- **"No answer" needs more than a score.** The best reranker score for unanswerable questions (median 1.75) is lower than for real ones (median 2.79), but the ranges overlap (1.60–2.28). A threshold helps; the answer step must still check the clause really covers the question (FR-1.10 is measured there).
- **Precedents are weak (0.30 with ≥ 2 of 3 expected; proxy for FR-1.12's 80%).** "Similar case" for an officer means the same activity, the same kind of problem, a similar quantity and distance. Text and vector search match words and topics (and the district name), not numeric closeness. A design question for the tools phase (Q-16), not a tuning job: tuning on 20 cases would overfit.

---

## 10. Common confusions

- **"Are views created automatically?"** No. We wrote them in `schema.sql`; the loader created them.
- **"Does a view copy the data?"** No. It's a saved query that runs each time; change a table and the view shows it at once.
- **"Did Bicep create the tables?"** No. Bicep created the empty database. The tables come from `schema.sql`, run by the loader.
- **"Masked = safe?"** Only against people without UNMASK. It's a display rule, not encryption.
- **"`AllowAzureServices` lets anyone in?"** It lets traffic from Azure reach the server; every connection still needs an Entra token and a database user. It goes away with private endpoints.
- **"Why were `work` and `audit` empty at first?"** Only the registry and config are loaded; the case tables fill when intake and the agents run (from Phase 3).
- **"Why does my first query hang?"** The database was paused. Wait about a minute.
- **"RD-01 v2 and SharePoint version 2.0: same thing?"** No. v2 is a new edition of the regulation (a separate file); 2.0 is a save in one file's history (§8).
- **"The downloaded .docx has a different hash, so is it corrupted?"** No. SharePoint added its metadata; the document content is identical (§8).
- **"Is the index a copy of SharePoint?"** Of the rules' text and metadata, yes; SharePoint stays the source of truth, and the index is rebuilt from it (§9.4).
- **"Did Bicep create the indexes?"** No. Bicep made the search service; our script creates the indexes (data-plane objects) from JSON definitions (§9.1).
- **"The filter picks the best clause?"** No. The filter removes what's not in force; the ranker picks the best of what's left (§9.3).
- **"Retrieve first, then the agent filters out superseded chunks?"** No. The tool puts the date filter in the query, so Search never ranks out-of-force chunks; filtering afterwards wastes top-k slots and trusts the model to do it (§9.3, D-012).
- **"Hybrid + semantic must have the best recall?"** Not necessarily: recall was similar across modes (0.93–0.96); semantic ranking mainly puts the right clause first (MRR 0.905) (§9.8).
- **"Superseded rules are deleted from the index?"** No. Both versions stay; the date filter chooses (§9.3).

## Related
- [[02 Identity and Access]] §8 (two locks), §10.4 (why our own SQL roles) · [[02b Access Reference]]
- Evidence: [[03 Data Record]], [[02 Environment and Setup Log]]; code: `docs/schema.sql`, `data/loaders/`, `infra/sql/identities.sql`
