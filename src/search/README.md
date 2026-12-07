# src/search: the two search indexes (data-load handoff, Part C)

The agent may only answer from rule clauses it retrieved (brief §3.9). This folder builds the searchable copy of the rules (`rules-dev`, from the SharePoint `Rules` library) and of the past decisions (`precedents-dev`) in Azure AI Search. Decisions: D-044 (index design), D-045 (temporary admin roles), D-047 (Search in Central India). Exercise content: fictional data.

| File | What | Why |
|---|---|---|
| `indexes/rules.json` | The rules index definition | One place for the index design; rebuildable from the repo (§5.2) |
| `indexes/precedents.json` | The precedents index definition | FR-1.12: similar past decisions, context only |
| `build_precedents.py` | `precedents.jsonl` → index documents | Precedents aren't SharePoint documents (§3.9) |
| `build_indexes.py` | Create indexes → load rules from SharePoint → load precedents → verify → freshness report | FR-1.7, FR-1.8, §3.9 RAG 2–3 |

## The index definitions (`indexes/*.json`)
JSON can't carry comments, so they're explained here. Written by hand from the handoff's C1 field list and D-044; no script generates them. To change an index: edit the JSON, re-run the build. Adding a field works in place; changing an existing field's type needs the index deleted and rebuilt.

`"name": "rules-{env}"`: `build_indexes.py` fills in the environment (`rules-dev`).

**`fields`**: one entry per column.

| Attribute | Means | Used on |
|---|---|---|
| `key: true` | The document's unique name | `id` (`RD-01-v1-Art6`) |
| `searchable` + `analyzer: en.microsoft` | Words are matched by keyword search, English word rules | `text`, `title`, `doc_title` |
| `filterable` | Usable in `filter` | `effective_from`, `effective_to`, `permit_types`, `status`, `source_*` |
| `retrievable` | Returned in answers | everything except the vectors |
| `Edm.DateTimeOffset` | A date as a UTC moment, so `le`/`gt` compare correctly | `effective_from`, `effective_to`, `indexed_at` |
| `Collection(Edm.String)` | A list, tested with `any(...)` | `permit_types` |
| `Collection(Edm.Single)` + `dimensions: 3072` | The embedding vector | `text_vector`, `summary_vector` |

**`vectorSearch`**: `text_vector` → profile `hnsw-cosine` → algorithm `hnsw` with `metric: cosine`. HNSW is a graph for finding nearest vectors fast; cosine compares their direction. No vectorizer: query vectors are made by our code, because Free-tier Search can't call Foundry with a managed identity (R-10).

**`semantic`**: what the semantic ranker reads when it re-orders the top results: title `title`, content `text`, keywords `doc_title` and `article` (for precedents: `activity`, `summary`, `key_factors`).

Where each field's **value** comes from (the parser, the PDF twin, the build script, the precedents file) is tabled in learning note 05 §9.6.

## Running
```bash
.venv/bin/python -m src.search.build_indexes                # build from SharePoint + verify + freshness
.venv/bin/python -m src.search.build_indexes --verify-only  # checks only
```
Runs as you (`az login`): needs Search Service Contributor + Search Index Data Contributor (temporary, D-045) and Foundry User. Re-running changes only files whose SHA-256 changed. Full walkthrough: `docs/learning/05 Data and Search.md` §9.
