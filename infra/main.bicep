// Core Azure resources for the permit/NOC solution (UC1), reused by UC2.
// Scope: resource group (rg-permits-dev). Deploy with main.bicepparam.
// Decisions: D-030 (one region), D-031 (cost tiers), D-035 to D-039 (this template).
// No secrets: every service uses Entra ID / managed identities; local (key) auth is disabled where the service allows it.

targetScope = 'resourceGroup'

// ---------- Parameters ----------

@description('Environment name, used in resource names and index names (rules-{env}).')
@allowed(['dev', 'test', 'prod'])
param env string = 'dev'

@description('Region for data and compute resources (D-030).')
param location string = resourceGroup().location

@description('Region for Foundry, Document Intelligence and Content Safety. Same as location unless a residency exception is recorded (A-08).')
param aiLocation string = location

@description('Region for Document Intelligence only. Same as aiLocation unless the service is not offered there (D-042: centralindia, not offered in southindia).')
param docIntelLocation string = aiLocation

@description('Region for AI Search. Same as location unless the semantic ranker is not offered there (D-047: centralindia, not offered in southindia).')
param searchLocation string = location

@description('Region for the Function Apps. Same as location unless Flex Consumption is not offered there.')
param functionLocation string = location

@description('Client ID of app-permits-intake-api-dev (Part B B3a, D-062): callers of func-intake need a token for it.')
param intakeApiClientId string

@description('Client ID of app-permits-tools-api-dev (Part D D1a, D-054): callers of func-tools (agents, builder) need a token for it.')
param toolsApiClientId string

@description('Graph drive ID of the SharePoint library Applications: where intake stores packs (D-064) and tools read them (D-058). An ID, not a secret.')
param applicationsDriveId string

@description('Part E (D-103, D-105): Graph drive IDs of the SharePoint libraries Templates (generate_pack reads the Word templates) and Drafts (it writes the drafts). IDs, not secrets.')
param templatesDriveId string
param draftsDriveId string

@description('Part E (D-107): web addresses of the Rules and Applications libraries; generate_pack builds a finding\'s clause and evidence links from them. Addresses, not secrets.')
param rulesWebUrl string
param applicationsWebUrl string

@description('Object ID of the builder/admin account (az ad signed-in-user show --query id -o tsv).')
param adminObjectId string

@description('UPN of the builder/admin account; becomes the Entra-only SQL admin.')
param adminUpn string

@description('Part D D5: principal ID of the hosted agent\'s agent identity (created by Foundry at the first agent deploy; infra/agent/outputs-agent.json). Empty = no agent roles yet.')
param agentPrincipalId string = ''

@description('Object ID of grp-role-platform (read-only monitoring for platform.ops). Empty = skip.')
param platformGroupObjectId string = ''

@description('Public IP of the build machine, allowed through the SQL firewall. Empty = no rule.')
param clientIpAddress string = ''

@description('AI Search tier. The semantic ranker free plan runs on Free too (D-044); basic only if Free limits are hit (D-031).')
@allowed(['free', 'basic'])
param searchSku string = 'free'

@description('D-045: true grants the admin the temporary index-builder roles on AI Search. After loading, set false AND delete both assignments (incremental mode never deletes).')
param indexBuilderAccess bool = false

@description('D-051: true grants the admin read-only Search Index Data Reader on AI Search (query from the laptop: local tool runs, evaluations). Set false outside dev.')
param builderReadAccess bool = false

@description('Content Safety tier. F0 is free (one per subscription).')
@allowed(['F0', 'S0'])
param contentSafetySku string = 'F0'

@description('Model deployment type. Standard keeps processing in aiLocation; GlobalStandard does not (residency exception).')
@allowed(['Standard', 'GlobalStandard', 'DataZoneStandard'])
param modelDeploymentSku string = 'Standard'

@description('Model deployments (D-014): small chat, large chat, embedding. Names and versions must come from: az cognitiveservices model list --location <aiLocation>. Optional per-item "sku" overrides modelDeploymentSku (D-042).')
param modelDeployments array = [
  { name: 'chat-small', model: 'gpt-4.1-mini', version: '2025-04-14', capacity: 30 }
  { name: 'chat-large', model: 'gpt-4.1', version: '2025-04-14', capacity: 10 }
  { name: 'embedding', model: 'text-embedding-3-small', version: '1', capacity: 30 }
]

