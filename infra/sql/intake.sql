/* Part B, step B1 (2026-12-09): what the intake API needs in Azure SQL. Mirrors docs/schema.sql; safe to re-run.
   - pack_sha256: one hash over the request's fields and every file's hash. Tells a retry of the same pack
     (same submission_id, same hash → return the existing case) from a changed pack (same submission_id,
     different hash → 409 conflict). Handoff 2026-12-08-phase3b-intake §2.
   - Two sequences give the case numbers, one per permit type: UC1-PT1-000001, UC1-PT2-000001 (D-061).
     The caller never chooses a case ID. NO CACHE: a restart doesn't skip a block of numbers.
   - intake_api may take the next number (NEXT VALUE FOR needs UPDATE on the sequence) and nothing more.
   - B4 (2026-12-09): intake_api may read config.checklist_items, the table check_completeness reads, so the API
     and the tools check declared document types against the same list (BR-1.7). That one table only.
   Run with: make sql-intake
   Exercise content: fictional data. */
IF COL_LENGTH('work.submissions', 'pack_sha256') IS NULL
    ALTER TABLE work.submissions ADD pack_sha256 CHAR(64) NOT NULL;   -- the table is empty until intake runs
GO
IF OBJECT_ID('work.case_seq_pt1', 'SO') IS NULL
    CREATE SEQUENCE work.case_seq_pt1 AS INT START WITH 1 INCREMENT BY 1 NO CACHE;
GO
IF OBJECT_ID('work.case_seq_pt2', 'SO') IS NULL
    CREATE SEQUENCE work.case_seq_pt2 AS INT START WITH 1 INCREMENT BY 1 NO CACHE;
GO
GRANT UPDATE ON OBJECT::work.case_seq_pt1 TO intake_api;
GRANT UPDATE ON OBJECT::work.case_seq_pt2 TO intake_api;
GO
GRANT SELECT ON config.checklist_items TO intake_api;   -- B4
GO
