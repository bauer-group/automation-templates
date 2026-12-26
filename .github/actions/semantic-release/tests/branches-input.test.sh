#!/usr/bin/env bash
#
# Behavioural test for the branches input in the Build Config step of ../action.yml.
#
# The input is documented as a JSON array or one branch, but was always written as
# ["<value>"], so an array gave ["["main","next"]"]: no valid JSON, and the step
# failed. Pins both forms, that a plain name is written exactly as before, and that
# a broken array is named as the cause.
#
# Runs the real step, extracted from action.yml at runtime.
#
# Usage: bash .github/actions/semantic-release/tests/branches-input.test.sh

set -uo pipefail

ACTION_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if ! command -v jq >/dev/null 2>&1; then echo "FATAL: jq is required to run this test"; exit 1; fi

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

awk '
  { sub(/\r$/, "") }
  $0 == "    - name: Build Config" { found = 1; next }
  found && !body && $0 == "      run: |" { body = 1; next }
  body && /^ {0,7}[^ ]/ { exit }
  body { sub(/^        /, ""); print }
' "$ACTION_DIR/action.yml" > "$WORK/step.sh"
if ! grep -q 'INPUT_BRANCHES' "$WORK/step.sh"; then
  echo "FATAL: could not extract the Build Config step from action.yml - update this test."
  exit 1
fi

# build <branches>: STATUS and .releaserc.json in $WORK/repo
build() {
  rm -rf "$WORK/repo"
  mkdir -p "$WORK/repo"
  (
    cd "$WORK/repo" || exit 99
    GITHUB_ACTION_PATH="$ACTION_DIR" DEFAULT_CHANGELOG_TITLE='' INPUT_FORCE_RELEASE=false INPUT_BRANCHES="$1" \
      bash --noprofile --norc -eo pipefail "$WORK/step.sh"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}
branches() { jq -c .branches "$WORK/repo/.releaserc.json" 2>/dev/null | tr -d '\r'; }

for name in main release/1.x feature-ä; do
  build "$name"
  check "one branch: $name" "$STATUS $(branches)" "0 [\"$name\"]"
done
build main
check "one branch: written as before" "$(sed -n '1,5p' "$WORK/repo/.releaserc.json" | tr -d '\r')" '{
  "branches": [
    "main"
  ],
  "plugins": ['

build '["main","next"]'
check "a JSON array" "$STATUS $(branches)" '0 ["main","next"]'
build '[
  "+([0-9])?(.{+([0-9]),x}).x",
  "main",
  {"name": "beta", "prerelease": true}
]'
check "an array with objects, over several lines" "$STATUS $(branches)" \
  '0 ["+([0-9])?(.{+([0-9]),x}).x","main",{"name":"beta","prerelease":true}]'
build '["main",'
check "a broken array fails" "$STATUS" 1
check "...and the error names the input" "$(grep -c '^::error::The branches input' "$WORK/log")" 1

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
