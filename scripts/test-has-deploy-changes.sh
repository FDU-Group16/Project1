#!/usr/bin/env bash
# Exercise the same Git two-tree comparison used on a release branch push.
set -euo pipefail

checker="$(cd "$(dirname "$0")" && pwd)/has-deploy-changes.sh"
repo=$(mktemp -d)
trap 'rm -rf -- "$repo"' EXIT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
git init -q "$repo"
cd "$repo"
git config user.name Test
git config user.email test@example.invalid
commit() {
  git add -A
  git commit -qm fixture
  git rev-parse HEAD
}
expect() {
  local actual
  actual=$(bash "$checker" "$1" "$2")
  [[ $actual == "$3" ]] || { echo "Expected $3 for $1..$2, got $actual" >&2; exit 1; }
}

zeros=0000000000000000000000000000000000000000
mkdir -p docs module/docs module
touch README.md docs/setup.sh module/docs/data.txt module/note.md report.pdf slides.pptx report.docx
touch $'module/docs/line\nbreak'
docs=$(commit)
expect "$zeros" "$docs" false

touch module/report.pdf
nested=$(commit)
expect "$docs" "$nested" true
expect "$nested" "$nested" false

unusual=$'module/source file\nname'
touch "$unusual" docs/extra.md
mixed=$(commit)
expect "$nested" "$mixed" true
expect "$zeros" "$mixed" true
git mv "$unusual" docs/moved.txt
moved=$(commit)
expect "$mixed" "$moved" true

git rm -q module/report.pdf
deleted=$(commit)
expect "$moved" "$deleted" true
touch docs/guide.md
docs_only=$(commit)
(cd module && expect "$deleted" "$docs_only" false)
(cd module && expect "$docs" "$nested" true)
if bash "$checker" "$zeros" "$zeros" >/dev/null 2>&1; then
  echo "Invalid comparison was accepted" >&2
  exit 1
fi
echo "Deploy change filtering passed."
