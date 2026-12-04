/* Map Entra identities to database roles in the permits database (07 Identity and Access Record §5.8).

   WHAT: creates a "contained" database user for each Entra identity and adds it to the role
   defined in docs/schema.sql. No logins or passwords: each user signs in with its Entra token.
   WHY:  getting through the SQL firewall and Entra sign-in is lock 1; these roles are lock 2,
   deciding which tables and views each identity can use (least privilege, brief §2.4 principle 3;
   read-only parameterised lookups, FR-1.11; append-only audit, FR-1.19).

   Placeholders $(...) are filled in by data/loaders/load_sql_azure.py --identities from
   infra/outputs-dev.json and Entra, so the file works for any environment. Safe to re-run.
   Exercise content: fictional data. */

-- Tools Function App identity: read-only registry views and config (get_applicant_history, buffer_check)
IF USER_ID(N'$(TOOLS)') IS NULL CREATE USER [$(TOOLS)] FROM EXTERNAL PROVIDER;
IF NOT EXISTS (SELECT 1 FROM sys.database_role_members rm JOIN sys.database_principals r ON r.principal_id = rm.role_principal_id JOIN sys.database_principals u ON u.principal_id = rm.member_principal_id WHERE r.name = N'agent_reader' AND u.name = N'$(TOOLS)')
    ALTER ROLE agent_reader ADD MEMBER [$(TOOLS)];

-- Intake Function App identity: create submissions, write audit lines
IF USER_ID(N'$(INTAKE)') IS NULL CREATE USER [$(INTAKE)] FROM EXTERNAL PROVIDER;
IF NOT EXISTS (SELECT 1 FROM sys.database_role_members rm JOIN sys.database_principals r ON r.principal_id = rm.role_principal_id JOIN sys.database_principals u ON u.principal_id = rm.member_principal_id WHERE r.name = N'intake_api' AND u.name = N'$(INTAKE)')
    ALTER ROLE intake_api ADD MEMBER [$(INTAKE)];

-- Foundry project identity (agent runtime, D-011): working tables, append-only audit lines
IF USER_ID(N'$(PROJECT)') IS NULL CREATE USER [$(PROJECT)] FROM EXTERNAL PROVIDER;
IF NOT EXISTS (SELECT 1 FROM sys.database_role_members rm JOIN sys.database_principals r ON r.principal_id = rm.role_principal_id JOIN sys.database_principals u ON u.principal_id = rm.member_principal_id WHERE r.name = N'agent_writer' AND u.name = N'$(PROJECT)')
    ALTER ROLE agent_writer ADD MEMBER [$(PROJECT)];

-- Platform and security owner group (platform.ops): read the audit trail, no case or registry data
IF USER_ID(N'$(PLATFORM)') IS NULL CREATE USER [$(PLATFORM)] FROM EXTERNAL PROVIDER;
IF NOT EXISTS (SELECT 1 FROM sys.database_role_members rm JOIN sys.database_principals r ON r.principal_id = rm.role_principal_id JOIN sys.database_principals u ON u.principal_id = rm.member_principal_id WHERE r.name = N'auditor' AND u.name = N'$(PLATFORM)')
    ALTER ROLE auditor ADD MEMBER [$(PLATFORM)];
