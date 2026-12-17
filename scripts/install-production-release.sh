#!/usr/bin/env bash
# Invoked on production under the deployment lock, with verified main sources.
set -euo pipefail
sha=${1:?Missing release SHA}
incoming=${2:?Missing incoming release}
root="$HOME/campus-resource-production"
mkdir -p "$root"
root=$(cd "$root" && pwd -P)
release="$root/releases/$sha"
[[ "$sha" =~ ^[0-9a-f]{40}$ && -d "$incoming" ]] || exit 1
controller="$incoming/scripts"
python3 "$controller/production-bundle.py" verify "$sha" "$incoming"
mkdir -p "$root/releases"
if [[ -e "$release" || -L "$release" ]]; then
  [[ ! -L "$release" && -f "$release/release.json" ]] && cmp -s "$incoming/release.json" "$release/release.json" || {
    echo 'Existing production release has a different or missing immutable record' >&2; exit 1;
  }
  if [[ -f "$incoming/deployment-files.sha256" ]]; then
    cmp -s "$incoming/deployment-files.sha256" "$release/deployment-files.sha256" &&
      (cd "$release" && sha256sum --check --strict --quiet deployment-files.sha256) || {
      echo 'Deployment files differ from the checked main commit' >&2; exit 1;
    }
  fi
  # Check the preserved archive and Compose sources before any Docker changes.
  cmp -s "$incoming/compose.staging.yaml" "$release/compose.staging.yaml" || { echo 'Production Compose sources differ' >&2; exit 1; }
  python3 "$controller/production-bundle.py" verify "$sha" "$release"
else
  if [[ -L "$root/current" && "$(readlink -f "$root/current")" == "$release" ]] ||
     { [[ -f "$root/deployments.log" ]] && grep -Eq "^[^ ]+ $sha$" "$root/deployments.log"; }; then
    echo 'Previously deployed release is missing its original archive' >&2; exit 1
  fi
  # Rename on the same filesystem. Retries reuse the first verified package.
  mv "$incoming" "$release"
  controller="$release/scripts"
fi
python3 "$controller/production-bundle.py" install "$sha" "$release"
if [[ -L "$root/current" && "$root/current" -ef "$release" ]] &&
   [[ -f "$root/deployments.log" ]] && grep -Eq "^[^ ]+ $sha$" "$root/deployments.log" &&
   DEPLOY_ENVIRONMENT=production bash "$controller/activate-staging.sh" "$sha" --check; then
  echo "Already healthy at $sha"
  exit 0
fi
DEPLOY_ENVIRONMENT=production bash "$controller/activate-staging.sh" "$sha"
