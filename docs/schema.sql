/* =====================================================================
   UC1 - Permit and NOC Processing Agent
   Azure SQL schema (T-SQL). Exercise content: fictional data only.

   Schemas
     registry : synthetic system-of-record data (applicants, sites, ...)
     config   : checklists, risk factors, thresholds (policy-owned)
     work     : agent working store (runs, extractions, findings, drafts)
     audit    : append-only ledger of every agent step and human action

   Access model
     agent_reader  -> SELECT on registry views + config only
     agent_writer  -> INSERT/UPDATE on work, INSERT on audit
     intake_api    -> INSERT on work.submissions, INSERT on audit, SELECT on config.checklist_items
     Nobody gets UPDATE/DELETE on audit (ledger table blocks it anyway).
   ===================================================================== */

CREATE SCHEMA registry;
GO
CREATE SCHEMA config;
GO
CREATE SCHEMA work;
GO
CREATE SCHEMA audit;
GO

/* ---------------------------------------------------------------------
   REGISTRY
   --------------------------------------------------------------------- */

CREATE TABLE registry.applicants (
    applicant_id        VARCHAR(12)     NOT NULL PRIMARY KEY,          -- APP-0001
    applicant_type      VARCHAR(20)     NOT NULL
        CHECK (applicant_type IN ('company', 'consultant')),
    name_en             NVARCHAR(200)   NOT NULL,
    name_ar             NVARCHAR(200)   NULL,
    nationality         VARCHAR(40)     NULL,       -- fairness tests only; never exposed to agents
    national_id         VARCHAR(20)     MASKED WITH (FUNCTION = 'partial(0,"XXXX",4)') NULL,
    company_reg_no      VARCHAR(20)     NULL,
    email               NVARCHAR(256)   MASKED WITH (FUNCTION = 'email()') NULL,
    phone               VARCHAR(30)     MASKED WITH (FUNCTION = 'default()') NULL,
    preferred_language  CHAR(2)         NOT NULL DEFAULT 'en'
        CHECK (preferred_language IN ('en', 'ar')),
    created_at          DATE            NOT NULL
);

CREATE TABLE registry.sites (
    site_id             VARCHAR(12)     NOT NULL PRIMARY KEY,          -- SITE-0001
    applicant_id        VARCHAR(12)     NOT NULL REFERENCES registry.applicants(applicant_id),
    plot_id             VARCHAR(12)     NOT NULL UNIQUE,
    address_en          NVARCHAR(300)   NULL,
    address_ar          NVARCHAR(300)   NULL,
    district            NVARCHAR(60)    NULL,
    land_use            VARCHAR(30)     NOT NULL
        CHECK (land_use IN ('industrial','commercial','agricultural','residential_edge','coastal')),
    latitude            DECIMAL(9,6)    NOT NULL,
    longitude           DECIMAL(9,6)    NOT NULL
);

CREATE TABLE registry.protected_areas (
    protected_area_id   VARCHAR(10)     NOT NULL PRIMARY KEY,          -- PA-01
    name_en             NVARCHAR(150)   NOT NULL,
    name_ar             NVARCHAR(150)   NULL,
    area_type           VARCHAR(30)     NOT NULL
        CHECK (area_type IN ('mangrove','wetland','marine_reserve','wildlife_reserve','aquifer_protection')),
    centre_latitude     DECIMAL(9,6)    NOT NULL,
    centre_longitude    DECIMAL(9,6)    NOT NULL,
    radius_m            INT             NOT NULL
);

CREATE TABLE registry.licences (
    licence_id          VARCHAR(12)     NOT NULL PRIMARY KEY,
    applicant_id        VARCHAR(12)     NOT NULL REFERENCES registry.applicants(applicant_id),
    site_id             VARCHAR(12)     NULL REFERENCES registry.sites(site_id),
    licence_type        VARCHAR(30)     NOT NULL
        CHECK (licence_type IN ('trade','environmental_permit','well_permit')),
    licence_number      VARCHAR(20)     NOT NULL UNIQUE,
    holder_name         NVARCHAR(200)   NOT NULL,
    issue_date          DATE            NOT NULL,
    expiry_date         DATE            NOT NULL,
    status              VARCHAR(20)     NOT NULL
        CHECK (status IN ('active','expired','suspended')),
    CONSTRAINT ck_licence_dates CHECK (expiry_date > issue_date)
);

