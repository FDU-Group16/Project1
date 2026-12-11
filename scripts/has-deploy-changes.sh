#!/usr/bin/env bash
# Print whether this push changed any path that participates in deployment.
set -euo pipefail

if [[ $# != 2 || ! $1 =~ ^[0-9a-f]{40}$ || ! $2 =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: has-deploy-changes.sh BEFORE_SHA AFTER_SHA" >&2
  exit 2
fi

before=$1
after=$2
if [[ $before =~ ^0{40}$ ]]; then
  before=$(git hash-object -t tree /dev/null)
fi

# Disable rename detection so moving code into docs still counts as deleting code.
if git diff --quiet --no-ext-diff --no-renames "$before" "$after" -- ':/' \
    ':(top,exclude,glob)**/*.md' ':(top,exclude,glob)**/docs/**' \
    ':(top,exclude,glob)*.pdf' ':(top,exclude,glob)*.docx' ':(top,exclude,glob)*.pptx'; then
  echo false
else
  status=$?
  [[ $status == 1 ]] || exit "$status"
  echo true
fi
