/* Allow the run status `routed_to_officer` (Part D step D3a; D-087). Mirrored in docs/schema.sql.
   Safe to re-run. Applied with `make sql-run-status-local` (D3) and `make sql-run-status` (Azure, D4, approval).

   WHAT: replaces the CHECK constraint on work.case_runs.status with one that also allows routed_to_officer.
         The old constraint has a name SQL Server made up, so it is found by its column, dropped, and
         re-created under a fixed name (ck_case_runs_status) so later changes can name it.
   WHY:  brief A4: a pack with a hidden instruction is processed, not approved, and logged; D-087: the run then
         ends with an officer (work queue injection_suspected) and no AI recommendation. The table must be able
         to record that end state (FR-1.19: every outcome on record).
   Exercise content: fictional data. */

DECLARE @name SYSNAME, @sql NVARCHAR(400);
SELECT @name = cc.name
FROM sys.check_constraints cc
JOIN sys.columns c ON c.object_id = cc.parent_object_id AND c.column_id = cc.parent_column_id
WHERE cc.parent_object_id = OBJECT_ID(N'work.case_runs') AND c.name = N'status'
  AND cc.definition NOT LIKE N'%routed_to_officer%';
IF @name IS NOT NULL
BEGIN
    SET @sql = N'ALTER TABLE work.case_runs DROP CONSTRAINT ' + QUOTENAME(@name);
    EXEC sp_executesql @sql;
END
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'ck_case_runs_status'
               AND parent_object_id = OBJECT_ID(N'work.case_runs'))
    ALTER TABLE work.case_runs ADD CONSTRAINT ck_case_runs_status
        CHECK (status IN ('running','awaiting_review','rfi_drafted','routed_to_officer','completed','failed_to_queue'));
GO
