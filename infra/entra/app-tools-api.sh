#!/usr/bin/env bash
# App registration for the tools API, so only allowed callers reach `func-tools` (D-054; Part D, D1a; Part G, D-123).
#
# WHAT: creates `app-permits-tools-api-dev`, an app registration that describes a web API: the tools'
#       "door and guest list". It signs nobody in and has no secret. It exposes:
#         - identifier api://<clientId>: the audience a token must name; func-tools refuses any other (D1c);
#         - app role Tools.Invoke: the "badge" a caller must hold to call any of the agents' tools;
#         - delegated scope user_impersonation, pre-authorised for the Azure CLI, so the smoke test (you, the
#           builder) gets a token with `az account get-access-token --resource api://<clientId>` without a
#           consent screen;
#       and sets "assignment required" on its service principal, so Entra issues tokens for this API only to
#       accounts and identities assigned a role. `assign` gives Tools.Invoke to the signed-in admin (for tests).
#       Later (D5) the hosted agents' own Entra agent identities got the same role: they are the real callers.
#       Part G (D-123, as updated in G1) adds three roles for the officer copilot, users only:
#         - Review.Act: may call the copilot tools (case summary, finding evidence, submit review), assigned to the
#           groups grp-role-reviewer and grp-role-sectionhead;
#         - Dept.AirIndustrial, Dept.Groundwater: the officer's department, assigned to grp-dept-air and
#           grp-dept-groundwater; the copilot tools refuse a case from another department (A7).
#       An officer's token then carries e.g. roles ["Review.Act", "Dept.AirIndustrial"]; src/tools/officer.py reads
#       them. Groups are found by name when the script runs, so no group ID is written in the repo. Assigning an app
#       role to a group needs Entra ID P1 (included in Microsoft 365 Business Premium, G0).
# WHY:  the tools read case data, registry records and documents, so the brief needs them callable only by the
#       agents, the officers of the case's department and the platform team (§2.6 Identity, §3.10, §3.11). The
#       Function App's built-in Entra check (switched on in D1c) refuses a request without a valid token for this
#       API before our code runs. Function keys would be shared secrets (D-037). Separate roles keep each caller to
#       its own tools: an officer can't call the agents' tools, an agent can't submit a review (least privilege).
#       This is the INBOUND side: who may call the tools. The OUTBOUND side (who the tools are when they call SQL,
#       Search, SharePoint, Document Intelligence, Foundry) is the managed identity id-func-tools-dev, created by
#       Bicep; it is not touched here. Entra objects aren't created by Bicep, so this script keeps them rebuildable
#       (§5.2), like app-intake-api.sh (D-062) and app-ingest.sh (D-048).
#
# Usage:  infra/entra/app-tools-api.sh <step>
#   status         show the app, its identifier, roles, scope, pre-authorised clients, assignment rule and assignments (read-only)
#   plan           show which roles and group assignments `roles` and `assign-groups` would add (read-only)
#   create         create or complete the app and its service principal; safe to re-run (writes every role in ROLES)
#   assign         assign Tools.Invoke to the signed-in admin; safe to re-run
#   roles          add any missing role in ROLES (existing roles and their IDs kept); safe to re-run (Part G)
#   assign-groups  assign the copilot roles to the groups in GROUP_ROLES; safe to re-run (Part G)
# Writes infra/entra/outputs-tools-api.json (IDs only, no secrets).
# TESTS: no automated test (it changes the tenant). Checked by `status` and `plan` read-backs, and by decoding a token
#        (`roles`) after each change, as recorded in docs/logs/07.
# Exercise content: fictional data.
set -euo pipefail

APP_NAME="app-permits-tools-api-dev"
ROLE="Tools.Invoke"
SCOPE="user_impersonation"
AZ_CLI_APP_ID="04b07795-8ddb-461a-bbee-02f9e1bf7b46"   # Microsoft's well-known Azure CLI client ID
OUT="$(dirname "$0")/outputs-tools-api.json"
G="https://graph.microsoft.com/v1.0"

# Every app role this API defines: value|display name|description|allowed member types (JSON).
# `create` and `roles` both write this full list, so re-running either never drops a role.
ROLES=(
  'Tools.Invoke|Invoke the permit tools|May call the tools API (case context, registry, rules, precedents, documents, completeness).|["User","Application"]'
  'Review.Act|Review cases in the officer copilot|May call the copilot tools as the signed-in officer: case summary, finding evidence, submit review (Part G, D-123).|["User"]'
  'Dept.AirIndustrial|Air and Industrial department|The officer works in Air and Industrial; the copilot tools open only that department cases (A7, D-123).|["User"]'
  'Dept.Groundwater|Groundwater department|The officer works in Groundwater; the copilot tools open only that department cases (A7, D-123).|["User"]'
)
# Which group gets which role (group display name|role value). Groups are looked up by name at run time.
GROUP_ROLES=(
  'grp-role-reviewer|Review.Act'
  'grp-role-sectionhead|Review.Act'
  'grp-dept-air|Dept.AirIndustrial'
  'grp-dept-groundwater|Dept.Groundwater'
)

