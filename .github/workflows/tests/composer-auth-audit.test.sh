#!/usr/bin/env bash
#
# Behavioural test for the Composer steps of ../php-build.yml and
# ../shopware5-build.yml.
#
# COMPOSER_AUTH_JSON: the templates passed it to `composer config --merge-auth`, an
# option Composer does not have, so every caller with the secret failed before the
# install. The steps that need it now hand it to Composer in COMPOSER_AUTH, which
# Composer merges over auth.json itself. Pinned: `composer install` gets the value,
# a runner's own COMPOSER_AUTH stays in place without the secret, no file is written
# and the value is not printed.
#
# The step bodies are extracted from the workflows at runtime and run against a
# stand-in for composer that records its arguments and COMPOSER_AUTH.
#
# Usage: bash .github/workflows/tests/composer-auth-audit.test.sh

set -uo pipefail

WORKFLOWS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

mkdir -p "$WORK/bin"
cat > "$WORK/bin/composer" <<'STUB'
#!/usr/bin/env bash
case "$*" in
  "--version") echo "Composer version 2.2.34 2026-12-09 16:27:32"; exit 0 ;;
  "audit --help") exit "${AUDIT_HELP_RC:-0}" ;;
esac
printf '%s|auth=%s|abandoned=%s\n' "$*" "${COMPOSER_AUTH-unset}" "${COMPOSER_AUDIT_ABANDONED-unset}" >> "$CALLS"
[ "$1" != audit ] || exit "${AUDIT_RC:-0}"
STUB
chmod +x "$WORK/bin/composer"

# extract_step <workflow> <step name>: the whole step, env: and run: included
extract_step() {
  awk -v name="      - name: $2" '
    { sub(/\r$/, "") }
    $0 == name { found = 1; print; next }
    found && /^      - / { exit }
    found { print }
  ' "$WORKFLOWS/$1"
}

# load_step <workflow> <step name>: STEP (the whole step) and $WORK/step.sh (its script)
load_step() {
  STEP=$(extract_step "$1" "$2")
  printf '%s\n' "$STEP" | awk 'body { sub(/^          /, ""); print } /^        run: \|$/ { body = 1 }' > "$WORK/step.sh"
  if [ ! -s "$WORK/step.sh" ]; then
    echo "FATAL: $1 has no step '$2' with a run: block - it was renamed; update this test."
    exit 1
  fi
}

# run_step [NAME=value ...]: STATUS, the output in $WORK/log, the calls in $WORK/calls
run_step() {
  rm -rf "$WORK/repo"
  mkdir -p "$WORK/repo"
  : > "$WORK/calls"
  : > "$WORK/output"
  echo '{}' > "$WORK/repo/composer.json"
  [ -n "${NO_LOCK:-}" ] || echo '{}' > "$WORK/repo/composer.lock"
  (
    cd "$WORK/repo" || exit 99
    env -u COMPOSER_AUTH "$@" PATH="$WORK/bin:$PATH" CALLS="$WORK/calls" GITHUB_OUTPUT="$WORK/output" \
      MATRIX_DEPENDENCY_VERSIONS=locked INPUT_COMPOSER_OPTIONS=--no-interaction \
      DETECTED_COMPOSER_JSON=./composer.json DETECTED_PLUGIN_ROOT=. \
      bash -e "$WORK/step.sh"
  ) > "$WORK/log" 2>&1
  STATUS=$?
}
calls() { cat "$WORK/calls"; }
auth()  { sed -n 's/.*|auth=\(.*\)|abandoned=.*/\1/p' "$WORK/calls"; }

SECRET='{"http-basic":{"repo.example.com":{"username":"token","password":"s3cr3t \"quoted\" $HOME"}}}'

# check_auth <workflow> <step name>: the loaded step hands the secret to Composer
check_auth() {
  local label="$1: $2"
  # shellcheck disable=SC2016 # literal workflow text
  check "$label: reads the secret from its env" \
    "$(printf '%s\n' "$STEP" | grep -cxF '          COMPOSER_AUTH_JSON: ${{ secrets.COMPOSER_AUTH_JSON }}')" 1
  run_step COMPOSER_AUTH_JSON="$SECRET"
  check "$label: succeeds with the secret" "$STATUS" 0
  check "$label: Composer gets the secret unchanged" "$(auth)" "$SECRET"
  check "$label: the secret is not printed" "$(grep -c 's3cr3t' "$WORK/log")" 0
  check "$label: no file is left behind" "$(cd "$WORK/repo" && ls -A | tr '\n' ' ')" "composer.json composer.lock "
  run_step COMPOSER_AUTH_JSON=
  check "$label: succeeds without the secret" "$STATUS" 0
  check "$label: no empty COMPOSER_AUTH without the secret" "$(auth)" unset
  run_step COMPOSER_AUTH_JSON= COMPOSER_AUTH='{"from":"runner"}'
  check "$label: the runner's own COMPOSER_AUTH stays" "$(auth)" '{"from":"runner"}'
}

echo "COMPOSER_AUTH_JSON"
for workflow in php-build.yml shopware5-build.yml; do
  check "$workflow: no --merge-auth, which Composer rejects" "$(grep -c -- '--merge-auth' "$WORKFLOWS/$workflow")" 0
done
load_step php-build.yml "📚 Install Dependencies"
check_auth php-build.yml install
load_step shopware5-build.yml "📚 Install Composer Dependencies"
check_auth shopware5-build.yml install

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
