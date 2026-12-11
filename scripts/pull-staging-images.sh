#!/usr/bin/env bash
set -euo pipefail
set +x

sha="${1:?Pass the release SHA}"
registry_user="${2:?Pass the registry user}"
api_image="${3:?Pass the API digest reference}"
web_image="${4:?Pass the Web digest reference}"
postgres_image="${5:?Pass the PostgreSQL digest reference}"
if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ||
      ! "$registry_user" =~ ^[A-Za-z0-9_-]+(\[bot\])?$ ]]; then
  echo "Invalid release SHA or registry user" >&2
  exit 1
fi
sources=("$api_image" "$web_image" "$postgres_image")
missing_indexes=()
for index in "${!sources[@]}"; do
  image="${sources[index]}"
  if [[ ! "$image" =~ ^ghcr\.io/[a-z0-9][a-z0-9._/-]*@sha256:[0-9a-f]{64}$ ]]; then
    echo "Expected immutable GHCR image references" >&2
    exit 1
  fi
  if docker image inspect "$image" >/dev/null 2>&1; then
    echo "Reusing local image $image"
  else
    missing_indexes+=("$index")
  fi
done

# Consume the credential even when every digest is already available locally.
IFS= read -r registry_token
: "${registry_token:?Registry token is required on stdin}"
if (( ${#missing_indexes[@]} > 0 )); then
  umask 077
  registry_config="$(mktemp -d "${TMPDIR:-/tmp}/project1-registry.XXXXXXXX")"
  trap 'rm -rf -- "$registry_config"' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  unset DOCKER_AUTH_CONFIG
  export DOCKER_CONFIG="$registry_config"
  mirror_file=/etc/project1/ghcr-pull-mirror
  mirror=""
  if [[ -e "$mirror_file" ]]; then
    mirror="$(cat "$mirror_file")"
    # A dotted DNS name is unambiguously a registry for the Docker CLI.
    dns_label='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
    if (( ${#mirror} > 253 )) || [[ ! "$mirror" =~ ^${dns_label}(\.${dns_label})+$ ]]; then
      echo "Expected one registry hostname in $mirror_file" >&2
      exit 1
    fi
    mkdir "$registry_config/anonymous"
    # A populated auths map prevents Docker from autodetecting a system helper.
    printf '{"auths":{"%s":{}}}\n' "$mirror" > "$registry_config/anonymous/config.json"
  fi

  mirror_image_id() {
    local ref="$1"
    local DOCKER_CONFIG="$registry_config/anonymous"
    if ! docker image inspect "$ref" >/dev/null 2>&1; then
      docker pull --platform linux/amd64 "$ref" </dev/null >/dev/null 2>&1 || return 1
    fi
    # Inspect the exact repo@digest; tag by local ID to keep the hostname out of logs.
    docker image inspect --format '{{.Id}}' "$ref" 2>/dev/null
  }

  prefetch_postgres_layers() {
    local source_image
    local DOCKER_CONFIG="$registry_config/anonymous"
    source_image="$(cat "${BASH_SOURCE[0]%/*}/../docker/staging-postgres-image.txt" 2>/dev/null)" || return 1
    [[ "$source_image" =~ ^docker\.io/library/postgres:18-alpine@sha256:[0-9a-f]{64}$ ]] || return 1
    if ! docker image inspect "$source_image" >/dev/null 2>&1; then
      docker pull --platform linux/amd64 "$source_image" </dev/null >/dev/null 2>&1
    fi
  }

  origin_images=()
  for index in "${missing_indexes[@]}"; do
    image="${sources[index]}"
    if [[ -n "$mirror" ]] && id="$(mirror_image_id "$mirror/${image#ghcr.io/}")" &&
       [[ "$id" =~ ^sha256:[0-9a-f]{64}$ ]]; then
      sources[index]="$id"
      echo "Using verified mirror digest for $image"
    else
      if [[ -n "$mirror" && "$image" == "$postgres_image" ]]; then
        prefetch_postgres_layers || echo "Public PostgreSQL layer prefetch unavailable; continuing with GHCR"
      fi
      origin_images+=("$image")
    fi
  done
  if (( ${#origin_images[@]} > 0 )); then
    printf '%s\n' '{"auths":{"ghcr.io":{}}}' > "$registry_config/config.json"
    printf '%s\n' "$registry_token" | docker login ghcr.io --username "$registry_user" --password-stdin
    unset registry_token
    for image in "${origin_images[@]}"; do
      docker pull --platform linux/amd64 "$image"
    done
  fi
fi
unset registry_token

# Prepare every digest before changing aliases or touching running containers.
for service in m1 m2 m3 d; do
  docker tag "${sources[0]}" "campus-resource-${service}:${sha}"
done
docker tag "${sources[1]}" "campus-resource-web:${sha}"
docker tag "${sources[2]}" "campus-resource-postgres:${sha}"
