#!/usr/bin/env bash
set -euo pipefail
set +x

: "${GITHUB_SHA:?GITHUB_SHA is required}"
: "${STAGING_SSH_HOST:?STAGING_SSH_HOST is required}"
: "${STAGING_SSH_USER:?STAGING_SSH_USER is required}"
if [[ ! "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected a full commit SHA" >&2
  exit 1
fi

case "${1:-}" in
  --build-on-dev)
    [[ "${DEPLOY_ENVIRONMENT:-staging}" == staging ]] || { echo "Host builds require staging" >&2; exit 1; }
    ;;
  '')
    : "${STAGING_REGISTRY_USER:?STAGING_REGISTRY_USER is required}"
    : "${STAGING_REGISTRY_TOKEN:?STAGING_REGISTRY_TOKEN is required}"
    : "${STAGING_API_IMAGE:?STAGING_API_IMAGE is required}"
    : "${STAGING_WEB_IMAGE:?STAGING_WEB_IMAGE is required}"
    : "${STAGING_POSTGRES_IMAGE:?STAGING_POSTGRES_IMAGE is required}"
    if [[ ! "$STAGING_REGISTRY_USER" =~ ^[A-Za-z0-9_-]+(\[bot\])?$ ]]; then
      echo "Invalid registry user" >&2
      exit 1
    fi
    for image in "$STAGING_API_IMAGE" "$STAGING_WEB_IMAGE" "$STAGING_POSTGRES_IMAGE"; do
      if [[ ! "$image" =~ ^ghcr\.io/[a-z0-9][a-z0-9._/-]*@sha256:[0-9a-f]{64}$ ]]; then
        echo "Expected immutable GHCR image references" >&2
        exit 1
      fi
    done
    ;;
  *) echo "Unknown deployment option: $1" >&2; exit 1 ;;
esac
if [[ ! "$STAGING_SSH_HOST" =~ ^[A-Za-z0-9][A-Za-z0-9.-]*$ ]] ||
   [[ ! "$STAGING_SSH_USER" =~ ^[A-Za-z_][A-Za-z0-9_.-]*$ ]]; then
  echo "Invalid staging SSH host or user" >&2
  exit 1
fi

ssh_port="${STAGING_SSH_PORT:-22}"
if [[ ! "$ssh_port" =~ ^[0-9]{1,5}$ ]] ||
   (( 10#$ssh_port < 1 || 10#$ssh_port > 65535 )); then
  echo "Invalid staging SSH port" >&2
  exit 1
fi

ssh_key_file="${HOME}/.ssh/staging_key"
known_hosts_file="${HOME}/.ssh/known_hosts"
if [[ ! -s "$ssh_key_file" || ! -s "$known_hosts_file" ]]; then
  echo "Staging SSH key and verified known_hosts are required" >&2
  exit 1
fi

if [[ "$(git rev-parse HEAD)" != "$GITHUB_SHA" ]]; then
  echo "Checked-out commit does not match the workflow commit" >&2
  exit 1
fi
DEPLOY_SHA="$GITHUB_SHA" docker compose --env-file .env.example \
  -f compose.staging.yaml config --quiet

ssh_options=(
  -p "$ssh_port"
  -i "$ssh_key_file"
  -o BatchMode=yes
  -o IdentitiesOnly=yes
  -o StrictHostKeyChecking=yes
  -o UserKnownHostsFile="$known_hosts_file"
  -o ConnectTimeout=15
  -o ServerAliveInterval=30
  -o ServerAliveCountMax=3
)
ssh_target="${STAGING_SSH_USER}@${STAGING_SSH_HOST}"

deployment_environment="${DEPLOY_ENVIRONMENT:-staging}"
case "$deployment_environment" in
  staging|production) ;;
  *) echo "Unknown deployment environment" >&2; exit 1 ;;
esac
# Expand HOME on the target as the deployment user.
remote_root="\$HOME/campus-resource-${deployment_environment}"
current_sha="$(ssh "${ssh_options[@]}" "$ssh_target" \
  "if [ -L \"$remote_root/current\" ]; then basename \"\$(readlink -f \"$remote_root/current\")\"; fi")"
if [[ "$current_sha" =~ ^[0-9a-f]{40}$ ]] &&
   git cat-file -e "${current_sha}^{commit}" 2>/dev/null &&
   git merge-base --is-ancestor "$GITHUB_SHA" "$current_sha"; then
  if ssh "${ssh_options[@]}" "$ssh_target" \
       "DEPLOY_ENVIRONMENT=$deployment_environment bash \"$remote_root/current/scripts/activate-staging.sh\" \"$current_sha\" --check"; then
    echo "$deployment_environment already runs $GITHUB_SHA or a healthy newer descendant; skipping"
    exit 0
  fi
  echo "Recorded $deployment_environment release is unhealthy; redeploying $GITHUB_SHA" >&2
fi

ssh "${ssh_options[@]}" "$ssh_target" 'docker info >/dev/null && docker compose version >/dev/null'

ssh "${ssh_options[@]}" "$ssh_target" \
  "mkdir -p \"$remote_root/releases/$GITHUB_SHA\""
git archive --format=tar HEAD | ssh "${ssh_options[@]}" "$ssh_target" \
  "tar -xf - -C \"$remote_root/releases/$GITHUB_SHA\""
if [[ "${1:-}" == --build-on-dev ]]; then
  ssh "${ssh_options[@]}" "$ssh_target" \
    "cd \"$remote_root/releases/$GITHUB_SHA\" && bash scripts/build-dev-images.sh \"$GITHUB_SHA\""
else
  printf 'API_IMAGE=%s\nWEB_IMAGE=%s\nPOSTGRES_IMAGE=%s\n' \
    "$STAGING_API_IMAGE" "$STAGING_WEB_IMAGE" "$STAGING_POSTGRES_IMAGE" |
    ssh "${ssh_options[@]}" "$ssh_target" \
      "cat > \"$remote_root/releases/$GITHUB_SHA/images.env\""
  printf '%s\n' "$STAGING_REGISTRY_TOKEN" |
    ssh "${ssh_options[@]}" "$ssh_target" \
      "bash \"$remote_root/releases/$GITHUB_SHA/scripts/pull-staging-images.sh\" \"$GITHUB_SHA\" \"$STAGING_REGISTRY_USER\" \"$STAGING_API_IMAGE\" \"$STAGING_WEB_IMAGE\" \"$STAGING_POSTGRES_IMAGE\""
fi
ssh "${ssh_options[@]}" "$ssh_target" \
  "DEPLOY_ENVIRONMENT=$deployment_environment bash \"$remote_root/releases/$GITHUB_SHA/scripts/activate-staging.sh\" \"$GITHUB_SHA\""
