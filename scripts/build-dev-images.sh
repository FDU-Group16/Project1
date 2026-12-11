#!/usr/bin/env bash
# Run from the archived release directory on the dev host.
set -euo pipefail
sha="${1:?Pass the release SHA}"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "Expected a full commit SHA" >&2; exit 1; }
postgres=$(cat docker/staging-postgres-image.txt)
[[ "$postgres" =~ ^docker\.io/library/postgres:18-alpine@sha256:[0-9a-f]{64}$ ]] || {
  echo "Expected the pinned PostgreSQL image" >&2
  exit 1
}

ids=$(mktemp -d)
trap 'rm -f "$ids/api" "$ids/web"; rmdir "$ids"' EXIT
built_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
for target in api web; do
  options=(--platform linux/amd64 --file "docker/$target.Dockerfile" --label "org.opencontainers.image.revision=$sha")
  if [[ "$target" == api ]]; then
    options+=(--build-arg "GIT_SHA=$sha" --build-arg "BUILT_AT=$built_at" --build-arg APP_VERSION=dev)
  fi
  docker build "${options[@]}" --iidfile "$ids/$target" .
done
if ! docker image inspect "$postgres" >/dev/null 2>&1; then
  docker pull --platform linux/amd64 "$postgres"
fi

api=$(cat "$ids/api")
for service in m1 m2 m3 d; do
  docker tag "$api" "campus-resource-$service:$sha"
done
docker tag "$(cat "$ids/web")" "campus-resource-web:$sha"
docker tag "$postgres" "campus-resource-postgres:$sha"
