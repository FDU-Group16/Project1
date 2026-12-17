#!/usr/bin/env bash
# On the staging host, report the entry point for the deployed release.
set -euo pipefail
set +x
[[ "${DEPLOY_ENVIRONMENT:-staging}" == staging ]] || { echo "Run this on staging." >&2; exit 1; }
cd -- "$HOME/campus-resource-staging/current"
if [[ -f compose.role-sandbox.yaml ]]; then
  echo "Open /test on the staging site to choose a demo account."
  exit 0
fi
release=$(pwd -P)
export DEPLOY_SHA="${release##*/}"
[[ "$DEPLOY_SHA" =~ ^[0-9a-f]{40}$ && -f docker/staging-picker/staging_picker.py ]] || {
  echo "Deploy the staging role picker first." >&2
  exit 1
}
docker compose -p campus-resource-staging --env-file "$HOME/campus-resource-staging/.env" \
  -f compose.staging.yaml -f compose.staging-web.yaml exec -T d-api \
  python -c 'from staging_picker import origin, invite; print(f"{origin()}/test#invite={invite()}")'
