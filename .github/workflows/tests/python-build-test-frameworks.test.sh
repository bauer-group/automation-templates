#!/usr/bin/env bash
#
# Behavioural test for the Run Tests step of ../python-build.yml.
#
#   - unittest wrote its report to the literal path $TEST_RESULTS_DIR/..., so every
#     run failed with FileNotFoundError, and installed xmlrunner, a different package
#     than the unittest-xml-reporting the code was written for;
#   - nose2 is documented but had no branch, like any misspelled framework: no test
#     ran and the step was green;
#   - nose2, and unittest before Python 3.12, exit 0 when they find no test, which was
#     green as well;
#   - pytest runs once more without coverage when the run with coverage fails, so a
#     build below coverage-threshold passed although coverage-fail-under was true.
#
# The step body is extracted from the workflow at runtime and run against stand-ins
# for pip, python and pytest that record their arguments.
#
# Usage: bash .github/workflows/tests/python-build-test-frameworks.test.sh

set -uo pipefail

WORKFLOW="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/python-build.yml"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

awk '
  { sub(/\r$/, "") }
  $0 == "      - name: 🧪 Run Tests" { found = 1; next }
  found && !body && $0 == "        run: |" { body = 1; next }
  body && /^ {0,9}[^ ]/ { exit }
  body { sub(/^          /, ""); print }
' "$WORKFLOW" | sed -e 's/\${{ runner.temp }}/$RUNNER_TEMP/' -e 's/\${{ github.run_id }}/1/' \
  -e 's/\${{ inputs.collect-coverage }}/$COVERAGE/' -e 's/\${{ inputs.coverage-fail-under }}/$FAIL_UNDER/' \
  -e 's/\${{ inputs.coverage-threshold }}/80/' > "$WORK/step.sh"
# shellcheck disable=SC2016 # literal workflow text
if [ ! -s "$WORK/step.sh" ] || grep -qF '${{' "$WORK/step.sh"; then
  echo "FATAL: could not extract the Run Tests step, or it pastes an unknown expression - update this test."
  exit 1
fi

mkdir -p "$WORK/bin"
for tool in pip python python3 pytest; do
  cat > "$WORK/bin/$tool" <<'STUB'
#!/usr/bin/env bash
{ printf '%s' "$(basename "$0")"; printf '<%s>' "$@"; echo; } >> "$CALLS"
# The report of nose2 and unittest, with one test unless NO_TESTS is set
while [ "$(basename "$0")" = python ] && [ "$#" -gt 0 ]; do
  case "$1" in
    --output-file | --junit-xml-path) echo "<testsuite>${NO_TESTS:-<testcase/>}</testsuite>" > "$2" ;;
  esac
  shift
done
case "$(basename "$0") $*" in
  "python "*) exit "${TEST_RC:-0}" ;;
  "pytest "*--cov=*) exit "${COVERAGE_RC:-0}" ;;
  "pytest "*) exit "${TEST_RC:-0}" ;;
esac
STUB
  chmod +x "$WORK/bin/$tool"
done

# run_step <framework> [NAME=value ...]: STATUS, $WORK/calls, $WORK/output, $WORK/log
run_step() {
  local framework="$1"
  shift
  rm -rf "$WORK/repo" "$WORK/temp"
  mkdir -p "$WORK/repo/unit tests" "$WORK/temp"
  : > "$WORK/calls"
  : > "$WORK/output"
  (
    cd "$WORK/repo" || exit 99
    env PATH="$WORK/bin:$PATH" CALLS="$WORK/calls" GITHUB_OUTPUT="$WORK/output" RUNNER_TEMP="$WORK/temp" \
      CUSTOM_TEST_CMD='' INPUT_TEST_FRAMEWORK="$framework" INPUT_TEST_PATH="unit tests" INPUT_PACKAGE_SOURCE_PATH='' \
      INPUT_COVERAGE_FORMAT=xml INPUT_TEST_ARGS='' COVERAGE=true FAIL_UNDER=false "$@" \
      bash --noprofile --norc -eo pipefail "$WORK/step.sh"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}
success() { grep -cxF 'results=success' "$WORK/output"; }
calls()   { sed "s|$WORK|WORK|g" "$WORK/calls"; }
# no_tests <framework>: it exits 0 without having found a test
no_tests() {
  run_step "$1" NO_TESTS=' '
  check "no test found fails the step" "$STATUS $(success)" "1 0"
  check "...and says so" "$(grep -c "^::error::$1 found no test in 'unit tests'" "$WORK/log")" 1
}

echo "unittest"
run_step unittest INPUT_TEST_ARGS='-t . -k "one two"'
check "succeeds" "$STATUS $(success)" "0 1"
check "installs the right package, reports into the results directory, passes test-args" "$(calls)" \
  "pip<install><unittest-xml-reporting>
python<-m><xmlrunner><discover><-s><unit tests><-p><test*.py><--output-file><WORK/temp/test-results/unittest-report.xml><-t><.><-k><one two>"
run_step unittest TEST_RC=1
check "failing tests fail the step" "$STATUS $(success)" "1 0"
no_tests unittest

echo "nose2"
run_step nose2
check "succeeds" "$STATUS $(success)" "0 1"
check "runs the tests and reports into the results directory" "$(calls)" \
  "pip<install><nose2>
python<-m><nose2><-s><unit tests><--plugin><nose2.plugins.junitxml><--junit-xml><--junit-xml-path><WORK/temp/test-results/nose2-report.xml>"
run_step nose2 TEST_RC=1
check "failing tests fail the step" "$STATUS $(success)" "1 0"
no_tests nose2

echo "other values"
run_step pytset
check "an unknown framework fails" "$STATUS $(success)" "1 0"
check "...and is named" "$(grep -c "^::error::Unknown test-framework 'pytset'" "$WORK/log")" 1
run_step pytset CUSTOM_TEST_CMD='pytest mine' INPUT_TEST_ARGS="it's unused"
check "a custom command runs whatever test-framework and test-args say" "$STATUS $(calls)" "0 pytest<mine>"

echo "pytest"
run_step pytest
check "succeeds" "$STATUS $(success)" "0 1"
check "reports into the results directory" "$(calls | grep -c '^pytest<unit tests><--junitxml=WORK/temp/test-results/pytest-report.xml>')" 1
run_step pytest COVERAGE_RC=1 TEST_RC=1
check "failing tests fail the step" "$STATUS $(success)" "1 0"
run_step pytest COVERAGE_RC=1
check "without coverage-fail-under a coverage problem does not fail the step" "$STATUS $(success)" "0 1"
run_step pytest COVERAGE_RC=1 FAIL_UNDER=true
check "with coverage-fail-under it does" "$STATUS $(success)" "1 0"
check "...and the threshold is named" "$(grep -c '^::error::.*threshold of 80%' "$WORK/log")" 1
run_step pytest FAIL_UNDER=true
check "enough coverage passes" "$STATUS $(success)" "0 1"

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
