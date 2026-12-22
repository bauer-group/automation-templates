#!/usr/bin/env bash
#
# Behavioural test for the label handling of ../modules-issue-automation.yml.
#
# Label names are free text. The module pasted them into its scripts: inside
# single shell quotes (an apostrophe closed the string and handed the rest to the
# shell), into Python source ('$LABEL' in config) and into a grep pattern. A name
# with a space was split into two labels. This pins:
#
#   - the "Get Issue Details" and "Process Labels" bodies contain no expression:
#     every value, label names included, arrives as an environment value;
#   - a label name with an apostrophe, a space or a command substitution is
#     matched against the configuration as it is, and nothing in it executes;
#   - close, comment, add_labels and remove_labels call gh as configured, a
#     dry run calls nothing, an unconfigured label is skipped, an empty list
#     adds or removes nothing;
#   - the repository placeholder in a comment is replaced;
#   - an unreadable configuration fails the step instead of passing silently.
#
# Both step bodies are extracted from the workflow at runtime and run the way the
# runner runs a step without `shell:` (bash -e), with gh replaced by a stub that
# records its arguments. Needs bash 4, jq and python3 with PyYAML (all on
# ubuntu-latest).
#
# Usage: bash .github/workflows/tests/issue-automation-labels.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKFLOW="$SCRIPT_DIR/../modules-issue-automation.yml"
[ -f "$WORKFLOW" ] || { echo "FATAL: workflow not found at $WORKFLOW"; exit 1; }
command -v jq > /dev/null || { echo "FATAL: jq is required"; exit 1; }
python3 -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

FAILED=0
check() {
  if [ "$2" = "$3" ]; then echo "  ok   $1"; else echo "  FAIL $1 (expected '$3', got '$2')"; FAILED=$((FAILED + 1)); fi
}

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# extract <step id> <file>: the step's run block, de-indented.
extract() {
  awk -v id="        id: $1" '
    $0 == id { found = 1; next }
    found && /^        run: \|$/ { collecting = 1; next }
    collecting {
      if ($0 == "") { print ""; next }
      if ($0 ~ /^          /) { sub(/^          /, ""); print; next }
      exit
    }
  ' "$WORKFLOW" > "$2"
  # shellcheck disable=SC2016 # literal workflow expression
  if [ ! -s "$2" ] || grep -q '\${{' "$2"; then
    echo "FATAL: the '$1' run block is missing or still pastes an expression into the script."
    exit 1
  fi
}
extract issue "$WORK/details.sh"
extract process "$WORK/process.sh"

# gh stub: one line per call, every argument in brackets, newlines as \n.
mkdir -p "$WORK/bin"
cat > "$WORK/bin/gh" << 'EOF'
#!/usr/bin/env bash
out="gh"
for a in "$@"; do out+=" [${a//$'\n'/\\n}]"; done
printf '%s\n' "$out" >> "$GH_LOG"
EOF
chmod +x "$WORK/bin/gh"

cat > "$WORK/config.yml" << 'EOF'
support:
  action: close
  comment: |
    Please use the discussions of ${{ github.repository }}.
  close_reason: not_planned

"it's":
  action: comment
  comment: Apostrophe label handled.

needs info:
  action: comment
  comment: |
    Please add details.
  add_labels: ["waiting for response", "triage"]
  remove_labels: ["needs-triage"]

silent:
  action: comment

no extras:
  action: comment
  comment: Nothing to add.
  add_labels: []
  remove_labels: [""]
EOF

# details <ISSUE_NUMBER> <PR_NUMBER> <ISSUE_LABELS_JSON> <PR_LABELS_JSON>: runs the
# details step in $WORK/run and leaves its GITHUB_OUTPUT there.
details() {
  rm -rf "${WORK:?}/run"; mkdir -p "$WORK/run"
  : > "$WORK/run/output"
  (cd "$WORK/run" && env ISSUE_NUMBER="$1" PR_NUMBER="$2" ISSUE_LABELS_JSON="$3" PR_LABELS_JSON="$4" \
    GITHUB_OUTPUT="$WORK/run/output" bash -e "$WORK/details.sh" > "$WORK/run/details.log" 2>&1)
}
output() { sed -n "s/^$1=//p" "$WORK/run/output"; }

