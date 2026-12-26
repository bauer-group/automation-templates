#!/usr/bin/env bash
#
# Behavioural test for the inputs that carry a list of extra arguments, such as
# build-args of ../dotnet-build.yml or configure-args of the makefile-build action.
#
# They used to be pasted into the script, so the shell split them. Now they arrive
# as environment variables and each step splits its own. This pins, for every such
# input:
#
#   - an argument in quotes stays one argument;
#   - nothing in the value is expanded or run;
#   - an empty value adds no argument, and needs no Python on the runner;
#   - a value written over several lines works, with or without a backslash at the
#     end of the line;
#   - a quote that is not closed fails the step instead of losing arguments.
#
# make and the dotnet-nuget action take plain words: quotes never grouped there.
#
# macOS runners have bash 3.2, which knows neither mapfile -d nor $'...' inside a
# quoted ${VAR//...}; the steps avoid both.
#
# The step bodies are extracted from the templates at runtime and run with stand-ins
# for the tools they call. ${{ }} expressions left in them become "x", inputs not
# under test "v".
#
# Usage: bash .github/workflows/tests/argument-inputs.test.sh

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); }

# Every stand-in writes one line per call: its arguments, each in <>.
mkdir -p "$WORK/bin" "$WORK/no-python"
cat > "$WORK/bin/stand-in" <<'STUB'
#!/usr/bin/env bash
LINE="" ; for ARG in "$@"; do LINE="$LINE<$ARG>"; done
printf '%s\n' "$LINE" >> "$CALLS"
STUB
chmod +x "$WORK/bin/stand-in"
for tool in dotnet composer mypy pytest pip make cp ran idf.py cmake west imgtool; do
  cp "$WORK/bin/stand-in" "$WORK/bin/$tool"
done
printf '#!/bin/sh\necho "python3 called" >&2; exit 127\n' > "$WORK/no-python/python3"
chmod +x "$WORK/no-python/python3"

# extract_run <file> <step name>: the run: body of the first step with that name
extract_run() {
  awk -v name="- name: $2" '
    { line = $0; sub(/^ +/, "", line) }
    !found && line == name { found = 1; next }
    found && !indent && line == "run: |" { indent = index($0, "run:") + 1; next }
    found && !indent && line ~ /^- name: / { exit }
    indent {
      if (line == "") { print ""; next }
      if (substr($0, 1, indent) ~ /[^ ]/) exit
      print substr($0, indent + 1)
    }
  ' "$ROOT/$1" | sed -E 's/\$\{\{[^}]*\}\}/x/g'
}

# extract_id <file> <step id>: the same for the step with that id
extract_id() {
  awk -v id="id: $2" '
    { line = $0; sub(/^ +/, "", line) }
    !found && line == id { found = 1; next }
    found && !indent && line == "run: |" { indent = index($0, "run:") + 1; next }
    found && !indent && line ~ /^- name: / { exit }
    indent {
      if (line == "") { print ""; next }
      if (substr($0, 1, indent) ~ /[^ ]/) exit
      print substr($0, indent + 1)
    }
  ' "$ROOT/$1"
}

