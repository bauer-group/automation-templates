#!/usr/bin/env bash
#
# Guard for every workflow, composite action and shipped example: nothing
# compares the event name with 'workflow_call'.
#
# In a called workflow github.event_name is the caller's event (push,
# pull_request, workflow_dispatch, ...). It is never 'workflow_call', so such a
# comparison is always false, and what depends on it never happens: runs-on and
# tag-name were ignored this way in documentation.yml, security-management.yml
# and teams-notifications.yml, without any error.
#
# To react to a call, read the inputs instead. They are empty on every other
# event, for example:
#   runs-on: ${{ startsWith(inputs.runs-on, '[') && fromJSON(inputs.runs-on) || inputs.runs-on || 'ubuntu-latest' }}
#
# The files are read as YAML, so YAML comments do not count; comment lines
# inside run: bodies are dropped. Found are comparisons in expressions and in
# shell code, contains() over a list of events, and case labels.
#
# Needs bash and python3 with PyYAML (both on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/workflow-call-event.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

python3 -I - "$SCRIPT_DIR/../../.." <<'PYEOF'
import glob
import os
import re
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.realpath(sys.argv[1])
PATTERNS = (".github/workflows/*.y*ml", ".github/actions/**/action.y*ml", "github/workflows/examples/**/*.y*ml")
CALL = r"""["']?\bworkflow_call\b["']?"""
HIT = re.compile(
    rf"(?:[!=]=?|=~|-eq|-ne)\s*{CALL}(?!\s*:)"           # == 'workflow_call', = "workflow_call"
    rf"|{CALL}\s*[!=]=="                                 # 'workflow_call' === (JavaScript)
    rf"|{CALL}\s*[!=]="                                  # 'workflow_call' ==
    rf"|(?i:event_?name)[^\n]*\bworkflow_call\b"         # one line with both, in either
    rf"|\bworkflow_call\b[^\n]*(?i:event_?name)"         # order: contains(...), a case
    rf"|^\s*(?:[\w\"'*]+\s*\|\s*)*{CALL}\s*(?:\|[^\n)]*)?\)",  # label: workflow_call) or push | workflow_call)
    re.M)
failed = 0


def check(label, ok, *detail):
    global failed
    if ok:
        print(f"  ok   {label}")
    else:
        failed += 1
        print(f"  FAIL {label}")
        for line in detail:
            print(f"         {line}")


def scalars(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from scalars(value)
    elif isinstance(node, list):
        for value in node:
            yield from scalars(value)
    elif isinstance(node, str):
        yield node


def hits(source):
    found = []
    for scalar in scalars(yaml.safe_load(source)):
        code = "\n".join(line for line in scalar.split("\n") if not re.match(r"\s*(?:#|//)", line))
        found += [m[0].strip() for m in HIT.finditer(code)]
    return found


print("detector")
for number, source in enumerate((
        "if: github.event_name == 'workflow_call' && inputs.x",
        "if: \"'workflow_call' == github.event_name\"",
        "if: github.event_name != 'workflow_call'",
        "if: |\n  always() && github.event_name ==\n  'workflow_call'",
        "runs-on: ${{ (github.event_name == 'workflow_call' && inputs.runs-on) || 'ubuntu-latest' }}",
        "if: contains(fromJSON('[\"push\", \"workflow_call\"]'), github.event_name)",
        "run: |\n  if [[ \"${{ github.event_name }}\" == \"workflow_call\" ]]; then echo; fi",
        "run: |\n  if [ \"$EVENT\" = workflow_call ]; then echo; fi",
        "run: |\n  case \"$EVENT\" in\n    push | workflow_call) echo ;;\n  esac",
        "run: |\n  case \"$EVENT\" in\n    \"workflow_call\") echo ;;\n  esac",
        "script: |\n  if (context.eventName === 'workflow_call') return"), 1):
    check(f"finds case {number}", hits(source), repr(source))
for number, source in enumerate((
        "on:\n  workflow_call:\n    inputs: {}",
        "on: [push, workflow_call]",
        "on: workflow_call",
        "x: 1  # github.event_name == 'workflow_call'",
        "run: |\n  # [ \"$EVENT\" = workflow_call ] is never true\n  echo ok",
        "description: 'Set by workflow_call (called by other workflows)'",
        "run: |\n  python3 - <<'PY'\n  reusable = isinstance(on, dict) and \"workflow_call\" in on\n  PY",
        "if: github.event_name == 'workflow_dispatch'"), 1):
    check(f"accepts case {number}", not hits(source), repr(source), *hits(source))

print("repository")
files = sorted({path for pattern in PATTERNS for path in glob.glob(os.path.join(ROOT, pattern), recursive=True)})
# A scan that finds nothing reports clean; there are well over two hundred.
check("the scan reaches the workflows, actions and examples", len(files) >= 200, f"{len(files)} files")
for path in files:
    found = hits(open(path, encoding="utf-8").read())
    if found:
        check(f"{os.path.relpath(path, ROOT)} does not compare the event name with 'workflow_call'", False,
              f"{len(found)} place(s):", *found[:5])
print(f"  {len(files)} files scanned")

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