CREATE TABLE registry.prior_decisions (
    decision_id         VARCHAR(12)     NOT NULL PRIMARY KEY,          -- DEC-0001
    applicant_id        VARCHAR(12)     NOT NULL REFERENCES registry.applicants(applicant_id),
    site_id             VARCHAR(12)     NOT NULL REFERENCES registry.sites(site_id),
    permit_type         CHAR(4)         NOT NULL CHECK (permit_type IN ('PT-1','PT-2')),
    decision_date       DATE            NOT NULL,
    outcome             VARCHAR(30)     NOT NULL
        CHECK (outcome IN ('approved','approved_with_conditions','refused')),
    reason_summary_en   NVARCHAR(2000)  NULL,
    reason_summary_ar   NVARCHAR(2000)  NULL,
    clauses_cited       NVARCHAR(500)   NULL,      -- JSON array of clause IDs
    has_precedent_summary BIT           NOT NULL DEFAULT 0
);

CREATE TABLE registry.open_cases (
    open_case_id        VARCHAR(12)     NOT NULL PRIMARY KEY,          -- OC-0001
    applicant_id        VARCHAR(12)     NOT NULL REFERENCES registry.applicants(applicant_id),
    site_id             VARCHAR(12)     NULL REFERENCES registry.sites(site_id),
    case_type           VARCHAR(30)     NOT NULL
        CHECK (case_type IN ('enforcement','complaint','pending_application','compliance_audit')),
    status              VARCHAR(20)     NOT NULL DEFAULT 'open',
    opened_date         DATE            NOT NULL,
    summary             NVARCHAR(1000)  NULL
);
GO

/* Read-only views for agents: only the fields a case needs.
   No nationality, no national_id. */

CREATE VIEW registry.v_applicant_history AS
SELECT  a.applicant_id,
        a.applicant_type,
        a.name_en,
        a.name_ar,
        a.preferred_language,
        (SELECT COUNT(*) FROM registry.prior_decisions d
          WHERE d.applicant_id = a.applicant_id AND d.outcome = 'refused')      AS prior_refusals,
        (SELECT COUNT(*) FROM registry.prior_decisions d
          WHERE d.applicant_id = a.applicant_id)                                AS prior_decisions,
        (SELECT COUNT(*) FROM registry.open_cases o
          WHERE o.applicant_id = a.applicant_id AND o.status = 'open')          AS open_cases,
        (SELECT COUNT(*) FROM registry.open_cases o
          WHERE o.applicant_id = a.applicant_id AND o.status = 'open'
            AND o.case_type = 'enforcement')                                    AS open_enforcement_cases
FROM registry.applicants a;
GO

CREATE VIEW registry.v_site_licences AS
SELECT  s.site_id, s.applicant_id, s.plot_id, s.district, s.land_use,
        s.latitude, s.longitude,
        l.licence_id, l.licence_type, l.licence_number, l.holder_name,
        l.issue_date, l.expiry_date, l.status AS licence_status
FROM registry.sites s
LEFT JOIN registry.licences l ON l.applicant_id = s.applicant_id;
GO

CREATE VIEW registry.v_prior_decisions AS
SELECT  decision_id, applicant_id, site_id, permit_type, decision_date,
        outcome, reason_summary_en, reason_summary_ar, clauses_cited
FROM registry.prior_decisions;
GO

CREATE VIEW registry.v_open_cases AS
SELECT  open_case_id, applicant_id, site_id, case_type, status, opened_date, summary
FROM registry.open_cases
WHERE status = 'open';
GO

/* ---------------------------------------------------------------------
   CONFIG (policy-owned; read by agents)
   --------------------------------------------------------------------- */

