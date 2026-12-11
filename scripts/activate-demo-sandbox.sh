#!/usr/bin/env bash
# Operate only the separate, internally networked staging role picker project.
set -euo pipefail
set +x
mode=${1:?Expected prepare, restore, check or stop}
release=$(cd "${2:?Missing release directory}" && pwd -P)
main_root=$(cd "${3:?Missing staging root}" && pwd -P)
main_project=${4:?Missing staging Compose project}
sha=${release##*/}
[[ "${DEPLOY_ENVIRONMENT:-}" == staging && "$sha" =~ ^[a-f0-9]{40}$ &&
   "$main_project" =~ ^[a-z0-9][a-z0-9_-]*staging[a-z0-9_-]*$ ]] || exit 1
project="$main_project-role-sandbox"
private_dir="$main_root/role-sandbox"
[[ ! -L "$private_dir" ]] || { echo 'Sandbox requires its own private directory' >&2; exit 1; }

# The main deployment shell may already export service credentials or endpoints.
# Compose interpolation for this project reads only its own generated env file.
clean=(env -i "PATH=$PATH" "HOME=$HOME")
for name in DOCKER_HOST DOCKER_CONTEXT DOCKER_CONFIG DOCKER_TLS_VERIFY DOCKER_CERT_PATH; do
  if [[ -n "${!name:-}" ]]; then clean+=("$name=${!name}"); fi
done
# Keep normal Compose errors visible; the only secret-bearing config output is piped below.
dc() {
  "${clean[@]}" "DEPLOY_SHA=$sha" "SANDBOX_INGRESS_VOLUME=$project-ingress" \
    docker compose -p "$project" --env-file "$private_dir/.env" -f "$release/compose.staging.yaml" \
    -f "$release/compose.role-sandbox.yaml" "$@"
}
check_stack() {
  local network service ids expected
  network=$(docker network inspect --format '{{.Internal}} {{index .Options "com.docker.network.bridge.gateway_mode_ipv4"}}' "${project}_default") || return 1
  [[ "$network" == 'true isolated' ]] || return 1
  ids=$(dc ps -q) || return 1
  expected=$(dc config --services | wc -l) || return 1
  # Inspect only network/port metadata, never the containers' private environments.
  docker inspect --format '{{len .NetworkSettings.Networks}} {{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}} {{len .HostConfig.PortBindings}}' $ids |
    awk -v network="${project}_default" -v count="$expected" '$1 != 1 || $2 != network || $3 != 0 {bad=1} END {exit bad || NR != count}' || return 1
  for service in postgres mailpit m1-scheduler m2-worker d-worker web; do
    [[ "$(dc ps --format '{{.Health}}' "$service")" == healthy ]] || return 1
  done
  dc exec -T d-api python -c 'import json,sys,urllib.request
for host, port in (("m1-api",3101),("m2-api",3102),("m3-api",3103),("d-api",3104)):
    with urllib.request.urlopen("http://%s:%d/version" % (host,port),timeout=3) as r:
        if json.load(r).get("gitSha")!=sys.argv[1]:
            sys.exit("Sandbox API version mismatch")' "$sha"
}

case "$mode" in
  check) check_stack; exit ;;
  stop) if [[ -f "$private_dir/.env" ]]; then dc stop; fi; exit ;;
  prepare|restore) ;;
  *) exit 1 ;;
esac
if [[ "$mode" == prepare ]]; then
  if [[ ! -f "$private_dir/.env" ]] && docker volume inspect "${project}_postgres-data" >/dev/null 2>&1; then
    echo 'Existing sandbox database volume needs its original private .env' >&2; exit 1
  fi
  "${clean[@]}" DEPLOY_ENVIRONMENT=staging "STAGING_DEPLOYMENT_ROOT=$private_dir" \
    bash "$release/scripts/init-staging-env.sh" --role-sandbox
fi
dc config --quiet
dc up -d --no-recreate --no-build --pull never --wait postgres
if [[ "$mode" == prepare ]]; then
  dc config --environment |
    awk -F= '$1 ~ /^(POSTGRES_PASSWORD|(D|M1|M2|M3)_DATABASE_URL|M2_MIGRATION_DATABASE_URL)$/ { print }' |
    dc run --rm --no-deps -T --pull never -v "$release/docker/provision-service-databases.py:/setup/base.py:ro" \
      -v "$release/docker/role-sandbox/provision.py:/setup/sandbox.py:ro" d-api python /setup/sandbox.py
  for service in d m1 m2 m3; do
    if [[ "$service" == m2 ]]; then
      # The privileged M2 migration URL stays off argv and out of long-lived containers.
      dc config --environment | sed -n 's/^M2_MIGRATION_DATABASE_URL=//p' |
        dc run --rm --no-deps -T --pull never m2-api python -c 'import os,sys
url=sys.stdin.readline().strip()
if not url: sys.exit("Missing sandbox migration URL")
os.environ["M2_DATABASE_URL"]=url
os.execvp(sys.executable,[sys.executable,"-m","services.m2.migrate"])'
    else
      dc run --rm --no-deps -T --pull never "$service-api" python -m "services.$service.migrate"
    fi
  done
  dc run --rm --no-deps -T --pull never d-api python -m services.d.seed --profile demo
fi
# PostgreSQL stays up while the candidate API/workers converge.
services=$(dc config --services | grep -vx postgres)
dc up -d --no-build --no-deps --pull never --wait --wait-timeout 120 --remove-orphans $services
check_stack