# process <LABELS_JSON> [DRY_RUN] [CONFIG_FILE]: runs the process step in
# $WORK/run for issue 7; gh calls land in $WORK/run/gh.log.
process() {
  : > "$WORK/run/gh.log"
  (cd "$WORK/run" && env PATH="$WORK/bin:$PATH" GH_LOG="$WORK/run/gh.log" GITHUB_TOKEN=dummy \
    GH_REPO=acme/widgets GITHUB_REPOSITORY=acme/widgets CONFIG_FILE="${3:-$WORK/config.yml}" \
    ISSUE_NUMBER=7 ISSUE_TYPE=issue LABELS_JSON="$1" DRY_RUN="${2:-false}" \
    bash -e "$WORK/process.sh" > "$WORK/run/process.log" 2>&1)
}

# A label name that runs a command if it is ever pasted into shell or Python.
# shellcheck disable=SC2016 # literal label name
EVIL='x$(touch pwned)'"'"';touch pwned;'"'"
LABELS_JSON=$(jq -cn --arg evil "$EVIL" '["support", "it'"'"'s", "needs info", $evil, "unconfigured"]')

echo "details: an issue"
details 7 "" "$LABELS_JSON" "[]"
check "the step succeeds" "$?" 0
check "type" "$(output type)" "issue"
check "number" "$(output number)" "7"
check "labels arrive unchanged as one JSON line" "$(output labels)" "$LABELS_JSON"
check "nothing in a label name executed" "$([ -e "$WORK/run/pwned" ] && echo yes || echo no)" no

echo "details: a pull request"
details "" 12 "[]" '["dependencies"]'
check "the step succeeds" "$?" 0
check "type" "$(output type)" "pull_request"
check "number" "$(output number)" "12"
check "labels" "$(output labels)" '["dependencies"]'

echo "details: neither"
details "" "" "[]" "[]"
check "the step succeeds" "$?" 0
check "no labels" "$(output labels)" "[]"
process "$(output labels)"
check "the process step succeeds" "$?" 0
check "and reports no labels" "$(grep -c 'No labels found' "$WORK/run/process.log")" 1
check "gh is not called" "$(wc -l < "$WORK/run/gh.log" | tr -d ' ')" 0

echo "process: every label is matched as it is"
details 7 "" "$LABELS_JSON" "[]"
process "$(output labels)"
check "the step succeeds" "$?" 0
EXPECTED='gh [issue] [comment] [7] [--body] [Please use the discussions of acme/widgets.]
gh [issue] [close] [7] [--reason] [not_planned]
gh [issue] [comment] [7] [--body] [Apostrophe label handled.]
gh [issue] [comment] [7] [--body] [Please add details.]
gh [issue] [edit] [7] [--add-label] [waiting for response]
gh [issue] [edit] [7] [--add-label] [triage]
gh [issue] [edit] [7] [--remove-label] [needs-triage]'
check "gh calls, in label order" "$(cat "$WORK/run/gh.log")" "$EXPECTED"
check "nothing in a label name executed" "$([ -e "$WORK/run/pwned" ] && echo yes || echo no)" no
check "unconfigured labels are skipped" "$(grep -c 'No configuration for label' "$WORK/run/process.log")" 2

echo "process: an entry without a comment"
process '["silent"]'
check "the step succeeds" "$?" 0
check "gh is not called" "$(wc -l < "$WORK/run/gh.log" | tr -d ' ')" 0

echo "process: empty add_labels and remove_labels"
process '["no extras"]'
check "the step succeeds" "$?" 0
check "only the comment is posted, no empty label reaches gh" "$(cat "$WORK/run/gh.log")" \
  'gh [issue] [comment] [7] [--body] [Nothing to add.]'

echo "process: dry run"
process "$LABELS_JSON" true
check "the step succeeds" "$?" 0
check "gh is not called" "$(wc -l < "$WORK/run/gh.log" | tr -d ' ')" 0
check "each configured label is reported" "$(grep -c 'DRY RUN' "$WORK/run/process.log")" 3

echo "process: an unreadable configuration"
printf 'support: [unclosed\n' > "$WORK/broken.yml"
process '["support"]' false "$WORK/broken.yml"
check "the step fails" "$?" 1
check "with an error annotation" "$(grep -c '^::error::Could not read the label configuration' "$WORK/run/process.log")" 1
check "gh is not called" "$(wc -l < "$WORK/run/gh.log" | tr -d ' ')" 0

echo
if [ "$FAILED" -gt 0 ]; then
  echo "$FAILED check(s) failed"
  exit 1
fi
echo "all checks passed"
