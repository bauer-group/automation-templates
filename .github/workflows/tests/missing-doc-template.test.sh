#!/usr/bin/env bash
#
# Regression test: a caller without a README or security policy template gets
# a skipped, green run of documentation.yml or security-management.yml instead
# of a failed one.
#
# python-semantic-release.yml calls both after every release unless the caller
# turns them off. Their "Validate Prerequisites" steps failed when the caller
# had no docs/README.template.MD or docs/SECURITY.template.MD, so the release
# run turned red after the release, and update-security, which needs
# update-documentation, was skipped. A missing template now ends in a notice,
# the remaining steps and the validation job are skipped, and the job is
# green. In this repository the templates are the source of README.MD and
# SECURITY.MD, so here a missing template still fails.
#
# For each case the real "Validate Prerequisites" body (and the should-run
# body before it) runs in a directory with or without the template, the way
# the runner runs a step without `shell:` (bash -e). The if: of every later
# step, the job outputs and the validation job's if: are then evaluated with
# GitHub's expression rules (&& and || return an operand, '' and null are
# falsy, == compares strings case-insensitively). An expression this
# evaluator does not know fails the test, so it gets updated.
#
# Needs bash and python3 with PyYAML (both on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/missing-doc-template.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKFLOWS_DIR="$SCRIPT_DIR/.."

python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I - "$WORKFLOWS_DIR" "$BASH" "$WORK" <<'PYEOF'
import math
import os
import re
import subprocess
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
WORKFLOWS_DIR, BASH, WORK = sys.argv[1:4]
THIS_REPOSITORY = "bauer-group/automation-templates"
failed = 0

# workflow file, generating job, template, validation job
WORKFLOWS = [
    ("documentation.yml", "generate-documentation", "docs/README.template.MD", "validate-documentation"),
    ("security-management.yml", "generate-security-policy", "docs/SECURITY.template.MD", "validate-security-policy"),
]


def check(label, ok, *detail):
    global failed
    if ok:
        print(f"  ok   {label}")
    else:
        failed += 1
        print(f"  FAIL {label}")
        for line in detail:
            print(f"         {line}")


# --- GitHub expressions -------------------------------------------------------
TOKEN = re.compile(r"\s*(?:(&&|\|\||==|!=|[!()])|('(?:[^']|'')*')|([A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*))")


def truthy(value):
    return value not in (None, False, "", 0) and not (isinstance(value, float) and math.isnan(value))


def number(value):
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    try:
        return float(value) if str(value).strip() else 0.0
    except ValueError:
        return math.nan


def equal(left, right):
    if isinstance(left, str) and isinstance(right, str):
        return left.casefold() == right.casefold()
    if type(left) is type(right):
        return left == right
    return number(left) == number(right)


def evaluate(expr, context):
    expr = expr.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    tokens, pos = [], 0
    while expr[pos:].strip():
        m = TOKEN.match(expr, pos)
        if not m:
            raise ValueError(f"the test cannot read {expr[pos:pos + 40]!r} - update it")
        tokens.append(m.groups())
        pos = m.end()
    tokens.append((None, None, None))
    index = 0

    def peek():
        return tokens[index][0]

    def take():
        nonlocal index
        index += 1
        return tokens[index - 1]

    def or_():
        value = and_()
        while peek() == "||":
            take()
            right = and_()
            value = value if truthy(value) else right
        return value

    def and_():
        value = eq()
        while peek() == "&&":
            take()
            right = eq()
            value = right if truthy(value) else value
        return value

    def eq():
        value = unary()
        while peek() in ("==", "!="):
            op = take()[0]
            right = unary()
            value = equal(value, right) if op == "==" else not equal(value, right)
        return value

    def unary():
        if peek() == "!":
            take()
            return not truthy(unary())
        return primary()

    def primary():
        op, string, name = take()
        if op == "(":
            value = or_()
            if take()[0] != ")":
                raise ValueError(f"unbalanced parentheses in {expr!r}")
            return value
        if string is not None:
            return string[1:-1].replace("''", "'")
        if name in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[name]
        if name and name.split(".")[0] in context:
            value = context
            for part in name.split("."):
                value = value.get(part) if isinstance(value, dict) else None
            return value
        raise ValueError(f"the test does not know {name or op!r} in {expr!r} - update it")

    value = or_()
    if peek() is not None:
        raise ValueError(f"unexpected {tokens[index]!r} in {expr!r}")
    return value


def text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def substitute(template, context):
    return re.sub(r"\$\{\{(.*?)\}\}", lambda m: text(evaluate(m[1], context)), template)


