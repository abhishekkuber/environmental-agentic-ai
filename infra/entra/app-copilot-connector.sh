#!/usr/bin/env bash
# App registration for the officer copilot's custom connector (Part G step G2; D-122).
#
# WHAT: creates `app-permits-copilot-connector-dev`, the Entra record the Power Platform custom connector uses to get a
#       token for the tools API ON BEHALF OF the signed-in officer (OAuth 2.0 on-behalf-of, "OBO"). It sets:
#         - single tenant (accounts in this directory only);
#         - API permission: delegated `user_impersonation` on the tools API (`app-permits-tools-api-dev`), plus
#           Microsoft Graph delegated `User.Read` (sign-in and basic profile); `consent` grants both for the tenant,
#           so officers see no consent screen;
#         - "Expose an API": identifier api://<clientId> and a scope `access_as_user`, with Microsoft's Azure API
#           Connections service (fe053c5f-…) as an authorised client, so a connection can be made without the user
#           signing in again (Microsoft Learn, "Configure OBO authentication for custom connectors", 2026-10-15);
#         - `redirect <url>` adds the connector's redirect URL (shown by the connector after its first save, G3) as
#           a Web redirect.
#       It creates NO secret. The connector needs one (Learn documents only a client secret for this setup); the
#       admin creates it in the Entra portal (30-day expiry) and pastes it straight into the connector's Security tab
#       in G3, so it never passes through Claude Code, the repo, .env or logs (D-122, an exception to D-037).
# WHY:  §2.6 and §3.10 ask that the officer's own identity reaches the tools, so the tools can apply the department
#       rule (A7) and name the officer in the ledger. The connector is the copilot's door to func-tools; this record
#       is the badge it shows Entra to ask for the officer's token. Entra objects aren't created by Bicep, so this
#       script keeps them rebuildable (§5.2), like app-tools-api.sh.
# FLOW (G6, reviewer.air asks for a summary): reviewer.air is signed in to Copilot Studio → the connector's connection
#       holds a token for this app (scope access_as_user) → Power Platform's token service exchanges it, with this
#       app's client ID and secret, for a token for api://<tools clientId> with scp user_impersonation (the OBO step)
#       → the token names reviewer.air and carries the roles assigned through groups (Review.Act, Dept.AirIndustrial)
#       → func-tools' built-in sign-in checks the audience → src/tools/officer.py reads the officer.
#
# Usage:  infra/entra/app-copilot-connector.sh <step>
#   status          show the app, its identifier, scope, authorised clients, permissions, consent, redirects, secrets (read-only)
#   plan            show what `create` and `consent` would set (read-only)
#   create          create or complete the app and its service principal; safe to re-run
#   consent         grant tenant-wide admin consent for its delegated permissions; safe to re-run
#   redirect <url>  add the connector's redirect URL as a Web redirect; safe to re-run
# Writes infra/entra/outputs-copilot-connector.json (IDs only, no secrets).
# TESTS: no automated test (it changes the tenant). Checked by `status` read-back and in G3 by the connector's Test tab
#        (200 for reviewer.air, 403 not_your_department for reviewer.gw), recorded in docs/logs/07.
# Exercise content: fictional data.
set -euo pipefail

APP_NAME="app-permits-copilot-connector-dev"
SCOPE="access_as_user"
API_CONNECTIONS_APP_ID="fe053c5f-3692-4f14-aef2-ee34fc081cae"   # Microsoft's Azure API Connections (Learn, OBO for custom connectors)
GRAPH_APP_ID="00000003-0000-0000-c000-000000000000"             # Microsoft Graph
GRAPH_USER_READ="e1fe6dd8-ba31-4d61-89e7-88639da4683d"          # Graph delegated User.Read
DIR="$(dirname "$0")"
TOOLS_JSON="$DIR/outputs-tools-api.json"
OUT="$DIR/outputs-copilot-connector.json"
G="https://graph.microsoft.com/v1.0"

TOOLS_APP_ID="$(jq -r .clientId "$TOOLS_JSON")"
TOOLS_SCOPE_ID="$(jq -r .scopeId "$TOOLS_JSON")"

app_id()    { az ad app list --display-name "$APP_NAME" --query "[0].appId" -o tsv; }
app_obj()   { az ad app list --display-name "$APP_NAME" --query "[0].id" -o tsv; }
sp_id()     { az ad sp list --filter "appId eq '$1'" --query "[0].id" -o tsv; }
scope_id()  { az ad app show --id "$1" --query "api.oauth2PermissionScopes[?value=='$SCOPE'].id | [0]" -o tsv; }
patch_app() { az rest --method PATCH --url "$G/applications/$1" --headers "Content-Type=application/json" --body "$2" -o none; }

write_outputs() {
  cat > "$OUT" <<JSON
{
  "appName": "$APP_NAME",
  "clientId": "$1",
  "identifierUri": "api://$1",
  "scope": "$SCOPE",
  "scopeId": "$2",
  "servicePrincipalId": "$3",
  "toolsApi": {"resourceUrl": "api://$TOOLS_APP_ID", "scope": "api://$TOOLS_APP_ID/user_impersonation"},
  "secret": "none here: created by the admin in the Entra portal and pasted into the connector (D-122)"
}
JSON
  echo "wrote $OUT"
}

