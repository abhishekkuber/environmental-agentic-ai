/* Keep the model's own answer on a finding when code didn't accept it (Part D step D3b; D-089).
   Mirrored in docs/schema.sql. Safe to re-run. Applied with `make sql-findings-answer-local` (D3) and
   `make sql-findings-answer` (Azure, D4, approval).

   WHAT: adds work.findings.model_answer NVARCHAR(4000) NULL. Filled only when the finding is "unclear" because
         code overrode the model: its reply wasn't in the agreed shape (twice), or its quote wasn't found word for
         word in the clause. Empty otherwise.
   WHY:  the officer who picks up the unclear requirement sees what the AI said and why it wasn't trusted, instead
         of starting from nothing. Kept in its own column, apart from `rationale`, because Drafting (Part E) writes
         letters from the rationale and an unchecked answer must never reach a letter. Kept here and not in the
         audit ledger: the reply may repeat names or document text, and ledger rows can never be deleted (D-071);
         the ledger keeps only the input hash.
   Exercise content: fictional data. */

IF COL_LENGTH(N'work.findings', N'model_answer') IS NULL
    ALTER TABLE work.findings ADD model_answer NVARCHAR(4000) NULL;
GO
