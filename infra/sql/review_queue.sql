/* work.v_review_queue: runs ready for an officer's review (Part F step F1; D-109). Mirrored in docs/schema.sql.
   Safe to re-run. Applied with `make sql-review-queue-local` (laptop) and `make sql-review-queue` (Azure, approval).

   WHAT: one row per case: its LATEST run, when that run ended ready for review (awaiting_review, routed_to_officer,
         rfi_drafted) in the last 14 days, with the outcome (recommendation, tier, who approves), the work-queue reason
         if routed to an officer, and the drafts (pack; letter = RFI or decision letter) as SharePoint paths.
         Example (A1): UC1-PT1-000013, run 3803b6da…, PT-1, air_industrial, awaiting_review, approve, low,
         technical_reviewer, pack Drafts/air_industrial/UC1-PT1-000013/decision_pack_…docx, letter the decision letter
         (D-113, Part F; before F4 the letter was NULL for a pack).
         No applicant text, names or document content: IDs, codes and paths only.
   WHY:  the flow "Case ready" reads it every 5 minutes (D-109) and creates the Dataverse case (D-110); it skips runs
         already in Dataverse, so the view needs no "picked up" marker and the flow writes nothing to work.*.
         A re-run supersedes the earlier run of the same case (latest run only).
   ROLE: workflow_rw = SELECT on this view; its ledger row goes through audit.record_decision (EXECUTE granted in
         infra/sql/record_decision.sql, D-118; the raw INSERT on the ledger granted here until F4 is revoked there).
         Defined for a production service account; in the demo the flow signs in as the admin (D-109 trade-off),
         so it has no member yet.
   TESTS: tests/agents/test_review_queue.py (local SQL Server): A1's re-run supersedes the first run, A2 shows its RFI
         letter, A1 its decision letter (D-113), A5 its work-queue reason, A8 (failed_to_queue) is absent; workflow_rw can
         read the view (its full grants: tests/agents/test_record_decision.py).
   Exercise content: fictional data. */

CREATE OR ALTER VIEW work.v_review_queue AS
WITH latest AS (
    SELECT r.run_id, r.case_id, r.status, r.ended_at,
           ROW_NUMBER() OVER (PARTITION BY r.case_id ORDER BY r.started_at DESC) AS rn
    FROM work.case_runs r
)
SELECT  l.run_id, l.case_id, s.permit_type, s.department, l.status, l.ended_at,
        o.completeness_verdict, o.recommendation, o.risk_tier, o.route_to_role,
        q.reason AS work_queue_reason,
        d.pack_path, d.letter_path, d.letter_type, d.template_version
FROM latest l
JOIN work.submissions s ON s.case_id = l.case_id
LEFT JOIN work.case_outcomes o ON o.run_id = l.run_id
OUTER APPLY (SELECT TOP 1 w.reason FROM work.work_queue w WHERE w.run_id = l.run_id ORDER BY w.queue_item_id) q
OUTER APPLY (SELECT MAX(CASE WHEN x.draft_type = 'decision_pack' THEN x.sharepoint_path END) AS pack_path,
                    MAX(CASE WHEN x.draft_type <> 'decision_pack' THEN x.sharepoint_path END) AS letter_path,
                    MAX(CASE WHEN x.draft_type <> 'decision_pack' THEN x.draft_type END) AS letter_type,
                    MAX(x.template_version) AS template_version
             FROM work.drafts x WHERE x.run_id = l.run_id) d
WHERE l.rn = 1
  AND l.status IN ('awaiting_review', 'routed_to_officer', 'rfi_drafted')
  AND l.ended_at >= DATEADD(day, -14, SYSUTCDATETIME())
  AND COALESCE(d.pack_path, d.letter_path) IS NOT NULL;
GO

IF DATABASE_PRINCIPAL_ID(N'workflow_rw') IS NULL
    CREATE ROLE workflow_rw;
GO
GRANT SELECT ON work.v_review_queue TO workflow_rw;
GO
