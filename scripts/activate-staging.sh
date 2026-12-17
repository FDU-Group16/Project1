#!/usr/bin/env bash
set -Eeuo pipefail
set +x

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
mode="${2:-deploy}"
case "$mode" in
  deploy|--check) ;;
  --rollback) [[ "$deployment_environment" == production ]] || { echo 'Rollback requires production' >&2; exit 1; } ;;
  *) echo 'Expected --check or --rollback' >&2; exit 1 ;;
esac
controller="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
project="campus-resource-${deployment_environment}"
default_root="${HOME}/${project}"
if [[ "$deployment_environment" == staging ]]; then
  default_root="${STAGING_DEPLOYMENT_ROOT:-$default_root}"
fi
deployment_root="$(readlink -f "$default_root")"
release="${deployment_root}/releases/${sha}"
env_file="${deployment_root}/.env"
current_link="${deployment_root}/current"

if [[ ! -f "$release/compose.staging.yaml" ]] || { [[ ! -f "$env_file" ]] && [[ "$mode" != deploy || -L "$current_link" ]]; }; then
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
  local files=(-f "$source_dir/compose.staging.yaml")
  local mailpit="axllent/mailpit:v1.34.1"
  if [[ "$deployment_environment" == staging && -f "$source_dir/compose.staging-web.yaml" ]]; then
    files+=(-f "$source_dir/compose.staging-web.yaml")
  elif [[ "$deployment_environment" == production && -f "$source_dir/release.json" ]]; then
    mailpit="campus-resource-mailpit:${source_dir##*/}"
  fi
  SANDBOX_INGRESS_VOLUME="$project-role-sandbox-ingress" MAILPIT_IMAGE="$mailpit" DEPLOY_SHA="${source_dir##*/}" docker compose -p "$project" --env-file "$env_file" "${files[@]}" "$@"
}

has_sandbox() {
  [[ "$deployment_environment" == staging && -f "$1/compose.role-sandbox.yaml" ]]
}

sandbox() {
  DEPLOY_ENVIRONMENT=staging bash "$controller/scripts/activate-demo-sandbox.sh" "$1" "$2" "$deployment_root" "$project"
}

restore_sandbox() {
  if [[ -n "$previous_release" ]] && has_sandbox "$previous_release"; then
    sandbox restore "$previous_release"
  elif has_sandbox "$release"; then
    sandbox stop "$release"
  fi
}

# Compose can map these container ports to different loopback ports on each host.
published_address() {
  local address
  address="$(compose_for "$1" port "$2" "$3")" || return 1
  case "$address" in
    0.0.0.0:*|"[::]":*) address="127.0.0.1:${address##*:}" ;;
  esac
  printf '%s\n' "$address"
}

healthy() {
  local source_dir="$1" check_sha="${2:-yes}"
  local service port address web_address
  for service in m1 m2 m3 d; do
    case "$service" in m1) port=3101;; m2) port=3102;; m3) port=3103;; d) port=3104;; esac
    if [[ "$check_sha" == yes ]]; then
      address="$(published_address "$source_dir" "$service-api" "$port")" || return 1
      [[ -n "$address" ]] || return 1
    else
      # Historical releases exposed the four fixed loopback ports.
      address="127.0.0.1:$port"
    fi
    curl --fail --silent --max-time 3 "http://${address}/healthz" >/dev/null || return 1
    if [[ "$check_sha" == yes ]]; then
      curl --fail --silent --max-time 3 "http://${address}/version" |
        python3 -c 'import json, sys
try:
    version = json.load(sys.stdin)
    valid = version["gitSha"] == sys.argv[1]
except (ValueError, KeyError, TypeError):
    valid = False
sys.exit(0 if valid else 1)' "${source_dir##*/}" || return 1
    fi
  done
  compose_for "$source_dir" exec -T postgres pg_isready -U campus -d campus >/dev/null 2>&1 || return 1
  if [[ "$deployment_environment" == production ]]; then
    compose_for "$source_dir" exec -T d-api sh -c \
      '[ "$APP_ENV" = production ] && [ "${D_TEST_ACCOUNTS_ENABLED:-0}" = 0 ]' || return 1
  fi
  # Old releases predate the scheduler. Check it whenever the release defines it;
  # rollback can still validate an old release without inventing a worker there.
  local services
  services="$(compose_for "$source_dir" config --services)" || return 1
  if grep -Fxq m1-scheduler <<< "$services"; then
    compose_for "$source_dir" exec -T m1-scheduler python -m services.m1.scheduler --healthcheck >/dev/null 2>&1 || return 1
  fi
  for service in d-worker m2-worker; do
    if grep -Fxq "$service" <<< "$services"; then
      [[ "$(compose_for "$source_dir" ps --format '{{.Health}}' "$service")" == healthy ]] || return 1
    fi
  done
  web_address="$(published_address "$source_dir" web 80)" || return 1
  curl --fail --silent --max-time 3 "http://${web_address}/" >/dev/null || return 1
  if [[ -f "$source_dir/compose.staging-web.yaml" || -f "$source_dir/release.json" ]]; then
    local expected=404 actual
    if [[ "$deployment_environment" == staging ]]; then expected=200; fi
    actual=$(curl --silent --output /dev/null --max-time 3 --write-out '%{http_code}' "http://${web_address}/test") || return 1
    [[ "$actual" == "$expected" ]] || return 1
  fi
  if has_sandbox "$source_dir"; then sandbox check "$source_dir" || return 1; fi
  if [[ -f "$source_dir/services/m3/export_contract.py" || -f "$source_dir/release.json" ]]; then
    curl --fail --silent --max-time 3 "http://${web_address}/api/m3/v1/context" >/dev/null || return 1
  fi
}

