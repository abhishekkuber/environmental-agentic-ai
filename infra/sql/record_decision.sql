/* audit.record_decision: the approval flow's one door into the ledger (Part F step F4; D-112, D-118).
   Mirrored in docs/schema.sql. Safe to re-run. Applied with `make sql-record-decision-local` (laptop) and
   `make sql-record-decision` (Azure, approval).

   WHAT: inserts ONE row into audit.agent_steps for an officer's answer to an approval:
           step_name  'workflow.decision_recorded' (fixed here, not by the caller)
           actor_type 'human' (fixed), actor_id = the approver's sign-in name (D-071 clarification: staff identity kept)
           human_action 'approve' or 'return'
           input_hash = SHA-256 of the approver's comment, as 64 hex characters (D-112: the reason as a hash, not text).
                        Computed over the comment as NVARCHAR, i.e. its UTF-16LE bytes: to check a comment later,
                        hash the same string the same way (HASHBYTES('SHA2_256', CAST(@text AS NVARCHAR(4000)))).
           output_ref = JSON pointer to the Dataverse decision row: {"store":"dataverse","table":"tm_reviewdecision",
                        "row_id":…, "proposed_outcome":…, "escalated":…}
         @comment and @decision_row_id may be left out (default NULL): Power Automate's SQL connector doesn't send a
         parameter whose value is empty (a high-risk approval without a reason; a return, which has no decision row).
         Without a row the pointer is {"store":…,"table":…,"proposed_outcome":…,"escalated":…}, no row_id.
         It refuses an unknown run for the case, an outcome other than approve/return, or an approver that isn't a
         sign-in name; on success it returns the new row's step_seq.
         Example (A1): EXEC audit.record_decision 'UC1-PT1-000013', '3803B6DA-…', 'reviewer.air@…', 'approve',
         N'Conditions 1–3 standard', '<Dataverse row ID>', 'approve', 0 → one ledger row, human, approve, hash.
   WHY:  every decision replays from the ledger (FR-1.19), with who and when (§3.11). Power Automate has no SHA-256
         function, so SQL computes the hash (D-118). The procedure fixes step_name and actor_type, so its caller can
         write only this one kind of ledger row: the role workflow_rw gets EXECUTE on it and loses its raw INSERT on
         the ledger (least privilege, D-037). The ledger stays append-only (Part C): nothing here updates or deletes.
   TESTS: tests/agents/test_record_decision.py (local SQL Server): an approval writes one human row with the hash of
         the comment and the Dataverse pointer; a return writes 'return'; an empty comment hashes the empty string; a return with
         the comment and the decision row left out (as the flow sends it) is accepted;
         an unknown run, a run of another case, a bad outcome or a bad approver → refused, nothing written;
         workflow_rw has SELECT on the view and EXECUTE on this procedure, and no INSERT on the ledger.
   Exercise content: fictional data. */

CREATE OR ALTER PROCEDURE audit.record_decision
    @case_id          VARCHAR(20),
    @run_id           UNIQUEIDENTIFIER,
    @approver         NVARCHAR(256),
    @outcome          VARCHAR(10),
    @comment          NVARCHAR(4000)   = NULL,    -- optional: the SQL connector leaves out an empty value
    @decision_row_id  UNIQUEIDENTIFIER = NULL,    -- optional: a return has no decision row
    @proposed_outcome VARCHAR(30),
    @escalated        BIT
AS
BEGIN
    SET NOCOUNT ON;
    IF @outcome NOT IN ('approve', 'return')
        THROW 50101, 'record_decision: outcome must be approve or return.', 1;
    IF @approver IS NULL OR @approver NOT LIKE '_%@_%._%'
        THROW 50102, 'record_decision: approver must be a sign-in name.', 1;
    IF NOT EXISTS (SELECT 1 FROM work.case_runs WHERE run_id = @run_id AND case_id = @case_id)
        THROW 50103, 'record_decision: no such run for this case.', 1;

    INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, input_hash, output_ref,
                                   human_action)
    VALUES (@case_id, @run_id, 'workflow.decision_recorded', 'human', @approver,
            LOWER(CONVERT(CHAR(64), HASHBYTES('SHA2_256', COALESCE(@comment, N'')), 2)),
            (SELECT 'dataverse' AS [store], 'tm_reviewdecision' AS [table], @decision_row_id AS row_id,
                    @proposed_outcome AS proposed_outcome, @escalated AS escalated
             FOR JSON PATH, WITHOUT_ARRAY_WRAPPER),
            @outcome);

    SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS step_seq;
END;
GO

IF DATABASE_PRINCIPAL_ID(N'workflow_rw') IS NULL
    CREATE ROLE workflow_rw;
GO
GRANT EXECUTE ON audit.record_decision TO workflow_rw;
REVOKE INSERT ON audit.agent_steps FROM workflow_rw;     -- the procedure is the only way in (D-118)
GO
