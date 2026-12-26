#!/usr/bin/env bash
#
# Behavioural test for the Run Tests step of ../action.yml.
#
# The step kept its arguments in one string, --collect:"XPlat Code Coverage" and
# --filter "<expression>" included. Quotes in a string do not group words, so
# dotnet got `--collect:"XPlat`, `Code` and `Coverage"` and stopped with MSB1008:
# with collect-coverage, the default, no test ever ran. Pins that dotnet gets each
# argument as one word, and none that was not asked for.
#
# The step body is extracted from action.yml at runtime and run against a stand-in
# for dotnet that records its arguments.
#
# Usage: bash .github/actions/dotnet-nuget/tests/run-tests-arguments.test.sh

set -uo pipefail

ACTION="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/action.yml"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

awk '
  { sub(/\r$/, "") }
  $0 == "    - name: Run Tests" { found = 1; next }
  found && !body && $0 == "      run: |" { body = 1; next }
  body && /^ {0,7}[^ ]/ { exit }
  body { sub(/^        /, ""); print }
' "$ACTION" > "$WORK/step.sh"
# shellcheck disable=SC2016 # literal action text
if [ ! -s "$WORK/step.sh" ] || grep -qF '${{' "$WORK/step.sh"; then
  echo "FATAL: could not extract the Run Tests step, or it pastes an expression - update this test."
  exit 1
fi

mkdir -p "$WORK/bin" "$WORK/repo"
cat > "$WORK/bin/dotnet" <<'STUB'
#!/usr/bin/env bash
{ printf '<%s>' "$@"; echo; } >> "$CALLS"
STUB
chmod +x "$WORK/bin/dotnet"

# run_step <configuration> <filter> <collect-coverage>: STATUS and the call in $WORK/calls
run_step() {
  : > "$WORK/calls"
  : > "$WORK/output"
  (
    cd "$WORK/repo" || exit 99
    PATH="$WORK/bin:$PATH" CALLS="$WORK/calls" GITHUB_OUTPUT="$WORK/output" COVERAGE_THRESHOLD=0 \
      INPUT_PROJECT_PATH=All.sln INPUT_TEST_PROJECT_PATH="my tests/A.csproj" \
      INPUT_CONFIGURATION="$1" INPUT_TEST_FILTER="$2" INPUT_COLLECT_COVERAGE="$3" \
      bash --noprofile --norc -eo pipefail "$WORK/step.sh"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}
BASE="<test><my tests/A.csproj><--no-build><-c>"
COVERAGE="<--collect:XPlat Code Coverage><--results-directory><./TestResults>"

run_step Release "" true
check "the defaults: coverage is one argument" "$STATUS $(cat "$WORK/calls")" "0 $BASE<Release>$COVERAGE"
check "the defaults: tests are reported as passed" "$(grep -cxF 'passed=true' "$WORK/output")" 1
run_step Release "" false
check "no coverage, no filter: no further argument" "$STATUS $(cat "$WORK/calls")" "0 $BASE<Release>"
run_step Release "FullyQualifiedName~Unit" false
check "a filter arrives without added quotes" "$(cat "$WORK/calls")" "$BASE<Release><--filter><FullyQualifiedName~Unit>"
# shellcheck disable=SC2016 # must arrive as text
run_step "My Config" 'DisplayName=adds "two" $HOME *' true
# shellcheck disable=SC2016
check "spaces, quotes and patterns stay in one argument" "$(cat "$WORK/calls")" \
  "$BASE<My Config><--filter><DisplayName=adds \"two\" \$HOME *>$COVERAGE"

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
