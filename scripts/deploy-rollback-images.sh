#!/usr/bin/env bash
# Invoked on the production host using controller scripts from the approved main revision.
set -euo pipefail
set +x

sha="${1:?Missing target commit}"
version="${2:?Missing target version}"
registry_user="${3:?Missing registry user}"
repository="${4:?Missing repository}"
[[ "$sha" =~ ^[0-9a-f]{40}$ && "$version" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] ||
  { echo "Invalid rollback target" >&2; exit 1; }
scripts="$(cd "$(dirname "$0")" && pwd -P)"
root="$HOME/campus-resource-production"
release="$root/releases/$sha"
if [[ ! -f "$release/compose.staging.yaml" || ! -f "$release/images.env" ]] ||
   ! grep -Eq "^[^ ]+ $sha$" "$root/deployments.log"; then
  echo "No successful production deployment and image record for $version ($sha)" >&2
  exit 1
fi

# Read plain data and restrict each digest to its original package. Never source the record.
lines=()
while IFS= read -r line || [[ -n "$line" ]]; do
  lines+=("$line")
done < "$release/images.env"
keys=(API_IMAGE WEB_IMAGE POSTGRES_IMAGE)
packages=(api web postgres)
images=()
prefix="ghcr.io/$(printf '%s' "$repository" | tr '[:upper:]' '[:lower:]')"
[[ ${#lines[@]} == ${#keys[@]} ]] || { echo "Incomplete production image record" >&2; exit 1; }
for i in "${!keys[@]}"; do
  expected="${keys[i]}=$prefix-${packages[i]}@sha256:"
  digest="${lines[i]#"$expected"}"
  if [[ "${lines[i]}" != "$expected"* || ! "$digest" =~ ^[0-9a-f]{64}$ ]]; then
    echo "Invalid production digest for ${packages[i]}" >&2
    exit 1
  fi
  images+=("$prefix-${packages[i]}@sha256:$digest")
done

# The runner's short-lived registry credential is passed straight through stdin.
bash "$scripts/pull-staging-images.sh" "$sha" "$registry_user" "${images[@]}"
DEPLOY_ENVIRONMENT=production bash "$scripts/activate-staging.sh" "$sha" --rollback
