#!/usr/bin/env bash
#
# Behavioural test for the commitlint config resolution of
# ../modules-pr-validation.yml.
#
# wagoid/commitlint-github-action resolves configFile in the caller's checkout
# and falls back to plain @commitlint/config-conventional when the file is not
# there. Callers without .github/config/commitlint.config.mjs therefore never
# got the template's rules, and LIB-BG-MCPCore #11 failed body-max-line-length
# on Dependabot's own 110-character body line - the line the template's config
# exempts. This pins:
#
#   - a caller's own config is used as is, and nothing is fetched;
#   - without one, the template's copy is fetched from
#     bauer-group/automation-templates@main - sparse, that one file only - into
#     the workspace, and configFile points at it;
#   - a failed fetch (repository unreachable, or the file gone) keeps the old
#     fallback with a warning instead of failing the job;
#   - the step runs before commitlint, under the same condition, and commitlint
#     reads the path it resolved.
#
# The step body is extracted from the workflow at runtime and run the way a
# `shell: bash` step runs, with real git against a local stand-in for the
# template repository, so no network is needed.
#
# Usage: bash .github/workflows/tests/pr-validation-commitlint-config.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKFLOW="$SCRIPT_DIR/../modules-pr-validation.yml"
TEMPLATE_CONFIG="$SCRIPT_DIR/../../config/commitlint.config.mjs"
[ -f "$WORKFLOW" ] || { echo "FATAL: workflow not found at $WORKFLOW"; exit 1; }
[ -f "$TEMPLATE_CONFIG" ] || { echo "FATAL: the template's commitlint config is not at $TEMPLATE_CONFIG"; exit 1; }
command -v git > /dev/null || { echo "FATAL: git is required"; exit 1; }

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

CALLER_PATH=".github/config/commitlint.config.mjs"
FETCHED_PATH=".automation-templates/.github/config/commitlint.config.mjs"
TEMPLATE_URL="https://github.com/bauer-group/automation-templates.git"

awk '
  $0 == "        id: commitlint-config" { found = 1; next }
  found && /^        run: \|$/ { collecting = 1; next }
  collecting {
    if ($0 == "") { print ""; next }
    if ($0 ~ /^          /) { sub(/^          /, ""); print; next }
    exit
  }
' "$WORKFLOW" > "$WORK/resolve.sh"
# shellcheck disable=SC2016 # literal workflow expression
if [ ! -s "$WORK/resolve.sh" ] || grep -q '\${{' "$WORK/resolve.sh"; then
  echo "FATAL: could not extract the 'commitlint-config' run block from the workflow."
  exit 1
fi

# The cases below swap this URL for a local repository. Without it they would
# reach for whatever the step names instead, so stop here rather than go online.
if [ "$(grep -cF "\"$TEMPLATE_URL\"" "$WORK/resolve.sh")" != 1 ]; then
  echo "FATAL: the step does not fetch from $TEMPLATE_URL (exactly once) - the template repository is the source."
  exit 1
fi

echo "wiring"
# shellcheck disable=SC2016 # literal workflow expression
check "commitlint reads the resolved path" \
  "$(grep -cxF '          configFile: ${{ steps.commitlint-config.outputs.config-file }}' "$WORKFLOW")" 1
check "no hard-coded configFile is left" "$(grep -cE '^ +configFile: *[^$ ]' "$WORKFLOW")" 0
check "the step has commitlint's condition" \
  "$(grep -A1 -xF '        id: commitlint-config' "$WORKFLOW" | grep -cxF '        if: inputs.enable-commit-lint == true')" 1
RESOLVE_LINE=$(grep -nxF '        id: commitlint-config' "$WORKFLOW" | cut -d: -f1)
COMMITS_LINE=$(grep -nxF '        id: commits' "$WORKFLOW" | cut -d: -f1)
check "the step runs before commitlint" "$([ -n "$RESOLVE_LINE" ] && [ -n "$COMMITS_LINE" ] && [ "$RESOLVE_LINE" -lt "$COMMITS_LINE" ] && echo yes)" yes

