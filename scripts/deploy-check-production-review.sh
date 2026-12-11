#!/usr/bin/env bash
set -euo pipefail

: "${GITHUB_REPOSITORY:?Missing repository}" "${GITHUB_RUN_ID:?Missing workflow run ID}"
repo="repos/$GITHUB_REPOSITORY"
if ! gh api "$repo/environments/production" |
    jq -e 'any(.protection_rules[]?; .type == "required_reviewers" and (.reviewers | length) > 0)' >/dev/null; then
  echo "::error::Configure required reviewers on the production environment before deploying." >&2
  exit 1
fi
if ! gh api "$repo/actions/runs/$GITHUB_RUN_ID/approvals" |
    jq -e 'any(.[]; .state == "approved" and .user.type == "User" and any(.environments[]?; .name == "production"))' >/dev/null; then
  echo "::error::No human approval for the production environment was found on this workflow run." >&2
  exit 1
fi
