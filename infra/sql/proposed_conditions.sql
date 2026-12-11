/* work.proposed_conditions: the conditions Compliance proposes for a run (D-108). Part E step E3.
   Mirrored in docs/schema.sql. Safe to re-run.
   Applied with `make sql-conditions-local` (laptop) and `make sql-conditions` (Azure, approval).

   WHAT: one row per proposed condition: the run, the condition as the officer reads it, and the clause (with its
         version) that asks for it. Example: UC1-P1-006, "Continuous PM10 monitoring with quarterly reporting
         (RD-02 Art.5): 10.9 t/yr is above 75% of the limit.", RD-02 Art.5, v1.
   WHY:  E0 found the conditions decided "approve with conditions" but were stored nowhere. The permit carries them,
         so the decision record must hold them (FR-1.19); the Draft step (FR-1.14), the approval flow (Part F) and
         the copilot (Part G) read them here. No new grant: agent_writer already has SELECT, INSERT, UPDATE on the
         work schema, so the agent identity can write it.
   Exercise content: fictional data. */

IF OBJECT_ID(N'work.proposed_conditions') IS NULL
CREATE TABLE work.proposed_conditions (
    condition_id        BIGINT IDENTITY NOT NULL PRIMARY KEY,
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    condition_text      NVARCHAR(500)   NOT NULL,
    clause_id           VARCHAR(30)     NULL,
    clause_version      VARCHAR(10)     NULL,
    created_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
);