case "${1:-status}" in
  status)
    AID="$(app_id)"
    [[ -z "$AID" ]] && { echo "$APP_NAME: not created"; exit 0; }
    echo "app $APP_NAME  clientId=$AID"
    az ad app show --id "$AID" --query "{audience:signInAudience, identifierUris:join(',',identifierUris), scopes:join(',',api.oauth2PermissionScopes[].value), authorisedClients:join(',',api.preAuthorizedApplications[].appId), permissions:requiredResourceAccess[].{api:resourceAppId, ids:join(',',resourceAccess[].id)}, webRedirects:join(',',web.redirectUris), secrets:length(passwordCredentials), certificates:length(keyCredentials)}" -o yaml
    SP="$(sp_id "$AID")"
    if [[ -n "$SP" ]]; then
      echo "service principal $SP"
      echo "consent grants:"; az rest --url "$G/servicePrincipals/$SP/oauth2PermissionGrants" --query "value[].{consentType:consentType, scope:scope}" -o table
    fi
    ;;

  plan)
    AID="$(app_id)"
    [[ -n "$AID" ]] && echo "= $APP_NAME exists ($AID): create would complete it" || echo "+ app $APP_NAME (single tenant), its service principal"
    echo "+ identifier api://<clientId>; scope $SCOPE (users); authorised client Azure API Connections ($API_CONNECTIONS_APP_ID)"
    echo "+ API permissions (delegated): tools API $(jq -r .appName "$TOOLS_JSON") user_impersonation; Microsoft Graph User.Read"
    echo "+ consent (separate step): tenant-wide admin consent for those two permissions"
    echo "  no secret, no certificate, no redirect yet (redirect added in G3 from the connector)"
    echo "unchanged: the tools API registration and its roles"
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
    # The scope the connector's connection asks for, then (second call: the scope must exist first) the authorised client.
    SID="$(scope_id "$AID")"; SID="${SID:-$(uuidgen | tr 'A-Z' 'a-z')}"
    patch_app "$OBJ" "{\"api\":{\"requestedAccessTokenVersion\":2,\"oauth2PermissionScopes\":[{\"id\":\"$SID\",\"value\":\"$SCOPE\",\"type\":\"User\",\"isEnabled\":true,\"adminConsentDisplayName\":\"Use the permit tools as the officer\",\"adminConsentDescription\":\"Lets the officer copilot's connector call the permit tools as the signed-in officer.\",\"userConsentDisplayName\":\"Use the permit tools as you\",\"userConsentDescription\":\"Lets the officer copilot call the permit tools as you.\"}]}}"
    patch_app "$OBJ" "{\"api\":{\"preAuthorizedApplications\":[{\"appId\":\"$API_CONNECTIONS_APP_ID\",\"delegatedPermissionIds\":[\"$SID\"]}]}}"
    # Delegated permissions: the tools API's user_impersonation, and Graph User.Read.
    patch_app "$OBJ" "{\"requiredResourceAccess\":[{\"resourceAppId\":\"$TOOLS_APP_ID\",\"resourceAccess\":[{\"id\":\"$TOOLS_SCOPE_ID\",\"type\":\"Scope\"}]},{\"resourceAppId\":\"$GRAPH_APP_ID\",\"resourceAccess\":[{\"id\":\"$GRAPH_USER_READ\",\"type\":\"Scope\"}]}]}"
    SP="$(sp_id "$AID")"
    [[ -z "$SP" ]] && SP="$(az ad sp create --id "$AID" --query id -o tsv)" && echo "created service principal $SP"
    write_outputs "$AID" "$SID" "$SP"
    ;;

  consent)
    # One tenant-wide delegated grant per API (consentType AllPrincipals), written directly in Graph. (`az ad app
    # permission admin-consent` returned without error on 2026-12-14 but created no grant; app-ingest.sh grants the
    # same way as here.) Safe to re-run: an existing grant gets its scope set again.
    AID="$(app_id)"; SP="$(sp_id "$AID")"
    [[ -z "$SP" ]] && { echo "run create first"; exit 1; }
    for pair in "$TOOLS_APP_ID|user_impersonation" "$GRAPH_APP_ID|User.Read"; do
      IFS='|' read -r api scope <<< "$pair"
      RES="$(sp_id "$api")"
      GID="$(az rest --url "$G/servicePrincipals/$SP/oauth2PermissionGrants" --query "value[?resourceId=='$RES'] | [0].id" -o tsv)"
      if [[ -z "$GID" ]]; then
        az rest --method POST --url "$G/oauth2PermissionGrants" --headers "Content-Type=application/json" \
          --body "{\"clientId\":\"$SP\",\"consentType\":\"AllPrincipals\",\"resourceId\":\"$RES\",\"scope\":\"$scope\"}" -o none
        echo "granted (all users): $scope"
      else
        az rest --method PATCH --url "$G/oauth2PermissionGrants/$GID" --headers "Content-Type=application/json" \
          --body "{\"scope\":\"$scope\"}" -o none
        echo "grant exists, scope set: $scope"
      fi
    done
    ;;

  redirect)
    URL="${2:?usage: redirect <connector redirect URL>}"
    [[ "$URL" == https://* ]] || { echo "the redirect must be an https URL"; exit 1; }
    AID="$(app_id)"; OBJ="$(app_obj)"
    CURRENT="$(az ad app show --id "$AID" --query "web.redirectUris" -o json)"
    NEW="$(jq -c --arg u "$URL" '(. + [$u]) | unique' <<< "$CURRENT")"
    patch_app "$OBJ" "{\"web\":{\"redirectUris\":$NEW}}"
    echo "web redirects: $NEW"
    ;;

  *) echo "unknown step: $1"; exit 1 ;;
esac
