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
     -s "$destination/site/index.html" && -s "$destination/site/test/index.html" ]]
}
if [[ -e "$destination" ]]; then
  verify_overlay || { echo 'Existing staging Web files do not match this release' >&2; exit 1; }
  exit 0
fi

temporary=$(mktemp -d "$PWD/.staging-web.XXXXXXXX")
trap 'rm -rf -- "$temporary"' EXIT
docker buildx build --platform linux/amd64 --file docker/web.Dockerfile --target staging-static \
  --output "type=local,dest=$temporary/site" .
[[ -s "$temporary/site/index.html" && -s "$temporary/site/test/index.html" ]]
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
