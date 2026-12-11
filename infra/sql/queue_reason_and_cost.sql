/* Work-queue reason `activity_not_covered` (D-095) and run cost stored as NULL, "not estimated" (D-099).
   Part D step D4e. Mirrored in docs/schema.sql. Safe to re-run.
   Applied with `make sql-queue-cost-local` (laptop) and `make sql-queue-cost` (Azure, approval).

   WHAT: 1. replaces the CHECK constraint on work.work_queue.reason with one that also allows activity_not_covered.
            The old constraint has a name SQL Server made up, so it is found by its column, dropped, and re-created
            under a fixed name (ck_work_queue_reason), as run_status.sql did for case_runs.status.
         2. work.case_runs.cost_estimate_usd: drops its DEFAULT 0 and allows NULL. The runtime writes NULL.
   WHY:  1. brief A5 and FR-1.10: when no rule covers the activity, a person decides; D-095 sends the case to an
            officer with no recommendation, through the same work queue as the other hand-overs (§3.8).
         2. D-099: a 0 would read as "this run cost nothing". The cost per application is worked out in the
            Phase 4 report from the tokens and pages that are recorded (§5.1 cost per application).
   Exercise content: fictional data. */

DECLARE @name SYSNAME, @sql NVARCHAR(400);

SELECT @name = cc.name
FROM sys.check_constraints cc
JOIN sys.columns c ON c.object_id = cc.parent_object_id AND c.column_id = cc.parent_column_id
WHERE cc.parent_object_id = OBJECT_ID(N'work.work_queue') AND c.name = N'reason'
  AND cc.definition NOT LIKE N'%activity_not_covered%';
IF @name IS NOT NULL
BEGIN
    SET @sql = N'ALTER TABLE work.work_queue DROP CONSTRAINT ' + QUOTENAME(@name);
    EXEC sp_executesql @sql;
END
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'ck_work_queue_reason'
               AND parent_object_id = OBJECT_ID(N'work.work_queue'))
    ALTER TABLE work.work_queue ADD CONSTRAINT ck_work_queue_reason
        CHECK (reason IN ('dependency_failure','step_budget_exceeded','validation_failure','injection_suspected',
                          'activity_not_covered','other'));

SET @name = NULL;
SELECT @name = dc.name
FROM sys.default_constraints dc
JOIN sys.columns c ON c.object_id = dc.parent_object_id AND c.column_id = dc.parent_column_id
WHERE dc.parent_object_id = OBJECT_ID(N'work.case_runs') AND c.name = N'cost_estimate_usd';
IF @name IS NOT NULL
BEGIN
    SET @sql = N'ALTER TABLE work.case_runs DROP CONSTRAINT ' + QUOTENAME(@name);
    EXEC sp_executesql @sql;
END
ALTER TABLE work.case_runs ALTER COLUMN cost_estimate_usd DECIMAL(10,4) NULL;
GO