@description('Python version for the Function Apps.')
param pythonVersion string = '3.11'

@description('Where monitoring alerts are emailed: the platform owner\'s mailbox (platform.ops, 07). Empty = portal only. Phase 4 P9.')
param alertEmail string = ''

@description('Azure SQL free offer: what happens when the monthly free amount is used up (D-031, R-17, BF-V38). AutoPause never bills: the database pauses until the 1st. BillOverUsage keeps it running and bills the extra use (from the trial credit here); set only for a session, then back.')
@allowed(['AutoPause', 'BillOverUsage'])
param sqlFreeLimitExhaustion string = 'AutoPause'

@description('Tags on every resource.')
param tags object = {
  project: 'tm-assessment'
  workload: 'permits'
  env: env
  managedBy: 'bicep'
}

// ---------- Names ----------

var suffix = uniqueString(subscription().id, resourceGroup().id, env)
var base = 'permits-${env}'
var names = {
  logs: 'log-${base}'
  appInsights: 'appi-${base}'
  keyVault: 'kv-${base}-${take(suffix, 6)}'
  storageTools: 'stfntools${take(suffix, 13)}' // D-043: one storage account per Function App
  storageIntake: 'stfnintake${take(suffix, 13)}'
  foundry: 'aif-${base}-${suffix}'
  project: 'proj-${base}'
  search: 'srch-${base}-${suffix}'
  docIntel: 'di-${base}-${suffix}'
  contentSafety: 'cs-${base}-${suffix}'
  sqlServer: 'sql-${base}-${suffix}'
  sqlDb: 'sqldb-${base}'
  idTools: 'id-func-tools-${env}'
  idIntake: 'id-func-intake-${env}'
  funcTools: 'func-tools-${base}-${take(suffix, 6)}'
  funcIntake: 'func-intake-${base}-${take(suffix, 6)}'
  acr: 'crpermits${env}${take(suffix, 6)}' // D-086: letters and digits only
}

// Built-in role definition IDs
var roles = {
  azureAiUser: '53ca6127-db72-4b80-b1b0-d745d6d5456d' // displayed as "Foundry User" since the rename
  cognitiveServicesUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
  cognitiveServicesOpenAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  searchIndexDataReader: '1407120a-92aa-4202-b7e9-c0e197c71c8f'
  searchIndexDataContributor: '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
  searchServiceContributor: '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
  keyVaultSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  keyVaultSecretsOfficer: 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
  monitoringMetricsPublisher: '3913510d-42f4-4e42-8a64-420c390055eb'
  reader: 'acdd72a7-3385-48ef-bd42-f606fba81ae7'
  monitoringReader: '43d0d8ad-25c7-4714-9337-8ba259a9fe05'
  logAnalyticsReader: '73c42c96-874c-492b-b04d-ab87d138a893'
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  foundryProjectManager: 'eadc314b-1a2d-4efa-be10-5d325db5065e'
}

// ---------- Monitoring (brief §3.12, §2.5 Operations) ----------

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: names.logs
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 1 } // cost guard (D-031)
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: names.appInsights
  location: location
  tags: tags
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
  }
}

// ---------- Secrets (brief §2.6 Identity: no secrets in code) ----------

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: names.keyVault
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    // Purge protection left off in dev so teardown can reuse names; on in the production roadmap.
    publicNetworkAccess: 'Enabled'
  }
}

// Function App storage: each app creates its own account in modules/functionApp.bicep (D-043).

// ---------- Foundry: resource, project, model deployments (brief §2.5 Agent runtime and models, §3.8) ----------

resource foundry 'Microsoft.CognitiveServices/accounts@2025-04-01-preview' = {
  name: names.foundry
  location: aiLocation
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: names.foundry
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled' // private endpoints in the hardening phase (D-031)
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-04-01-preview' = {
  parent: foundry
  name: names.project
  location: aiLocation
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: 'Permits ${env}'
    description: 'UC1 permit/NOC agents (shared with UC2): models, hosted agent, tracing, evaluations.'
  }
}

