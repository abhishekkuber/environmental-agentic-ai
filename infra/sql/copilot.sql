/* The officer copilot's window on the run results and its one door into the ledger (Part G step G1; D-121, D-124).
   Mirrored in docs/schema.sql. Safe to re-run. Applied with `make sql-copilot-local` (laptop) and `make sql-copilot`
   (Azure, approval).

   WHAT: four read-only views and one procedure, for the copilot tools on func-tools (src/tools/copilot.py):
         work.v_copilot_case      one row per case: its LATEST run (any status), with the case's permit type and
                                  department, the outcome (completeness, recommendation, risk tier and score, approver
                                  role), the work-queue reason and the agent's plain explanation of it
                                  (work_queue_message, BF-V30, D-139), the draft paths, and the REVIEW STATE of that run, from
                                  the latest ledger row about it: not_submitted; submitted (copilot.review_submitted);
                                  decided (workflow.decision_recorded, approve); returned (the same row, return).
                                  The run's own status stays awaiting_review after a decision (the decision lives in
                                  Dataverse and the ledger), so without this a decided case would look ready for review. Example (A1): UC1-PT1-000013, run
                                  cede8b43…, PT-1, air_industrial, awaiting_review, complete, approve, low, 1.00,
                                  technical_reviewer, pack and letter paths in Drafts/air_industrial/UC1-PT1-000013/.
         work.v_copilot_findings  one row per finding and citation: verdict, rationale, evidence note, the field the
                                  finding rests on (document type, field, value, page, confidence) and the citation
                                  (rule document, clause, version, quote, quote verified, in force on the application date).
         work.v_copilot_details   the run's other lists in one shape (kind, code, text, value, clause): risk factors with
                                  the policy owner's description, proposed conditions, and checklist items that are
                                  missing or invalid.
         audit.record_copilot_event  ONE ledger row per copilot tool call: step_name 'copilot.<event>' (event =
                                  case_viewed, evidence_viewed, review_submitted, access_denied), actor 'human' = the
                                  officer's sign-in name, input_hash = SHA-256 of the officer's reason (submissions;
                                  D-071: hash, not text), output_ref = a short JSON note from the tool (what was asked:
                                  the requirement code, the outcome and finding count, or for a refusal the department
                                  asked for and the officer's departments; never case content). human_action 'submit'
                                  for a submission. Returns the new row's step_seq.
   WHY:  the copilot reads as the tools' managed identity but on the officer's behalf; the views give it exactly the columns
         a review needs (no applicant names or contact details, §3.11 privacy), so the role below needs no table grant.
         Every copilot call, and above all a refusal (A7: "access is denied and the attempt is logged"), lands in the same
         append-only ledger a replay reads (FR-1.19). The procedure fixes step_name and actor_type, so the tools can
         write only these rows (least privilege, the D-118 pattern).
         "Latest run" matches work.v_review_queue (a re-run supersedes the earlier run); unlike that view, any status and
         any age is shown, so the copilot can say "this run isn't ready for review" instead of "no such case".
   ROLE: copilot_reader = SELECT on the views and work.v_case_context, EXECUTE on the procedure. In Azure the tools'
         identity (id-func-tools-dev) is added to it; on the laptop that user doesn't exist, so the step is skipped.
   TESTS: tests/tools/test_copilot_sql.py (local SQL Server): A1 written to the database shows in the case view with its
         outcome and drafts, review state not_submitted → submitted → decided after a recorded approval, a re-run supersedes the first run, findings carry their citations and evidence field, details
         list the risk factors and conditions (A2: missing items); each event writes one human row with the right
         step_name, hash and note; an unknown event, a bad sign-in name or a bad case ID is refused and nothing is
         written; copilot_reader has exactly its grants.
   Exercise content: fictional data. */

CREATE OR ALTER VIEW work.v_copilot_case AS
WITH latest AS (
    SELECT r.run_id, r.case_id, r.status, r.started_at, r.ended_at,
           ROW_NUMBER() OVER (PARTITION BY r.case_id ORDER BY r.started_at DESC) AS rn
    FROM work.case_runs r
)
SELECT  l.case_id, s.permit_type, s.department, l.run_id, l.status AS run_status, l.started_at, l.ended_at,
        o.completeness_verdict, o.recommendation, o.risk_tier, o.total_risk_score, o.route_to_role,
        q.reason AS work_queue_reason,
        JSON_VALUE(CASE WHEN ISJSON(q.context) = 1 THEN q.context END, '$.message') AS work_queue_message,
        d.pack_path, d.letter_path, d.letter_type,
        CASE WHEN h.step_name IS NULL THEN 'not_submitted'
             WHEN h.step_name = 'copilot.review_submitted' THEN 'submitted'
             WHEN h.human_action = 'approve' THEN 'decided'
             ELSE 'returned' END AS review_state,
        h.occurred_at AS review_state_at
FROM latest l
JOIN work.submissions s ON s.case_id = l.case_id
LEFT JOIN work.case_outcomes o ON o.run_id = l.run_id
OUTER APPLY (SELECT TOP 1 w.reason, w.context FROM work.work_queue w WHERE w.run_id = l.run_id
             ORDER BY w.queue_item_id) q
OUTER APPLY (SELECT TOP 1 a.step_name, a.human_action, a.occurred_at FROM audit.agent_steps a
             WHERE a.case_id = l.case_id AND a.run_id = l.run_id
               AND a.step_name IN ('workflow.decision_recorded', 'copilot.review_submitted')
             ORDER BY a.step_seq DESC) h