app_id()     { az ad app list --display-name "$APP_NAME" --query "[0].appId" -o tsv; }
app_obj()    { az ad app list --display-name "$APP_NAME" --query "[0].id" -o tsv; }
sp_id()      { az ad sp list --filter "appId eq '$1'" --query "[0].id" -o tsv; }
role_id_of() { az ad app show --id "$1" --query "appRoles[?value=='$2'].id | [0]" -o tsv; }
scope_id()   { az ad app show --id "$1" --query "api.oauth2PermissionScopes[?value=='$SCOPE'].id | [0]" -o tsv; }
group_id()   { az ad group list --display-name "$1" --query "[0].id" -o tsv; }
patch_app()  { az rest --method PATCH --url "$G/applications/$1" --headers "Content-Type=application/json" --body "$2" -o none; }
# Is this principal already assigned this role on the service principal? (prints the assignment ID, or nothing)
assigned()   { az rest --url "$G/servicePrincipals/$1/appRoleAssignedTo" --query "value[?principalId=='$2' && appRoleId=='$3'] | [0].id" -o tsv; }

# The full appRoles JSON: every role in ROLES, keeping the ID of a role that already exists. Graph matches roles by ID:
# a new ID for an existing role would count as removing the old one, which Graph refuses while it is enabled.
roles_json() {
  local aid="$1" out="" value name desc types rid
  for r in "${ROLES[@]}"; do
    IFS='|' read -r value name desc types <<< "$r"
    rid="$(role_id_of "$aid" "$value")"; rid="${rid:-$(uuidgen | tr 'A-Z' 'a-z')}"
    out+="${out:+,}{\"id\":\"$rid\",\"value\":\"$value\",\"displayName\":\"$name\",\"description\":\"$desc\",\"allowedMemberTypes\":$types,\"isEnabled\":true}"
  done
  printf '{"appRoles":[%s]}' "$out"
}

write_outputs() {
  local aid="$1" sp="$2" sid="$3"
  cat > "$OUT" <<JSON
{
  "appName": "$APP_NAME",
  "clientId": "$aid",
  "identifierUri": "api://$aid",
  "appRole": "$ROLE",
  "appRoleId": "$(role_id_of "$aid" "$ROLE")",
  "copilotRoles": {
    "Review.Act": "$(role_id_of "$aid" Review.Act)",
    "Dept.AirIndustrial": "$(role_id_of "$aid" Dept.AirIndustrial)",
    "Dept.Groundwater": "$(role_id_of "$aid" Dept.Groundwater)"
  },
  "scope": "$SCOPE",
  "scopeId": "$sid",
  "servicePrincipalId": "$sp"
}
JSON
  echo "wrote $OUT"
}