@batchSize(1) // deployments on one account must not run in parallel
resource deployments 'Microsoft.CognitiveServices/accounts/deployments@2025-04-01-preview' = [
  for d in modelDeployments: {
    parent: foundry
    name: d.name
    sku: {
      name: d.?sku ?? modelDeploymentSku // per-deployment override (D-042)
      capacity: d.capacity // thousands of tokens per minute
    }
    properties: {
      model: {
        format: 'OpenAI'
        name: d.model
        version: d.version
      }
      versionUpgradeOption: 'NoAutoUpgrade' // pinned versions: reproducible evaluations (brief §2.6 Model management)
      raiPolicyName: 'Microsoft.DefaultV2'
    }
    dependsOn: [project]
  }
]

// ---------- Document Intelligence (brief §2.5 Retrieval, FR extraction) ----------

resource docIntel 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: names.docIntel
  location: docIntelLocation
  tags: tags
  kind: 'FormRecognizer'
  sku: { name: 'S0' } // F0 reads only 2 pages per document; packs are up to 30 pages (D-031)
  properties: {
    customSubDomainName: names.docIntel
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

// ---------- Content Safety + Prompt Shields (brief §2.6 Content and prompt safety, §3.11 Prompt injection) ----------

resource contentSafety 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: names.contentSafety
  location: aiLocation
  tags: tags
  kind: 'ContentSafety'
  sku: { name: contentSafetySku }
  properties: {
    customSubDomainName: names.contentSafety
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

// ---------- Azure AI Search (brief §2.5 Retrieval, §3.10: separate index per environment) ----------

resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: names.search
  location: searchLocation
  tags: tags
  sku: { name: searchSku }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'default'
    disableLocalAuth: true // Entra ID only
    publicNetworkAccess: 'enabled'
    semanticSearch: 'free' // semantic ranker, free plan: runs on every tier incl. Free, monthly allowance (FR-1.8, D-044)
  }
}

// ---------- Azure SQL: registry, working store, audit ledger (brief §3.9, §3.10; D-015) ----------

resource sqlServer 'Microsoft.Sql/servers@2023-08-01-preview' = {
  name: names.sqlServer
  location: location
  tags: tags
  properties: {
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    administrators: {
      administratorType: 'ActiveDirectory'
      azureADOnlyAuthentication: true // no SQL logins or passwords
      login: adminUpn
      sid: adminObjectId
      tenantId: tenant().tenantId
      principalType: 'User'
    }
  }
}

resource sqlDb 'Microsoft.Sql/servers/databases@2023-08-01-preview' = {
  parent: sqlServer
  name: names.sqlDb
  location: location
  tags: tags
  sku: {
    name: 'GP_S_Gen5'
    tier: 'GeneralPurpose'
    family: 'Gen5'
    capacity: 2
  }
  properties: {
    useFreeLimit: true // Azure SQL free offer (D-031)
    freeLimitExhaustionBehavior: sqlFreeLimitExhaustion // AutoPause (default) never bills; BillOverUsage only for a session (BF-V38)
    autoPauseDelay: 60
    minCapacity: json('0.5')
    maxSizeBytes: 34359738368 // 32 GB, the free-offer limit
    zoneRedundant: false
  }
}

// Lets Azure services (the Function Apps) reach SQL until private endpoints are added (hardening).
resource sqlAllowAzure 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = {
  parent: sqlServer
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource sqlAllowClient 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = if (!empty(clientIpAddress)) {
  parent: sqlServer
  name: 'BuilderMachine'
  properties: {
    startIpAddress: clientIpAddress
    endIpAddress: clientIpAddress
  }
}

// ---------- Managed identities (brief §2.4 principle 3, §2.6; 07 §5.7) ----------

resource idTools 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: names.idTools
  location: functionLocation
  tags: tags
}

resource idIntake 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: names.idIntake
  location: functionLocation
  tags: tags
}

// ---------- Function Apps (brief §2.5 Tools and workflow, §3.8 tool catalogue) ----------

