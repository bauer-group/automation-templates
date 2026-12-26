#!/usr/bin/env bash
#
# Behavioural test for the steps of ../python-build.yml that read pyproject.toml.
#
# They used `python3 -c "try: import tomllib; except ..."`, which is a syntax error
# (a compound statement cannot be written on one line), with the error sent to
# /dev/null. So the version in pyproject.toml was never read, and the [dev] extra
# was never installed. Pinned:
#
#   - the version: [project], [tool.poetry], a dynamic one through a pip dry run,
#     and the fallback when there is none;
#   - Python without tomllib (3.10 and older) reads the file with pip's own tomli;
#   - the extra dev or development is installed, unless install-dev-requirements is
#     false, and a broken one warns instead of failing;
#   - requirements files are installed whether or not the project declares its
#     dependencies.
#
# The step bodies are extracted from the workflow at runtime. pip is a stand-in that
# records its calls; python3 is real and only `python3 -m pip` is answered here.
#
# Usage: bash .github/workflows/tests/python-build-pyproject.test.sh

set -uo pipefail

WORKFLOW="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/python-build.yml"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

command -v jq >/dev/null 2>&1 || { echo "FATAL: jq is required to run this test"; exit 1; }

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

# extract_run <step name>: the run: body, github.run_number as 7, the boolean as $DEV
extract_run() {
  awk -v name="      - name: $1" '
    { sub(/\r$/, "") }
    $0 == name { found = 1; next }
    found && !body && $0 == "        run: |" { body = 1; next }
    body && /^ {0,9}[^ ]/ { exit }
    body { sub(/^          /, ""); print }
  ' "$WORKFLOW" | sed -e 's/\${{ github.run_number }}/7/' -e 's/\${{ inputs.install-dev-requirements }}/$DEV/'
}
extract_run "🏷️ Determine Version" > "$WORK/version.sh"
extract_run "📚 Install Dependencies" > "$WORK/install.sh"
# shellcheck disable=SC2016 # literal workflow text
if [ ! -s "$WORK/version.sh" ] || [ ! -s "$WORK/install.sh" ] || grep -qF '${{' "$WORK/version.sh" "$WORK/install.sh"; then
  echo "FATAL: could not extract the steps, or they paste an unknown expression - update this test."
  exit 1
fi

# modules/ comes first on PYTHONPATH: a pip package that records its calls, answers
# the dry run and brings a tomli. old/ hides tomllib, as on Python 3.10.
mkdir -p "$WORK/bin" "$WORK/modules/pip/_vendor/tomli" "$WORK/old"
: > "$WORK/modules/pip/__init__.py"
: > "$WORK/modules/pip/_vendor/__init__.py"
cat > "$WORK/modules/pip/__main__.py" <<'PY'
import json, os, sys
with open(os.environ["CALLS"], "a", newline="\n") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
if "--dry-run" not in sys.argv:
    sys.exit(1 if os.environ.get("BROKEN_EXTRA") and any("[" in a for a in sys.argv) else 0)
if os.environ.get("BACKEND_VERSION"):
    print(json.dumps({"install": [{"metadata": {"version": os.environ["BACKEND_VERSION"]}}]}))
else:
    sys.exit("error: the build backend failed")
PY
# Stands in for tomli with the real parser, whether or not the import of it is blocked.
cat > "$WORK/modules/pip/_vendor/tomli/__init__.py" <<'PY'
import sys
_blocked = sys.modules.pop("tomllib", None)
_path = [p for p in sys.path if p.endswith("old")]
for p in _path:
    sys.path.remove(p)
from tomllib import load
sys.path[:0] = _path
PY
echo 'raise ModuleNotFoundError("No module named tomllib")' > "$WORK/old/tomllib.py"
printf '#!/usr/bin/env bash\nexec python3 -m pip "$@"\n' > "$WORK/bin/pip"
chmod +x "$WORK/bin/pip"
native() { if command -v cygpath >/dev/null 2>&1; then cygpath -w "$1"; else printf '%s' "$1"; fi; }
SEP=:
if command -v cygpath >/dev/null 2>&1; then SEP=';'; fi

