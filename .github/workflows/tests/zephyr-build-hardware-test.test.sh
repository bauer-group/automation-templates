#!/usr/bin/env bash
#
# Regression test for the hardware-test job of ../zephyr-build.yml.
#
# The job's if: was `always() && build == success && nucleo || esp32 || nrf`. As
# || binds looser than &&, an esp32 or nrf board started it even after a failed
# build. Any matching board started it unasked: on [self-hosted, zephyr-hardware],
# where it only printed a flash tool name, and without such a runner it queued for
# up to 24 hours and then failed. The job is opt-in now (enable-hardware-test,
# default false) and needs the input, a successful build AND a matching board.
#
# The job's real if: is read from the workflow and evaluated for each case, so a
# regression in the expression fails here. The evaluator knows what the
# expression may use: always(), inputs.<name>, needs.build.result, contains(),
# &&, ||, ==, != and parentheses; anything else fails the test so it gets updated.
#
# Usage: bash .github/workflows/tests/zephyr-build-hardware-test.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKFLOW="$SCRIPT_DIR/../zephyr-build.yml"

if [ ! -f "$WORKFLOW" ]; then
  echo "FATAL: zephyr-build.yml not found at $WORKFLOW"
  exit 1
fi
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

python3 -I - "$WORKFLOW" <<'PYEOF'
import re
import sys

import yaml

doc = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
failed = 0


def check(label, got, want):
    global failed
    if got == want:
        print(f"  ok   {label}")
    else:
        failed += 1
        print(f"  FAIL {label} (expected {want!r}, got {got!r})")


print("input")
inputs = doc[True]["workflow_call"]["inputs"]  # PyYAML reads the key `on` as True
spec = inputs.get("enable-hardware-test") or {}
check("enable-hardware-test is declared", "enable-hardware-test" in inputs, True)
check("enable-hardware-test is a boolean", spec.get("type"), "boolean")
check("enable-hardware-test defaults to false", spec.get("default"), False)

print("job")
job = doc["jobs"]["hardware-test"]
check("hardware-test has a timeout", isinstance(job.get("timeout-minutes"), int), True)
check("hardware-test still needs the build", job.get("needs"), ["build"])

TOKEN = re.compile(r"\s*(?:(&&|\|\||==|!=|[(),])|('(?:[^']|'')*')|([A-Za-z_][A-Za-z0-9_.-]*(?:\(\))?))")


def translate(expr):
    """GitHub expression -> Python expression (&& binds tighter than ||, as in Python)."""
    out, pos, expr = [], 0, expr.strip()
    while pos < len(expr):
        m = TOKEN.match(expr, pos)
        if not m or m.end() == pos:
            raise ValueError(f"cannot read the expression at: {expr[pos:pos + 30]!r}")
        pos = m.end()
        op, string, name = m.groups()
        if op:
            out.append({"&&": " and ", "||": " or "}.get(op, op))
        elif string:
            out.append(repr(string[1:-1].replace("''", "'")))
        elif name == "always()":
            out.append("True")
        elif name == "contains":
            out.append("contains")
        elif name.startswith("inputs."):
            out.append(f"I[{name[len('inputs.'):]!r}]")
        elif name == "needs.build.result":
            out.append("BUILD")
        else:
            raise ValueError(f"the test does not know {name!r} - update it")
    return "".join(out)


def contains(haystack, needle):
    # GitHub's contains() on a string: case-insensitive substring.
    return str(needle).lower() in str(haystack).lower()


# eval is safe here: translate() emits only the whitelisted tokens above (operators,
# string literals via repr, True, contains, I[...], BUILD) and raises on anything
# else, and the expression is evaluated without builtins.
try:
    code = compile(translate(str(job.get("if", ""))), "hardware-test.if", "eval")
except (ValueError, SyntaxError) as exc:
    print(f"  FAIL hardware-test if: cannot be evaluated: {exc}")
    sys.exit(1)

print("when the job starts")
CASES = [
    # (enable-hardware-test, build result, boards, starts)
    (False, "success", '["nucleo_f429zi"]', False),
    (False, "success", '["esp32", "nrf52840dk_nrf52840"]', False),
    (True, "failure", '["esp32"]', False),
    (True, "failure", '["nrf52840dk_nrf52840"]', False),
    (True, "failure", '["nucleo_f429zi"]', False),
    (True, "cancelled", '["esp32"]', False),
    (True, "skipped", '["nrf52840dk_nrf52840"]', False),
    (True, "success", '["qemu_x86"]', False),
    (True, "success", '["frdm_k64f", "my_custom_board"]', False),
    (True, "success", '["nucleo_f429zi"]', True),
    (True, "success", '["esp32"]', True),
    (True, "success", '["qemu_x86", "nrf52840dk_nrf52840"]', True),
]
for enabled, build, boards, want in CASES:
    env = {"I": {"enable-hardware-test": enabled, "boards": boards}, "BUILD": build,
           "contains": contains, "True": True}
    got = bool(eval(code, {"__builtins__": {}}, env))
    check(f"enable={str(enabled).lower():5} build={build:9} boards={boards} -> "
          f"{'starts' if want else 'skipped'}", got, want)

print()
if failed:
    print(f"{failed} check(s) failed")
    sys.exit(1)
print("all checks passed")
PYEOF
