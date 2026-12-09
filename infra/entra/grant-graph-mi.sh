#!/usr/bin/env bash
# Give a managed identity the Microsoft Graph application permission Lists.SelectedOperations.Selected
# (Part B, B3b; D-064 for id-func-intake-dev, D-058 for id-func-tools-dev).
#
# WHAT: adds one app role assignment: <managed identity> → Microsoft Graph, role Lists.SelectedOperations.Selected.
#       On its own this opens NOTHING: it only lets the identity be given access to named lists, one at a time
#       (src/sharepoint/grant_list.py does that, step B3c). The assignment itself is the admin consent; there is
#       no separate consent screen for managed identities.
# WHY:  intake writes and the tools read application documents in SharePoint through Graph with their managed
#       identities (no secrets, D-037). The Selected permission is the narrowest Graph offers (§2.4 principle 3).
#       Entra objects aren't created by Bicep, so this script keeps them rebuildable (§5.2).
#
# Usage:  infra/entra/grant-graph-mi.sh <identity-name> <status|grant|revoke>
#   e.g.  infra/entra/grant-graph-mi.sh id-func-intake-dev grant
# The permission's ID is looked up by name on the Graph service principal, never hard-coded. Safe to re-run.
# Exercise content: fictional data.
set -euo pipefail

MI="${1:?identity name, e.g. id-func-intake-dev}"
STEP="${2:-status}"
RG="rg-permits-dev"
PERM="Lists.SelectedOperations.Selected"
GRAPH_APP_ID="00000003-0000-0000-c000-000000000000"
G="https://graph.microsoft.com/v1.0"

MI_SP="$(az identity show -g "$RG" -n "$MI" --query principalId -o tsv)"
GRAPH_SP="$(az ad sp show --id "$GRAPH_APP_ID" --query id -o tsv)"
ROLE="$(az ad sp show --id "$GRAPH_APP_ID" --query "appRoles[?value=='$PERM'].id | [0]" -o tsv)"
[[ -z "$ROLE" ]] && { echo "STOP: Graph has no application permission named $PERM in this tenant"; exit 1; }
existing() { az rest --url "$G/servicePrincipals/$MI_SP/appRoleAssignments" --query "value[?appRoleId=='$ROLE'] | [0].id" -o tsv; }

case "$STEP" in
  status)
    echo "$MI (service principal $MI_SP): Graph application permissions:"
    az rest --url "$G/servicePrincipals/$MI_SP/appRoleAssignments" --query "value[].{resource:resourceDisplayName, appRoleId:appRoleId}" -o table
    echo "($PERM = $ROLE)"
    ;;
  grant)
    if [[ -n "$(existing)" ]]; then echo "$MI already has $PERM"; else
      az rest --method POST --url "$G/servicePrincipals/$MI_SP/appRoleAssignments" --headers "Content-Type=application/json" \
        --body "{\"principalId\":\"$MI_SP\",\"resourceId\":\"$GRAPH_SP\",\"appRoleId\":\"$ROLE\"}" -o none
      echo "granted $PERM to $MI"
    fi
    ;;
  revoke)
    A="$(existing)"
    if [[ -z "$A" ]]; then echo "$MI doesn't have $PERM"; else
      az rest --method DELETE --url "$G/servicePrincipals/$MI_SP/appRoleAssignments/$A" -o none
      echo "revoked $PERM from $MI"
    fi
    ;;
  *) echo "unknown step: $STEP"; exit 1 ;;
esac