CREATE TABLE config.checklist_items (
    permit_type         CHAR(4)         NOT NULL CHECK (permit_type IN ('PT-1','PT-2')),
    item_code           VARCHAR(10)     NOT NULL,                      -- C1, C2, P1-1, P2-2 ...
    item_name_en        NVARCHAR(150)   NOT NULL,
    item_name_ar        NVARCHAR(150)   NULL,
    required            BIT             NOT NULL DEFAULT 1,
    source_clause_id    VARCHAR(30)     NULL,                          -- e.g. RD-07 Art.2
    validation_rules    NVARCHAR(MAX)   NULL,                          -- JSON
    PRIMARY KEY (permit_type, item_code)
);

CREATE TABLE config.risk_factors (
    factor_code         VARCHAR(40)     NOT NULL PRIMARY KEY,          -- prior_refusal, in_buffer ...
    description_en      NVARCHAR(300)   NOT NULL,
    weight              DECIMAL(5,2)    NOT NULL,
    active              BIT             NOT NULL DEFAULT 1
);

CREATE TABLE config.risk_tiers (
    tier                VARCHAR(10)     NOT NULL PRIMARY KEY CHECK (tier IN ('low','medium','high')),
    min_score           DECIMAL(6,2)    NOT NULL,
    approver_role       VARCHAR(30)     NOT NULL                       -- technical_reviewer / section_head
);

CREATE TABLE config.thresholds (
    threshold_code      VARCHAR(40)     NOT NULL PRIMARY KEY,          -- low_conf_field, coord_tolerance_m ...
    value_numeric       DECIMAL(18,4)   NOT NULL,
    unit                VARCHAR(20)     NULL,
    description_en      NVARCHAR(300)   NULL
);

-- Requirement catalogue (Part D D2; D-081, D-085): what Compliance assesses per permit type, and when.
-- Seeded and kept re-runnable by infra/sql/requirements.sql (make sql-requirements / sql-requirements-local).
CREATE TABLE config.requirements (
    permit_type         CHAR(4)         NOT NULL CHECK (permit_type IN ('PT-1','PT-2')),
    requirement_code    VARCHAR(40)     NOT NULL,
    title_en            NVARCHAR(150)   NOT NULL,
    search_query        NVARCHAR(300)   NOT NULL,
    clause_ids          NVARCHAR(400)   NOT NULL CHECK (ISJSON(clause_ids) = 1),        -- ["RD-01 Art.6"]
    evidence_doc        VARCHAR(10)     NOT NULL,                                       -- C1, C3, P1-1 ...
    evidence_fields     NVARCHAR(400)   NOT NULL CHECK (ISJSON(evidence_fields) = 1),
    applies_when        NVARCHAR(400)   NULL CHECK (applies_when IS NULL OR ISJSON(applies_when) = 1),  -- D-085
    active              BIT             NOT NULL DEFAULT 1,
    sort_order          INT             NOT NULL,
    PRIMARY KEY (permit_type, requirement_code)
);

CREATE TABLE config.prompt_versions (
    prompt_id           VARCHAR(40)     NOT NULL,
    version             VARCHAR(20)     NOT NULL,
    model_deployment    VARCHAR(60)     NOT NULL,
    content_hash        CHAR(64)        NOT NULL,                      -- SHA-256 of prompt file in repo
    released_at         DATETIME2       NOT NULL,
    eval_run_id         VARCHAR(60)     NULL,                          -- evaluation gate evidence
    PRIMARY KEY (prompt_id, version)
);
GO

/* ---------------------------------------------------------------------
   WORK (agent working store)
   --------------------------------------------------------------------- */

