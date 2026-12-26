#!/usr/bin/env bash
#
# Behavioural test for the Setup Package Manager step of ../python-build.yml.
#
# Poetry came from `curl https://install.python-poetry.org | python3 -`: a script run
# unseen, with nothing to verify it. It is installed with pip now, into a virtual
# environment of its own. Pinned: nothing is piped from the network, a failed
# install fails the step, and only the poetry command reaches the PATH - with the
# bin directory of that environment on it, python and pip of the project's later
# steps would work on Poetry's packages.
#
# The step body is extracted from the workflow at runtime. The virtual environment is
# made by a stand-in for python, whose own python stands in for the install.
#
# Usage: bash .github/workflows/tests/python-build-poetry-install.test.sh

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
  $0 == "      - name: 🔧 Setup Package Manager" { found = 1; next }
  found && !body && $0 == "        run: |" { body = 1; next }
  body && /^ {0,9}[^ ]/ { exit }
  body { sub(/^          /, ""); print }
' "$WORKFLOW" > "$WORK/step.sh"
if [ ! -s "$WORK/step.sh" ]; then
  echo "FATAL: python-build.yml has no step 'Setup Package Manager' - it was renamed; update this test."
  exit 1
fi

mkdir -p "$WORK/bin"
cat > "$WORK/bin/python" <<'STUB'
#!/usr/bin/env bash
# python -m venv <dir>
[ "$1 $2" = "-m venv" ] || exit 2
mkdir -p "$3/$VENV_BIN"
cat > "$3/$VENV_BIN/python" <<'PY'
#!/usr/bin/env bash
echo "$*" >> "$CALLS"
[ -z "${INSTALL_RC:-}" ] || exit "$INSTALL_RC"
printf '#!/bin/sh\necho poetry\n' > "$(dirname "$0")/poetry$POETRY_SUFFIX"
chmod +x "$(dirname "$0")/poetry$POETRY_SUFFIX"
PY
cp "$3/$VENV_BIN/python" "$3/$VENV_BIN/pip"
chmod +x "$3/$VENV_BIN/python" "$3/$VENV_BIN/pip"
STUB
printf '#!/usr/bin/env bash\necho "curl $*" >> "$CALLS"\n' > "$WORK/bin/curl"
printf '#!/usr/bin/env bash\ncat >/dev/null\n' > "$WORK/bin/python3"
chmod +x "$WORK/bin"/*

# run_step <runner OS> <bin directory of a venv there> <suffix of commands> [NAME=value ...]
run_step() {
  local os="$1" bin="$2" suffix="$3"
  shift 3
  rm -rf "$WORK/temp"
  mkdir -p "$WORK/temp" "$WORK/home"
  : > "$WORK/calls"
  : > "$WORK/path"
  env PATH="$WORK/bin:$PATH" HOME="$WORK/home" CALLS="$WORK/calls" GITHUB_PATH="$WORK/path" RUNNER_TEMP="$WORK/temp" \
    RUNNER_OS="$os" VENV_BIN="$bin" POETRY_SUFFIX="$suffix" INPUT_PACKAGE_MANAGER=poetry "$@" \
    bash --noprofile --norc -eo pipefail "$WORK/step.sh" > "$WORK/log" 2>&1
  STATUS=$?
}
on_path() { ls -A "$(cat "$WORK/path")" 2>/dev/null | tr '\n' ' '; }

while read -r os bin suffix; do
  run_step "$os" "$bin" "$suffix"
  check "$os: installs poetry from the package index" "$STATUS $(cat "$WORK/calls")" "0 -m pip install --quiet poetry"
  check "$os: only the poetry command is put on the PATH" "$(on_path)" "poetry$suffix "
done <<'EOF'
Linux bin
macOS bin
Windows Scripts .exe
EOF
run_step Linux bin "" INSTALL_RC=1
check "a failed install fails the step" "$STATUS" 1

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
