# 02 Monitoring and Alerts

What to look at, what each alert means, and what nothing is watching yet.

## The dashboard

Azure portal → resource group `rg-permits-dev` → workbook **UC1 operations (permits)** (also under Application Insights `appi-permits-dev` → Workbooks). The top half shows health for the last 24 hours, the bottom half the case figures for the last 7 days. Logs are kept for 30 days. `platform.ops` can open it with read-only roles.

**Every tile reads logs, never the database** (D-135). The agent writes one log line at the end of each run (`uc1.run_metrics`), the tools one per call and one per officer submission (`uc1.review_submitted`), and the platform records requests, model calls and tokens itself. The reason is the database's free offer: any query wakes it, and once awake it stays up at least an hour (about 1,800 of the 100,000 free vCore-seconds a month). A dashboard that queried SQL would use up the allowance just by being opened.

| Tile | Healthy | Look closer when |
|---|---|---|
| Agent runs per hour, and the slowest | About a minute a run; about 75 seconds for 30 pages | A run passes 5 minutes |
| Tool calls by outcome | Almost all `ok` | Errors gather on one tool: that tool's service is the suspect |
| Time inside the tools | Reading takes about 1 second a page | Reading slows while the page count is the same |
| Model tokens per hour | About 5,000 a run | Tokens rise without more runs |
| Model calls by result | 200 | 400 means refused, 429 means too many requests |
| Intake by status and time | 201 | Any 5xx |

## The alerts

Each rule is checked every 15 minutes and emails `platform.ops`. The platform owner reads the alert and the dashboard, and the admin makes the fix.

### `tool-errors` (severity 2)

**Fires when** five or more tool calls fail with a server error in 15 minutes.

1. On the dashboard, find which tool is failing.
2. Check its service: Document Intelligence, Content Safety, AI Search, SharePoint or SQL. A paused database is the most common cause.
3. When the service answers again, rerun the cases queued as `dependency_failure` ([runbook](01%20Runbook.md#handle-the-work-queue)).

### `agent-failed-or-slow` (severity 2)

**Fires when** one agent run fails or takes over 5 minutes.

1. Check whether the database was asleep when the run started.
2. Look for a frozen run with the query below.
3. Read the case trail to see the last step. Rerun the case if it isn't decided or waiting for approval.

### `model-refused` (severity 3)

**Fires when** the model service refuses a request (HTTP 400). Either the safety filter blocked the content or our request was malformed.

1. Find the case from the time of the alert, and read its trail.
2. If a document holds hostile text, leave the case to an officer. Don't rerun it.
3. If ordinary cases are refused, suspect the last release and consider rolling back.

### `token-spike` (severity 3)

**Fires when** more than 300,000 tokens are used in an hour, which is about 50 normal runs.

1. Ask whether someone is running an evaluation or load test. That's the usual reason.
2. If not, stop the agent ([runbook](01%20Runbook.md#stop-the-agent)), then look for repeated runs of one case.

## Checks to run by hand

No alert covers these. Run them as the admin, for example in the portal's query editor for the database. The platform owner can't, because they read case tables. Each one keeps the database awake, so run them once a session.

**Frozen runs.** Should return nothing. It returned 5 on 2026-12-18, all from the second load test (BF-V27); the next agent run closes such runs (D-138). If it returns a row and no case is due, run the check by hand: `EXEC work.close_stalled_runs`.

```sql
SELECT run_id, case_id, started_at FROM work.case_runs
WHERE status = 'running' AND started_at < DATEADD(minute, -15, SYSUTCDATETIME());
```

**Work-queue age.**

```sql
SELECT reason, COUNT(*) AS open_items, MAX(DATEDIFF(hour, created_at, SYSUTCDATETIME())) AS oldest_hours
FROM work.work_queue WHERE resolved_at IS NULL GROUP BY reason ORDER BY open_items DESC;
```

**Outcomes over the last 7 days.** The share of `rfi_drafted` is the RFI rate.

```sql
SELECT status, COUNT(*) AS runs FROM work.case_runs
WHERE started_at >= DATEADD(day, -7, SYSUTCDATETIME()) GROUP BY status;
```

**Hostile text found in documents.**

```sql
SELECT detector, COUNT(*) AS hits, MAX(detected_at) AS latest FROM work.injection_events GROUP BY detector;
```

**Packs received but never run.** It returned 71 on 2026-12-18. These are test submissions.

```sql
SELECT COUNT(*) FROM work.submissions s
WHERE NOT EXISTS (SELECT 1 FROM work.case_runs r WHERE r.case_id = s.case_id);
```

**Approvals.** The run history of **Review and approval** in Power Automate shows failed and timed-out approvals. No Azure alert sees them.

## Case figures (D-135)

Below the six health tiles, the workbook has five tiles for the last 7 days, under the heading **Case figures** (live since 2026-12-18).

| Tile | What it counts | Reported by |
|---|---|---|
| Runs by outcome, and the RFI rate | Runs per status; the share that drafted a request for information | The agent, at the end of each run |
| Retrieval hit rate | Clause lookups that returned every clause asked for | The agent |
| Groundedness (automatic) | Cited findings whose quote is word for word in the clause | The agent |
| Cost drivers per run | Pages read, reader attempts, semantic queries, tokens. Dollars come from [04 Cost Model](04%20Cost%20Model.md) | The agent |
| Officer override rate | Reviews whose outcome differs from the agent's; findings edited or rejected | The copilot's submit tool |

Each figure is one log line, with codes and counts only. The definitions are in `src/agents/run_metrics.py`.

## Against the brief

§3.12 lists what the dashboard and alerts must cover.

| Asked for | Status |
|---|---|
| Request volume, latency, failures | On the dashboard |
| Tokens | On the dashboard |
| Cost | Pages, searches and tokens per run on the dashboard (D-135, live 2026-12-18). Dollars come from a script ([04 Cost Model](04%20Cost%20Model.md)) |
| RFI rate | On the dashboard (D-135, live 2026-12-18) |
| Queue ageing | By hand: `python -m eval.work_queue list` shows each open item's age. Items now close (D-136, live 2026-12-18), so a tile is possible; not built |
| Retrieval hit rate, groundedness | On the dashboard (D-135, live 2026-12-18). The human sample review stays in `eval/groundedness.py --sample` |
| Officer override rate | On the dashboard (D-135, live 2026-12-18; first override seen) |
| Alerts: errors, latency, safety filter | In place |
| Alerts: cost anomalies | Tokens only. Page reading, over 90% of the cost, has no alert |

*Exercise content: fictional data.*