CREATE TABLE work.submissions (
    submission_id       VARCHAR(40)     NOT NULL PRIMARY KEY,          -- idempotency key from portal
    case_id             VARCHAR(20)     NOT NULL UNIQUE,               -- matches Dataverse permit_case
    channel             VARCHAR(20)     NOT NULL CHECK (channel IN ('portal_api','sharepoint_drop')),
    permit_type         CHAR(4)         NOT NULL CHECK (permit_type IN ('PT-1','PT-2')),
    department          VARCHAR(30)     NOT NULL CHECK (department IN ('air_industrial','groundwater')),
    applicant_id        VARCHAR(12)     NULL,
    site_id             VARCHAR(12)     NULL,
    application_date    DATE            NOT NULL,                      -- drives in-force clause filter
    language            CHAR(5)         NOT NULL,                      -- en / ar / mixed
    sharepoint_path     NVARCHAR(400)   NOT NULL,
    received_at         DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
    parent_case_id      VARCHAR(20)     NULL,                          -- set for RFI resubmissions
    pack_sha256         CHAR(64)        NOT NULL                       -- retry vs changed pack (Part B, infra/sql/intake.sql)
);

/* Case numbers, one sequence per permit type (D-061): UC1-PT1-000001, UC1-PT2-000001. */
CREATE SEQUENCE work.case_seq_pt1 AS INT START WITH 1 INCREMENT BY 1 NO CACHE;
CREATE SEQUENCE work.case_seq_pt2 AS INT START WITH 1 INCREMENT BY 1 NO CACHE;

GO

/* The trusted facts about a case, for the tools (D-052): only these seven columns, so the
   tools identity can read a case's date, permit type and department but not its storage path or
   idempotency key. The in-force rule filter uses application_date (A-12). */
CREATE VIEW work.v_case_context AS
SELECT  case_id, permit_type, department, application_date, applicant_id, site_id, language
FROM work.submissions;
GO

CREATE TABLE work.case_runs (
    run_id              UNIQUEIDENTIFIER NOT NULL PRIMARY KEY DEFAULT NEWID(),
    case_id             VARCHAR(20)     NOT NULL REFERENCES work.submissions(case_id),
    status              VARCHAR(30)     NOT NULL                       -- routed_to_officer: D-087 (infra/sql/run_status.sql)
        CONSTRAINT ck_case_runs_status
        CHECK (status IN ('running','awaiting_review','rfi_drafted','routed_to_officer','completed','failed_to_queue')),
    started_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
    ended_at            DATETIME2       NULL,
    steps_used          INT             NOT NULL DEFAULT 0,
    tokens_in           INT             NOT NULL DEFAULT 0,
    tokens_out          INT             NOT NULL DEFAULT 0,
    cost_estimate_usd   DECIMAL(10,4)   NULL,                          -- NULL = not estimated (D-099); cost per
                                                                       -- application is in the Phase 4 report
    prompt_bundle_ver   VARCHAR(20)     NOT NULL
);

CREATE TABLE work.documents (
    document_id         UNIQUEIDENTIFIER NOT NULL PRIMARY KEY DEFAULT NEWID(),
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    file_name           NVARCHAR(260)   NOT NULL,
    declared_type       VARCHAR(10)     NULL,
    classified_type     VARCHAR(10)     NULL,
    class_confidence    DECIMAL(5,4)    NULL,
    page_count          INT             NULL,
    language            CHAR(5)         NULL,
    ocr_min_confidence  DECIMAL(5,4)    NULL,
    injection_flag      BIT             NOT NULL DEFAULT 0
);

CREATE TABLE work.extracted_fields (
    field_id            BIGINT IDENTITY NOT NULL PRIMARY KEY,
    document_id         UNIQUEIDENTIFIER NOT NULL REFERENCES work.documents(document_id),
    field_name          VARCHAR(60)     NOT NULL,
    raw_value           NVARCHAR(1000)  NULL,                          -- UC1: the tool's typed value (D-098)
    normalised_value    NVARCHAR(1000)  NULL,                          -- unused in UC1 (D-098)
    confidence          DECIMAL(5,4)    NULL,
    page                INT             NULL,
    bounding_region     NVARCHAR(400)   NULL,                          -- JSON polygon
    low_confidence      BIT             NOT NULL DEFAULT 0,            -- flagged, not guessed (FR-1.3)
    validation_status   VARCHAR(20)     NULL CHECK (validation_status IN ('valid','invalid','unchecked')), -- unused in UC1 (D-098):
    validation_reason   NVARCHAR(400)   NULL                           -- checks live in work.completeness_items
);

