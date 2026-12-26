#!/usr/bin/env bash
#
# Regression test for what documentation.yml and security-management.yml do
# with the inputs of a call.
#
# Both compared github.event_name with 'workflow_call' to recognise a call. In
# a called workflow github.event_name is the caller's event, so that was never
# true: security-management.yml ran on ubuntu-latest whatever runs-on said and
# never used tag-name. Using tag-name as it comes is wrong as well: callers
# pass `inputs.tag-name || github.ref_name`, which is "main" or "12/merge"
# outside a tag push. The first would show up as the version, the second stops
# the generator. This pins:
#
#   - runs-on: a label and a JSON array select the runner of every job; without
#     a call it is ubuntu-latest;
#   - tag-name: the real Resolve Tag Name step runs in a repository with a tag;
#     only an existing tag becomes the version, after custom-version and a tag
#     push;
#   - no run body of security-management.yml contains free text of an
#     expression, and its summary shows versions as they are.
#
# The real expressions are read from the workflows and evaluated, so a
# regression in one fails here.
#
# Needs bash, git and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/doc-workflows-call-inputs.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I - "$SCRIPT_DIR/.." "$BASH" "$WORK" <<'PYEOF'
import json
import os
import re
import subprocess
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
WORKFLOWS_DIR, BASH, WORK = sys.argv[1:4]
WORKFLOWS = ["security-management.yml", "documentation.yml"]
EXPR = re.compile(r"\$\{\{\s*(.*?)\s*\}\}", re.S)
TOKEN = re.compile(r"\s*(?:(&&|\|\||==|!=|[(),])|('(?:[^']|'')*')|([A-Za-z_][A-Za-z0-9_.-]*))")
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


def evaluate(expr, context):
    """GitHub expression -> Python: and/or return an operand, as && and || do. A name the
    context does not hold is '', which is what an unset input or output is."""
    out, pos, expr = [], 0, expr.strip()
    while pos < len(expr):
        m = TOKEN.match(expr, pos)
        if not m:
            raise ValueError(f"the test cannot read {expr[pos:pos + 40]!r} - update it")
        pos = m.end()
        op, string, name = m.groups()
        if op:
            out.append({"&&": " and ", "||": " or "}.get(op, op))
        elif string:
            out.append(repr(string[1:-1].replace("''", "'")))
        elif name in ("startsWith", "fromJSON"):
            out.append(name)
        elif name.split(".")[0] in ("github", "inputs", "steps", "needs"):
            out.append(f"C.get({name!r}, '')")
        else:
            raise ValueError(f"the test does not know {name!r} in {expr!r} - update it")
    # Only the whitelisted tokens above get here, and there are no builtins.
    return eval("".join(out), {"__builtins__": {}}, {
        "C": context, "startsWith": lambda text, start: str(text).lower().startswith(start.lower()),
        "fromJSON": json.loads})


def text(value):
    return str(value).lower() if isinstance(value, bool) else str(value)


def run_step(step, context, cwd, case):
    env = dict(os.environ)
    for key, value in (step.get("env") or {}).items():
        env[key] = EXPR.sub(lambda m: text(evaluate(m[1], context)), str(value))
    base = os.path.join(WORK, case)
    for key in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY"):
        env[key] = f"{base}.{key}"
        open(env[key], "wb").close()
    with open(base + ".sh", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(EXPR.sub(lambda m: text(evaluate(m[1], context)), step["run"]))
    result = subprocess.run([BASH, "-e", base + ".sh"], cwd=cwd, env=env, capture_output=True)
    return (result.returncode, open(env["GITHUB_OUTPUT"], encoding="utf-8").read(),
            open(env["GITHUB_STEP_SUMMARY"], encoding="utf-8").read(),
            (result.stdout + result.stderr).decode("utf-8", "replace"))


REPOSITORY = os.path.join(WORK, "repository")
os.makedirs(REPOSITORY)
for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "c"], ["tag", "v1.2.3"]):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=REPOSITORY, check=True,
                   capture_output=True)
MARK = os.path.join(WORK, "executed")

