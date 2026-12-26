#!/usr/bin/env bash
#
# Regression test for the configure and scan steps of ../action.yml, run with a real
# gitleaks binary.
#
# The action failed on every run: it passed --format, which gitleaks 8 does not have
# (exit 126, "unknown flag"). Behind that were more: the configuration it generates
# was rejected ("Failed to load config"), exit 1 was read as "secrets found" although
# gitleaks also uses it for that, a clean junit report counted as findings because it
# is not empty, and a working directory scan read the git history. Pinned:
#
#   - json, csv, junit and sarif report a finding, and a clean folder as clean, with
#     the right count and a report file in place;
#   - the generated configuration is valid, keeps the default rules, and exclude-paths
#     excludes whole path components (".git" must not take .github with it);
#   - config-path wins over a .gitleaks.toml in the repository;
#   - a scan that could not run fails and is not reported as a finding;
#   - scan-history decides whether the history or the files are scanned.
#
# The token is generated at runtime, so this file never contains a string shaped like
# a credential.
#
# Needs bash, git, jq, python3 with PyYAML and gitleaks on PATH (the Workflow
# Validation job installs the pinned version).
#
# Usage: bash .github/actions/gitleaks-scan/tests/scan.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for tool in gitleaks jq git; do
  command -v "$tool" > /dev/null 2>&1 || { echo "FATAL: $tool is not on PATH"; exit 1; }
done
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# --- The real step bodies -------------------------------------------------------
python3 -I - "$SCRIPT_DIR/../action.yml" "$WORK" <<'PYEOF' || exit 1
import sys, yaml
with open(sys.argv[1], encoding="utf-8") as fh:
    steps = yaml.safe_load(fh)["runs"]["steps"]
for key, name in (("configure", "Configure Gitleaks"), ("scan", "Run Gitleaks Scan")):
    found = [s for s in steps if name in s["name"]]
    if len(found) != 1 or "${{" in found[0]["run"]:
        sys.exit(f"FATAL: step '{name}' is missing or interpolates an expression into its script")
    with open(f"{sys.argv[2]}/{key}.sh", "w", encoding="utf-8", newline="\n") as out:
        out.write(found[0]["run"])
PYEOF

FAILED=0
pass() { echo "  ok   $1"; }
fail() { echo "  FAIL $1"; FAILED=$((FAILED + 1)); sed 's/^/         /' "$OUT.log"; }
check() { if [ "$2" = "$3" ]; then pass "$1"; else fail "$1 (expected '$3', got '$2')"; fi; }

FAKE_PAT="ghp_$(head -c 4000 /dev/urandom | LC_ALL=C tr -dc 'a-zA-Z0-9' | head -c 36)"

# new_repo: an empty folder in $DIR. secret <path>: puts the token there.
CASE=0
new_repo() {
  CASE=$((CASE + 1))
  DIR="$WORK/repo.$CASE" OUT="$WORK/out.$CASE"
  mkdir -p "$DIR/gitleaks-reports"
  echo "nothing to see" > "$DIR/readme.md"
}
secret() { mkdir -p "$(dirname "$DIR/$1")"; echo "token: $FAKE_PAT" > "$DIR/$1"; }

# run_steps <format> [scan-history] [config-path]: both steps, as the runner runs them.
# RESULT is "<exit code> <secrets-found> <secrets-count>".
run_steps() {
  : > "$OUT"
  : > "$OUT.log"
  RC=0
  for step in configure scan; do
    (cd "$DIR" && env INPUT_FORMAT="$1" INPUT_SCAN_HISTORY="${2:-false}" INPUT_CONFIG_PATH="${3:-}" \
      INPUT_EXCLUDE_PATHS=".git,node_modules, dist/" INPUT_BASELINE_PATH="" INPUT_VERBOSE=false \
      INPUT_REDACT_SECRETS=true GITHUB_OUTPUT="$OUT" \
      bash --noprofile --norc -eo pipefail "$WORK/$step.sh") >> "$OUT.log" 2>&1 || { RC=$?; break; }
  done
  RESULT="$RC $(sed -n 's/^secrets-found=//p' "$OUT") $(sed -n 's/^secrets-count=//p' "$OUT")"
}

echo "Testing with gitleaks $(gitleaks version)"

for format in json csv junit sarif; do
  echo "- $format"
  new_repo
  run_steps "$format"
  check "a folder without a secret is clean" "$RESULT" "0 false 0"
  new_repo
  secret a.md
  secret src/b.md
  run_steps "$format"
  check "two secrets are found and counted" "$RESULT" "0 true 2"
  if [ -s "$DIR/gitleaks-reports/gitleaks-report.$format" ] \
     && ! grep -rqF "$FAKE_PAT" "$DIR/gitleaks-reports" "$OUT.log"; then
    pass "the report is written and redacted"
  else
    fail "the report is written and redacted"
  fi
done

echo "- exclude-paths"
new_repo
secret node_modules/pkg/a.md
secret app/dist/a.md
run_steps json
check "excluded directories are skipped at any depth" "$RESULT" "0 false 0"
new_repo
secret .github/a.md
secret redistribute.md
run_steps json
check ".git does not exclude .github, dist not redistribute.md" "$RESULT" "0 true 2"

echo "- configuration"
new_repo
secret a.md
printf '[extend]\nuseDefault = true\n[allowlist]\npaths = ["a.md"]\n' > "$DIR/.gitleaks.toml"
run_steps json
check "a .gitleaks.toml of the repository is used" "$RESULT" "0 false 0"
printf '[extend]\nuseDefault = true\n' > "$DIR/custom.toml"
run_steps json false custom.toml
check "config-path wins over it" "$RESULT" "0 true 1"
new_repo
printf 'this is no configuration\n' > "$DIR/.gitleaks.toml"
run_steps json
check "a scan that could not start fails the step" "$RC" 1
if grep -q '^::error::Gitleaks exited with 1 .*did not complete' "$OUT.log" && ! grep -q 'found secrets' "$OUT.log"; then
  pass "and is not reported as a finding"
else
  fail "and is not reported as a finding"
fi

echo "- scan-history"
new_repo
secret a.md
git_in() { git -C "$DIR" -c user.name=test -c user.email=test@example.invalid -c commit.gpgsign=false "$@" > /dev/null 2>&1; }
git_in init
git_in add a.md
git_in commit -m one
git_in rm a.md
git_in commit -m two
run_steps json false
check "false: a secret that only the history holds is not reported" "$RESULT" "0 false 0"
run_steps json true
check "true: it is" "$RESULT" "0 true 1"

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
