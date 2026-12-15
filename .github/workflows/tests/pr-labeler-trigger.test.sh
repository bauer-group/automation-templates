#!/usr/bin/env bash
#
# Regression test for ../pr-labeler.yml, ../modules-pr-labeler.yml and the shipped
# caller examples.
#
# GitHub blocks pull_request_target in public repositories since 2026-12-02. The
# labeler triggered on it, so every caller in a public repository ended as
# startup_failure with zero jobs and no pull request was labelled. The trigger is
# now pull_request. Under pull_request a fork gets a read-only token, so the module
# job must skip forks instead of failing red, while pull_request_target and
# workflow_dispatch callers (still possible during the migration) keep running.
#
# Usage: bash .github/workflows/tests/pr-labeler-trigger.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$SCRIPT_DIR/../../.."
MODULE="$ROOT/.github/workflows/modules-pr-labeler.yml"
ENTRY="$ROOT/.github/workflows/pr-labeler.yml"
EXAMPLES=("$ROOT/github/workflows/examples/documentation/pr-labeler.yml"
          "$ROOT/github/workflows/examples/documentation/pr-labeler-example.yml")

for f in "$MODULE" "$ENTRY" "${EXAMPLES[@]}"; do
  if [ ! -f "$f" ]; then
    echo "FATAL: $f not found"
    exit 1
  fi
done

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

echo "triggers"
for f in "$ENTRY" "${EXAMPLES[@]}"; do
  name="${f#"$ROOT"/}"
  check "$name triggers on pull_request" "$(grep -cE '^  pull_request:$' "$f")" 1
  check "$name has no pull_request_target trigger" "$(grep -cE '^  pull_request_target:' "$f")" 0
done

echo "module job guards"
JOB=$(awk '/^  labeler:$/{f=1; next} f && /^    steps:$/{exit} f' "$MODULE")
check "fork pull requests are skipped, other events run" \
  "$(printf '%s\n' "$JOB" | grep -cF "if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository")" 1
check "job has a timeout" "$(printf '%s\n' "$JOB" | grep -cE '^    timeout-minutes: [0-9]+$')" 1

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
