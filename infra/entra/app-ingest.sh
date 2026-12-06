#!/usr/bin/env bash
# App registration for the build scripts that upload to and read from SharePoint (D-048).
#
# WHAT: creates `app-permits-ingest-dev`, a public client (no secret, no certificate) that asks for the
#       delegated Microsoft Graph permission Sites.Selected, and manages its consent. The builder signs in
#       in the browser; the token returns to http://localhost (D-050: device code is blocked by security defaults).
# WHY:  scripts on the builder's laptop reach SharePoint through Microsoft Graph (brief §3.10). Managed
#       identities only exist inside Azure, so laptop scripts need an app registration. Sites.Selected
#       grants nothing until a site is named (handoff step G3), so the app can reach the `Permits`
#       site only, and never more than the signed-in user (least privilege, §2.4 principle 3).
#       Entra objects aren't created by our Bicep, so this script keeps them rebuildable (§5.2).
#
# Usage:  infra/entra/app-ingest.sh <step>
#   status           show the app, its requested permissions and its consent grant   (read-only)
#   create           create the app, add Sites.Selected, create its service principal (G2)
#   consent          grant tenant-wide consent for Sites.Selected                   (G2)
#   fullcontrol-on   TEMPORARY: add and consent Sites.FullControl.All for the site grant (G3)
#   fullcontrol-off  remove Sites.FullControl.All and cut it from the consent grant     (G3)
# Every step is safe to re-run. Writes infra/entra/outputs-entra.json (IDs only, no secrets).
# Exercise content: fictional data.
set -euo pipefail

APP_NAME="app-permits-ingest-dev"
GRAPH_APP_ID="00000003-0000-0000-c000-000000000000"   # Microsoft Graph's well-known application ID
OUT="$(dirname "$0")/outputs-entra.json"

graph_sp_id()  { az ad sp show --id "$GRAPH_APP_ID" --query id -o tsv; }
# Permission IDs are looked up by name from the Graph service principal, never hard-coded.
scope_id()     { az ad sp show --id "$GRAPH_APP_ID" --query "oauth2PermissionScopes[?value=='$1'].id | [0]" -o tsv; }
app_id()       { az ad app list --display-name "$APP_NAME" --query "[0].appId" -o tsv; }
sp_id()        { az ad sp list --filter "appId eq '$1'" --query "[0].id" -o tsv; }
has_perm()     { [[ -n "$(az ad app show --id "$1" --query "requiredResourceAccess[?resourceAppId=='$GRAPH_APP_ID'].resourceAccess[] | [?id=='$2'] | [0].id" -o tsv)" ]]; }
add_perm()     { has_perm "$1" "$2" || az ad app permission add --id "$1" --api "$GRAPH_APP_ID" --api-permissions "$2=Scope" -o none; }  # `permission add` doesn't check for duplicates
grant_id()     { az ad app permission list-grants --id "$1" --query "[?resourceId=='$(graph_sp_id)'] | [0].id" -o tsv 2>/dev/null || true; }

set_grant_scope() {  # $1 = client SP object id, $2 = space-separated scopes
  local gid; gid="$(grant_id "$1")"
  if [[ -z "$gid" ]]; then
    az ad app permission grant --id "$1" --api "$(graph_sp_id)" --scope "$2" -o none
  else
    az rest --method PATCH --url "https://graph.microsoft.com/v1.0/oauth2PermissionGrants/$gid" \
      --headers "Content-Type=application/json" --body "{\"scope\": \"$2\"}" -o none
  fi
}

write_outputs() {
  local aid="$1"
  cat > "$OUT" <<EOF
{
  "appName": "$APP_NAME",
  "clientId": "$aid",
  "tenant": "PersonalProject447.onmicrosoft.com",
  "siteHost": "personalproject447.sharepoint.com",
  "sitePath": "/sites/Permits"
}
EOF
  echo "wrote $OUT"
}

case "${1:-status}" in
  status)
    AID="$(app_id)"
    [[ -z "$AID" ]] && { echo "$APP_NAME: not created"; exit 0; }
    echo "app $APP_NAME  clientId=$AID"
    az ad app show --id "$AID" --query "{publicClientFlows:isFallbackPublicClient, audience:signInAudience, redirectUris:join(',', publicClient.redirectUris), secrets:length(passwordCredentials), certificates:length(keyCredentials)}" -o table
    echo "requested Graph permissions:"
    az ad app permission list --id "$AID" --query "[?resourceAppId=='$GRAPH_APP_ID'].resourceAccess[].id" -o tsv
    SP="$(sp_id "$AID")"
    [[ -n "$SP" ]] && echo "consented scopes: $(az ad app permission list-grants --id "$SP" --query "[0].scope" -o tsv 2>/dev/null)"
    ;;

  create)
    AID="$(app_id)"
    if [[ -z "$AID" ]]; then
      # Public client: no secret; the builder signs in in the browser (D-048, D-050).
      AID="$(az ad app create --display-name "$APP_NAME" --is-fallback-public-client true \
               --sign-in-audience AzureADMyOrg --query appId -o tsv)"
      echo "created $APP_NAME ($AID)"
    else
      echo "$APP_NAME exists ($AID)"
    fi
    # Browser sign-in (D-050): Entra may return the token only to a program on this machine.
    az ad app update --id "$AID" --public-client-redirect-uris "http://localhost" -o none
    SEL="$(scope_id Sites.Selected)"
    add_perm "$AID" "$SEL"
    [[ -z "$(sp_id "$AID")" ]] && az ad sp create --id "$AID" -o none && echo "created service principal"
    write_outputs "$AID"
    ;;

  consent)
    AID="$(app_id)"; SP="$(sp_id "$AID")"
    set_grant_scope "$SP" "Sites.Selected"
    echo "consent: Sites.Selected"
    ;;

  fullcontrol-on)
    AID="$(app_id)"; SP="$(sp_id "$AID")"
    FC="$(scope_id Sites.FullControl.All)"
    add_perm "$AID" "$FC"
    set_grant_scope "$SP" "Sites.Selected Sites.FullControl.All"
    echo "TEMPORARY consent: Sites.Selected Sites.FullControl.All. Run fullcontrol-off straight after the site grant."
    ;;

  fullcontrol-off)
    AID="$(app_id)"; SP="$(sp_id "$AID")"
    FC="$(scope_id Sites.FullControl.All)"
    az ad app permission delete --id "$AID" --api "$GRAPH_APP_ID" --api-permissions "$FC" -o none 2>/dev/null || true
    set_grant_scope "$SP" "Sites.Selected"
    echo "consent back to: Sites.Selected"
    ;;

  *) echo "unknown step: $1"; exit 1 ;;
esac