CREATE TABLE work.completeness_items (
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    item_code           VARCHAR(10)     NOT NULL,
    status              VARCHAR(10)     NOT NULL CHECK (status IN ('present','missing','invalid')),
    reason              NVARCHAR(400)   NULL,
    document_id         UNIQUEIDENTIFIER NULL REFERENCES work.documents(document_id),
    PRIMARY KEY (run_id, item_code)
);

CREATE TABLE work.findings (
    finding_id          UNIQUEIDENTIFIER NOT NULL PRIMARY KEY DEFAULT NEWID(),
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    requirement_code    VARCHAR(60)     NOT NULL,
    verdict             VARCHAR(12)     NOT NULL CHECK (verdict IN ('met','not_met','unclear')),
    rationale           NVARCHAR(2000)  NOT NULL,
    evidence_field_id   BIGINT          NULL REFERENCES work.extracted_fields(field_id),
    evidence_note       NVARCHAR(500)   NULL,
    officer_note        NVARCHAR(500)   NULL,                          -- for 'unclear' (A5)
    model_answer        NVARCHAR(4000)  NULL                           -- unchecked AI reply when code overrode it (D-089)
);

CREATE TABLE work.citations (
    citation_id         BIGINT IDENTITY NOT NULL PRIMARY KEY,
    finding_id          UNIQUEIDENTIFIER NOT NULL REFERENCES work.findings(finding_id),
    chunk_id            VARCHAR(80)     NOT NULL,                      -- AI Search key
    doc_id              VARCHAR(10)     NOT NULL,
    clause_id           VARCHAR(30)     NOT NULL,
    clause_version      VARCHAR(10)     NOT NULL,
    quote               NVARCHAR(1000)  NOT NULL,
    quote_verified      BIT             NOT NULL,                      -- exact substring in chunk (A-25)
    in_force_on_app_date BIT            NOT NULL
);

CREATE TABLE work.risk_scores (
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    factor_code         VARCHAR(40)     NOT NULL REFERENCES config.risk_factors(factor_code),
    factor_value        DECIMAL(10,4)   NOT NULL,
    weighted_score      DECIMAL(10,4)   NOT NULL,
    PRIMARY KEY (run_id, factor_code)
);

CREATE TABLE work.case_outcomes (
    run_id              UNIQUEIDENTIFIER NOT NULL PRIMARY KEY REFERENCES work.case_runs(run_id),
    completeness_verdict VARCHAR(12)    NOT NULL CHECK (completeness_verdict IN ('complete','incomplete')),
    risk_tier           VARCHAR(10)     NULL REFERENCES config.risk_tiers(tier),
    total_risk_score    DECIMAL(10,4)   NULL,
    recommendation      VARCHAR(30)     NULL
        CHECK (recommendation IN ('approve','approve_with_conditions','refuse','request_information')),
    route_to_role       VARCHAR(30)     NULL
);

CREATE TABLE work.proposed_conditions (                            -- D-108 (infra/sql/proposed_conditions.sql)
    condition_id        BIGINT IDENTITY NOT NULL PRIMARY KEY,
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    condition_text      NVARCHAR(500)   NOT NULL,
    clause_id           VARCHAR(30)     NULL,
    clause_version      VARCHAR(10)     NULL,
    created_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
);

CREATE TABLE work.drafts (
    draft_id            UNIQUEIDENTIFIER NOT NULL PRIMARY KEY DEFAULT NEWID(),
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    draft_type          VARCHAR(20)     NOT NULL CHECK (draft_type IN ('decision_pack','rfi_letter','decision_letter')),
    language            CHAR(2)         NOT NULL CHECK (language IN ('en','ar')),
    sharepoint_path     NVARCHAR(400)   NOT NULL,
    template_version    VARCHAR(20)     NOT NULL,
    created_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
);