case "${1:-status}" in
  status)
    AID="$(app_id)"
    [[ -z "$AID" ]] && { echo "$APP_NAME: not created"; exit 0; }
    echo "app $APP_NAME  clientId=$AID"
    az ad app show --id "$AID" --query "{identifierUris:join(',',identifierUris), roles:join(',',appRoles[].value), scopes:join(',',api.oauth2PermissionScopes[].value), preAuthorised:join(',',api.preAuthorizedApplications[].appId), secrets:length(passwordCredentials), certificates:length(keyCredentials)}" -o yaml
    SP="$(sp_id "$AID")"
    if [[ -n "$SP" ]]; then
      echo "service principal $SP  assignmentRequired=$(az ad sp show --id "$SP" --query appRoleAssignmentRequired -o tsv)"
      echo "assigned:"; az rest --url "$G/servicePrincipals/$SP/appRoleAssignedTo" --query "value[].{who:principalDisplayName, type:principalType, role:appRoleId}" -o table
    fi
    ;;

  plan)
    AID="$(app_id)"; SP="$(sp_id "$AID")"
    echo "roles on $APP_NAME:"
    for r in "${ROLES[@]}"; do
      IFS='|' read -r value _ _ types <<< "$r"
      if [[ -n "$(role_id_of "$AID" "$value")" ]]; then echo "  = $value (exists)"; else echo "  + $value  (members: $types)"; fi
    done
    echo "group assignments on its service principal:"
    for gr in "${GROUP_ROLES[@]}"; do
      IFS='|' read -r grp value <<< "$gr"
      GID="$(group_id "$grp")"; RID="$(role_id_of "$AID" "$value")"
      if [[ -z "$GID" ]]; then echo "  ! $grp not found"; continue; fi
      members="$(az ad group member list --group "$GID" --query "join(', ', [].userPrincipalName)" -o tsv | sed 's/@[^,]*//g')"
      if [[ -n "$RID" && -n "$(assigned "$SP" "$GID" "$RID")" ]]; then echo "  = $grp -> $value (exists)"
      else echo "  + $grp -> $value   members: $members"; fi
    done
    echo "unchanged: Tools.Invoke and its assignments; scope $SCOPE; Azure CLI pre-authorised; assignment required"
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
    # The app roles (the badges): the full list every time, existing IDs kept.
    patch_app "$OBJ" "$(roles_json "$AID")"
    # The delegated scope, then (in a second call, as Graph requires the scope to exist first) Azure CLI pre-authorised.
    SID="$(scope_id "$AID")"; SID="${SID:-$(uuidgen | tr 'A-Z' 'a-z')}"
    patch_app "$OBJ" "{\"api\":{\"requestedAccessTokenVersion\":2,\"oauth2PermissionScopes\":[{\"id\":\"$SID\",\"value\":\"$SCOPE\",\"type\":\"User\",\"isEnabled\":true,\"adminConsentDisplayName\":\"Call the permit tools\",\"adminConsentDescription\":\"Call the tools API as the signed-in user.\",\"userConsentDisplayName\":\"Call the permit tools\",\"userConsentDescription\":\"Call the tools API as you.\"}]}}"
    patch_app "$OBJ" "{\"api\":{\"preAuthorizedApplications\":[{\"appId\":\"$AZ_CLI_APP_ID\",\"delegatedPermissionIds\":[\"$SID\"]}]}}"
    SP="$(sp_id "$AID")"
    [[ -z "$SP" ]] && SP="$(az ad sp create --id "$AID" --query id -o tsv)" && echo "created service principal $SP"
    # Assignment required: Entra gives tokens for this API only to accounts and identities assigned a role.
    az ad sp update --id "$SP" --set appRoleAssignmentRequired=true -o none
    write_outputs "$AID" "$SP" "$SID"
    ;;

  assign)
    AID="$(app_id)"; SP="$(sp_id "$AID")"; RID="$(role_id_of "$AID" "$ROLE")"
    ME="$(az ad signed-in-user show --query id -o tsv)"
    if [[ -n "$(assigned "$SP" "$ME" "$RID")" ]]; then
      echo "already assigned"
    else
      az rest --method POST --url "$G/servicePrincipals/$SP/appRoleAssignedTo" --headers "Content-Type=application/json" \
        --body "{\"principalId\":\"$ME\",\"resourceId\":\"$SP\",\"appRoleId\":\"$RID\"}" -o none
      echo "assigned $ROLE to the signed-in admin"
    fi
    ;;

  roles)
    AID="$(app_id)"; OBJ="$(app_obj)"; SP="$(sp_id "$AID")"
    patch_app "$OBJ" "$(roles_json "$AID")"
    echo "roles now: $(az ad app show --id "$AID" --query "join(', ', appRoles[].value)" -o tsv)"
    write_outputs "$AID" "$SP" "$(scope_id "$AID")"
    ;;

  assign-groups)
    AID="$(app_id)"; SP="$(sp_id "$AID")"
    for gr in "${GROUP_ROLES[@]}"; do
      IFS='|' read -r grp value <<< "$gr"
      GID="$(group_id "$grp")"; RID="$(role_id_of "$AID" "$value")"
      [[ -z "$GID" ]] && { echo "group $grp not found"; exit 1; }
      [[ -z "$RID" ]] && { echo "role $value missing: run 'roles' first"; exit 1; }
      if [[ -n "$(assigned "$SP" "$GID" "$RID")" ]]; then
        echo "$grp -> $value: already assigned"
      else
        az rest --method POST --url "$G/servicePrincipals/$SP/appRoleAssignedTo" --headers "Content-Type=application/json" \
          --body "{\"principalId\":\"$GID\",\"resourceId\":\"$SP\",\"appRoleId\":\"$RID\"}" -o none
        echo "$grp -> $value: assigned"
      fi
    done
    ;;

  *) echo "unknown step: $1"; exit 1 ;;
esac
