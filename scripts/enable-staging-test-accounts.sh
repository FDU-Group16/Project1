#!/usr/bin/env bash
# Explicit opt-in for the existing course staging deployment; never prints secrets.
set -euo pipefail
set +x
umask 077
if [[ "${DEPLOY_ENVIRONMENT:-staging}" != staging || $# != 1 || "$1" != "--course-test-site" ]]; then
  echo 'Usage on staging: enable-staging-test-accounts.sh --course-test-site' >&2
  exit 1
fi
deployment_root="$(readlink -f "${HOME}/campus-resource-staging")"
release="$(readlink -f "${deployment_root}/current")"
sha="${release##*/}"
if [[ ! "$sha" =~ ^[0-9a-f]{40}$ || "$release" != "$deployment_root/releases/"* ||
      ! -f "$release/services/d/identity/seed.py" || ! -f "$release/scripts/bootstrap-test-accounts.py" ]]; then
  echo 'Deploy the test-account implementation before running setup.' >&2
  exit 1
fi
compose=(docker compose -p campus-resource-staging --env-file "$deployment_root/.env" -f "$release/compose.staging.yaml")
if [[ -f "$release/compose.staging-web.yaml" ]]; then
  compose+=(-f "$release/compose.staging-web.yaml")
fi
export DEPLOY_SHA="$sha"
"${compose[@]}" up -d --no-build --pull never postgres </dev/null
"${compose[@]}" run --rm --no-deps -T --entrypoint python \
  -v "$deployment_root:/staging" -v "$release/scripts:/bootstrap-scripts:ro" \
  d-api /bootstrap-scripts/bootstrap-test-accounts.py --course-test-site \
  --env-file /staging/.env </dev/null
"${compose[@]}" up -d --no-build --pull never d-api m1-api m3-api </dev/null
# Nginx resolves the upstream service IPs at startup. Refresh it after APIs are
# recreated with the newly completed database environment.
"${compose[@]}" up -d --no-build --pull never --no-deps --force-recreate web </dev/null
ready=0
for ((attempt=1; attempt<=30; attempt++)); do
  if "${compose[@]}" run --rm --no-deps -T --entrypoint python \
      -v "$deployment_root/.env:/staging/.env:ro" \
      -v "$release/scripts:/bootstrap-scripts:ro" \
      d-api /bootstrap-scripts/bootstrap-test-accounts.py --course-test-site --env-file /staging/.env --verify </dev/null; then
    ready=1
    break
  else
    status=$?
    if [[ "$status" != 75 ]]; then
      echo 'Test-account business verification failed; stopping without repeated password attempts.' >&2
      exit "$status"
    fi
  fi
  sleep 2
done
if [[ "$ready" != 1 ]]; then
  echo 'Test accounts initialized, but business verification failed. Inspect API configuration; do not report deployment as complete.' >&2
  exit 1
fi
echo 'Password login and M3 business access verified on the server.'
echo "Demo password is in the staging server private .env (D_DEMO_PASSWORD)."