CREATE TABLE work.work_queue (
    queue_item_id       BIGINT IDENTITY NOT NULL PRIMARY KEY,
    case_id             VARCHAR(20)     NOT NULL,
    run_id              UNIQUEIDENTIFIER NULL,
    reason              VARCHAR(40)     NOT NULL                       -- activity_not_covered: D-095
        CONSTRAINT ck_work_queue_reason                                -- (infra/sql/queue_reason_and_cost.sql)
        CHECK (reason IN ('dependency_failure','step_budget_exceeded','validation_failure','injection_suspected',
                          'activity_not_covered','other')),
    context             NVARCHAR(MAX)   NOT NULL,                      -- JSON: last state, errors, inputs
    created_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
    assigned_to         NVARCHAR(256)   NULL,
    resolved_at         DATETIME2       NULL,
    resolution          VARCHAR(20)     NULL                           -- BF-V34, D-136 (infra/sql/queue_resolution.sql)
        CONSTRAINT ck_work_queue_resolution CHECK (resolution IN ('superseded','handled','dismissed')),
    resolved_by         NVARCHAR(256)   NULL
);

CREATE TABLE work.injection_events (
    event_id            BIGINT IDENTITY NOT NULL PRIMARY KEY,
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    document_id         UNIQUEIDENTIFIER NULL REFERENCES work.documents(document_id),
    source              VARCHAR(20)     NOT NULL CHECK (source IN ('document','officer_prompt')),
    detector            VARCHAR(30)     NOT NULL,                      -- prompt_shields / heuristic
    excerpt_masked      NVARCHAR(500)   NULL,
    detected_at         DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
);