# run_step <PATH prefix> <input variable> <value>: STATUS and the calls in $CALLS
run_step() {
  rm -rf "$WORK/repo" "$WORK/calls"
  # directories that make a step reach its tool
  mkdir -p "$WORK/repo"/{tests,dist,coverage-html,nupkg,app,idf}
  : > "$WORK/repo/idf/export.sh"
  : > "$WORK/repo/sdkconfig.v"
  : > "$WORK/repo/app/v.conf"
  : > "$WORK/repo/nupkg/a.nupkg"
  cp "$WORK/bin/stand-in" "$WORK/repo/tool"
  : > "$WORK/calls"
  (
    cd "$WORK/repo" || exit 1
    for NAME in $(grep -oE '\b(INPUT|OUT|MATRIX|FIRMWARE)_[A-Z_]+' "$WORK/step.sh" | sort -u); do export "$NAME=v"; done
    export CALLS="$WORK/calls" PATH="$1$WORK/bin:$PATH" GITHUB_OUTPUT="$WORK/output" RUNNER_TEMP="$WORK" \
      RUNNER_OS=Linux INPUT_TYPE_CHECKER=mypy INPUT_TEST_FRAMEWORK=pytest INPUT_CONFIGURE_SCRIPT=./tool \
      INPUT_BUILD_COMMAND=./tool INPUT_APPLICATION_PATH=app APP="$WORK/repo/app" IDF_PATH="$WORK/repo/idf" \
      FIRMWARE_PROJECT_DIR="$WORK/repo" GITHUB_WORKSPACE="$WORK/repo" GITHUB_ENV="$WORK/env"
    export "$2=$3"
    bash -e "$WORK/step.sh"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}

called_with() { grep -qF -- "$1" "$WORK/calls"; }

# check_input <quoted|words> <file> <step name, or id:ID> <input variable>
check_input() {
  local kind="$1" label="${2#.github/}: $3 ($4)" var="$4"
  case "$3" in
    id:*) extract_id "$2" "${3#id:}" > "$WORK/step.sh" ;;
    *) extract_run "$2" "$3" > "$WORK/step.sh" ;;
  esac
  if [ ! -s "$WORK/step.sh" ] || ! grep -q "$var" "$WORK/step.sh"; then
    fail "$label: step not found or it no longer reads $var"
    return
  fi

  run_step "" "$var" $'--one \\\n--two'
  if [ "$STATUS" -eq 0 ] && called_with "<--one><--two>"; then pass "$label: joined lines"
  else fail "$label: joined lines (exit $STATUS): $(cat "$WORK/calls")"; fi

  run_step "" "$var" $'--one\n--two\n'
  if [ "$STATUS" -eq 0 ] && called_with "<--one><--two>"; then pass "$label: several lines"
  else fail "$label: several lines (exit $STATUS): $(cat "$WORK/calls")"; fi

  # shellcheck disable=SC2016 # must arrive as text
  run_step "" "$var" '--one=$HOME --two=$(ran) --three;ran'
  # shellcheck disable=SC2016
  if [ "$STATUS" -eq 0 ] && called_with '<--one=$HOME><--two=$(ran)><--three;ran>'; then pass "$label: nothing is run"
  else fail "$label: nothing is run (exit $STATUS): $(cat "$WORK/calls")"; fi

  run_step "$WORK/no-python:" "$var" ''
  if [ "$STATUS" -eq 0 ] && [ -s "$WORK/calls" ] && ! called_with "<>"; then pass "$label: empty"
  else fail "$label: empty (exit $STATUS): $(cat "$WORK/calls" "$WORK/log")"; fi

  [ "$kind" = quoted ] || return 0

  run_step "" "$var" "--one=\"two words\" 'three  four'"
  if [ "$STATUS" -eq 0 ] && called_with "<--one=two words><three  four>"; then pass "$label: quotes group"
  else fail "$label: quotes group (exit $STATUS): $(cat "$WORK/calls")"; fi

  run_step "" "$var" '--one "two'
  if [ "$STATUS" -ne 0 ] && ! called_with "<--one>"; then pass "$label: open quote fails"
  else fail "$label: open quote fails (exit $STATUS): $(cat "$WORK/calls")"; fi
}

W=.github/workflows A=.github/actions

check_input quoted $W/dotnet-build.yml "📚 Restore Dependencies" INPUT_RESTORE_ARGS
check_input quoted $W/dotnet-build.yml "🏗️ Build Project" INPUT_BUILD_ARGS
check_input quoted $W/dotnet-build.yml "🧪 Run Tests" INPUT_TEST_ARGS
check_input quoted $W/dotnet-build.yml "📦 Publish Application" INPUT_PUBLISH_ARGS
check_input quoted $W/dotnet-publish-binaries.yml "🏗️ Publish (\${{ matrix.platform.rid }})" INPUT_EXTRA_PUBLISH_ARGS
check_input quoted $W/dotnet-publish-binaries.yml "🏗️ Publish (\${{ matrix.platform.rid }})" INPUT_EXTRA_MSBUILD_PROPERTIES
check_input quoted $W/php-build.yml "📚 Install Dependencies" INPUT_COMPOSER_OPTIONS
check_input quoted $W/php-build.yml "📤 Prepare Artifacts" INPUT_ARTIFACT_PATH
check_input quoted $W/nodejs-build.yml "📤 Prepare Artifacts" INPUT_ARTIFACT_PATH
check_input quoted $W/python-build.yml "🔤 Run Type Checking" INPUT_TYPE_CHECK_ARGS
check_input quoted $W/python-build.yml "🧪 Run Tests" INPUT_TEST_ARGS
check_input quoted $A/containerized-embedded-build/action.yml "🔨 Run containerised build" INPUT_BUILD_ARGS
check_input words $A/dotnet-nuget/action.yml "Restore Dependencies" INPUT_EXTRA_MSBUILD_PROPERTIES
check_input words $A/dotnet-nuget/action.yml "Build Project" INPUT_EXTRA_MSBUILD_PROPERTIES
check_input words $A/dotnet-nuget/action.yml "Create NuGet Package" INPUT_EXTRA_MSBUILD_PROPERTIES
check_input words $A/makefile-build/action.yml "🎯 Run Configure" INPUT_CONFIGURE_ARGS
check_input words $A/makefile-build/action.yml "🔨 Build Project" INPUT_MAKE_TARGETS

# The firmware templates are written on separate branches. Until they are together, a
# missing one is skipped; the constant that ends this is in the contract test.
for TEMPLATE in esp32-build stm32-build zephyr-build; do
  if [ -f "$ROOT/$W/$TEMPLATE.yml" ]; then
    check_input quoted "$W/$TEMPLATE.yml" id:build INPUT_BUILD_ARGS
  elif grep -q '^REQUIRE_ALL_TEMPLATES = False$' "$ROOT/tools/tests/test_firmware_contract.py"; then
    echo "  SKIP $TEMPLATE.yml does not exist on this branch"
  else
    fail "$TEMPLATE.yml does not exist"
  fi
done

echo ""
if [ "$FAILED" -gt 0 ]; then echo "❌ $FAILED check(s) failed"; exit 1; fi
echo "✅ all checks passed"
