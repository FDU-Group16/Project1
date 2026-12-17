#!/usr/bin/env bash
# Verify the actual front door with the same images, socket and static mounts used by staging.
set -euo pipefail
image=${1:?Pass the production Web image}
overlay=$(cd "${2:?Pass the staging Web export directory}" && pwd)
config=$(cd "$(dirname "$0")/../docker/role-sandbox" && pwd)
[[ -s "$overlay/site/index.html" && -s "$overlay/sandbox/index.html" ]]
containers=()
socket=$(docker volume create)
cleanup() {
  for container in ${containers[@]+"${containers[@]}"}; do docker stop "$container" >/dev/null; done
  docker volume rm "$socket" >/dev/null
}
trap cleanup EXIT
aliases=()
for upstream in m1-api m2-api m3-api d-api mailpit; do
  aliases+=(--add-host "$upstream:127.0.0.1")
done
sandbox=$(docker run --rm -d --network none "${aliases[@]}" \
  -v "$socket:/run/role-sandbox" \
  --mount "type=bind,src=$config/nginx.conf,dst=/etc/nginx/conf.d/default.conf,readonly" \
  --mount "type=bind,src=$overlay/sandbox,dst=/usr/share/nginx/html/test,readonly" "$image")
containers+=("$sandbox")
for mode in production staging; do
  mounts=()
  expected=404
  if [[ "$mode" == staging ]]; then
    mounts=(-v "$socket:/run/role-sandbox:ro"
      --mount "type=bind,src=$overlay/site,dst=/usr/share/nginx/html,readonly"
      --mount "type=bind,src=$config/ingress.conf,dst=/etc/nginx/project1/test-routes.conf,readonly")
    expected=200
  fi
  container=$(docker run --rm -d -p 127.0.0.1::80 "${aliases[@]}" ${mounts[@]+"${mounts[@]}"} "$image")
  containers+=("$container")
  origin="http://$(docker port "$container" 80/tcp)"
  for ((attempt=0; attempt<40; attempt++)); do
    if curl --noproxy '*' -fs --max-time 2 "$origin/" >/dev/null; then break; fi
    sleep 0.25
  done
  if (( attempt == 40 )); then docker logs "$container" >&2; exit 1; fi
  for url in /test /test/ /test/index.html /test/m1; do
    status=$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$origin$url")
    [[ "$status" == "$expected" ]] || { echo "$mode $url: HTTP $status (expected $expected)" >&2; exit 1; }
  done
  if [[ "$mode" == staging ]]; then
    curl --noproxy '*' -fs "$origin/test" | cmp - "$overlay/sandbox/index.html"
    asset=$(sed -n 's/.*src="\(\/test\/assets\/[^"]*\.js\)".*/\1/p' "$overlay/sandbox/index.html" | head -1)
    [[ -n "$asset" ]]
    curl --noproxy '*' -fs "$origin$asset" | cmp - "$overlay/sandbox/${asset#/test/}"
  else
    for url in /test/session /test/activate /test/api/d/api/v1/auth/me; do
      status=$(curl --noproxy '*' -s -X POST -o /dev/null -w '%{http_code}' "$origin$url")
      [[ "$status" == 404 ]]
    done
  fi
  if docker exec "$container" grep -rl -- 'approver-cs' /usr/share/nginx/html/assets >/dev/null; then
    echo "$mode primary application contains the sandbox account catalog" >&2; exit 1
  fi
  echo "$mode /test: HTTP $expected; primary assets isolated"
done