for number, workflow in enumerate(WORKFLOWS):
    doc = yaml.safe_load(open(os.path.join(WORKFLOWS_DIR, workflow), encoding="utf-8"))
    print(f"{workflow}: runs-on")
    for label, context, want in (
            ("no call", {}, "ubuntu-latest"),
            ("a label", {"inputs.runs-on": "ubuntu-24.04"}, "ubuntu-24.04"),
            ("a JSON array", {"inputs.runs-on": '["self-hosted", "linux"]'}, ["self-hosted", "linux"]),
            ("the input default",
             {"inputs.runs-on": doc[True]["workflow_call"]["inputs"]["runs-on"]["default"]}, "ubuntu-latest")):
        got = [evaluate(EXPR.fullmatch(job["runs-on"])[1], dict(context, **{"github.event_name": "push"}))
               for job in doc["jobs"].values()]
        check(f"{label}: every job runs on {want}", got == [want] * len(got), str(got))

    print(f"{workflow}: tag-name")
    steps = next(iter(doc["jobs"].values()))["steps"]
    tag = next((step for step in steps if step.get("id") == "tag"), None)
    generate = next((step for step in steps if step.get("id") == "generate"), None)
    if not tag or not generate:
        check("has the steps tag and generate", False, "renamed or removed? update this test")
        continue
    version = EXPR.fullmatch(generate["with"]["custom-version"])[1]
    for index, (label, context, want) in enumerate((
            ("an existing tag", {"inputs.tag-name": "v1.2.3"}, "v1.2.3"),
            ("a branch", {"inputs.tag-name": "main"}, ""),
            ("a pull request ref", {"inputs.tag-name": "12/merge"}, ""),
            ("a tag that does not exist", {"inputs.tag-name": "v9.9.9"}, ""),
            ("no tag-name", {}, ""),
            ("special characters", {"inputs.tag-name": f'v1.2.3"; touch {MARK}; echo "$(touch {MARK})'}, ""),
            ("a line break", {"inputs.tag-name": "v1.2.3\nname=x"}, ""),
            ("custom-version goes first", {"inputs.tag-name": "v1.2.3", "inputs.custom-version": "2.0.0"}, "2.0.0"),
            ("a tag push goes first", {"inputs.tag-name": "v1.2.3", "github.ref": "refs/tags/v3.0.0",
                                       "github.ref_name": "v3.0.0"}, "v3.0.0"))):
        rc, output, _, log = run_step(tag, context, REPOSITORY, f"tag-{number}-{index}")
        name = output.partition("=")[2].rstrip("\n")
        got = evaluate(version, dict(context, **{"steps.tag.outputs.name": name}))
        check(f"{label}: the version passed on is {want or 'empty (the action takes the latest tag)'}",
              rc == 0 and got == want and output.count("\n") <= 1 and not os.path.exists(MARK),
              f"exit {rc}, got {got!r}, output {output!r}", *log.splitlines()[-3:])

print("security-management.yml: values are data")
doc = yaml.safe_load(open(os.path.join(WORKFLOWS_DIR, "security-management.yml"), encoding="utf-8"))
steps = [step for job in doc["jobs"].values() for step in job["steps"]]
# The event name, and force-update, which is a boolean.
pasted = [f"{step['name']}: {expr}" for step in steps for expr in EXPR.findall(step.get("run", ""))
          if expr not in ("github.event_name", "inputs.force-update")]
check("no run body contains free text of an expression", not pasted, *pasted[:5])
SPECIAL = f'1.0"; touch {MARK}; echo "`touch {MARK}`$(touch {MARK}) & | \\'
NEEDS = "needs.generate-security-policy.outputs."
summary_step = next(step for step in steps if "Security Policy Summary" in step["name"])
for index, (updated, passed, rows) in enumerate((
        ("true", "true", ("✅ Updated", "✅ Passed")), ("false", "skipped", ("⏭️ No changes", "⏭️ Skipped")),
        ("false", "false", ("⏭️ No changes", "❌ Failed")))):
    context = {NEEDS + "should_run": "true", NEEDS + "security_updated": updated, NEEDS + "validation_passed": passed,
               NEEDS + "current_version": SPECIAL, NEEDS + "policy_version": SPECIAL,
               NEEDS + "next_review_date": "December 2027", "github.ref": "refs/heads/main", "github.ref_name": "main"}
    rc, _, summary, log = run_step(summary_step, context, REPOSITORY, f"summary-{index}")
    want = [f"| **Security Policy Generated** | {rows[0]} |", f"| **Template Validation** | {rows[1]} |"]
    if updated == "true":
        want += [f"- Version: {SPECIAL}", f"- Policy Version: {SPECIAL}", "- Next Review: December 2027"]
    check(f"summary, updated={updated} validation={passed}: shows the values as they are",
          rc == 0 and all(line in summary.splitlines() for line in want) and not os.path.exists(MARK),
          *log.splitlines()[-3:], *summary.splitlines())

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
