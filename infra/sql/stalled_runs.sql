/* Runs whose container died: end them and hand the case to a person (BF-V27; D-138). Mirrored in docs/schema.sql.
   Safe to re-run. Applied with `make sql-stalled-runs-local` (laptop) and `make sql-stalled-runs` (Azure, approval).

   WHAT: work.close_stalled_runs @quiet_minutes = 15. A run is stalled when its status is still 'running', it started
         more than @quiet_minutes ago AND it has written no audit row for that long. For each one, in one transaction:
           - work.case_runs: status failed_to_queue, ended_at set;
           - work.work_queue: one item, reason 'other', context {error: run_stalled, last_step, message, ...}, unless the
             case already has a later run (that run replaced it, as D-136 does for other items);
           - two ledger rows, actor 'stalled-run-check': workflow.work_queue (if an item was made) and
             workflow.run_ended, the last row every run has (D-096).
         Returns one row per run closed: case_id, run_id, queued (1 or 0).
         Example (LOAD-002, 2026-12-17): 5 of 20 runs stopped at 08:11 and stayed 'running' for days.
   WHY:  §3.11 resilience, "no silent drops". The code that reports a failure runs inside the container, so it can't
         report that container's own death; the next agent run does, when it starts (src/agents/workflow.py).
         No timer: each check would wake the free database for an hour (D-031). On a paid plan a timer would also
         call this every 5 minutes (D-138, roadmap).
         Silence, not age: a slow run with many retries may pass 15 minutes, but a tool call ends within 180 s and
         writes a row, so a living run is never quiet for 15. Officers' rows (actor_type human) don't count: opening
         the case in the copilot must not make a dead run look alive. Under 5 minutes is refused for the same reason.
         Reason 'other': the cause isn't known (BF-V27 points to the platform, not confirmed), so it doesn't claim
         a dependency failed. READPAST: when 20 runs start together, each stalled run is closed once.
   ROLE: EXECUTE for agent_writer (the agent). No table grant is added.
   TESTS: tests/agents/test_stalled_runs.py (local SQL Server).
   Exercise content: fictional data. */

CREATE OR ALTER PROCEDURE work.close_stalled_runs
    @quiet_minutes INT = 15
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    IF @quiet_minutes IS NULL OR @quiet_minutes < 5
        THROW 50141, 'close_stalled_runs: quiet_minutes must be 5 or more.', 1;
    DECLARE @before DATETIME2 = DATEADD(minute, -@quiet_minutes, SYSUTCDATETIME());
    DECLARE @closed TABLE (run_id UNIQUEIDENTIFIER PRIMARY KEY, case_id VARCHAR(20), started_at DATETIME2,
                           queued BIT DEFAULT 0, last_step VARCHAR(60));
    BEGIN TRANSACTION;
        UPDATE r
        SET status = 'failed_to_queue', ended_at = SYSUTCDATETIME()
        OUTPUT inserted.run_id, inserted.case_id, inserted.started_at INTO @closed (run_id, case_id, started_at)
        FROM work.case_runs r WITH (ROWLOCK, READPAST, UPDLOCK)
        WHERE r.status = 'running' AND r.started_at < @before
          AND NOT EXISTS (SELECT 1 FROM audit.agent_steps a
                          WHERE a.case_id = r.case_id AND a.run_id = r.run_id AND a.actor_type <> 'human'
                            AND a.occurred_at >= @before);

        UPDATE c
        SET queued = CASE WHEN EXISTS (SELECT 1 FROM work.case_runs later WHERE later.case_id = c.case_id
                                         AND later.started_at > c.started_at) THEN 0 ELSE 1 END,
            last_step = (SELECT TOP 1 a.step_name FROM audit.agent_steps a WHERE a.case_id = c.case_id
                           AND a.run_id = c.run_id AND a.actor_type <> 'human' ORDER BY a.step_seq DESC)
        FROM @closed c;

        INSERT INTO work.work_queue (case_id, run_id, reason, context)
        SELECT c.case_id, c.run_id, 'other',
               (SELECT c.case_id AS case_id, 'run_stalled' AS error, c.last_step AS last_step,
                       @quiet_minutes AS quiet_minutes, CAST(0 AS BIT) AS partial_decision,
                       'The AI run stopped partway and never finished, so it made no recommendation. '
                       + 'Any findings shown are incomplete. Please run the case again, or assess it yourself.' AS message
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM @closed c WHERE c.queued = 1;

        INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, output_ref)
        SELECT c.case_id, c.run_id, 'workflow.work_queue', 'system', 'stalled-run-check',
               (SELECT 'work.work_queue' AS [table], LOWER(CONVERT(VARCHAR(36), c.run_id)) AS run_id, 'other' AS reason
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)
        FROM @closed c WHERE c.queued = 1;

        INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, output_ref)
        SELECT c.case_id, c.run_id, 'workflow.run_ended', 'system', 'stalled-run-check',
               (SELECT 'work.case_runs' AS [table], LOWER(CONVERT(VARCHAR(36), c.run_id)) AS run_id,
                       'failed_to_queue' AS status, NULL AS completeness, NULL AS recommendation, NULL AS risk_tier,
                       NULL AS route_to_role, CASE WHEN c.queued = 1 THEN 'other' END AS work_queue_reason,
                       JSON_QUERY('[]') AS steps, 0 AS tokens_in, 0 AS tokens_out, 'run_stalled' AS error
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM @closed c;
    COMMIT;
    SELECT case_id, run_id, queued FROM @closed ORDER BY started_at;
END;
GO

IF DATABASE_PRINCIPAL_ID(N'agent_writer') IS NOT NULL
    GRANT EXECUTE ON work.close_stalled_runs TO agent_writer;
GO
