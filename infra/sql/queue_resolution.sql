/* Closing work-queue items (BF-V34; D-136). Mirrored in docs/schema.sql. Safe to re-run.
   Applied with `make sql-queue-resolution-local` (laptop) and `make sql-queue-resolution` (Azure, approval).

   WHAT: 1. work.work_queue gains `resolution` ('superseded', 'handled', 'dismissed') and `resolved_by` (who closed
            it). `resolved_at` and `assigned_to` were there from the start but nothing ever set them.
         2. work.assign_queue_item @queue_item_id, @assignee: an open item gets an owner (a sign-in name); one
            ledger row 'workflow.queue_item_assigned', actor = the caller.
         3. work.resolve_queue_item @queue_item_id, @resolution, @note: a person closes an open item as handled
            (the case was dealt with) or dismissed (nothing to do, e.g. a test case). One ledger row
            'workflow.queue_item_resolved', actor_type human, actor = the caller (ORIGINAL_LOGIN(), so nobody can
            close an item in someone else's name, as BF-C03), human_action = the resolution, input_hash = SHA-256 of
            the note (the note itself is not stored, D-071, D-112). Refuses an unknown item, one already closed, or
            any other resolution ('superseded' is set only by the agent runtime).
         4. One-off: items whose case has a later run are marked superseded (the rerun replaced the run that
            queued them; the agent runtime does this itself from version 9 on, src/agents/store.py).
            Example (2026-12-18): UC1-PT2-000070's A8 item stays open (no later run); an item of a load-test case
            that was run again is closed as superseded.
   WHY:  §3.11 resilience: failures go to a person "with the full context"; a queue nobody can close can't show
         what is still waiting, so ageing can't be measured (BF-V34, D-135). The procedures fix the ledger's
         step_name and actor, so closing is always on record (FR-1.19), and the ledger stays append-only.
   ROLE: no new grant. The admin (db owner) runs them today; in production an operations role would get EXECUTE.
         The agent runtime closes superseded items with its existing UPDATE on work.* (agent_writer).
   TESTS: tests/agents/test_queue_resolution.py (local SQL Server): resolve writes the columns and one human ledger
         row with the note's hash; a second resolve, an unknown item or resolution 'superseded' is refused and
         nothing is written; assign sets the owner and writes its row; the backfill closes only items with a later
         run; re-running the script changes nothing.
   Exercise content: fictional data. */

IF COL_LENGTH('work.work_queue', 'resolution') IS NULL
    ALTER TABLE work.work_queue ADD resolution VARCHAR(20) NULL
        CONSTRAINT ck_work_queue_resolution CHECK (resolution IN ('superseded', 'handled', 'dismissed'));
IF COL_LENGTH('work.work_queue', 'resolved_by') IS NULL
    ALTER TABLE work.work_queue ADD resolved_by NVARCHAR(256) NULL;
GO

CREATE OR ALTER PROCEDURE work.assign_queue_item
    @queue_item_id BIGINT,
    @assignee      NVARCHAR(256)
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @case_id VARCHAR(20), @run_id UNIQUEIDENTIFIER, @reason VARCHAR(40);
    IF @assignee IS NULL OR @assignee NOT LIKE '_%@_%._%'
        THROW 50131, 'assign_queue_item: assignee must be a sign-in name.', 1;
    SELECT @case_id = case_id, @run_id = run_id, @reason = reason
    FROM work.work_queue WHERE queue_item_id = @queue_item_id AND resolved_at IS NULL;
    IF @case_id IS NULL
        THROW 50132, 'assign_queue_item: no open item with this ID.', 1;
    BEGIN TRANSACTION;
        UPDATE work.work_queue SET assigned_to = @assignee WHERE queue_item_id = @queue_item_id;
        INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, output_ref)
        VALUES (@case_id, @run_id, 'workflow.queue_item_assigned', 'human', ORIGINAL_LOGIN(),
                (SELECT @queue_item_id AS queue_item_id, @reason AS reason, @assignee AS assigned_to
                 FOR JSON PATH, WITHOUT_ARRAY_WRAPPER));
    COMMIT;
END;
GO

CREATE OR ALTER PROCEDURE work.resolve_queue_item
    @queue_item_id BIGINT,
    @resolution    VARCHAR(20),
    @note          NVARCHAR(1000) = NULL
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @case_id VARCHAR(20), @run_id UNIQUEIDENTIFIER, @reason VARCHAR(40);
    IF @resolution IS NULL OR @resolution NOT IN ('handled', 'dismissed')
        THROW 50133, 'resolve_queue_item: resolution must be handled or dismissed.', 1;
    SELECT @case_id = case_id, @run_id = run_id, @reason = reason
    FROM work.work_queue WHERE queue_item_id = @queue_item_id AND resolved_at IS NULL;
    IF @case_id IS NULL
        THROW 50134, 'resolve_queue_item: no open item with this ID.', 1;
    BEGIN TRANSACTION;
        UPDATE work.work_queue
        SET resolved_at = SYSUTCDATETIME(), resolution = @resolution, resolved_by = ORIGINAL_LOGIN(),
            assigned_to = COALESCE(assigned_to, ORIGINAL_LOGIN())
        WHERE queue_item_id = @queue_item_id;
        INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, input_hash, output_ref,
                                       human_action)
        VALUES (@case_id, @run_id, 'workflow.queue_item_resolved', 'human', ORIGINAL_LOGIN(),
                LOWER(CONVERT(CHAR(64), HASHBYTES('SHA2_256', COALESCE(@note, N'')), 2)),
                (SELECT @queue_item_id AS queue_item_id, @reason AS reason, @resolution AS resolution
                 FOR JSON PATH, WITHOUT_ARRAY_WRAPPER),
                @resolution);
    COMMIT;
    SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS step_seq;
END;
GO

-- One-off backfill: an item whose case was run again later is superseded by that run.
UPDATE q
SET resolved_at = SYSUTCDATETIME(), resolution = 'superseded', resolved_by = 'backfill (BF-V34)'
FROM work.work_queue q
JOIN work.case_runs mine ON mine.run_id = q.run_id
WHERE q.resolved_at IS NULL
  AND EXISTS (SELECT 1 FROM work.case_runs later
              WHERE later.case_id = q.case_id AND later.started_at > mine.started_at);
GO