# project <pyproject.toml, or - for none>
project() {
  rm -rf "$WORK/repo"
  mkdir -p "$WORK/repo"
  [ "$1" = - ] || printf '%s\n' "$1" > "$WORK/repo/pyproject.toml"
}
# run_step <version|install> [NAME=value ...]: STATUS, $WORK/log, $WORK/calls, $WORK/output
run_step() {
  local script="$WORK/$1.sh"
  shift
  : > "$WORK/calls"
  : > "$WORK/output"
  (
    cd "$WORK/repo" || exit 99
    env PATH="$WORK/bin:$PATH" PYTHONPATH="$(native "$WORK/modules")" CALLS="$(native "$WORK/calls")" \
      GITHUB_OUTPUT="$WORK/output" DEV=true INPUT_INSTALL_COMMAND='' INPUT_PACKAGE_MANAGER=pip \
      INPUT_REQUIREMENTS_FILES='["requirements.txt"]' "$@" \
      bash --noprofile --norc -eo pipefail "$script"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}
version() { sed -n 's/^version=//p' "$WORK/output"; }
calls()   { tr -d '\r' < "$WORK/calls" | tr '\n' ';'; }
OLD_PYTHON="PYTHONPATH=$(native "$WORK/old")$SEP$(native "$WORK/modules")"

echo "Determine Version"
project $'[project]\nname = "a"\nversion = "1.2.3"'
run_step version
check "the version of [project]" "$STATUS $(version)" "0 1.2.3"
check "...without asking pip" "$(calls)" ""
run_step version "$OLD_PYTHON"
check "...also without tomllib" "$STATUS $(version)" "0 1.2.3"
project $'[tool.poetry]\nname = "a"\nversion = "4.0.1"'
run_step version
check "the version of [tool.poetry]" "$STATUS $(version)" "0 4.0.1"
project $'[project]\nname = "a"\ndynamic = ["version"]'
run_step version BACKEND_VERSION=2.5.0
check "a dynamic version comes from the build backend" "$STATUS $(version)" "0 2.5.0"
check "...by a dry run" "$(calls)" "install --quiet --dry-run --no-deps --ignore-installed --report - .;"
run_step version
check "a build backend that fails falls back" "$STATUS $(version)" "0 0.1.0-dev.7"
check "...with a warning" "$(grep -c '^::warning::' "$WORK/log")" 1
project -
echo 'from setuptools import setup; setup(name="a")' > "$WORK/repo/setup.py"
run_step version BACKEND_VERSION=0.9
check "a setup.py without pyproject.toml" "$STATUS $(version)" "0 0.9"
project '[tool.ruff]'
run_step version
check "a pyproject.toml without a project falls back quietly" "$STATUS $(version) $(grep -c '^::warning' "$WORK/log")" "0 0.1.0-dev.7 0"
project -
run_step version
check "no Python metadata at all falls back quietly" "$STATUS $(version) $(grep -c '^::warning' "$WORK/log")" "0 0.1.0-dev.7 0"

echo "Install Dependencies"
ALL=$'[project]\nname = "a"\nversion = "1"\ndependencies = ["six"]\n[project.optional-dependencies]\n'
project "$ALL"'dev = ["pytest"]'
echo six > "$WORK/repo/requirements.txt"
run_step install
check "the project, its requirements file and [dev]" "$STATUS $(calls)" "0 install -r requirements.txt;install -e .;install -e .[dev];"
check "the declared dependencies are recognised" "$(grep -c 'Installing dependencies from pyproject.toml' "$WORK/log")" 1
run_step install "$OLD_PYTHON"
check "...also without tomllib" "$STATUS $(calls)" "0 install -r requirements.txt;install -e .;install -e .[dev];"
run_step install DEV=false
check "no extra with install-dev-requirements false" "$STATUS $(calls)" "0 install -r requirements.txt;install -e .;"
run_step install BROKEN_EXTRA=1
check "an extra that cannot be installed warns" "$STATUS $(grep -c '^::warning::The \[dev\]' "$WORK/log")" "0 1"
project "$ALL"'development = ["pytest"]'
run_step install
check "[development] when there is no [dev]" "$STATUS $(calls)" "0 install -e .;install -e .[development];"
project "$ALL"'docs = ["sphinx"]'
run_step install
check "other extras are not installed" "$STATUS $(calls)" "0 install -e .;"
project $'[project]\nname = "a"\nversion = "1"'
echo six > "$WORK/repo/requirements.txt"
run_step install
check "no declared dependencies: the requirements file" "$STATUS $(calls)" "0 install -r requirements.txt;install -e .;"
check "...and the log says so" "$(grep -c 'No dependencies found in pyproject.toml' "$WORK/log")" 1

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
