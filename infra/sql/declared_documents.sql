/* What the applicant SAID each file is, for the tools (Phase 4 P2d; D-128; BF-V04). Mirrored in docs/schema.sql.
   Safe to re-run. Applied with `make sql-declared-docs` (Azure, approval).

   WHAT: work.v_declared_documents: one row per file of a case: case_id, file_name, declared_type. Read from the intake
         API's own ledger row (step_name 'intake.received', output_ref.files: file name, declared type, hash, size),
         the latest one per case. The intake API writes that row when it creates the case (Part B, D-060 to D-066), so
         every case already has it; nothing is copied or backfilled.
   WHY:  extract_document classifies by the printed title. When a scan is so poor that the title can't be read (P2-028's
         ownership evidence: "Evidence of Sand owocevtip"), the file came out `unknown`, so the Intake step left it out
         and the officer's request said "not submitted" instead of "illegible, please re-scan" (RD-07 Art.7). The
         applicant's declared type is the only other source. It is used ONLY for an illegible file whose title can't be
         read, and such a file is still marked illegible (invalid), so a claim can never make a document pass.
   ROLE: SELECT for agent_reader (the tools' identity, id-func-tools-dev), like work.v_case_context (D-052). The view
         shows file names and types only: no case content, no applicant details, nothing else from the ledger.
   TESTS: no local SQL Server test (Docker off); the view is read back in Azure after it is applied (DI-002c in
         docs/logs/06 Evaluation Log.md), and the tool's use of it is tested offline with the labels provider
         (tests/tools/test_extract_document.py, tests/tools/test_contracts.py).
   Exercise content: fictional data. */
CREATE OR ALTER VIEW work.v_declared_documents AS
SELECT  s.case_id, f.file_name, f.declared_type
FROM    audit.agent_steps AS s
CROSS APPLY OPENJSON(s.output_ref, '$.files')
        WITH (file_name NVARCHAR(260) '$.file_name', declared_type VARCHAR(10) '$.declared_type') AS f
WHERE   s.step_name = 'intake.received'
  AND   ISJSON(s.output_ref) = 1
  AND   s.step_seq = (SELECT MAX(s2.step_seq) FROM audit.agent_steps AS s2
                      WHERE s2.case_id = s.case_id AND s2.step_name = 'intake.received');
GO
GRANT SELECT ON work.v_declared_documents TO agent_reader;
GO
