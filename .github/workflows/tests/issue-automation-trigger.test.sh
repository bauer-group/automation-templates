#!/usr/bin/env bash
#
# Regression test for ../issue-automation.yml, ../modules-issue-automation.yml and
# the shipped caller examples.
#
# GitHub blocks pull_request_target in public repositories since 2026-12-02. The
# issue automation triggered on it for labelled pull requests, so every label a
# pull request got (Dependabot labels each of its pull requests) ended as
# startup_failure with zero jobs. The trigger is now pull_request. Under
# pull_request a fork gets a read-only token, so the module job must skip forks
# instead of failing red, while issues, pull_request_target callers (still
# possible in private repositories) and other events keep running.
#
# pull_request checks out the merge ref by default. The module therefore reads its
# label configuration from the base commit, so a pull request cannot choose the
# actions applied to itself.
#
# Usage: bash .github/workflows/tests/issue-automation-trigger.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$SCRIPT_DIR/../../.."
MODULE="$ROOT/.github/workflows/modules-issue-automation.yml"
ENTRY="$ROOT/.github/workflows/issue-automation.yml"
EXAMPLES=("$ROOT/github/workflows/examples/documentation/issue-automation.yml"
          "$ROOT/github/workflows/examples/documentation/issue-automation-example.yml")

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
  check "$name triggers on labelled issues" "$(grep -A1 -xF '  issues:' "$f" | grep -cxF '    types: [labeled]')" 1
  check "$name triggers on labelled pull requests" "$(grep -A1 -xF '  pull_request:' "$f" | grep -cxF '    types: [labeled]')" 1
  check "$name does not use pull_request_target outside comments" \
    "$(grep -vE '^[[:space:]]*#' "$f" | grep -c 'pull_request_target')" 0
done

echo "module job guards"
JOB=$(awk '/^  process-issue:$/{f=1; next} f && /^    steps:$/{exit} f' "$MODULE")
check "fork pull requests are skipped, other events run" \
  "$(printf '%s\n' "$JOB" | grep -cxF "    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository")" 1
check "job has a timeout" "$(printf '%s\n' "$JOB" | grep -cE '^    timeout-minutes: [0-9]+$')" 1

echo "label configuration comes from the base"
CHECKOUT=$(awk '/^      - name: .*Checkout Repository$/{f=1; next} f && /^      - name: /{exit} f' "$MODULE")
check "the module checks out exactly once" "$(grep -c 'uses: actions/checkout@' "$MODULE")" 1
# shellcheck disable=SC2016 # literal workflow expression
check "pull request events check out the base commit" \
  "$(printf '%s\n' "$CHECKOUT" | grep -cxF '          ref: ${{ github.event.pull_request.base.sha }}')" 1
check "the checkout keeps no credentials" \
  "$(printf '%s\n' "$CHECKOUT" | grep -cxF '          persist-credentials: false')" 1

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