OUTER APPLY (SELECT MAX(CASE WHEN x.draft_type = 'decision_pack' THEN x.sharepoint_path END) AS pack_path,
                    MAX(CASE WHEN x.draft_type <> 'decision_pack' THEN x.sharepoint_path END) AS letter_path,
                    MAX(CASE WHEN x.draft_type <> 'decision_pack' THEN x.draft_type END) AS letter_type
             FROM work.drafts x WHERE x.run_id = l.run_id) d
WHERE l.rn = 1;
GO

CREATE OR ALTER VIEW work.v_copilot_findings AS
SELECT  f.run_id, f.finding_id, f.requirement_code, f.verdict, f.rationale, f.evidence_note, f.officer_note,
        doc.classified_type AS evidence_document_type, e.field_name AS evidence_field, e.raw_value AS evidence_value,
        e.page AS evidence_page, e.confidence AS evidence_confidence, e.low_confidence AS evidence_low_confidence,
        c.doc_id, c.clause_id, c.clause_version, c.quote, c.quote_verified, c.in_force_on_app_date
FROM work.findings f
LEFT JOIN work.extracted_fields e ON e.field_id = f.evidence_field_id
LEFT JOIN work.documents doc ON doc.document_id = e.document_id
LEFT JOIN work.citations c ON c.finding_id = f.finding_id;
GO

CREATE OR ALTER VIEW work.v_copilot_details AS
SELECT  r.run_id, 'risk_factor' AS kind, r.factor_code AS code, rf.description_en AS text,
        r.factor_value AS value, r.weighted_score AS weighted, CAST(NULL AS VARCHAR(30)) AS clause_id,
        CAST(NULL AS VARCHAR(10)) AS clause_version
FROM work.risk_scores r
JOIN config.risk_factors rf ON rf.factor_code = r.factor_code
UNION ALL
SELECT  p.run_id, 'condition', CAST(p.condition_id AS VARCHAR(40)), p.condition_text, NULL, NULL, p.clause_id,
        p.clause_version
FROM work.proposed_conditions p
UNION ALL
SELECT  ci.run_id, 'checklist_' + ci.status, ci.item_code, ci.reason, NULL, NULL, NULL, NULL
FROM work.completeness_items ci
WHERE ci.status <> 'present';
GO

CREATE OR ALTER PROCEDURE audit.record_copilot_event
    @event       VARCHAR(20),
    @officer     NVARCHAR(256),
    @case_id     VARCHAR(20),
    @run_id      UNIQUEIDENTIFIER = NULL,
    @reason      NVARCHAR(4000)   = NULL,    -- submissions: the officer's overall reason (stored as a hash only)
    @note        NVARCHAR(1000)   = NULL     -- a short JSON note from the tool; no case content
AS
BEGIN
    SET NOCOUNT ON;
    IF @event NOT IN ('case_viewed', 'evidence_viewed', 'review_submitted', 'access_denied')
        THROW 50111, 'record_copilot_event: unknown event.', 1;
    IF @officer IS NULL OR @officer NOT LIKE '_%@_%._%'
        THROW 50112, 'record_copilot_event: officer must be a sign-in name.', 1;
    IF @case_id IS NULL OR @case_id NOT LIKE 'UC1-%'
        THROW 50113, 'record_copilot_event: case_id must be a case ID.', 1;
    IF @note IS NOT NULL AND ISJSON(@note) = 0
        THROW 50114, 'record_copilot_event: note must be JSON.', 1;

    INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, input_hash, output_ref, human_action)
    VALUES (@case_id, @run_id, 'copilot.' + @event, 'human', @officer,
            CASE WHEN @event = 'review_submitted'
                 THEN LOWER(CONVERT(CHAR(64), HASHBYTES('SHA2_256', COALESCE(@reason, N'')), 2)) END,
            @note,
            CASE WHEN @event = 'review_submitted' THEN 'submit' END);

    SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS step_seq;
END;
GO

IF DATABASE_PRINCIPAL_ID(N'copilot_reader') IS NULL
    CREATE ROLE copilot_reader;
GO
GRANT SELECT ON work.v_copilot_case     TO copilot_reader;
GRANT SELECT ON work.v_copilot_findings TO copilot_reader;
GRANT SELECT ON work.v_copilot_details  TO copilot_reader;
GRANT SELECT ON work.v_case_context     TO copilot_reader;
GRANT EXECUTE ON audit.record_copilot_event TO copilot_reader;
GO
IF USER_ID(N'id-func-tools-dev') IS NOT NULL
   AND IS_ROLEMEMBER(N'copilot_reader', N'id-func-tools-dev') = 0
    ALTER ROLE copilot_reader ADD MEMBER [id-func-tools-dev];
GO
/* G5 (D-125): "Review and approval" writes ONE kind of copilot row, access_denied, when it refuses an officer who is not
   in the case's department group (the topic was bypassed). Same door as the tools, so the refusal lands in the same
   ledger (A7). In the demo the flow signs in to SQL as the admin (D-109 trade-off), who can already run it; this grant
   keeps workflow_rw (no members; the permission set for a production service account, record_decision.sql) complete. */
IF DATABASE_PRINCIPAL_ID(N'workflow_rw') IS NOT NULL
    GRANT EXECUTE ON audit.record_copilot_event TO workflow_rw;
GO
