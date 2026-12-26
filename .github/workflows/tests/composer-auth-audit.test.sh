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
# Security Check: it ran a binary of the archived local-php-security-checker,
# downloaded without a checksum (and in shopware5-build.yml looked for it in the
# wrong directory, so nothing was checked). It is `composer audit --locked` now.
# Pinned: findings follow fail-on-security-issues, abandoned packages are only
# listed, a missing composer.lock counts as "could not check" in php-build.yml and
# is skipped in shopware5-build.yml, and with a Composer older than 2.4, which has no
# audit, the step fails if fail-on-security-issues is true and warns otherwise; it
# never passes as clean.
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

echo "Security Check"
for workflow in php-build.yml shopware5-build.yml; do
  check "$workflow: no binary is downloaded" "$(grep -c 'local-php-security-checker' "$WORKFLOWS/$workflow")" 0
done
result()   { sed -n 's/^result=//p' "$WORK/output"; }
errors()   { grep -c '^::error title=Security check did not run::Composer version 2.2.34' "$WORK/log"; }
warnings() { grep -c '^::warning title=Security check did not run::Composer version 2.2.34' "$WORK/log"; }

# php-build.yml: load_audit <fail-on-security-issues>
load_audit() {
  load_step php-build.yml "🔒 Security Check"
  sed -i "s/\${{ inputs.fail-on-security-issues }}/$1/g" "$WORK/step.sh"
}
# The step's own env: value, so the setting cannot be dropped from the workflow only.
abandoned_env() { printf '%s\n' "$STEP" | sed -n 's/^          COMPOSER_AUDIT_ABANDONED: //p'; }

load_audit true
check_auth php-build.yml audit
run_step COMPOSER_AUTH_JSON= COMPOSER_AUDIT_ABANDONED="$(abandoned_env)"
check "php-build: a clean audit passes" "$STATUS|$(result)" "0|✅ No known vulnerabilities"
check "php-build: the lock file is audited, abandoned packages only reported" "$(calls)" "audit --locked|auth=unset|abandoned=report"
run_step COMPOSER_AUTH_JSON= AUDIT_RC=1
check "php-build: findings fail the build" "$STATUS|$(result)" "1|❌ Vulnerabilities found or audit failed"
run_step COMPOSER_AUTH_JSON= AUDIT_HELP_RC=1 AUDIT_RC=1
check "php-build: Composer without audit fails the gate" "$STATUS|$(errors)" "1|1"
check "php-build: ...and is not reported as clean" "$(result)" "⚠️ Not run (Composer older than 2.4)"
load_audit false
run_step COMPOSER_AUTH_JSON= AUDIT_RC=1
check "php-build: findings do not fail with fail-on-security-issues false" "$STATUS|$(result)" "0|❌ Vulnerabilities found or audit failed"
run_step COMPOSER_AUTH_JSON= AUDIT_HELP_RC=1 AUDIT_RC=1
check "php-build: Composer without audit only warns then" "$STATUS|$(warnings)|$(result)" "0|1|⚠️ Not run (Composer older than 2.4)"

load_step shopware5-build.yml "🔒 Security Check"
check_auth shopware5-build.yml audit
run_step COMPOSER_AUTH_JSON= COMPOSER_AUDIT_ABANDONED="$(abandoned_env)" AUDIT_RC=1
check "shopware5-build: findings are not blocking" "$STATUS|$(grep -c 'non-blocking' "$WORK/log")" "0|1"
check "shopware5-build: the lock file is audited, abandoned packages only reported" "$(calls)" "audit --locked|auth=unset|abandoned=report"
NO_LOCK=1 run_step COMPOSER_AUTH_JSON=
check "shopware5-build: skipped without a composer.lock" "$STATUS|$(calls)" "0|"
run_step COMPOSER_AUTH_JSON= AUDIT_HELP_RC=1
check "shopware5-build: Composer without audit warns" "$STATUS|$(warnings)|$(calls)" "0|1|"

echo
if [ "$FAILED" -gt 0 ]; then echo "$FAILED check(s) failed"; exit 1; fi
echo "all checks passed"
