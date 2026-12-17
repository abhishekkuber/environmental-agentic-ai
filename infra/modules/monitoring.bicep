// Monitoring for UC1 (Phase 4 P9; brief §3.12 "Monitoring: dashboard and alerts"): one workbook (the dashboard)
// and four log alert rules on Application Insights, sent to the platform owner (persona "platform and security
// owner", §3.3: reads monitoring, no case access). Every query reads telemetry that exists today (checked on
// 2026-12-17 with `az monitor app-insights query`):
//   - the tools' one JSON line per call (src/tools/runner.py: tool, outcome, error_code, status, duration_ms);
//   - the intake API's one JSON line per call (src/intake/submit.py: status, error_code, duration_ms);
//   - the hosted agent's requests (role agentsv2: duration, success) and its model calls (role uc1-agent:
//     dependencies to chat/completions with their HTTP result, and the gen_ai.client.token.usage metric).
// Cost (D-031): the workbook is free; each log alert checked every 15 minutes is $0.50 a month (Azure retail
// price, South India, 2026-12-17), so about $2 a month; the action group's emails are free (first 1,000 a month).
// Not covered here (in the ledger, Azure SQL, not in Application Insights): injection detections
// (work.injection_events) and runs left `running` (BF-V27); see docs/UC1 Release and Rollback.md, "Watch".

@description('Azure region for the alert rules (the workbook and rules sit next to Application Insights).')
param location string

@description('Tags applied to every resource.')
param tags object

@description('Resource ID of Application Insights (the alerts\' and the workbook\'s data).')
param appInsightsId string

@description('Name prefix, e.g. permits-dev.')
param base string

@description('Where alerts are emailed: the platform owner\'s mailbox. Empty = alerts fire in the portal only.')
param alertEmail string = ''

resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-${base}-platform'
  location: 'global'
  tags: tags
  properties: {
    groupShortName: 'uc1-ops'
    enabled: true
    emailReceivers: empty(alertEmail) ? [] : [
      { name: 'platform-owner', emailAddress: alertEmail, useCommonAlertSchema: true }
    ]
  }
}

// name, what it means, severity (0 critical … 4 verbose), the query (one row per matching event unless it
// returns a measure), window, threshold. Each runs every 15 minutes (the cheapest frequency).
var rules = [
  {
    name: 'tool-errors'
    description: 'Five or more tool calls failed with a server error in 15 minutes (a dependency down or throttling: Document Intelligence, Prompt Shields, Search, SharePoint, SQL). The agents retry twice, then send the case to the work queue.'
    severity: 2
    window: 'PT15M'
    query: 'traces | where cloud_RoleName startswith "func-tools" and message startswith "{" | extend j = parse_json(message) | where tostring(j.outcome) != "ok" and toint(j.status) >= 500'
    measure: ''
    threshold: 4
  }
  {
    name: 'agent-failed-or-slow'
    description: 'A hosted agent run failed, or took longer than 5 minutes (the brief\'s decision-pack target, §3.12).'
    severity: 2
    window: 'PT15M'
    query: 'requests | where cloud_RoleName == "agentsv2" | where success == false or duration > 300000'
    measure: ''
    threshold: 0
  }
  {
    name: 'model-refused'
    description: 'A model call was refused (HTTP 400: the content filter blocked it, or a malformed request). Safety signal: someone may be pushing harmful content through a case.'
    severity: 3
    window: 'PT15M'
    query: 'dependencies | where cloud_RoleName == "uc1-agent" and name has "chat/completions" and resultCode == "400"'
    measure: ''
    threshold: 0
  }
  {
    name: 'token-spike'
    description: 'More than 300,000 model tokens in an hour (a normal 30-page run uses about 6,000, so about 50 runs an hour): a cost anomaly, a loop or an unexpected batch.'
    severity: 3
    window: 'PT1H'
    query: 'customMetrics | where name == "gen_ai.client.token.usage" | summarize tokens = sum(valueSum) by bin(timestamp, 1h)'
    measure: 'tokens'
    threshold: 300000
  }
]

resource alerts 'Microsoft.Insights/scheduledQueryRules@2023-12-01' = [for r in rules: {
  name: 'alert-${base}-${r.name}'
  location: location
  tags: tags
  properties: {
    displayName: 'UC1 ${r.name}'
    description: r.description
    severity: r.severity
    enabled: true
    scopes: [ appInsightsId ]
    evaluationFrequency: 'PT15M'
    windowSize: r.window
    autoMitigate: true
    criteria: {
      allOf: [
        union({
          query: r.query
          operator: 'GreaterThan'
          threshold: r.threshold
          failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 }
        }, empty(r.measure) ? { timeAggregation: 'Count' } : { timeAggregation: 'Total', metricMeasureColumn: r.measure })
      ]
    }
    actions: { actionGroups: [ actionGroup.id ] }
  }
}]

// The dashboard: an Azure Monitor workbook over Application Insights (infra/monitoring/uc1-workbook.json).
resource workbook 'Microsoft.Insights/workbooks@2023-06-01' = {
  name: guid(resourceGroup().id, 'uc1-operations-workbook')
  location: location
  tags: tags
  kind: 'shared'
  properties: {
    displayName: 'UC1 operations (permits)'
    category: 'workbook'
    sourceId: appInsightsId
    serializedData: loadTextContent('../monitoring/uc1-workbook.json')
  }
}

output actionGroupId string = actionGroup.id
output alertRuleNames array = [for (r, i) in rules: alerts[i].name]
output workbookName string = workbook.name
