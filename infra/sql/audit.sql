/* The auditor's view of a case's trail, and the auditor's right to check the ledger (Part C step C4; FR-1.19,
   BR-1.5; D-075, D-077). Mirrored in docs/schema.sql. Safe to re-run. Applied with `make sql-audit`.

   WHAT: audit.v_case_trail = every ledger row of audit.agent_steps, plus
         - when its transaction was committed and by whom (the ledger's own record, sys.database_ledger_transactions);
         - whether the prompt it names is registered, for which model and with which file hash (config.prompt_versions).
         VIEW LEDGER CONTENT lets the auditor read those ledger records and run sys.sp_verify_database_ledger.
   WHY:  "any decision can be replayed from the audit" (FR-1.19) needs one place to read a case in order; the
         `committed_by` column is the ledger's proof of WHICH identity wrote each row, which the row's own
         actor_id can't prove. The auditor reads through the view: SELECT on the audit schema is enough for the
         prompt columns (the view and config.prompt_versions have the same owner), no access to config is given.
         The auditor, not only the admin, can verify the ledger (separation of duties, §3.11).
   Exercise content: fictional data. */

CREATE OR ALTER VIEW audit.v_case_trail AS
SELECT s.case_id, s.run_id, s.step_seq, s.step_name, s.actor_type, s.actor_id,
       s.prompt_id, s.prompt_version, s.model_deployment, s.input_hash,
       s.retrieved_chunk_ids, s.tool_calls, s.output_ref, s.safety_result,
       s.human_action, s.human_reason, s.latency_ms, s.tokens_in, s.tokens_out, s.occurred_at,
       t.commit_time,
       t.principal_name                       AS committed_by,
       p.model_deployment                     AS prompt_registered_model,
       p.content_hash                         AS prompt_registered_hash
FROM audit.agent_steps s
LEFT JOIN sys.database_ledger_transactions t ON t.transaction_id = s.ledger_start_transaction_id
LEFT JOIN config.prompt_versions p          ON p.prompt_id = s.prompt_id AND p.version = s.prompt_version;
GO

GRANT VIEW LEDGER CONTENT TO auditor;
GO
