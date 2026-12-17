// One Function App on the Flex Consumption plan (one app per plan, as Flex requires),
// with its OWN storage account for host state and the deployment package (D-043).
// Storage uses the app's user-assigned managed identity: no keys.

@description('Function App name (globally unique).')
param name string

@description('Azure region.')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Name of this app\'s own storage account (3-24 lowercase letters and digits), D-043.')
param storageAccountName string

@description('Blob container that holds this app\'s deployment package.')
param deploymentContainerName string = 'deploy'

@description('Resource ID of the user-assigned managed identity the app runs as.')
param identityId string

@description('Client ID of that identity (used by the Functions host and by DefaultAzureCredential).')
param identityClientId string

@description('Object (principal) ID of that identity, for its storage role assignments.')
param identityPrincipalId string

@description('Application Insights connection string (telemetry endpoint, not a credential).')
param appInsightsConnectionString string

@description('Python version for the Flex runtime.')
param pythonVersion string = '3.11'

@description('Upper bound on scale-out, a cost guard.')
param maximumInstanceCount int = 40

@description('HTTP calls one instance takes at once before Flex adds another; 0 = the platform default (1 for Python). D-133.')
param httpPerInstanceConcurrency int = 0

@description('Extra app settings for this app (name/value pairs).')
param extraAppSettings array = []

@description('Client ID of the app registration that callers must hold a token for. Empty = no platform sign-in (only until the app has one: func-tools gets it in A6, D-054).')
param authClientId string = ''

// ---------- Own storage account (D-043: one per app, so neither app can touch the other's code) ----------

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false // identity-only access (D-037)
    supportsHttpsTrafficOnly: true
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storage
  name: 'default'
}

resource deployContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: deploymentContainerName
}

// Microsoft's minimum for identity-based host storage: Blob Data Owner (host state, deployment package)
// + Table Data Contributor (host diagnostic events). No Queue role: only needed for blob/queue triggers (D-043).
var storageRoles = [
  'b7e6dc6d-f1e8-4753-8033-0f276bb0955b' // Storage Blob Data Owner
  '0a9a7e1f-b9d0-4cc4-a60d-0319b160aaa3' // Storage Table Data Contributor
]

resource storageRoleAssignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [
  for r in storageRoles: {
    name: guid(storage.id, identityId, r)
    scope: storage
    properties: {
      roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', r)
      principalId: identityPrincipalId
      principalType: 'ServicePrincipal'
    }
  }
]

// ---------- Plan and app ----------

resource plan 'Microsoft.Web/serverfarms@2024-04-01' = {
  name: 'plan-${name}'
  location: location
  tags: tags
  kind: 'functionapp'
  sku: {
    name: 'FC1'
    tier: 'FlexConsumption'
  }
  properties: {
    reserved: true // Linux
  }
}

resource app 'Microsoft.Web/sites@2024-04-01' = {
  name: name
  location: location
  tags: tags
  kind: 'functionapp,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${identityId}': {}
    }
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${storage.properties.primaryEndpoints.blob}${deployContainer.name}'
          authentication: {
            type: 'UserAssignedIdentity'
            userAssignedIdentityResourceId: identityId
          }
        }
      }
      scaleAndConcurrency: union({
        maximumInstanceCount: maximumInstanceCount
        instanceMemoryMB: 2048
      }, httpPerInstanceConcurrency > 0 ? {
        triggers: { http: { perInstanceConcurrency: httpPerInstanceConcurrency } }
      } : {})
      runtime: {
        name: 'python'
        version: pythonVersion
      }
    }
    siteConfig: {
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: concat([
        { name: 'AzureWebJobsStorage__accountName', value: storageAccountName }
        { name: 'AzureWebJobsStorage__credential', value: 'managedidentity' }
        { name: 'AzureWebJobsStorage__clientId', value: identityClientId }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
        { name: 'AZURE_CLIENT_ID', value: identityClientId }
      ], extraAppSettings)
    }
  }
  dependsOn: [storageRoleAssignments] // the identity needs storage access the moment the app starts
}

// Built-in sign-in ("Easy Auth", D-062): the platform refuses any request without a valid Entra token for this
// API (401) before our code runs. Every path, openapi.json included. Version-2 tokens carry the bare client ID
// as audience (seen in B3a), so both forms are allowed. Which ROLE the token holds is checked in code
// (src/intake/caller.py), because Easy Auth doesn't check roles. No token store: this is an API, no browser login.
resource auth 'Microsoft.Web/sites/config@2024-04-01' = if (!empty(authClientId)) {
  parent: app
  name: 'authsettingsV2'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      requireAuthentication: true
      unauthenticatedClientAction: 'Return401'
    }
    httpSettings: { requireHttps: true }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          openIdIssuer: '${environment().authentication.loginEndpoint}${tenant().tenantId}/v2.0'
          clientId: authClientId
        }
        validation: {
          allowedAudiences: [authClientId, 'api://${authClientId}']
        }
      }
    }
    login: { tokenStore: { enabled: false } }
  }
}

output name string = app.name
output storageAccountName string = storage.name
output defaultHostName string = app.properties.defaultHostName
