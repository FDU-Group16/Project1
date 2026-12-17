#!/usr/bin/env bash
# Run inside the exact git archive on the dev builder; never called on production.
set -euo pipefail
sha="${1:?Pass the release SHA}"
mode="${2:-staging}"
version="${3:-dev}"
[[ "$sha" =~ ^[0-9a-f]{40}$ && "$mode" =~ ^(staging|production)$ && "$version" =~ ^(dev|v[0-9]+\.[0-9]+\.[0-9]+)$ ]] || exit 1
postgres=$(cat docker/staging-postgres-image.txt)
[[ "$postgres" =~ ^docker\.io/library/postgres:18-alpine@sha256:[0-9a-f]{64}$ ]] || exit 1

# Staging and the main artifact can request an identical commit concurrently.
# Keep the OS lock across exec; never replace its inode.
if [[ "${CAMPUS_BUILD_LOCKED:-}" != "$sha" ]]; then
  exec python3 -c 'import fcntl, os, pathlib, sys
p=pathlib.Path.home()/".cache/campus-resource-builds"; p.mkdir(parents=True,exist_ok=True)
fd=os.open(p/(sys.argv[2]+".lock"),os.O_CREAT|os.O_RDWR,0o600)
fcntl.flock(fd,fcntl.LOCK_EX); os.set_inheritable(fd,True)
os.environ["CAMPUS_BUILD_LOCKED"]=sys.argv[2]
os.execvp("bash",["bash",*sys.argv[1:]])' "$0" "$sha" "$mode" "$version"
fi
ids=$(mktemp -d)
trap 'rm -f "$ids/api" "$ids/web"; rmdir "$ids"' EXIT
built_at="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
for target in api web; do
  ref="campus-resource-web:$sha"
  if [[ "$target" == api ]]; then ref="campus-resource-d:$sha"; fi
  if docker image inspect "$ref" >/dev/null 2>&1; then
    revision=$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$ref")
    platform=$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$ref")
    [[ "$revision" == "$sha" && "$platform" == linux/amd64 ]] || { echo "Existing $target image has a different revision or platform" >&2; exit 1; }
    docker image inspect --format '{{.Id}}' "$ref" > "$ids/$target"
    continue
  fi
  options=(--platform linux/amd64 --file "docker/$target.Dockerfile" --label "org.opencontainers.image.revision=$sha")
  if [[ "$target" == api ]]; then
    options+=(--build-arg "GIT_SHA=$sha" --build-arg "BUILT_AT=$built_at" --build-arg "APP_VERSION=$version")
  fi
  docker build "${options[@]}" --iidfile "$ids/$target" .
done
if ! docker image inspect "$postgres" >/dev/null 2>&1; then docker pull --platform linux/amd64 "$postgres"; fi
if [[ "$mode" == production ]]; then
  mailpit=$(cat docker/production-mailpit-image.txt)
  [[ "$mailpit" =~ ^docker\.io/axllent/mailpit:v[0-9]+\.[0-9]+\.[0-9]+@sha256:[0-9a-f]{64}$ ]] || exit 1
  if ! docker image inspect "$mailpit" >/dev/null 2>&1; then docker pull --platform linux/amd64 "$mailpit"; fi
  docker tag "$mailpit" "campus-resource-mailpit:$sha"
fi
api=$(cat "$ids/api")
for service in m1 m2 m3 d; do docker tag "$api" "campus-resource-$service:$sha"; done
docker tag "$(cat "$ids/web")" "campus-resource-web:$sha"
docker tag "$postgres" "campus-resource-postgres:$sha"
if [[ "$mode" == staging && -f scripts/build-staging-web-overlay.sh ]]; then
  bash scripts/build-staging-web-overlay.sh "$sha"
fi