CREATE TABLE work.officer_feedback (
    feedback_id         BIGINT IDENTITY NOT NULL PRIMARY KEY,
    run_id              UNIQUEIDENTIFIER NOT NULL REFERENCES work.case_runs(run_id),
    finding_id          UNIQUEIDENTIFIER NULL REFERENCES work.findings(finding_id),
    officer_upn         NVARCHAR(256)   NOT NULL,
    action              VARCHAR(20)     NOT NULL CHECK (action IN ('accept','edit','reject')),
    original_verdict    VARCHAR(12)     NULL,
    new_verdict         VARCHAR(12)     NULL,
    reason              NVARCHAR(1000)  NULL,
    text_change_ratio   DECIMAL(5,4)    NULL,                          -- for "no major edit" (A-21)
    created_at          DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

/* ---------------------------------------------------------------------
   AUDIT (append-only ledger; replay source for FR-1.19)
   --------------------------------------------------------------------- */

CREATE TABLE audit.agent_steps (
    step_seq            BIGINT IDENTITY NOT NULL,
    case_id             VARCHAR(20)     NOT NULL,
    run_id              UNIQUEIDENTIFIER NULL,
    step_name           VARCHAR(60)     NOT NULL,      -- intake.extract, compliance.assess, ...
    actor_type          VARCHAR(10)     NOT NULL CHECK (actor_type IN ('agent','tool','human','system')),
    actor_id            NVARCHAR(256)   NOT NULL,      -- agent name, tool name, or officer UPN
    prompt_id           VARCHAR(40)     NULL,
    prompt_version      VARCHAR(20)     NULL,
    model_deployment    VARCHAR(60)     NULL,
    input_hash          CHAR(64)        NULL,
    retrieved_chunk_ids NVARCHAR(MAX)   NULL,          -- JSON array
    tool_calls          NVARCHAR(MAX)   NULL,          -- JSON: name, args (masked), result hash
    output_ref          NVARCHAR(MAX)   NULL,          -- JSON or pointer to work.* rows
    safety_result       NVARCHAR(400)   NULL,          -- Prompt Shields / Content Safety outcome
    human_action        VARCHAR(20)     NULL,          -- approve / edit / reject / return
    human_reason        NVARCHAR(1000)  NULL,
    latency_ms          INT             NULL,
    tokens_in           INT             NULL,
    tokens_out          INT             NULL,
    occurred_at         DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
)
WITH (LEDGER = ON (APPEND_ONLY = ON));
GO

CREATE INDEX ix_audit_case ON audit.agent_steps (case_id, occurred_at);
CREATE INDEX ix_findings_run ON work.findings (run_id);
CREATE INDEX ix_sites_applicant ON registry.sites (applicant_id);
CREATE INDEX ix_licences_applicant ON registry.licences (applicant_id, licence_type);
GO

/* ---------------------------------------------------------------------
   ROLES (bind managed identities after deployment)
   --------------------------------------------------------------------- */

CREATE ROLE agent_reader;
GRANT SELECT ON registry.v_applicant_history TO agent_reader;
GRANT SELECT ON registry.v_site_licences     TO agent_reader;
GRANT SELECT ON registry.v_prior_decisions   TO agent_reader;
GRANT SELECT ON registry.v_open_cases        TO agent_reader;
GRANT SELECT ON registry.protected_areas     TO agent_reader;
GRANT SELECT ON SCHEMA::config               TO agent_reader;
GRANT SELECT ON work.v_case_context           TO agent_reader;   -- D-052

CREATE ROLE agent_writer;
GRANT SELECT, INSERT, UPDATE ON SCHEMA::work TO agent_writer;
GRANT INSERT ON audit.agent_steps            TO agent_writer;
GRANT SELECT ON SCHEMA::config               TO agent_writer;

CREATE ROLE intake_api;
GRANT INSERT, SELECT ON work.submissions     TO intake_api;
GRANT INSERT ON audit.agent_steps            TO intake_api;
GRANT UPDATE ON OBJECT::work.case_seq_pt1    TO intake_api;   -- NEXT VALUE FOR (D-061)
GRANT UPDATE ON OBJECT::work.case_seq_pt2    TO intake_api;
GRANT SELECT ON config.checklist_items       TO intake_api;   -- B4: same checklist as check_completeness

CREATE ROLE auditor;
GRANT SELECT ON SCHEMA::audit                TO auditor;
GO

/* D-128 (Phase 4 P2d): the applicant's declared type per file, from the intake API's ledger row; same as
   infra/sql/declared_documents.sql. Used by extract_document only for an illegible file whose title can't be read. */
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

/* Auditor's trail view and ledger check (Part C, D-075, D-077); same as infra/sql/audit.sql. */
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

/* After deployment, map Entra identities to these roles: infra/sql/identities.sql
   (run with `make sql-identities`). In dev that gives:
   id-func-tools-dev                                   -> agent_reader
   id-func-intake-dev                                  -> intake_api
   Foundry project identity (aif-permits-dev-<suffix>/projects/proj-permits-dev) -> agent_writer
   grp-role-platform (Entra group)                     -> auditor
   Nobody except the data loader (the Entra admin, one-off) can write to registry.*.
   UNMASK is not granted to any agent identity. */

-- Part F (D-109): runs ready for review; see infra/sql/review_queue.sql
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

-- Part F (D-112, D-118): the approval flow's one door into the ledger; see infra/sql/record_decision.sql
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

GRANT EXECUTE ON audit.record_decision TO workflow_rw;
GO

/* Officer copilot (Part G, D-121, D-124): views, ledger procedure and role copilot_reader; same as infra/sql/copilot.sql
   (documented there). Exercise content: fictional data. */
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
-- G5 (D-125): the approval flow's department guard writes access_denied rows; workflow_rw is the role for its production account (D-109).
IF DATABASE_PRINCIPAL_ID(N'workflow_rw') IS NOT NULL
    GRANT EXECUTE ON audit.record_copilot_event TO workflow_rw;
GO
IF USER_ID(N'id-func-tools-dev') IS NOT NULL
   AND IS_ROLEMEMBER(N'copilot_reader', N'id-func-tools-dev') = 0
    ALTER ROLE copilot_reader ADD MEMBER [id-func-tools-dev];
GO

-- BF-V34 (D-136): closing work-queue items, always on record; see infra/sql/queue_resolution.sql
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

/* Runs whose container died (BF-V27, D-138); same as infra/sql/stalled_runs.sql (documented there).
   Exercise content: fictional data. */
CREATE OR ALTER PROCEDURE work.close_stalled_runs
    @quiet_minutes INT = 15
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    IF @quiet_minutes IS NULL OR @quiet_minutes < 5
        THROW 50141, 'close_stalled_runs: quiet_minutes must be 5 or more.', 1;
    DECLARE @before DATETIME2 = DATEADD(minute, -@quiet_minutes, SYSUTCDATETIME());
    DECLARE @closed TABLE (run_id UNIQUEIDENTIFIER PRIMARY KEY, case_id VARCHAR(20), started_at DATETIME2,
                           queued BIT DEFAULT 0, last_step VARCHAR(60));
    BEGIN TRANSACTION;
        UPDATE r
        SET status = 'failed_to_queue', ended_at = SYSUTCDATETIME()
        OUTPUT inserted.run_id, inserted.case_id, inserted.started_at INTO @closed (run_id, case_id, started_at)
        FROM work.case_runs r WITH (ROWLOCK, READPAST, UPDLOCK)
        WHERE r.status = 'running' AND r.started_at < @before
          AND NOT EXISTS (SELECT 1 FROM audit.agent_steps a
                          WHERE a.case_id = r.case_id AND a.run_id = r.run_id AND a.actor_type <> 'human'
                            AND a.occurred_at >= @before);

        UPDATE c
        SET queued = CASE WHEN EXISTS (SELECT 1 FROM work.case_runs later WHERE later.case_id = c.case_id
                                         AND later.started_at > c.started_at) THEN 0 ELSE 1 END,
            last_step = (SELECT TOP 1 a.step_name FROM audit.agent_steps a WHERE a.case_id = c.case_id
                           AND a.run_id = c.run_id AND a.actor_type <> 'human' ORDER BY a.step_seq DESC)
        FROM @closed c;

        INSERT INTO work.work_queue (case_id, run_id, reason, context)
        SELECT c.case_id, c.run_id, 'other',
               (SELECT c.case_id AS case_id, 'run_stalled' AS error, c.last_step AS last_step,
                       @quiet_minutes AS quiet_minutes, CAST(0 AS BIT) AS partial_decision,
                       'The AI run stopped partway and never finished, so it made no recommendation. '
                       + 'Any findings shown are incomplete. Please run the case again, or assess it yourself.' AS message
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM @closed c WHERE c.queued = 1;

        INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, output_ref)
        SELECT c.case_id, c.run_id, 'workflow.work_queue', 'system', 'stalled-run-check',
               (SELECT 'work.work_queue' AS [table], LOWER(CONVERT(VARCHAR(36), c.run_id)) AS run_id, 'other' AS reason
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER)
        FROM @closed c WHERE c.queued = 1;

        INSERT INTO audit.agent_steps (case_id, run_id, step_name, actor_type, actor_id, output_ref)
        SELECT c.case_id, c.run_id, 'workflow.run_ended', 'system', 'stalled-run-check',
               (SELECT 'work.case_runs' AS [table], LOWER(CONVERT(VARCHAR(36), c.run_id)) AS run_id,
                       'failed_to_queue' AS status, NULL AS completeness, NULL AS recommendation, NULL AS risk_tier,
                       NULL AS route_to_role, CASE WHEN c.queued = 1 THEN 'other' END AS work_queue_reason,
                       JSON_QUERY('[]') AS steps, 0 AS tokens_in, 0 AS tokens_out, 'run_stalled' AS error
                FOR JSON PATH, WITHOUT_ARRAY_WRAPPER, INCLUDE_NULL_VALUES)
        FROM @closed c;
    COMMIT;
    SELECT case_id, run_id, queued FROM @closed ORDER BY started_at;
END;
GO

IF DATABASE_PRINCIPAL_ID(N'agent_writer') IS NOT NULL
    GRANT EXECUTE ON work.close_stalled_runs TO agent_writer;
GO
