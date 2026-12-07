/* D-052 (2026-12-07): the tools read a case's trusted facts through one narrow view.
   Applies the same view and grant as docs/schema.sql to an existing database (safe to re-run).
   Run with: make sql-case-context
   Exercise content: fictional data. */
CREATE OR ALTER VIEW work.v_case_context AS
SELECT  case_id, permit_type, department, application_date, applicant_id, site_id, language
FROM work.submissions;
GO
GRANT SELECT ON work.v_case_context TO agent_reader;
GO