if [[ "$mode" == "--check" ]]; then
  # Pre-versioned staging releases can still be checked when a queued run
  # encounters a newer deployment. All activations and production checks verify SHA.
  check_sha=yes
  if [[ "$deployment_environment" == staging ]] && ! grep -qs '^ARG GIT_SHA' "$release/docker/api.Dockerfile"; then
    check_sha=no
  fi
  healthy "$release" "$check_sha"
  exit
fi

wait_until_healthy() {
  local attempt
  for ((attempt = 1; attempt <= 60; attempt++)); do
    if healthy "$@"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# PostgreSQL is started separately. Changing the application SHA must not
# recreate the database container or interrupt the previous version's traffic.
application_services() {
  compose_for "$1" config --services | grep -vx postgres
}

start_applications() {
  local source_dir="$1" services
  services="$(application_services "$source_dir")" || return 1
  # Compose service names cannot contain whitespace.
  compose_for "$source_dir" up -d --no-deps --no-build --pull never --wait --wait-timeout 120 --remove-orphans $services
}

set_current() {
  # os.replace atomically replaces the symlink itself on Linux and macOS.
  python3 - "$deployment_root" "$1" <<'PY'
from pathlib import Path
import os
import sys
root = Path(sys.argv[1])
pending = root / ".current-next"
pending.unlink(missing_ok=True)
pending.symlink_to(sys.argv[2])
os.replace(pending, root / "current")
PY
}

rollback() {
  local status=$?
  trap - ERR
  rm -f "${deployment_root}/.current-next"
  echo "$deployment_environment deployment of $sha failed; restoring the previous release" >&2
  restore_sandbox || echo "Sandbox recovery failed; inspect the isolated project" >&2
  if [[ -n "$previous_release" ]]; then
    local previous_has_version=no
    if grep -qs '^ARG GIT_SHA' "$previous_release/docker/api.Dockerfile"; then previous_has_version=yes; fi
    if ! start_applications "$previous_release" ||
       ! wait_until_healthy "$previous_release" "$previous_has_version"; then
      echo "Automatic application rollback also failed; inspect the server" >&2
    else
      set_current "$previous_release"
    fi
  else
    local services
    if services="$(application_services "$release")"; then compose_for "$release" stop $services || true; fi
    rm -f "$current_link"
  fi
  exit "$status"
}

if [[ "$mode" == deploy ]]; then
  DEPLOY_ENVIRONMENT="$deployment_environment" bash "$controller/scripts/init-staging-env.sh"
fi
compose_for "$release" config --quiet
services="$(compose_for "$release" config --services)"
if grep -Fxq mailpit <<< "$services"; then
  if [[ "$deployment_environment" == staging ]]; then
    compose_for "$release" pull --policy missing mailpit
  else
    mailpit=axllent/mailpit:v1.34.1
    if [[ -f "$release/release.json" ]]; then mailpit="campus-resource-mailpit:$sha"; fi
    docker image inspect "$mailpit" >/dev/null || { echo "Missing local production Mailpit image" >&2; exit 1; }
  fi
fi

if [[ "$mode" == deploy ]]; then
  compose_for "$release" up -d --no-recreate --no-build --pull never --wait postgres

  # The private credentials cross the pipe only; no secrets go into command
  # arguments, the release archive or the environment of long-lived services.
  compose_for "$release" config --environment |
    awk -F= '$1 ~ /^(POSTGRES_PASSWORD|(D|M1|M2|M3)_DATABASE_URL|M2_MIGRATION_DATABASE_URL)$/ { print }' |
    compose_for "$release" run --rm --no-deps -T --pull never \
      -v "$controller/docker/provision-service-databases.py:/provision-service-databases.py:ro" \
      d-api python /provision-service-databases.py
  m2_migration_url="$(compose_for "$release" config --environment | sed -n 's/^M2_MIGRATION_DATABASE_URL=//p')"
  for service in d m1 m2 m3; do
    if [[ "$service" == m2 && -n "$m2_migration_url" ]]; then
      M2_DATABASE_URL="$m2_migration_url" compose_for "$release" run --rm --no-deps -T --pull never \
        m2-api python -m services.m2.migrate
    else
      compose_for "$release" run --rm --no-deps -T --pull never "$service-api" python -m "services.$service.migrate"
    fi
  done
  profile=prod
  if [[ "$deployment_environment" == staging ]]; then profile=demo; fi
  compose_for "$release" run --rm --no-deps -T --pull never d-api python -m services.d.seed --profile "$profile"
else
  # Explicit rollback only switches already-published application images.
  compose_for "$release" exec -T postgres pg_isready -U campus -d campus >/dev/null
fi

if has_sandbox "$release"; then
  if ! sandbox prepare "$release"; then
    restore_sandbox || echo "Sandbox recovery failed; inspect the isolated project" >&2
    exit 1
  fi
fi
trap rollback ERR
start_applications "$release"
wait_until_healthy "$release" yes
set_current "$release"
trap - ERR

printf '%s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$sha" >> "${deployment_root}/deployments.log" ||
  echo "Warning: could not append deployments.log; current still records the deployed SHA" >&2
echo "$deployment_environment is healthy at commit $sha"