var commonSettings = [
  { name: 'ENVIRONMENT', value: env }
  { name: 'SEARCH_ENDPOINT', value: 'https://${search.name}.search.windows.net' }
  { name: 'SEARCH_RULES_INDEX', value: 'rules-${env}' }
  { name: 'SEARCH_PRECEDENTS_INDEX', value: 'precedents-${env}' }
  { name: 'SQL_SERVER', value: sqlServer.properties.fullyQualifiedDomainName }
  { name: 'SQL_DATABASE', value: sqlDb.name }
  { name: 'KEY_VAULT_URI', value: keyVault.properties.vaultUri }
]

module funcTools 'modules/functionApp.bicep' = {
  name: 'func-tools'
  params: {
    name: names.funcTools
    location: functionLocation
    tags: union(tags, { role: 'agent-tools' })
    storageAccountName: names.storageTools
    identityId: idTools.id
    identityClientId: idTools.properties.clientId
    identityPrincipalId: idTools.properties.principalId
    appInsightsConnectionString: appInsights.properties.ConnectionString
    pythonVersion: pythonVersion
    // Part D D1c (D-054): Easy Auth with the tools API's app registration (inbound: who may call the tools)
    authClientId: toolsApiClientId
    // D-133 (Phase 4 P8c, BF-V26): the tools wait on other services, so one instance takes 16 calls at once
    // (Flex's Python default is 1, so a burst of 20 runs waited for about 20 cold instances)
    httpPerInstanceConcurrency: 16
    // Real sources in Azure (the laptop uses labels/csv/seed/local); FOUNDRY_ENDPOINT for embeddings (D-055)
    extraAppSettings: concat(commonSettings, [
      { name: 'DOCINTEL_ENDPOINT', value: docIntel.properties.endpoint }
      { name: 'CONTENT_SAFETY_ENDPOINT', value: contentSafety.properties.endpoint }
      { name: 'FOUNDRY_ENDPOINT', value: foundry.properties.endpoint }
      { name: 'CASE_CONTEXT_SOURCE', value: 'sql' }
      { name: 'REGISTRY_SOURCE', value: 'sql' }
      { name: 'CONFIG_SOURCE', value: 'sql' }
      { name: 'DOCUMENT_SOURCE', value: 'sharepoint' }
      { name: 'APPLICATIONS_DRIVE_ID', value: applicationsDriveId }
      // Part E E5: generate_pack (tool 9) reads Templates, writes Drafts with the tools identity (list grants, E4)
      { name: 'DRAFTING_STORE', value: 'sharepoint' }
      { name: 'TEMPLATES_DRIVE_ID', value: templatesDriveId }
      { name: 'DRAFTS_DRIVE_ID', value: draftsDriveId }
      { name: 'RULES_WEB_URL', value: rulesWebUrl }
      { name: 'APPLICATIONS_WEB_URL', value: applicationsWebUrl }
      // D-133: threads for the 16 calls (synchronous functions run on this pool; PyMuPDF takes turns, _PDF_LOCK)
      { name: 'PYTHON_THREADPOOL_THREAD_COUNT', value: '16' }
    ])
  }
}

module funcIntake 'modules/functionApp.bicep' = {
  name: 'func-intake'
  params: {
    name: names.funcIntake
    location: functionLocation
    tags: union(tags, { role: 'intake-api' })
    storageAccountName: names.storageIntake
    identityId: idIntake.id
    identityClientId: idIntake.properties.clientId
    identityPrincipalId: idIntake.properties.principalId
    appInsightsConnectionString: appInsights.properties.ConnectionString
    pythonVersion: pythonVersion
    authClientId: intakeApiClientId
    // Part B B4: real SQL ledger and checklist, SharePoint store (the laptop uses memory/seed/local)
    extraAppSettings: concat(commonSettings, [
      { name: 'INTAKE_LEDGER', value: 'sql' }
      { name: 'INTAKE_STORE', value: 'sharepoint' }
      { name: 'CONFIG_SOURCE', value: 'sql' }
      { name: 'APPLICATIONS_DRIVE_ID', value: applicationsDriveId }
    ])
  }
}

// ---------- Role assignments (07 Identity and Access Record §5.7) ----------
// Function host storage roles live in modules/functionApp.bicep, scoped to each app's own account (D-043).

