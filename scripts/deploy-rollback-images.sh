#!/usr/bin/env bash
# Run only with controller scripts from the approved main commit.
set -euo pipefail
sha=${1:?Missing target commit}
version=${2:?Missing target version}
repository=${3:?Missing repository}
[[ "$sha" =~ ^[0-9a-f]{40}$ && "$version" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] || exit 1
scripts="$(cd "$(dirname "$0")" && pwd -P)"
root="$HOME/campus-resource-production"
release="$root/releases/$sha"
[[ ! -L "$release" && -f "$release/compose.staging.yaml" ]] && grep -Eq "^[^ ]+ $sha$" "$root/deployments.log" || {
  echo "Missing successful production deployment for $version ($sha)" >&2; exit 1;
}
if [[ -f "$release/release.json" ]]; then
  python3 "$scripts/production-bundle.py" install "$sha" "$release"
else
  python3 "$scripts/production-bundle.py" legacy "$sha" "$release" "$repository"
fi
DEPLOY_ENVIRONMENT=production bash "$scripts/activate-staging.sh" "$sha" --rollback
