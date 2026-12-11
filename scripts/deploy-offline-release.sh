#!/usr/bin/env bash
# Runner transport. Build and production credentials are supplied by separate jobs.
set -euo pipefail
set +x
action=${1:?Expected build, install, or rollback}
sha=${2:?Expected exact commit}
input=${3:?Expected version, bundle directory, or version tag}
[[ "$sha" =~ ^[0-9a-f]{40}$ && "$(git rev-parse HEAD)" == "$sha" ]] || { echo 'Checked out SHA mismatch' >&2; exit 1; }
case "$action" in
  build)
    [[ "$input" =~ ^(dev|v[0-9]+\.[0-9]+\.[0-9]+)$ && $# == 4 ]] || exit 1
    root_name=campus-resource-main-builds
    ;;
  install|rollback)
    [[ "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_SHA:-}" == "$sha" && "${DEPLOY_ENVIRONMENT:-}" == production ]] || exit 1
    root_name=campus-resource-production
    ;;
  *) exit 1 ;;
esac
host=${STAGING_SSH_HOST:?}
user=${STAGING_SSH_USER:?}
port=${STAGING_SSH_PORT:-22}
[[ "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ && "$user" =~ ^[a-zA-Z_][a-zA-Z0-9_.-]*$ &&
   "$port" =~ ^[0-9]{1,5}$ ]] && (( 10#$port > 0 && 10#$port < 65536 )) || exit 1
ssh_opts=(-T -p "$port" -i "$HOME/.ssh/staging_key" -o BatchMode=yes -o StrictHostKeyChecking=yes
          -o IdentitiesOnly=yes -o "UserKnownHostsFile=$HOME/.ssh/known_hosts" -o ConnectTimeout=15
          -o ServerAliveInterval=30 -o ServerAliveCountMax=3)
remote() { ssh "${ssh_opts[@]}" "$user@$host" "$@"; }

if [[ "$action" == rollback ]]; then
  [[ "$input" =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ && "${GITHUB_REPOSITORY:?}" =~ ^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$ ]] || exit 1
  target=$(git rev-parse --verify "refs/tags/$input^{commit}")
  [[ "$target" =~ ^[0-9a-f]{40}$ ]] && git merge-base --is-ancestor "$target" "$sha" || { echo 'Target tag must be on main' >&2; exit 1; }
elif [[ "$action" == install ]]; then
  python3 scripts/production-bundle.py verify "$sha" "$input"
  current=$(remote 'link="$HOME/campus-resource-production/current"; if test -L "$link"; then basename "$(readlink -f "$link")"; fi')
  if [[ "$current" =~ ^[0-9a-f]{40}$ && "$current" != "$sha" ]] &&
     git cat-file -e "$current^{commit}" 2>/dev/null && git merge-base --is-ancestor "$sha" "$current"; then
    remote "DEPLOY_ENVIRONMENT=production bash \"\$HOME/campus-resource-production/current/scripts/activate-staging.sh\" $current --check"
    echo "Production already runs healthy newer main commit $current"
    exit 0
  fi
fi
work=$(remote "set -eu; umask 077; mkdir -p \"\$HOME/$root_name\"; mktemp -d \"\$HOME/$root_name/incoming.XXXXXXXX\"")
[[ "$work" =~ ^/[A-Za-z0-9_./-]+/$root_name/incoming\.[a-zA-Z0-9]{8}$ ]] || { echo 'Invalid incoming directory' >&2; exit 1; }
trap 'remote "rm -rf -- \"$work\"" || true' EXIT

if [[ "$action" == rollback ]]; then
  git archive HEAD scripts/deploy-rollback-images.sh scripts/production-bundle.py scripts/activate-staging.sh |
    remote "tar -xf - -C '$work'"
  # Even legacy release Compose files must match the reviewed tag on main.
  git show "$target:compose.staging.yaml" | remote "cmp - '$work/../releases/$target/compose.staging.yaml'"
  remote "flock '$work/../.activation.lock' bash '$work/scripts/deploy-rollback-images.sh' '$target' '$input' '$GITHUB_REPOSITORY'"
  exit
fi
remote "mkdir -m 700 '$work/source'"
# Archive content comes only from the checked commit; the runner workspace and
# either host's private .env are never included.
if [[ "$action" == build ]]; then
  git archive --format=tar "$sha" | remote "tar -xf - -C '$work/source'"
else
  files=(compose.staging.yaml scripts/activate-staging.sh scripts/init-staging-env.sh
         scripts/production-bundle.py scripts/install-production-release.sh
         docker/provision-service-databases.py docker/api.Dockerfile docker/web.Dockerfile)
  git archive --format=tar "$sha" "${files[@]}" | remote "tar -xf - -C '$work/source'"
  # The allowlist contains fixed paths; verify their bytes against the runner's checked Git objects.
  for file in "${files[@]}"; do
    digest=$(git show "$sha:$file" | sha256sum | cut -d' ' -f1)
    printf '%s  %s\n' "$digest" "$file"
  done | remote "cat > '$work/source/deployment-files.sha256' && cd '$work/source' && sha256sum --check --strict --quiet deployment-files.sha256"
fi
if [[ "$action" == build ]]; then
  remote "set -eu; cd '$work/source'; mkdir -p '$work/../bundles'; bundle='$work/../bundles/$sha';
    if ! test -d \"\$bundle\"; then
      bash scripts/build-dev-images.sh '$sha' production '$input';
    fi;
    flock '$work/../bundles/$sha.lock' python3 scripts/production-bundle.py create '$sha' \"\$bundle\""
  mkdir -p "$4"
  for file in release.json images.tar.gz; do remote "cat '$work/../bundles/$sha/$file'" > "$4/$file"; done
  python3 scripts/production-bundle.py verify "$sha" "$4"
  exit
fi
for file in release.json images.tar.gz; do
  remote "umask 077; cat > '$work/source/$file'" < "$input/$file"
done
# Activation and immutable-record publication are one host-side critical section.
remote "flock '$work/../.activation.lock' bash '$work/source/scripts/install-production-release.sh' '$sha' '$work/source'"
