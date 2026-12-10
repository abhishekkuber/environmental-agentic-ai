/* The requirement catalogue: what Compliance assesses for each permit type, and when (Part D step D2;
   D-081, D-085). Mirrored in docs/schema.sql. Safe to re-run: creates the table if missing and adds a seed row
   only if that requirement isn't there yet, so a policy owner's later edit is never overwritten.
   Applied with `make sql-requirements` (Azure) and `make sql-requirements-local` (the laptop database).

   WHAT: one row per (permit type, requirement):
         - search_query: the question Compliance sends to search_rules for this requirement;
         - clause_ids: the rule clauses that govern it, without version (the version in force on the
           application date is chosen by search_rules); more than one when clauses can conflict (survey_age);
         - evidence_doc, evidence_fields: where the applicant's value is (extract_document's field names;
           C1's declared figures are under `declared.`);
         - applies_when: NULL = always; otherwise ONE condition (D-085):
             {"field": "<doc>.<field>", "equals": <value>}
             {"field": "<doc>.<field>", "above_param": "<rule parameter>"}   (also below_param)
           A threshold is named, never copied: its number comes from the params of the clause in force.
   WHY:  the model never invents the list of requirements (D-081); the policy owner sees what is checked and
         when in one table and can change it without a code release (BR-1.7, like config.checklist_items).
         Read by the agent runtime (agent_writer has SELECT on the config schema) and checked against the
         105 labels by tests/agents/test_requirements.py.
   Exercise content: fictional data. */

IF OBJECT_ID(N'config.requirements', N'U') IS NULL
CREATE TABLE config.requirements (
    permit_type         CHAR(4)         NOT NULL CHECK (permit_type IN ('PT-1','PT-2')),
    requirement_code    VARCHAR(40)     NOT NULL,
    title_en            NVARCHAR(150)   NOT NULL,
    search_query        NVARCHAR(300)   NOT NULL,
    clause_ids          NVARCHAR(400)   NOT NULL CHECK (ISJSON(clause_ids) = 1),        -- ["RD-01 Art.6"]
    evidence_doc        VARCHAR(10)     NOT NULL,                                       -- C1, C3, P1-1 ...
    evidence_fields     NVARCHAR(400)   NOT NULL CHECK (ISJSON(evidence_fields) = 1),   -- ["site_lat","site_lon"]
    applies_when        NVARCHAR(400)   NULL CHECK (applies_when IS NULL OR ISJSON(applies_when) = 1),  -- D-085
    active              BIT             NOT NULL DEFAULT 1,
    sort_order          INT             NOT NULL,
    PRIMARY KEY (permit_type, requirement_code)
);
GO

-- Seed (D-081): the requirement codes the labels use. One line per row (tests read these lines).
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-1' AND requirement_code = 'buffer_distance') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-1', N'buffer_distance', N'Distance from protected areas', N'minimum buffer distance between the site and a protected area', N'["RD-01 Art.6"]', N'C1', N'["site_lat","site_lon"]', NULL, 1, 10);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-1' AND requirement_code = 'licence_validity') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-1', N'licence_validity', N'Trade licence validity', N'trade licence remaining validity after the application date', N'["RD-01 Art.4"]', N'C3', N'["expiry_date"]', NULL, 1, 20);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-1' AND requirement_code = 'pm10_cap') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-1', N'pm10_cap', N'PM10 emission limit', N'annual PM10 emission limit for an industrial site', N'["RD-02 Art.3"]', N'C1', N'["declared.pm10_t_per_year"]', NULL, 1, 30);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-1' AND requirement_code = 'waste_storage') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-1', N'waste_storage', N'Waste storage period', N'maximum period waste may be stored on site', N'["RD-03 Art.3"]', N'C1', N'["declared.waste_storage_days"]', NULL, 1, 40);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-1' AND requirement_code = 'secondary_containment') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-1', N'secondary_containment', N'Secondary containment for liquid waste', N'secondary containment required for stored liquid waste', N'["RD-03 Art.5"]', N'P1-1', N'["liquid_waste","containment_description"]', N'{"field":"P1-1.liquid_waste","equals":true}', 1, 50);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-2' AND requirement_code = 'buffer_distance') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-2', N'buffer_distance', N'Distance from protected areas', N'minimum buffer distance between the site and a protected area', N'["RD-01 Art.6"]', N'C1', N'["site_lat","site_lon"]', NULL, 1, 10);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-2' AND requirement_code = 'licence_validity') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-2', N'licence_validity', N'Trade licence validity', N'trade licence remaining validity after the application date', N'["RD-01 Art.4"]', N'C3', N'["expiry_date"]', NULL, 1, 20);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-2' AND requirement_code = 'abstraction_cap') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-2', N'abstraction_cap', N'Groundwater abstraction limit', N'annual groundwater abstraction limit per well', N'["RD-04 Art.3"]', N'C1', N'["declared.abstraction_m3_per_year"]', NULL, 1, 30);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-2' AND requirement_code = 'well_design') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-2', N'well_design', N'Well construction and grouting', N'well design and minimum casing grout depth', N'["RD-04 Art.5"]', N'P2-1', N'["grout_depth_m"]', NULL, 1, 40);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-2' AND requirement_code = 'survey_age') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-2', N'survey_age', N'Age of the hydrogeological survey', N'maximum age of the hydrogeological survey, including for coastal sites', N'["RD-05 Art.2","RD-01 Art.9"]', N'P2-2', N'["survey_date"]', NULL, 1, 50);
IF NOT EXISTS (SELECT 1 FROM config.requirements WHERE permit_type = 'PT-2' AND requirement_code = 'pumping_test') INSERT INTO config.requirements (permit_type, requirement_code, title_en, search_query, clause_ids, evidence_doc, evidence_fields, applies_when, active, sort_order) VALUES (N'PT-2', N'pumping_test', N'Pumping test', N'pumping test required above an abstraction volume, and its minimum duration', N'["RD-05 Art.5"]', N'P2-2', N'["pumping_test_hours"]', N'{"field":"C1.declared.abstraction_m3_per_year","above_param":"pumping_test_above_m3_per_year"}', 1, 60);
GO
