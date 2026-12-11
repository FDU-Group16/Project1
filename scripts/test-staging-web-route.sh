#!/usr/bin/env bash
# Test the shipped Nginx image with and without the release-specific static mount.
set -euo pipefail
image=${1:?Pass the production Web image}
site=${2:?Pass the staging-static export directory}
site=$(cd "$site" && pwd)
[[ -s "$site/test/index.html" ]]
containers=()
cleanup() {
  for container in "${containers[@]}"; do docker stop "$container" >/dev/null; done
}
trap cleanup EXIT
options=(--rm -d -p 127.0.0.1::80)
for upstream in m1-api m2-api m3-api d-api mailpit; do
  options+=(--add-host "$upstream:127.0.0.1")
done
for mode in production staging; do
  mount=()
  expected=404
  if [[ "$mode" == staging ]]; then
    mount=(--mount "type=bind,src=$site,dst=/usr/share/nginx/html,readonly")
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
    status=$(curl --noproxy '*' --silent --output /dev/null --write-out '%{http_code}' "$origin$url")
    [[ "$status" == "$expected" ]] || { echo "$mode $url: expected $expected, received $status" >&2; exit 1; }
  done
  if docker exec "$container" grep -rl -- 'approver-cs' /usr/share/nginx/html/assets >/dev/null; then
    [[ "$mode" == staging ]] || { echo 'Production contains the demo account catalog' >&2; exit 1; }
  else
    [[ "$mode" == production ]] || { echo 'Staging account catalog is missing' >&2; exit 1; }
  fi
  echo "$mode /test: HTTP $expected; account catalog verified"
done
