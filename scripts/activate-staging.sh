#!/usr/bin/env bash
set -Eeuo pipefail

sha="${1:?Pass the commit SHA to deploy}"
if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected a full commit SHA" >&2
  exit 1
fi

deployment_environment="${DEPLOY_ENVIRONMENT:-staging}"
case "$deployment_environment" in
  staging) ;;
  production)
    # Exported variables take precedence over the host's Compose .env file.
    export D_APP_ENV=production D_TEST_ACCOUNTS_ENABLED=0
    ;;
  *) echo "Unknown deployment environment" >&2; exit 1 ;;
esac
project="campus-resource-${deployment_environment}"
default_root="${HOME}/${project}"
if [[ "$deployment_environment" == staging ]]; then
  default_root="${STAGING_DEPLOYMENT_ROOT:-$default_root}"
fi
deployment_root="$(readlink -f "$default_root")"
release="${deployment_root}/releases/${sha}"
env_file="${deployment_root}/.env"
current_link="${deployment_root}/current"

if [[ ! -f "$release/compose.staging.yaml" || ! -f "$env_file" ]]; then
  echo "$deployment_environment release or server-side .env file is missing" >&2
  exit 1
fi

previous_release=""
if [[ -L "$current_link" ]]; then
  previous_release="$(readlink -f "$current_link")"
  if [[ "$previous_release" != "${deployment_root}/releases/"* ||
        ! -f "$previous_release/compose.staging.yaml" ]]; then
    echo "Current release link points outside the release directory" >&2
    exit 1
  fi
fi

compose_for() {
  local source_dir="$1"
  shift
  DEPLOY_SHA="${source_dir##*/}" docker compose -p "$project" --env-file "$env_file" -f "$source_dir/compose.staging.yaml" "$@"
}

healthy() {
  local source_dir="$1"
  compose_for "$source_dir" exec -T postgres pg_isready -U campus -d campus >/dev/null 2>&1 || return 1
  if [[ "$deployment_environment" == production ]]; then
    compose_for "$source_dir" exec -T d-api sh -c \
      '[ "$APP_ENV" = production ] && [ "$D_TEST_ACCOUNTS_ENABLED" = 0 ]' || return 1
  fi
  local port
  for port in 3101 3102 3103 3104; do
    curl --fail --silent --max-time 3 "http://127.0.0.1:${port}/healthz" >/dev/null || return 1
  done
  # Old releases predate the scheduler. Check it whenever the release defines it;
  # rollback can still validate an old release without inventing a worker there.
  local services
  services="$(compose_for "$source_dir" config --services)" || return 1
  if grep -Fxq m1-scheduler <<< "$services"; then
    compose_for "$source_dir" exec -T m1-scheduler python -m services.m1.scheduler --healthcheck >/dev/null 2>&1 || return 1
  fi
  local web_address
  web_address="$(compose_for "$source_dir" port web 80)" || return 1
  if [[ "$web_address" == 0.0.0.0:* ]]; then
    web_address="127.0.0.1:${web_address##*:}"
  fi
  curl --fail --silent --max-time 3 "http://${web_address}/" >/dev/null || return 1
  if [[ -f "$source_dir/services/m3/export_contract.py" ]]; then
    curl --fail --silent --max-time 3 "http://${web_address}/api/m3/v1/context" >/dev/null || return 1
  fi
}

if [[ "${2:-}" == "--check" ]]; then
  healthy "$release"
  exit
fi

wait_until_healthy() {
  local source_dir="$1"
  local attempt
  for ((attempt = 1; attempt <= 60; attempt++)); do
    if healthy "$source_dir"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

rollback() {
  local status=$?
  trap - ERR
  rm -f "${deployment_root}/.current-next"
  echo "$deployment_environment deployment of $sha failed; restoring the previous release" >&2
  if [[ -n "$previous_release" ]]; then
    if ! compose_for "$previous_release" up -d --no-build --pull never --remove-orphans ||
       ! wait_until_healthy "$previous_release"; then
      echo "Automatic application rollback also failed; inspect the server" >&2
    else
      ln -sfn "$previous_release" "${deployment_root}/.current-next"
      mv -Tf "${deployment_root}/.current-next" "$current_link"
    fi
  else
    compose_for "$release" down || true
    rm -f "$current_link"
  fi
  exit "$status"
}

# Upgrade the existing private .env before Compose reads the new release configuration.
DEPLOY_ENVIRONMENT="$deployment_environment" bash "$release/scripts/init-staging-env.sh"
compose_for "$release" config --quiet
# The subsequent offline startup needs Mailpit in the local image cache.
compose_for "$release" pull --policy missing mailpit
ln -sfn "$release" "${deployment_root}/.current-next"
trap rollback ERR
compose_for "$release" up -d --no-build --pull never --remove-orphans
wait_until_healthy "$release"
mv -Tf "${deployment_root}/.current-next" "$current_link"
trap - ERR

printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$sha" >> "${deployment_root}/deployments.log" ||
  echo "Warning: could not append deployments.log; current still records the deployed SHA" >&2
echo "$deployment_environment is healthy at commit $sha"
