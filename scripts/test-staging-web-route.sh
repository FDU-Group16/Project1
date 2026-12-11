#!/usr/bin/env bash
# Test the shipped Nginx image with and without the release-specific static mount.
set -euo pipefail
image=${1:?Pass the production Web image}
site=${2:?Pass the staging-static export directory}
site=$(cd "$site" && pwd)
routes=$(cd "$(dirname "$0")/../docker/staging-picker" && pwd)/routes.conf
[[ -s "$site/test/index.html" && -s "$routes" ]]
containers=()
cleanup() {
  for container in "${containers[@]}"; do docker stop "$container" >/dev/null; done
}
trap cleanup EXIT
options=(--rm -d -p 127.0.0.1::80)
for upstream in m1-api m2-api m3-api d-api mailpit; do
  options+=(--add-host "$upstream:127.0.0.1")
done
check_status() {
  local method=$1 path=$2 expected=$3 status
  status=$(curl --noproxy '*' --silent --show-error --max-time 5 --request "$method" \
    --output /dev/null --write-out '%{http_code}' "$origin$path")
  [[ "$status" == "$expected" ]] || {
    echo "$mode $method $path: expected $expected, received $status" >&2
    return 1
  }
}

for mode in production staging; do
  mount=()
  expected=404
  if [[ "$mode" == staging ]]; then
    mount=(--mount "type=bind,src=$site,dst=/usr/share/nginx/html,readonly"
           --mount "type=bind,src=$routes,dst=/etc/nginx/project1/staging-routes/picker.conf,readonly")
    expected=200
  fi
  container=$(docker run "${options[@]}" ${mount[@]+"${mount[@]}"} "$image")
  containers+=("$container")
  origin="http://$(docker port "$container" 80/tcp)"
  # During startup Docker's published port can accept and reset a connection before Nginx listens.
  for ((attempt=0; attempt<40; attempt++)); do
    if curl --noproxy '*' --fail --silent --max-time 2 "$origin/" >/dev/null; then break; fi
    sleep 0.25
  done
  if (( attempt == 40 )); then docker logs "$container" >&2; exit 1; fi
  for url in /test /test/ /test/index.html; do
    check_status GET "$url" "$expected"
  done
  for url in /test/session /test/activate; do
    if [[ "$mode" == production ]]; then
      check_status GET "$url" 404
      check_status POST "$url" 404
    else
      # A wrong method is rejected by the real staging Nginx configuration before contacting D.
      check_status GET "$url" 405
    fi
  done
  if docker exec "$container" grep -rl -- 'approver-cs' /usr/share/nginx/html/assets >/dev/null; then
    [[ "$mode" == staging ]] || { echo 'Production contains the demo account catalog' >&2; exit 1; }
  else
    [[ "$mode" == production ]] || { echo 'Staging account catalog is missing' >&2; exit 1; }
  fi
  echo "$mode /test HTTP $expected; picker routes and account catalog verified"
done