// Tools identity: query indexes, call Document Intelligence and Content Safety, read secrets
resource toolsSearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, idTools.id, roles.searchIndexDataReader)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataReader)
    principalId: idTools.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource toolsDocIntel 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(docIntel.id, idTools.id, roles.cognitiveServicesUser)
  scope: docIntel
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesUser)
    principalId: idTools.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource toolsContentSafety 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(contentSafety.id, idTools.id, roles.cognitiveServicesUser)
  scope: contentSafety
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesUser)
    principalId: idTools.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource toolsKeyVault 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, idTools.id, roles.keyVaultSecretsUser)
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.keyVaultSecretsUser)
    principalId: idTools.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Tools identity on Foundry (Part D D1c, D-055): find_precedents and search_rules embed the query text
resource toolsOpenAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, idTools.id, roles.cognitiveServicesOpenAiUser)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesOpenAiUser)
    principalId: idTools.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Foundry project identity (agent runtime when hosted in Foundry, D-011): call models, query indexes
resource projectOpenAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, project.id, roles.cognitiveServicesOpenAiUser)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesOpenAiUser)
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource projectSearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(search.id, project.id, roles.searchIndexDataReader)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataReader)
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// Tracing: the Foundry project's Tracing connection authenticates as the project identity, so the
// identity needs to publish telemetry to Application Insights (brief §3.12, §2.6; D-037).
// First granted by the portal on 2026-11-30; now defined here.
resource projectTracing 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(appInsights.id, project.id, roles.monitoringMetricsPublisher)
  scope: appInsights
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.monitoringMetricsPublisher)
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// ---------- Hosted agent (Part D D5; D-078 (a), D-086; brief §2.5, §3.8, §5.1 item 2) ----------
// The container registry Foundry pulls the agent image from. Basic: about USD 0.17 a day (D-031); no admin user,
// anonymous pull is off by default (and not offered on Basic): the builder pushes with Entra (Owner), Foundry pulls as the project identity (AcrPull).
resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: names.acr
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Enabled' // the project predates private-registry support (projects after 25 Jun 2026)
  }
}

// Foundry pulls the hosted agent's image with the PROJECT identity (infrastructure only; the agent's own runtime
// identity is created at deploy and gets its roles then, outside Bicep: it doesn't exist before the deploy).
resource projectAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, project.id, roles.acrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPull)
    principalId: project.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

// The hosted agent's OWN identity (created by Foundry at the first deploy, so it arrives here as a parameter):
// 1. calling the chat models the way the runtime does, on the account's OpenAI endpoint (the default access is
//    only through the project endpoint; the first hosted run got 401 without this, AG-002);
// 2. sending its traces to Application Insights (brief §3.12; the platform's exporter got 403 without this).
// SQL (agent_writer) and the tools API (Tools.Invoke) aren't Azure roles: infra/agent/deploy_agent.py grant.
resource agentOpenAi 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(agentPrincipalId)) {
  name: guid(foundry.id, agentPrincipalId, roles.cognitiveServicesOpenAiUser)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesOpenAiUser)
    principalId: agentPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource agentTracing 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(agentPrincipalId)) {
  name: guid(appInsights.id, agentPrincipalId, roles.monitoringMetricsPublisher)
  scope: appInsights
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.monitoringMetricsPublisher)
    principalId: agentPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// Builder (admin): data-plane rights that Owner does not include
// Creating hosted agents and their versions (agents/write) needs Foundry Project Manager at project scope (D5).
resource adminProjectManager 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(project.id, adminObjectId, roles.foundryProjectManager)
  scope: project
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.foundryProjectManager)
    principalId: adminObjectId
    principalType: 'User'
  }
}

resource adminFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, adminObjectId, roles.azureAiUser)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.azureAiUser)
    principalId: adminObjectId
    principalType: 'User'
  }
}

