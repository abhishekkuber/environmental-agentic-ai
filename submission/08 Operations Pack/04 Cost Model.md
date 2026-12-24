# 04 Cost Model

What one application costs, what the environment costs when idle, and what would change at higher volume. Prices are Azure list prices in US dollars, fetched on 2026-12-16.

## Per application

| Pack | Cost | Source |
|---|---|---|
| Ordinary pack, 9 pages | **$0.10** | Acceptance runs, 2026-12-17: $0.092 to $0.096 |
| 30-page pack | **$0.31** | Performance runs, 2026-12-17 |

Where the $0.096 goes for scenario A1 (complete pack, 9 pages):

| Part | Cost | Share |
|---|---|---|
| Reading the documents ($10 per 1,000 pages) | $0.090 | 94% |
| The AI model | $0.003 | 3% |
| Safety check and search | $0.003 | 3% |

**Tokens per run.** About 5,000 tokens a run (4,500 in, 500 out), whatever the pack's size, because the model reads requirements, clauses and a few extracted facts, never the documents:

| Run | Pages | Model calls | Tokens in / out | Model cost | Run cost |
|---|---|---|---|---|---|
| A1, complete pack | 9 | 6 | 4,543 / 500 | $0.0026 | $0.096 |
| A6, high risk (one more requirement) | 9 | 7 | 5,419 / 613 | $0.0031 | $0.096 |
| A2, incomplete (RFI) | 9 | 0 | 0 / 0 | $0 | $0.092 |
| 30-page packs (PF-001 to PF-005) | 30 | 6 to 8 | 4,543–6,232 / 485–726 | about $0.003 | $0.31 |

At gpt-4.1-mini's $0.40 per million tokens in and $1.60 out, A1 is 4,543 × $0.40/M + 500 × $1.60/M ≈ $0.0026. An incomplete pack uses no tokens: the RFI letter is filled by code (D-102).

**The page count sets the cost.** As a rule of thumb, allow one cent a page plus half a cent. A cheaper model would save almost nothing. Reading pages twice is what hurts, for example when a failing document is retried.

These figures leave out the compute for the agent, tools and database, and the officer's copilot questions, which Copilot Studio bills separately.

## Monthly volume

Calculated from the figures above, for processing only:

| Applications a month | All 9-page packs | All 30-page packs |
|---|---|---|
| 100 | $10 | $31 |
| 1,000 | $96 | $310 |
| 10,000 | $960 | $3,100 |

## The environment itself

Azure charged about **$1.30** in total from 2026-11-27 to 2026-12-16, mostly for the container registry. The four alert rules, added after that, cost about $2 a month.

It's this low because several services are on free tiers:

| Service | Free limit | At the limit |
|---|---|---|
| Azure SQL | 100,000 vCore-seconds a month | The database pauses until the 1st |
| Search ranking | 1,000 queries a month | Not tested |
| Content Safety | 5 requests a second | Requests are refused and retried. Seen twice with 20 runs at once |
| AI Search | One small shared service | Must move to a paid tier for production |

The bill shows no charge for document pages, although the runs used a paid tier. We don't know why (Q-20), so plan with the list price.

## What keeps it low

- Functions and the agent run only when called. The agent's container stops 2 minutes after its last request.
- **Case ready** stays off outside sessions.
- We removed an extra reading feature that added $6 per 1,000 pages and changed no result. That cut a run from $0.15 to $0.10 (decision D-132).

## Update the figures

```bash
.venv/bin/python -m eval.prices --refresh
.venv/bin/python -m eval.perf_report --tag <name>
```

The first fetches today's list prices into `eval/prices.yaml`. The second prices recorded runs from the ledger and runs no cases. `eval/cost_model.py` holds the method and its assumptions.

*Exercise content: fictional data.*
