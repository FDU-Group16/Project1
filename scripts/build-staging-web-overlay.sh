#!/usr/bin/env bash
# Export the staging browser build alongside the release, preserving the base image.
set -euo pipefail
sha=${1:?Pass the release commit SHA}
if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then
  echo 'Expected a full release SHA' >&2
  exit 1
fi
destination="$PWD/.staging-web"
verify_overlay() {
  [[ -f "$destination/revision" && "$(cat "$destination/revision")" == "$sha" &&
     -s "$destination/site/index.html" && -s "$destination/sandbox/index.html" ]]
}
if [[ -e "$destination" ]]; then
  verify_overlay || { echo 'Existing staging Web files do not match this release' >&2; exit 1; }
  exit 0
fi

temporary=$(mktemp -d "$PWD/.staging-web.XXXXXXXX")
container=""
cleanup() {
  if [[ -n "$container" ]]; then docker rm "$container" >/dev/null; fi
  rm -rf -- "$temporary"
}
trap cleanup EXIT
# Dev may only have the classic Docker CLI. Both builders export the same target.
builder=(docker build)
if docker buildx version >/dev/null 2>&1; then builder=(docker buildx build --load); fi
for mode in staging sandbox; do
  output="$temporary/site"
  if [[ "$mode" == sandbox ]]; then output="$temporary/sandbox"; fi
  "${builder[@]}" --platform linux/amd64 --file docker/web.Dockerfile --target build \
    --build-arg "WEB_MODE=$mode" --iidfile "$temporary/image.id" .
  container=$(docker create "$(cat "$temporary/image.id")")
  mkdir "$output"
  docker cp "$container:/workspace/apps/web/dist/." "$output/"
  docker rm "$container" >/dev/null
  container=""
  [[ -s "$output/index.html" ]]
  rm -f -- "$temporary/image.id"
done
printf '%s\n' "$sha" > "$temporary/revision"
# Concurrent retries can finish together. Publish a complete directory in one rename.
python3 - "$temporary" "$destination" <<'PY'
import errno
import os
import sys
try:
    os.rename(sys.argv[1], sys.argv[2])
except OSError as error:
    if error.errno not in (errno.EEXIST, errno.ENOTEMPTY):
        raise
PY
verify_overlay