# A stand-in for automation-templates: main carries the real config next to other
# files, and the default branch is NOT main, so only an explicit main finds it.
GIT=(git -c user.name=test -c user.email=test@example.invalid -c commit.gpgsign=false -c init.defaultBranch=main)
make_template() {
  local repo="$1" with_config="$2"
  "${GIT[@]}" init -q "$repo"
  git -C "$repo" symbolic-ref HEAD refs/heads/main
  mkdir -p "$repo/.github/config" "$repo/.github/workflows"
  echo "readme" > "$repo/README.MD"
  echo '{"name":"automation-templates"}' > "$repo/package.json"
  echo "name: x" > "$repo/.github/workflows/x.yml"
  echo "other: true" > "$repo/.github/config/other.yml"
  [ "$with_config" = yes ] && cp "$TEMPLATE_CONFIG" "$repo/.github/config/commitlint.config.mjs"
  git -C "$repo" add -A
  "${GIT[@]}" -C "$repo" commit -q -m "main"
  git -C "$repo" checkout -q -b develop
  echo "// develop, not main" > "$repo/.github/config/commitlint.config.mjs"
  git -C "$repo" add -A
  "${GIT[@]}" -C "$repo" commit -q -m "develop"
  # What github.com allows and a plain local repository does not: partial clones.
  git -C "$repo" config uploadpack.allowFilter true
  git -C "$repo" config uploadpack.allowAnySHA1InWant true
}
make_template "$WORK/template" yes
make_template "$WORK/template-without-config" no

# script_for <repository path>: the step, fetching from that repository.
script_for() {
  local script
  script="$WORK/resolve.$(basename "$1").sh"
  sed "s#$TEMPLATE_URL#file://$1#" "$WORK/resolve.sh" > "$script"
  printf '%s' "$script"
}

# run_case <name> <step script> <caller has a config: yes|no>
run_case() {
  CASE="$WORK/case-$1"
  "${GIT[@]}" init -q "$CASE"
  if [ "$3" = yes ]; then
    mkdir -p "$CASE/.github/config"
    echo "// the caller's own" > "$CASE/$CALLER_PATH"
  fi
  export GITHUB_OUTPUT="$CASE.output"
  : > "$GITHUB_OUTPUT"
  (cd "$CASE" && bash --noprofile --norc -eo pipefail "$2") > "$CASE.log" 2>&1
  RC=$?
  CONFIG=$(sed -n 's/^config-file=//p' "$GITHUB_OUTPUT" | tail -1)
  WARNINGS=$(grep -c '^::warning' "$CASE.log")
}

echo "- the caller has its own config"
run_case own "$(script_for "$WORK/template")" yes
check "succeeds" "$RC" 0
check "uses the caller's config" "$CONFIG" "$CALLER_PATH"
check "the caller's config is unchanged" "$(cat "$CASE/$CALLER_PATH")" "// the caller's own"
check "nothing is fetched" "$([ -e "$CASE/.automation-templates" ] && echo fetched || echo none)" none
check "no warning" "$WARNINGS" 0

echo "- the caller has no config"
run_case fetch "$(script_for "$WORK/template")" no
check "succeeds" "$RC" 0
check "uses the template's copy" "$CONFIG" "$FETCHED_PATH"
check "the copy is the template's config from main" \
  "$(cmp -s "$TEMPLATE_CONFIG" "$CASE/$FETCHED_PATH" && echo same || echo different)" same
check "only that one file is checked out" \
  "$(find "$CASE/.automation-templates" -path "$CASE/.automation-templates/.git" -prune -o -type f -print | wc -l | tr -d ' ')" 1
check "no warning" "$WARNINGS" 0

echo "- the caller has no config, the template repository is unreachable"
run_case unreachable "$(script_for "$WORK/missing")" no
check "succeeds" "$RC" 0
check "keeps the old fallback" "$CONFIG" "$CALLER_PATH"
check "warns" "$WARNINGS" 1

echo "- the caller has no config, the template repository no longer has it on main"
run_case gone "$(script_for "$WORK/template-without-config")" no
check "succeeds" "$RC" 0
check "keeps the old fallback" "$CONFIG" "$CALLER_PATH"
check "warns" "$WARNINGS" 1

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
