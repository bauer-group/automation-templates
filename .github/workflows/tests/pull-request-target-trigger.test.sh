#!/usr/bin/env bash
#
# Guard for every YAML file in the repository: workflows, composite actions,
# shipped examples and tool configuration.
#
# GitHub blocks pull_request_target by default in public repositories since
# 2026-12-02; a run on it ends as startup_failure without any job. The PR labeler
# and the issue automation both triggered on it and failed in every public
# repository until they were moved to pull_request. Consumers copy the examples,
# so a single example on pull_request_target spreads the failure again.
#
# Fails on any non-comment line that names pull_request_target - as a trigger key,
# a scalar or list trigger, or an event_name comparison - outside ALLOWED. Comments
# explaining the block stay possible. Move a hit to pull_request instead (forks get
# a read-only token there: skip them with
#   if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
# ), or allow-list the file below with the reason it must stay.
#
# Usage: bash .github/workflows/tests/pull-request-target-trigger.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

# Paths relative to the repository root, each with the reason it may keep
# pull_request_target. Empty on purpose.
ALLOWED=(
)

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

# hits <file>...: every non-comment line that names pull_request_target, as
# "<file>:<line>: <text>". A trailing comment is dropped first; a whole-line
# comment never counts. One awk for all files: the scan covers hundreds.
hits() {
  awk '
    /^[[:space:]]*#/ { next }
    { line = $0; sub(/[[:space:]]+#.*$/, "", line) }
    line ~ /pull_request_target/ { print FILENAME ":" FNR ": " $0 }
  ' "$@"
}

echo "detector"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
n=0
for positive in \
  'on:\n  pull_request_target:\n    types: [labeled]' \
  'on: pull_request_target' \
  'on: [push, pull_request_target]' \
  'triggers:\n  - "pull_request_target"' \
  'on:\n  "pull_request_target":  # trailing comment' \
  "    if: github.event_name == 'pull_request_target'"; do
  n=$((n + 1))
  printf '%b\n' "$positive" > "$WORK/positive-$n.yml"
  check "finds case $n" "$(hits "$WORK/positive-$n.yml" | grep -c .)" 1
done
printf '%s\n' '# pull_request_target is blocked since 2026-12-02' \
  '  # pull_request, not pull_request_target' \
  '  pull_request:  # replaces pull_request_target' > "$WORK/negative.yml"
check "ignores comments" "$(hits "$WORK/negative.yml" | grep -c .)" 0

echo "repository"
mapfile -t FILES < <(find "$ROOT" \( -name .git -o -name node_modules \) -prune -o \
  -type f \( -name '*.yml' -o -name '*.yaml' \) -print | sort)
# A scan that finds nothing reports clean; there are well over a hundred.
check "the scan reaches the workflows and examples" "$([ "${#FILES[@]}" -ge 100 ] && echo yes || echo "no (${#FILES[@]} files)")" yes

HITS=$(hits "${FILES[@]}")
for a in "${ALLOWED[@]}"; do
  check "$a is allow-listed and still needs it" \
    "$(grep -qF "$ROOT/$a:" <<< "$HITS" && echo yes || echo "no - remove it from ALLOWED")" yes
done
while IFS= read -r hit; do
  [ -n "$hit" ] || continue
  name="${hit#"$ROOT"/}"
  name="${name%%:*}"
  allowed=no
  for a in "${ALLOWED[@]}"; do [ "$a" = "$name" ] && allowed=yes; done
  [ "$allowed" = yes ] && continue
  check "$name does not use pull_request_target" "${hit#"$ROOT"/}" ""
done <<< "$HITS"
echo "  ok   ${#FILES[@]} YAML files scanned, ${#ALLOWED[@]} allow-listed"

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
