#!/usr/bin/env bash
#
# Behavioural test for two steps of ../action.yml: which reviews count, and what the
# merge request asks GitHub for.
#
#   - the merge names the commit that was checked, so GitHub refuses a newer one;
#   - only an approval of that commit counts;
#   - the last decision of a reviewer counts, a later comment does not replace it;
#   - all pages of reviews are read, and an error answer stops the step.
#
# The step bodies are extracted from the action at runtime and run with a stand-in
# for curl.
#
# Usage: bash .github/actions/auto-merge/tests/checked-commit.test.sh

set -uo pipefail

ACTION="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/action.yml"
WORK="$(mktemp -d)"
export WORK
trap 'rm -rf "$WORK"' EXIT

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); }

# extract_run <step id>: the run: body of that step
extract_run() {
  awk -v id="      id: $1" '
    $0 == id { found = 1; next }
    found && !body && $0 == "      run: |" { body = 1; next }
    body && /^ {0,7}[^ ]/ { exit }
    body { print substr($0, 9) }
  ' "$ACTION" | sed -E 's/\$\{\{[^}]*\}\}/x/g'
}

mkdir -p "$WORK/bin"
cat > "$WORK/bin/curl" <<'STUB'
#!/usr/bin/env bash
URL="${!#}"
while [ $# -gt 0 ]; do [ "$1" != "-d" ] || printf '%s' "$2" > "$WORK/request"; shift; done
case "$URL" in
  */merge) echo '{"sha":"merged"}' ;;
  *page=2) cat "$WORK/page2" ;;
  *) cat "$WORK/page1" ;;
esac
STUB
chmod +x "$WORK/bin/curl"

# run_step <step id>: runs it like the runner does; STATUS and the outputs in $WORK/out
run_step() {
  extract_run "$1" > "$WORK/step.sh"
  [ -s "$WORK/step.sh" ] || { fail "step $1 not found in action.yml"; return; }
  : > "$WORK/out"
  PATH="$WORK/bin:$PATH" GITHUB_OUTPUT="$WORK/out" GITHUB_TOKEN=x \
    STEP_PR_INFO_PR_NUMBER=1 STEP_PR_INFO_PR_HEAD_SHA=new STEP_PR_INFO_PR_TITLE='say "hi" \ now' \
    INPUT_MERGE_METHOD=squash INPUT_REQUIRED_REVIEWS=1 \
    bash --noprofile --norc -eo pipefail "$WORK/step.sh" > "$WORK/log" 2>&1
  STATUS=$?
}

review() { printf '{"user":{"login":"%s"},"state":"%s","commit_id":"%s"}' "$1" "$2" "$3"; }

# reviews <expected true|false> <description> <page 1> [page 2]
reviews() {
  printf '%s' "$3" > "$WORK/page1"
  printf '%s' "${4:-[]}" > "$WORK/page2"
  run_step check-reviews
  if [ "$STATUS" -eq 0 ] && grep -qx "reviews-satisfied=$1" "$WORK/out"; then pass "$2"; else
    fail "$2"; cat "$WORK/log"; fi
}

echo "auto-merge: reviews"
reviews true  "an approval of the checked commit counts" "[$(review a APPROVED new)]"
reviews false "an approval of an older commit does not count" "[$(review a APPROVED old)]"
reviews false "changes requested after an approval withdraw it" \
  "[$(review a APPROVED new),$(review a CHANGES_REQUESTED new)]"
reviews true  "an approval after changes requested counts" \
  "[$(review a CHANGES_REQUESTED old),$(review b COMMENTED new),$(review a APPROVED new)]"
reviews true  "a comment after an approval does not withdraw it" \
  "[$(review a APPROVED new),$(review a COMMENTED new)]"
reviews false "a dismissed approval does not count" "[$(review a DISMISSED new)]"
reviews false "no reviews" "[]"
FULL="$(review a APPROVED new)$(for _ in $(seq 99); do printf ','; review b COMMENTED new; done)"
reviews false "a withdrawal on the second page is seen" "[$FULL]" "[$(review a CHANGES_REQUESTED new)]"

echo '{"message":"Bad credentials"}' > "$WORK/page1"
run_step check-reviews
if [ "$STATUS" -ne 0 ] && ! grep -q "=true" "$WORK/out"; then pass "an error answer stops the step"; else
  fail "an error answer stops the step"; cat "$WORK/log"; fi

echo "auto-merge: merge request"
run_step merge-pr
if [ "$(jq -r .sha "$WORK/request" 2>/dev/null | tr -d '\r')" = new ]; then pass "it names the checked commit"; else
  fail "it names the checked commit"; cat "$WORK/log"; fi
if [ "$(jq -r .commit_title "$WORK/request" 2>/dev/null | tr -d '\r')" = 'say "hi" \ now' ]; then pass "the title arrives unchanged"; else
  fail "the title arrives unchanged"; cat "$WORK/log"; fi

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