# --- the job, step by step ----------------------------------------------------
def run_step(step, context, workdir, case):
    env = dict(os.environ)
    for key, value in (step.get("env") or {}).items():
        env[key] = substitute(str(value), context)
    script = os.path.join(WORK, f"{case}.{step['id']}.sh")
    with open(script, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(substitute(step["run"], context))
    env["GITHUB_OUTPUT"] = os.path.join(WORK, f"{case}.{step['id']}.output")
    env["GITHUB_STEP_SUMMARY"] = os.path.join(WORK, f"{case}.{step['id']}.summary")
    open(env["GITHUB_OUTPUT"], "wb").close()
    result = subprocess.run([BASH, "-e", script], cwd=workdir, env=env, capture_output=True)
    outputs = {}
    for line in open(env["GITHUB_OUTPUT"], encoding="utf-8").read().splitlines():
        key, _, value = line.partition("=")
        outputs[key] = value
    return result.returncode, outputs, (result.stdout + result.stderr).decode("utf-8", "replace")


def simulate(doc, job_id, template, validate_id, case, repository, event, inputs, has_template):
    workdir = os.path.join(WORK, case)
    os.makedirs(os.path.join(workdir, "docs"))
    if has_template:
        open(os.path.join(workdir, template), "w").close()
    job = doc["jobs"][job_id]
    context = {"github": {"repository": repository, "event_name": event, "ref": "refs/heads/main",
                          "ref_name": "main", "ref_type": "branch"},
               "inputs": inputs, "steps": {}, "secrets": {}, "env": {}}
    ran, log, job_failed = [], "", False
    for step in job["steps"]:
        name = step.get("id") or step["name"]
        if "if" in step and not truthy(evaluate(str(step["if"]), context)):
            context["steps"][name] = {"outputs": {}, "outcome": "skipped"}
            continue
        ran.append(name)
        if step.get("id") in ("should-run", "prerequisites"):
            rc, outputs, output = run_step(step, context, workdir, case)
            log += output
            context["steps"][name] = {"outputs": outputs}
            if rc != 0:
                job_failed = True
                break
        elif step.get("id") == "generate":
            # What the generator action reports after writing a changed file.
            context["steps"][name] = {"outputs": {"changes_detected": "true", "validation_passed": "true"}}
    outputs = {} if job_failed else {key: text(evaluate(str(value), context))
                                     for key, value in (job.get("outputs") or {}).items()}
    needs = {job_id: {"outputs": outputs, "result": "failure" if job_failed else "success"}}
    validate = doc["jobs"][validate_id]
    # No status function in the if:, so the implicit success() applies first.
    validate_runs = not job_failed and truthy(evaluate(str(validate["if"]), dict(context, needs=needs)))
    return job_failed, ran, outputs, validate_runs, log


for workflow, job_id, template, validate_id in WORKFLOWS:
    doc = yaml.safe_load(open(os.path.join(WORKFLOWS_DIR, workflow), encoding="utf-8"))
    steps = doc["jobs"][job_id]["steps"]
    ids = [step.get("id") for step in steps]
    for needed in ("should-run", "prerequisites", "generate"):
        if needed not in ids:
            check(f"{workflow}: has a step with id {needed}", False, "renamed or removed? update this test")
            sys.exit(1)
    later = [step.get("id") or step["name"] for step in steps[ids.index("prerequisites") + 1:]]

    def case(label, *args):
        try:
            return simulate(doc, job_id, template, validate_id, f"{workflow}-{label}", *args)
        except ValueError as exc:
            check(f"{workflow} {label}: conditions can be evaluated", False, str(exc))
            sys.exit(1)

    call = {"force-update": True, "custom-version": "1.2.3"}
    print(f"{workflow}: this repository, push, template present")
    job_failed, ran, outputs, validate_runs, log = case("self", THIS_REPOSITORY, "push", {}, True)
    check("the job succeeds", not job_failed, *log.splitlines()[-3:])
    check("every later step runs", all(name in ran for name in later), f"ran: {ran}")
    check("template_found is true", outputs.get("template_found") == "true", str(outputs))
    check("the validation job runs", validate_runs)

    print(f"{workflow}: this repository, template missing")
    job_failed, ran, outputs, validate_runs, log = case("self-missing", THIS_REPOSITORY, "push", {}, False)
    check("the job fails", job_failed, f"ran: {ran}")
    check("the log names the missing template", f"Template file not found: {template}" in log, *log.splitlines()[-3:])
    check("the validation job does not run", not validate_runs)

    print(f"{workflow}: a caller with the template")
    job_failed, ran, outputs, validate_runs, log = case("caller", "example-org/example-app", "push", call, True)
    check("the job succeeds", not job_failed, *log.splitlines()[-3:])
    check("every later step runs", all(name in ran for name in later), f"ran: {ran}")
    check("the validation job runs", validate_runs)

    print(f"{workflow}: a caller without the template")
    job_failed, ran, outputs, validate_runs, log = case("caller-missing", "example-org/example-app", "push", call, False)
    check("the job succeeds", not job_failed, *log.splitlines()[-3:])
    check("a notice says why nothing is generated",
          re.search(rf"^::notice title=[^:]*skipped::example-org/example-app has no {re.escape(template)}", log, re.M)
          is not None, *log.splitlines()[-3:])
    check("no later step runs", not any(name in ran for name in later), f"ran: {ran}")
    check("template_found is false", outputs.get("template_found") == "false", str(outputs))
    check("validation_passed is skipped", outputs.get("validation_passed") == "skipped", str(outputs))
    check("the validation job does not run", not validate_runs)

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
