#!/usr/bin/env bash
# App registration for the tools API, so only allowed callers reach `func-tools` (D-054; Part D, D1a).
#
# WHAT: creates `app-permits-tools-api-dev`, an app registration that describes a web API: the tools'
#       "door and guest list". It signs nobody in and has no secret. It exposes:
#         - identifier api://<clientId>: the audience a token must name; func-tools refuses any other (D1c);
#         - app role Tools.Invoke: the "badge" a caller must hold to call any tool;
#         - delegated scope user_impersonation, pre-authorised for the Azure CLI, so the smoke test (you, the
#           builder) gets a token with `az account get-access-token --resource api://<clientId>` without a
#           consent screen;
#       and sets "assignment required" on its service principal, so Entra issues tokens for this API only to
#       accounts and identities assigned the role. `assign` gives the role to the signed-in admin (for tests).
#       Later (D5) the hosted agents' own Entra agent identities get the same role: they are the real callers.
# WHY:  the tools read case data, registry records and documents, so the brief needs them callable only by the
#       agents and the platform team (§2.6 Identity, §3.10, §3.11). The Function App's built-in Entra check
#       (switched on in D1c) refuses a request without a valid token for this API before our code runs.
#       Function keys would be shared secrets (D-037). This is the INBOUND side: who may call the tools.
#       The OUTBOUND side (who the tools are when they call SQL, Search, SharePoint, Document Intelligence,
#       Foundry) is the managed identity id-func-tools-dev, created by Bicep; it is not touched here.
#       Entra objects aren't created by Bicep, so this script keeps them rebuildable (§5.2), like
#       app-intake-api.sh (D-062) and app-ingest.sh (D-048).
#
# Usage:  infra/entra/app-tools-api.sh <step>
#   status   show the app, its identifier, role, scope, pre-authorised clients, assignment rule and assignments (read-only)
#   create   create or complete the app and its service principal; safe to re-run
#   assign   assign Tools.Invoke to the signed-in admin; safe to re-run
# Writes infra/entra/outputs-tools-api.json (IDs only, no secrets).
# Exercise content: fictional data.
set -euo pipefail

APP_NAME="app-permits-tools-api-dev"
ROLE="Tools.Invoke"
SCOPE="user_impersonation"
AZ_CLI_APP_ID="04b07795-8ddb-461a-bbee-02f9e1bf7b46"   # Microsoft's well-known Azure CLI client ID
OUT="$(dirname "$0")/outputs-tools-api.json"
G="https://graph.microsoft.com/v1.0"

app_id()  { az ad app list --display-name "$APP_NAME" --query "[0].appId" -o tsv; }
app_obj() { az ad app list --display-name "$APP_NAME" --query "[0].id" -o tsv; }
sp_id()   { az ad sp list --filter "appId eq '$1'" --query "[0].id" -o tsv; }
role_id() { az ad app show --id "$1" --query "appRoles[?value=='$ROLE'].id | [0]" -o tsv; }
scope_id(){ az ad app show --id "$1" --query "api.oauth2PermissionScopes[?value=='$SCOPE'].id | [0]" -o tsv; }
patch_app() { az rest --method PATCH --url "$G/applications/$1" --headers "Content-Type=application/json" --body "$2" -o none; }

