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

[[ ( "${1:-}" == --build-on-dev || "${1:-}" == --run-integration ) && "${DEPLOY_ENVIRONMENT:-staging}" == staging ]] || {
  echo "Use --build-on-dev or --run-integration for staging; production requires the offline release controller" >&2; exit 1;
}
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

deployment_environment=staging
remote_root='$HOME/campus-resource-staging'

verify_demo_login() {
  local compose
  compose="cd \"$remote_root/releases/$GITHUB_SHA\" && DEPLOY_SHA=$GITHUB_SHA docker compose -p campus-resource-staging --env-file \"$remote_root/.env\" -f compose.staging.yaml"
  ssh "${ssh_options[@]}" "$ssh_target" \
    "$compose exec -T d-api python - < scripts/verify-staging-test-accounts.py"
  if [[ -f scripts/verify-role-sandbox.py ]]; then
    # Use the deployed HTTP gateway and its public demo accounts; no tester credentials are needed.
    ssh "${ssh_options[@]}" "$ssh_target" \
      "$compose exec -T d-api python - http://web < scripts/verify-role-sandbox.py"
  fi
}

current_sha="$(ssh "${ssh_options[@]}" "$ssh_target" \
  "if [ -L \"$remote_root/current\" ]; then basename \"\$(readlink -f \"$remote_root/current\")\"; fi")"
if [[ "$1" == --run-integration ]]; then
  # A rerun may find a newer deployment. Never test a different revision or target the shared DB.
  [[ "$current_sha" == "$GITHUB_SHA" ]] || { echo "Staging revision changed before integration" >&2; exit 1; }
  ssh "${ssh_options[@]}" "$ssh_target" \
    "cd \"$remote_root/releases/$GITHUB_SHA\" && timeout --kill-after=150s 12m python3 tests/integration/run.py --release-sha $GITHUB_SHA"
  exit 0
fi

if [[ "$current_sha" =~ ^[0-9a-f]{40}$ ]] &&
   git cat-file -e "${current_sha}^{commit}" 2>/dev/null &&
   git merge-base --is-ancestor "$GITHUB_SHA" "$current_sha"; then
  if ssh "${ssh_options[@]}" "$ssh_target" \
       "DEPLOY_ENVIRONMENT=$deployment_environment bash \"$remote_root/current/scripts/activate-staging.sh\" \"$current_sha\" --check"; then
    if [[ "$current_sha" == "$GITHUB_SHA" ]]; then
      verify_demo_login
    elif [[ "$current_sha" != "$GITHUB_SHA" && -n "${GITHUB_OUTPUT:-}" ]]; then
      printf 'superseded=true\n' >> "$GITHUB_OUTPUT"
    fi
    echo "$deployment_environment already runs $GITHUB_SHA or a healthy newer descendant; skipping"
    exit 0
  fi
  if [[ "$current_sha" != "$GITHUB_SHA" ]]; then
    echo "A newer release could not be verified. Refusing to replace it with an older revision." >&2
    exit 1
  fi
  echo "Recorded $deployment_environment release is unhealthy; redeploying $GITHUB_SHA" >&2
fi

ssh "${ssh_options[@]}" "$ssh_target" 'docker info >/dev/null && docker compose version >/dev/null'

ssh "${ssh_options[@]}" "$ssh_target" \
  "mkdir -p \"$remote_root/releases/$GITHUB_SHA\""
git archive --format=tar HEAD | ssh "${ssh_options[@]}" "$ssh_target" \
  "tar -xf - -C \"$remote_root/releases/$GITHUB_SHA\""
ssh "${ssh_options[@]}" "$ssh_target" \
    "cd \"$remote_root/releases/$GITHUB_SHA\" && bash scripts/build-dev-images.sh \"$GITHUB_SHA\""
ssh "${ssh_options[@]}" "$ssh_target" \
  "DEPLOY_ENVIRONMENT=$deployment_environment bash \"$remote_root/releases/$GITHUB_SHA/scripts/activate-staging.sh\" \"$GITHUB_SHA\""
verify_demo_login
