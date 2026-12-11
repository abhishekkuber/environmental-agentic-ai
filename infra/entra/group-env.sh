#!/usr/bin/env bash
# Part F step F0 (D-068): the security group of the Power Platform trial environment.
# WHAT: creates the Entra security group grp-env-permits (if missing) and adds the people who work in the
#       environment: the admin (builds and owns the flows), the intake officers, the technical reviewers and the
#       section heads of both departments. Not added: intake.other (the no-department intruder, A7),
#       policy.owner and platform.ops (no case work), applicant.inbox (external).
# WHY:  the New environment form requires a security group; only its members can use the environment, so
#       approvers must be in it to answer the Teams approvals (Part F, D-111). Department rules stay where they
#       are (SQL, SharePoint, the tools); this group only opens the environment's door.
# Safe to re-run: adds only what's missing. The tenant's domain is looked up live (nothing tenant-specific here).
# Usage: bash infra/entra/group-env.sh
# Exercise content: fictional data.
set -euo pipefail
GROUP="grp-env-permits"
DESC="Power Platform trial environment (Part F, D-068): who may use the environment. Department access is enforced elsewhere."
DOMAIN="$(az ad signed-in-user show --query userPrincipalName -o tsv | cut -d@ -f2)"
MEMBERS=(intake.air intake.gw reviewer.air reviewer.gw head.air head.gw)

GID="$(az ad group list --display-name "$GROUP" --query "[0].id" -o tsv)"
if [ -z "$GID" ]; then
  GID="$(az ad group create --display-name "$GROUP" --mail-nickname "$GROUP" --description "$DESC" --query id -o tsv)"
  echo "created $GROUP"
else
  echo "$GROUP exists"
fi
add() {
  if [ "$(az ad group member check --group "$GID" --member-id "$1" --query value -o tsv)" = "true" ]; then
    echo "  $2: already a member"
  else
    az ad group member add --group "$GID" --member-id "$1" && echo "  $2: added"
  fi
}
add "$(az ad signed-in-user show --query id -o tsv)" "admin (signed-in user)"
for u in "${MEMBERS[@]}"; do
  add "$(az ad user show --id "$u@$DOMAIN" --query id -o tsv)" "$u"
done
echo "members:"; az ad group member list --group "$GID" --query "[].userPrincipalName" -o tsv | cut -d@ -f1 | sort
