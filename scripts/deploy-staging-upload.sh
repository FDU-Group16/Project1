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
  --rollback|'')
    : "${STAGING_REGISTRY_USER:?STAGING_REGISTRY_USER is required}"
    : "${STAGING_REGISTRY_TOKEN:?STAGING_REGISTRY_TOKEN is required}"
    if [[ ! "$STAGING_REGISTRY_USER" =~ ^[A-Za-z0-9_-]+(\[bot\])?$ ]]; then
      echo "Invalid registry user" >&2
      exit 1
    fi
    if [[ "${1:-}" == --rollback ]]; then
      if [[ "${DEPLOY_ENVIRONMENT:-}" != production || "${GITHUB_REF:-}" != refs/heads/main ||
            $# != 2 || ! "$2" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ||
            ! "${GITHUB_REPOSITORY:-}" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]]; then
        echo "Rollback requires main, production, a repository and a vX.Y.Z version tag" >&2
        exit 1
      fi
      target_sha="$(git rev-parse --verify "refs/tags/$2^{commit}")"
      if [[ ! "$target_sha" =~ ^[0-9a-f]{40}$ ]] || ! git merge-base --is-ancestor "$target_sha" "$GITHUB_SHA"; then
        echo "The version tag must point to a commit on main" >&2
        exit 1
      fi
    else
      for image in "${STAGING_API_IMAGE:?}" "${STAGING_WEB_IMAGE:?}" "${STAGING_POSTGRES_IMAGE:?}"; do
        if [[ ! "$image" =~ ^ghcr\.io/[a-z0-9][a-z0-9._/-]*@sha256:[0-9a-f]{64}$ ]]; then
          echo "Expected immutable GHCR image references" >&2
          exit 1
        fi
      done
    fi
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
if [[ "${1:-}" == --rollback ]]; then
  # The controller is archived from checked-out main. Only its Compose release and
  # immutable image record come from the historical deployment.
  controller="$remote_root/rollback-controllers/$GITHUB_SHA"
  ssh "${ssh_options[@]}" "$ssh_target" "umask 077 && mkdir -p \"$controller\""
  git archive --format=tar HEAD scripts/deploy-rollback-images.sh scripts/activate-staging.sh \
    scripts/pull-staging-images.sh docker/staging-postgres-image.txt |
    ssh "${ssh_options[@]}" "$ssh_target" "tar -xf - -C \"$controller\""
  printf '%s\n' "$STAGING_REGISTRY_TOKEN" |
    ssh "${ssh_options[@]}" "$ssh_target" \
      "bash \"$controller/scripts/deploy-rollback-images.sh\" \"$target_sha\" \"$2\" \"$STAGING_REGISTRY_USER\" \"$GITHUB_REPOSITORY\""
  exit
fi

verify_demo_login() {
  local compose
  compose="cd \"$remote_root/releases/$GITHUB_SHA\" && DEPLOY_SHA=$GITHUB_SHA docker compose -p campus-resource-staging --env-file \"$remote_root/.env\" -f compose.staging.yaml"
  ssh "${ssh_options[@]}" "$ssh_target" \
    "$compose exec -T d-api python - < scripts/verify-staging-test-accounts.py"
  if [[ -f tests/integration/run.py && -n "${D_DEMO_PASSWORD:-}" ]]; then
    # Compare once before any integration login attempts. Keep both passwords off argv and logs.
    local compare='import hmac, os, sys; sys.exit(0 if hmac.compare_digest(sys.stdin.buffer.read(), os.environ["D_DEMO_PASSWORD"].encode()) else "Staging integration password differs from the demo seed credential")'
    printf '%s' "$D_DEMO_PASSWORD" |
      ssh "${ssh_options[@]}" "$ssh_target" "$compose exec -T d-api python -c '$compare'"
  fi
}

current_sha="$(ssh "${ssh_options[@]}" "$ssh_target" \
  "if [ -L \"$remote_root/current\" ]; then basename \"\$(readlink -f \"$remote_root/current\")\"; fi")"
if [[ "$current_sha" =~ ^[0-9a-f]{40}$ ]] &&
   git cat-file -e "${current_sha}^{commit}" 2>/dev/null &&
   git merge-base --is-ancestor "$GITHUB_SHA" "$current_sha"; then
  if ssh "${ssh_options[@]}" "$ssh_target" \
       "DEPLOY_ENVIRONMENT=$deployment_environment bash \"$remote_root/current/scripts/activate-staging.sh\" \"$current_sha\" --check"; then
    if [[ "$deployment_environment" == production && "$current_sha" == "$GITHUB_SHA" ]]; then
      ssh "${ssh_options[@]}" "$ssh_target" \
        "test -s \"$remote_root/releases/$GITHUB_SHA/images.env\" && grep -Eq '^[^ ]+ $GITHUB_SHA$' \"$remote_root/deployments.log\" ||
         { echo 'The active production revision lacks a successful deployment record and immutable image manifest' >&2; exit 1; }"
    elif [[ "$deployment_environment" == staging && "$current_sha" == "$GITHUB_SHA" ]]; then
      verify_demo_login
    elif [[ "$current_sha" != "$GITHUB_SHA" && -n "${GITHUB_OUTPUT:-}" ]]; then
      printf 'superseded=true\n' >> "$GITHUB_OUTPUT"
    fi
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
  already_current=false
  if [[ "$current_sha" == "$GITHUB_SHA" ]]; then already_current=true; fi
  printf 'API_IMAGE=%s\nWEB_IMAGE=%s\nPOSTGRES_IMAGE=%s\n' \
    "$STAGING_API_IMAGE" "$STAGING_WEB_IMAGE" "$STAGING_POSTGRES_IMAGE" |
    ssh "${ssh_options[@]}" "$ssh_target" \
      "set -eu; cd \"$remote_root/releases/$GITHUB_SHA\"; umask 077; tmp=\$(mktemp .images.XXXXXXXX); trap 'rm -f \"\$tmp\"' EXIT; cat > \"\$tmp\";
       if test -f images.env; then
         cmp -s \"\$tmp\" images.env || { echo 'Image digests differ from the immutable record for this commit' >&2; exit 1; }
       elif $already_current || { test -f \"$remote_root/deployments.log\" && grep -Eq '^[^ ]+ $GITHUB_SHA$' \"$remote_root/deployments.log\"; }; then
         echo 'The recorded production image manifest is missing; restore it from the original publication' >&2; exit 1;
       else mv \"\$tmp\" images.env; fi"
  printf '%s\n' "$STAGING_REGISTRY_TOKEN" |
    ssh "${ssh_options[@]}" "$ssh_target" \
      "bash \"$remote_root/releases/$GITHUB_SHA/scripts/pull-staging-images.sh\" \"$GITHUB_SHA\" \"$STAGING_REGISTRY_USER\" \"$STAGING_API_IMAGE\" \"$STAGING_WEB_IMAGE\" \"$STAGING_POSTGRES_IMAGE\""
fi
ssh "${ssh_options[@]}" "$ssh_target" \
  "DEPLOY_ENVIRONMENT=$deployment_environment bash \"$remote_root/releases/$GITHUB_SHA/scripts/activate-staging.sh\" \"$GITHUB_SHA\""
if [[ "$deployment_environment" == staging && "${1:-}" == --build-on-dev ]]; then
  verify_demo_login
fi