// Temporary index-builder roles (D-045), only while indexBuilderAccess = true.
// Index Data Contributor loads documents (data plane: Owner can't). Service Contributor manages index definitions;
// an Owner already can (management permission, found 2026-12-07), so it matters only for a builder who isn't Owner.
// Turning the parameter off does NOT remove them: delete both with az role assignment delete (approved step).
resource adminSearchContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (indexBuilderAccess) {
  name: guid(search.id, adminObjectId, roles.searchIndexDataContributor)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataContributor)
    principalId: adminObjectId
    principalType: 'User'
  }
}

resource adminSearchService 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (indexBuilderAccess) {
  name: guid(search.id, adminObjectId, roles.searchServiceContributor)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchServiceContributor)
    principalId: adminObjectId
    principalType: 'User'
  }
}

// Standing read-only access for the builder in dev (D-051): query, never change, the indexes.
resource adminSearchReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (builderReadAccess) {
  name: guid(search.id, adminObjectId, roles.searchIndexDataReader)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexDataReader)
    principalId: adminObjectId
    principalType: 'User'
  }
}

resource adminDocIntel 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(docIntel.id, adminObjectId, roles.cognitiveServicesUser)
  scope: docIntel
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesUser)
    principalId: adminObjectId
    principalType: 'User'
  }
}

resource adminContentSafety 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(contentSafety.id, adminObjectId, roles.cognitiveServicesUser)
  scope: contentSafety
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesUser)
    principalId: adminObjectId
    principalType: 'User'
  }
}

resource adminKeyVault 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, adminObjectId, roles.keyVaultSecretsOfficer)
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.keyVaultSecretsOfficer)
    principalId: adminObjectId
    principalType: 'User'
  }
}

// Platform and security owner group: read-only monitoring, no data access (07 §4, §5.7)
var platformRoles = [roles.reader, roles.monitoringReader, roles.logAnalyticsReader]

resource platformReaders 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for r in platformRoles: if (!empty(platformGroupObjectId)) {
    name: guid(resourceGroup().id, platformGroupObjectId, r)
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', r)
      principalId: platformGroupObjectId
      principalType: 'Group'
    }
  }
]

// ---------- Diagnostic logs to Log Analytics (brief §3.12 Monitoring) ----------

resource diagFoundry 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: foundry
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

resource diagSearch 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: search
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

resource diagDocIntel 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: docIntel
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

resource diagContentSafety 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: contentSafety
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'allLogs', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

resource diagKeyVault 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: keyVault
  properties: {
    workspaceId: logs.id
    logs: [{ categoryGroup: 'audit', enabled: true }]
    metrics: [{ category: 'AllMetrics', enabled: true }]
  }
}

// ---------- Outputs (names and endpoints only; no keys) ----------

// ---------- Monitoring (Phase 4 P9; §3.12 "dashboard and alerts"): workbook + 4 log alerts, about $2 a month ----------
module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: {
    location: location
    tags: union(tags, { role: 'monitoring' })
    appInsightsId: appInsights.id
    base: base
    alertEmail: alertEmail
  }
}

output foundryName string = foundry.name
output foundryEndpoint string = foundry.properties.endpoint
output projectName string = project.name
output modelDeploymentNames array = [for (d, i) in modelDeployments: deployments[i].name]
output searchName string = search.name
output searchEndpoint string = 'https://${search.name}.search.windows.net'
output docIntelEndpoint string = docIntel.properties.endpoint
output contentSafetyEndpoint string = contentSafety.properties.endpoint
output sqlServerFqdn string = sqlServer.properties.fullyQualifiedDomainName
output sqlDatabaseName string = sqlDb.name
output keyVaultName string = keyVault.name
output appInsightsName string = appInsights.name
output logAnalyticsName string = logs.name
output toolsFunctionApp string = funcTools.outputs.name
output intakeFunctionApp string = funcIntake.outputs.name
output acrName string = acr.name
output acrLoginServer string = acr.properties.loginServer
output toolsStorageAccount string = funcTools.outputs.storageAccountName
output intakeStorageAccount string = funcIntake.outputs.storageAccountName
output toolsIdentityName string = idTools.name
output intakeIdentityName string = idIntake.name
output projectPrincipalId string = project.identity.principalId
output alertRuleNames array = monitoring.outputs.alertRuleNames
output workbookName string = monitoring.outputs.workbookName
