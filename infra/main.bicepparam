// Parameters for rg-permits-dev. Identity values come from environment variables so the file
// holds nothing tenant-specific and the environment can be rebuilt elsewhere (brief §2.4 principle 8, §5.2).
using './main.bicep'

param env = 'dev'
param location = 'southindia'

// Change only if a check in the deployment steps fails (record a decision if you do):
param aiLocation = 'southindia'
param functionLocation = 'southindia'
// D-042: Document Intelligence is not offered in southindia (checked 2026-11-30); nearest Indian region.
param docIntelLocation = 'centralindia'
// D-047: the semantic ranker (FR-1.8) is not offered in southindia (deploy error 2026-12-03); Central India has it.
param searchLocation = 'centralindia'

param adminObjectId = readEnvironmentVariable('ADMIN_OBJECT_ID')
param adminUpn = readEnvironmentVariable('ADMIN_UPN')
param platformGroupObjectId = readEnvironmentVariable('PLATFORM_GROUP_ID', '')
param clientIpAddress = readEnvironmentVariable('CLIENT_IP', '')
// Part B B4 (set by infra/env.sh). No default on purpose: a deploy without them stops instead of leaving the intake API without sign-in.
param intakeApiClientId = readEnvironmentVariable('INTAKE_API_CLIENT_ID')
param applicationsDriveId = readEnvironmentVariable('APPLICATIONS_DRIVE_ID')
// Part E E5 (set by infra/env.sh): generate_pack's libraries (D-103, D-105). No default: a deploy without them stops.
param templatesDriveId = readEnvironmentVariable('TEMPLATES_DRIVE_ID')
param draftsDriveId = readEnvironmentVariable('DRAFTS_DRIVE_ID')
param rulesWebUrl = readEnvironmentVariable('RULES_WEB_URL')
param applicationsWebUrl = readEnvironmentVariable('APPLICATIONS_WEB_URL')
// Phase 4 P9: monitoring alerts to the platform owner (built in infra/env.sh from the admin's domain; not in git)
param alertEmail = readEnvironmentVariable('ALERT_EMAIL', '')
// BF-V38: AutoPause unless a session needs the database after the month's free amount is used (then back to AutoPause).
param sqlFreeLimitExhaustion = readEnvironmentVariable('SQL_FREE_LIMIT_EXHAUSTION', 'AutoPause')
// Part D D1c (set by infra/env.sh). No default: a deploy without it stops instead of leaving the tools without sign-in.
param toolsApiClientId = readEnvironmentVariable('TOOLS_API_CLIENT_ID')
// Part D D5 (set by infra/env.sh from infra/agent/outputs-agent.json): the hosted agent's identity. Empty until the first agent deploy.
param agentPrincipalId = readEnvironmentVariable('AGENT_PRINCIPAL_ID', '')

param searchSku = 'free'
// D-045: true only while building and loading the indexes (last: 2026-12-06/07, Part C/D); false otherwise.
// Switching true -> false does not delete the two assignments (incremental mode): delete them with az (approved step).
param indexBuilderAccess = false
// D-051: the builder can query the indexes from the laptop (read-only). False outside dev.
param builderReadAccess = true
param contentSafetySku = 'F0'
param modelDeploymentSku = 'Standard'

// Checked against the southindia catalogue and quota on 2026-11-30 (D-039, D-042).
// Chat: no Standard quota in southindia, so GlobalStandard (residency exception D-042; data at rest stays in India).
// A Standard quota request is filed; when granted, change sku to 'Standard' (and the model if needed): code uses the aliases.
// Embedding: Standard (regional processing); text-embedding-3-small has no Standard SKU in southindia.
// capacity = thousands of tokens per minute, within quota (gpt4.1-mini GS 200, gpt-5-mini GS 500, 3-large Standard 350).
param modelDeployments = [
  // chat-small 30 → 200 (2026-12-17, Phase 4 P8c load test, brief §3.12 "20 concurrent applications"):
  // one run sends about 6k tokens, most in its first 30 s, so 20 runs started together burst at about 200k a minute.
  // 200 is the whole regional quota for gpt-4.1-mini GlobalStandard. Pay per token, so a higher limit costs nothing by itself.
  { name: 'chat-small', model: 'gpt-4.1-mini', version: '2025-04-14', capacity: 200, sku: 'GlobalStandard' }
  { name: 'chat-large', model: 'gpt-5-mini', version: '2025-08-07', capacity: 50, sku: 'GlobalStandard' }
  { name: 'embedding', model: 'text-embedding-3-large', version: '1', capacity: 50, sku: 'Standard' }
]

param pythonVersion = '3.11'