case "${1:-status}" in
  status)
    AID="$(app_id)"
    [[ -z "$AID" ]] && { echo "$APP_NAME: not created"; exit 0; }
    echo "app $APP_NAME  clientId=$AID"
    az ad app show --id "$AID" --query "{identifierUris:join(',',identifierUris), roles:join(',',appRoles[].value), roleMembers:join(',',appRoles[0].allowedMemberTypes), scopes:join(',',api.oauth2PermissionScopes[].value), preAuthorised:join(',',api.preAuthorizedApplications[].appId), secrets:length(passwordCredentials), certificates:length(keyCredentials)}" -o yaml
    SP="$(sp_id "$AID")"
    if [[ -n "$SP" ]]; then
      echo "service principal $SP  assignmentRequired=$(az ad sp show --id "$SP" --query appRoleAssignmentRequired -o tsv)"
      echo "assigned:"; az rest --url "$G/servicePrincipals/$SP/appRoleAssignedTo" --query "value[].{who:principalDisplayName, type:principalType}" -o table
    fi
    ;;

  create)
    AID="$(app_id)"
    if [[ -z "$AID" ]]; then
      AID="$(az ad app create --display-name "$APP_NAME" --sign-in-audience AzureADMyOrg --query appId -o tsv)"
      echo "created $APP_NAME ($AID)"
    else
      echo "$APP_NAME exists ($AID)"
    fi
    OBJ="$(app_obj)"
    az ad app update --id "$AID" --identifier-uris "api://$AID" -o none
    # The app role (the badge). Users (the builder, for tests) and applications (the agents' identities) may hold it.
    RID="$(role_id "$AID")"; RID="${RID:-$(uuidgen | tr 'A-Z' 'a-z')}"
    patch_app "$OBJ" "{\"appRoles\":[{\"id\":\"$RID\",\"value\":\"$ROLE\",\"displayName\":\"Invoke the permit tools\",\"description\":\"May call the tools API (case context, registry, rules, precedents, documents, completeness).\",\"allowedMemberTypes\":[\"User\",\"Application\"],\"isEnabled\":true}]}"
    # The delegated scope, then (in a second call, as Graph requires the scope to exist first) Azure CLI pre-authorised.
    SID="$(scope_id "$AID")"; SID="${SID:-$(uuidgen | tr 'A-Z' 'a-z')}"
    patch_app "$OBJ" "{\"api\":{\"requestedAccessTokenVersion\":2,\"oauth2PermissionScopes\":[{\"id\":\"$SID\",\"value\":\"$SCOPE\",\"type\":\"User\",\"isEnabled\":true,\"adminConsentDisplayName\":\"Call the permit tools\",\"adminConsentDescription\":\"Call the tools API as the signed-in user.\",\"userConsentDisplayName\":\"Call the permit tools\",\"userConsentDescription\":\"Call the tools API as you.\"}]}}"
    patch_app "$OBJ" "{\"api\":{\"preAuthorizedApplications\":[{\"appId\":\"$AZ_CLI_APP_ID\",\"delegatedPermissionIds\":[\"$SID\"]}]}}"
    SP="$(sp_id "$AID")"
    [[ -z "$SP" ]] && SP="$(az ad sp create --id "$AID" --query id -o tsv)" && echo "created service principal $SP"
    # Assignment required: Entra gives tokens for this API only to accounts and identities assigned a role.
    az ad sp update --id "$SP" --set appRoleAssignmentRequired=true -o none
    cat > "$OUT" <<EOF
{
  "appName": "$APP_NAME",
  "clientId": "$AID",
  "identifierUri": "api://$AID",
  "appRole": "$ROLE",
  "appRoleId": "$RID",
  "scope": "$SCOPE",
  "scopeId": "$SID",
  "servicePrincipalId": "$SP"
}
EOF
    echo "wrote $OUT"
    ;;

  assign)
    AID="$(app_id)"; SP="$(sp_id "$AID")"; RID="$(role_id "$AID")"
    ME="$(az ad signed-in-user show --query id -o tsv)"
    if [[ -n "$(az rest --url "$G/servicePrincipals/$SP/appRoleAssignedTo" --query "value[?principalId=='$ME' && appRoleId=='$RID'] | [0].id" -o tsv)" ]]; then
      echo "already assigned"
    else
      az rest --method POST --url "$G/servicePrincipals/$SP/appRoleAssignedTo" --headers "Content-Type=application/json" \
        --body "{\"principalId\":\"$ME\",\"resourceId\":\"$SP\",\"appRoleId\":\"$RID\"}" -o none
      echo "assigned $ROLE to the signed-in admin"
    fi
    ;;

  *) echo "unknown step: $1"; exit 1 ;;
esac
