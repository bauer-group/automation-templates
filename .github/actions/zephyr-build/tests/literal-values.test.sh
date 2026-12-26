#!/usr/bin/env bash
#
# Regression test for ../action.yml and .github/workflows/zephyr-build.yml:
# inputs, matrix values and step outputs reach the scripts as data.
#
# Both pasted them into the text of their run: bodies, where a quote, a line
# break or $(...) in a value is shell code. They now arrive through env.
#
# The real steps run in order, the way the runner runs them: each ${{ }} in a
# step's env and in its run body is replaced by its value first, so an expression
# that comes back into a run body fails here by its effect, not only by the
# static check. west, twister and check_compliance.py are stand-ins that record
# their arguments; nothing is downloaded. This pins:
#
#   - no run body contains an expression that carries free text;
#   - ordinary values still give the same commands: extra-cmake-args is split at
#     whitespace and line breaks, test-pattern is globbed, defaults apply;
#   - values with " ` $ ; and $(...) are not executed;
#   - zephyr-version must be a plain version, as it is written to GITHUB_ENV;
#   - config-file stays accepted, deprecated and without effect.
#
# Needs bash and python3 with PyYAML (both on ubuntu-latest).
#
# Usage: bash .github/actions/zephyr-build/tests/literal-values.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ACTION_FILE="$SCRIPT_DIR/../action.yml"
WORKFLOW_FILE="$SCRIPT_DIR/../../../workflows/zephyr-build.yml"

for file in "$ACTION_FILE" "$WORKFLOW_FILE"; do
  [ -f "$file" ] || { echo "FATAL: not found: $file"; exit 1; }
done
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I - "$ACTION_FILE" "$WORKFLOW_FILE" "$BASH" "$WORK" <<'PYEOF'
import json
import os
import re
import subprocess
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
ACTION, WORKFLOW, BASH, WORK = sys.argv[1:5]
action = yaml.safe_load(open(ACTION, encoding="utf-8"))
workflow = yaml.safe_load(open(WORKFLOW, encoding="utf-8"))
CALL_INPUTS = workflow[True]["workflow_call"]["inputs"]  # PyYAML reads the key `on` as True
EXPR = re.compile(r"\$\{\{\s*(.*?)\s*\}\}", re.S)
SHA_BASE, SHA_HEAD = "a" * 40, "b" * 40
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


# --- static -------------------------------------------------------------------
print("static")
FIXED = re.compile(r"github\.event_name|needs\.[\w-]+\.result|steps\.[\w-]+\.outcome")
BOOLEAN = {f"inputs.{name}" for name, spec in CALL_INPUTS.items() if spec.get("type") == "boolean"}


def free_text(expr, booleans):
    """Whether the expression can put text of a caller into the script."""
    rest = re.sub(r"'(?:[^']|'')*'", " ", expr)
    return any(name not in booleans and not FIXED.fullmatch(name) for name in re.findall(r"[A-Za-z_][\w.-]*", rest))


STEPS = action["runs"]["steps"]
JOB_STEPS = [step for job in workflow["jobs"].values() for step in job.get("steps", [])]
# A composite action has no typed inputs, so none of its inputs may be pasted.
for where, steps, booleans in (("action", STEPS, set()), ("workflow", JOB_STEPS, BOOLEAN)):
    pasted = [f"{step['name']}: {expr}" for step in steps for expr in EXPR.findall(step.get("run", ""))
              if free_text(expr, booleans)]
    check(f"{where}: no run body contains free text of an expression", not pasted, *pasted[:5])

spec = action["inputs"].get("config-file") or {}
check("action: config-file is accepted, deprecated and empty by default",
      spec.get("deprecationMessage") and not spec.get("required") and spec.get("default") == "", str(spec))
spec = CALL_INPUTS.get("config-file") or {}
check("workflow: config-file is accepted, deprecated and empty by default",
      "Deprecated" in spec.get("description", "") and not spec.get("required") and spec.get("default") == "", str(spec))
check("config-file is read nowhere", not any("inputs.config-file" in open(path, encoding="utf-8").read()
                                             for path in (ACTION, WORKFLOW)))

# --- stand-ins ----------------------------------------------------------------
TOOLS, ZEPHYR = os.path.join(WORK, "tools"), os.path.join(WORK, "zephyr")
RECORD = """import json, os, sys
with open(os.environ["TEST_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps([%r] + sys.argv[1:]) + "\\n")
"""
os.makedirs(TOOLS)
os.makedirs(os.path.join(ZEPHYR, "scripts", "ci"))
for path, name in (("scripts/twister", "twister"), ("scripts/ci/check_compliance.py", "check_compliance")):
    with open(os.path.join(ZEPHYR, path), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(RECORD % name)
with open(os.path.join(WORK, "west.py"), "w", encoding="utf-8", newline="\n") as handle:
    handle.write(RECORD % "west" + "if sys.argv[1] == 'list': print(os.environ['TEST_ZEPHYR'])\n")
for name, body in (("west", 'exec python3 -I "$TEST_WEST" "$@"'), ("nproc", "echo 8")):
    with open(os.path.join(TOOLS, name), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(f"#!/usr/bin/env bash\n{body}\n")
    os.chmod(os.path.join(TOOLS, name), 0o755)


def run_step(step, evaluate, cwd, case, env):
    """One step like the runner; returns (exit status, outputs, GITHUB_ENV text, summary, log)."""
    def substitute(text):
        return EXPR.sub(lambda m: evaluate(m[1]), text)

    env = dict(os.environ, **env)
    for key, value in (step.get("env") or {}).items():
        env[key] = substitute(str(value))
    base = os.path.join(WORK, case + "." + re.sub(r"\W+", "_", step["name"]))
    files = {"GITHUB_OUTPUT": base + ".output", "GITHUB_ENV": base + ".env", "GITHUB_STEP_SUMMARY": base + ".summary"}
    for key, path in files.items():
        open(path, "wb").close()
        env[key] = path
    with open(base + ".sh", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(substitute(step["run"]))
    result = subprocess.run([BASH, "--noprofile", "--norc", "-eo", "pipefail", base + ".sh"],
                            cwd=cwd, env=env, capture_output=True)
    read = {key: open(path, encoding="utf-8").read() for key, path in files.items()}
    outputs = dict(line.partition("=")[::2] for line in read["GITHUB_OUTPUT"].splitlines())
    return (result.returncode, outputs, read["GITHUB_ENV"], read["GITHUB_STEP_SUMMARY"],
            (result.stdout + result.stderr).decode("utf-8", "replace"))


# --- the action ---------------------------------------------------------------
# Every step except the ones that install software on the runner.
SKIP = ("Install System Dependencies", "Install West and Python Dependencies", "Setup Zephyr SDK", "Coverage Report")
ran_names = [step["name"] for step in STEPS if "run" in step]
for name in SKIP:
    check(f"action: has a step '{name}'", any(name in step for step in ran_names), "renamed? update this test")


def run_action(case, inputs, event="push", app="app"):
    values = {name: str(spec.get("default", "")) for name, spec in action["inputs"].items()}
    values.update(inputs)
    root = os.path.join(WORK, case)
    cwd = os.path.join(root, app)
    for path in ("tests/kernel", "tests/shell", "manifest", "build/zephyr"):
        os.makedirs(os.path.join(cwd, path))
    open(os.path.join(cwd, "manifest", "west.yml"), "w").close()
    log_file = os.path.join(root, "calls")
    open(log_file, "w").close()
    outcomes, outputs = {}, {}
    env = {"PATH": TOOLS + os.pathsep + os.environ["PATH"], "TEST_LOG": log_file, "TEST_ZEPHYR": ZEPHYR,
           "TEST_WEST": os.path.join(WORK, "west.py"), "RUNNER_OS": "Linux", "GITHUB_SHA": SHA_HEAD,
           "SDK_VERSION": "0.17.4"}

    def evaluate(expr):
        if expr.startswith("inputs."):
            return values[expr[len("inputs."):]]
        if expr in ("github.event_name", "runner.os", "github.sha", "github.event.pull_request.base.sha"):
            return {"github.event_name": event, "runner.os": "Linux", "github.sha": SHA_HEAD,
                    "github.event.pull_request.base.sha": SHA_BASE if event == "pull_request" else ""}[expr]
        m = re.fullmatch(r"steps\.([\w-]+)\.(?:outputs\.([\w-]+)|outcome)", expr)
        if m:
            return outputs.get(m[1], {}).get(m[2], "") if m[2] else outcomes.get(m[1], "skipped")
        raise ValueError(f"the test does not know the expression {expr!r} - update it")

    log = ""
    for step in STEPS:
        if "run" not in step or any(name in step["name"] for name in SKIP):
            continue
        condition = re.match(r"inputs\.([\w-]+) == 'true'", step.get("if", ""))
        if condition and values[condition[1]] != "true":
            continue
        rc, out, _, _, step_log = run_step(step, evaluate, cwd if "working-directory" in step else root, case, env)
        log += step_log
        outcomes[step.get("id", step["name"])] = "success" if rc == 0 else "failure"
        outputs[step.get("id", step["name"])] = out
        if rc != 0:
            return step["name"], [], log, cwd
    calls = [json.loads(line) for line in open(log_file, encoding="utf-8")]
    return None, [call for call in calls if call[:2] != ["west", "list"]], log, cwd


def summary_file(cwd):
    text = open(os.path.join(cwd, "zephyr-artifacts", "build-summary.txt"), encoding="utf-8").read()
    return [line for line in text.splitlines() if not line.startswith("Date: ")]


INIT = [["west", "init", "-m", "https://github.com/zephyrproject-rtos/zephyr"], ["west", "update"],
        ["west", "zephyr-export"]]
print("action: ordinary values")
step, calls, log, cwd = run_action("defaults", {"application-path": "app"})
check("defaults: every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
want = INIT + [["west", "build", "-b", "qemu_x86", ".", "--", "-DCMAKE_BUILD_TYPE=Debug", "-j8"],
               ["twister", "--platform", "qemu_x86", "--testsuite-root", ".", "--test", "tests/kernel", "tests/shell"]]
check("defaults: the commands are the same as before", calls == want, *map(str, calls))

step, calls, log, cwd = run_action("full", {
    "application-path": "app", "board": "nucleo_f429zi", "build-type": "release", "enable-coverage": "true",
    "extra-cmake-args": "-DCONFIG_A=y\n-DCONFIG_B=y  -DOVERLAY_CONFIG=boards/b.conf\n", "parallel-jobs": "3",
    "test-pattern": "tests/kernel", "west-config-path": "manifest/west.yml", "static-analysis": "true"},
    event="pull_request")
check("all inputs set: every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
want = [["west", "init", "-l", "manifest"]] + INIT[1:] + [
    ["check_compliance", "-c", f"{SHA_BASE}..{SHA_HEAD}"],
    ["west", "build", "-b", "nucleo_f429zi", ".", "--", "-DCONFIG_A=y", "-DCONFIG_B=y",
     "-DOVERLAY_CONFIG=boards/b.conf", "-DCMAKE_BUILD_TYPE=Release", "-DCONFIG_COVERAGE=y", "-DCONFIG_COVERAGE_GCOV=y",
     "-j3"],
    ["twister", "--platform", "nucleo_f429zi", "--testsuite-root", ".", "--coverage", "--test", "tests/kernel"]]
got = [call for call in calls if call != ["west", "build", "-t", "sparse"]]  # only where sparse is installed
check("all inputs set: the commands are the same as before", got == want, *map(str, got))
if step is None:
    check("all inputs set: build-summary.txt names them", summary_file(cwd) == [
        "Zephyr Build Summary", "====================", "Board: nucleo_f429zi", "Build Type: release",
        "Zephyr SDK: 0.17.4", "Application Path: app", "Tests Enabled: true", "Coverage Enabled: true",
        "Compliance Checks: true", "Static Analysis: true"], *summary_file(cwd))

print("action: special characters are data")
MARK = os.path.join(WORK, "executed")
SPECIAL = f'"; touch {MARK}; echo "`touch {MARK}`$(touch {MARK})\ntouch {MARK} #'
for name in ("board", "build-type", "extra-cmake-args", "parallel-jobs", "test-pattern", "west-config-path",
             "config-file"):
    step, calls, log, cwd = run_action(f"special-{name}", {"application-path": "app", name: SPECIAL})
    check(f"{name}: every step succeeds and nothing in it runs", step is None and not os.path.exists(MARK),
          f"failed: {step}" if step else "", *log.splitlines()[-5:])
    if os.path.exists(MARK):
        os.remove(MARK)
    if name == "extra-cmake-args":
        build = [call for call in calls if call[1:2] == ["build"]]
        check(f"{name}: arrives in west build as the same words", build == [
            ["west", "build", "-b", "qemu_x86", ".", "--"] + SPECIAL.split() + ["-DCMAKE_BUILD_TYPE=Debug", "-j8"]],
            *map(str, build))
step, calls, log, cwd = run_action("special-app", {"application-path": "app $(x) `y`"}, app="app $(x) `y`")
check("application-path: every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
if step is None:
    check("application-path: build-summary.txt shows it as it is",
          "Application Path: app $(x) `y`" in summary_file(cwd), *summary_file(cwd))

print("action: zephyr-version")
sdk = next(step for step in STEPS if "Setup Zephyr SDK" in step["name"])


def run_sdk(case, version):
    home = os.path.join(WORK, case)
    for known in ("0.17.4", "0.16.5-rc1"):
        os.makedirs(os.path.join(home, f"zephyr-sdk-{known}"))  # present, so nothing is downloaded
    return run_step(sdk, lambda expr: {"inputs.zephyr-version": version}.get(expr, "linux"), home, case, {"HOME": home})


for version, installed in (("latest", "0.17.4"), ("0.16.5-rc1", "0.16.5-rc1")):
    rc, _, env_text, _, log = run_sdk(f"sdk-{version}", version)
    home = os.path.join(WORK, f"sdk-{version}")
    check(f"{version}: SDK {installed} is used", rc == 0 and env_text.splitlines() == [
        f"SDK_VERSION={installed}", f"SDK_DIR={home}/zephyr-sdk-{installed}",
        f"ZEPHYR_SDK_INSTALL_DIR={home}/zephyr-sdk-{installed}"], *env_text.splitlines(), *log.splitlines()[-3:])
for number, version in enumerate(("0.17.4\nEXTRA=1", SPECIAL, "../x", "")):
    rc, _, env_text, _, log = run_sdk(f"sdk-bad-{number}", version)
    check(f"{version[:12]!r}: rejected before anything is written",
          rc != 0 and env_text == "" and "Invalid Zephyr SDK version" in log and not os.path.exists(MARK),
          *env_text.splitlines(), *log.splitlines()[-3:])

# --- the workflow -------------------------------------------------------------
print("workflow: special characters are data")
SECRET_SCAN = "(inputs.security-scan-engine == 'none' || inputs.security-scan-engine == '')"


def run_workflow_step(name, case, text):
    def evaluate(expr):
        if expr.startswith(SECRET_SCAN):
            return "disabled (opt-in)"
        if expr.startswith("inputs.enable-hardware-test &&"):
            return "disabled (opt-in)"
        if expr in BOOLEAN:
            return "true"
        if FIXED.fullmatch(expr):
            return "success"
        if re.fullmatch(r"(inputs|matrix|steps)\.[\w.-]+", expr):
            return text
        raise ValueError(f"the test does not know the expression {expr!r} - update it")

    step = next(step for step in JOB_STEPS if name in step["name"])
    return run_step(step, evaluate, WORK, case, {})


for name in ("Test Results Summary", "Flash and Test Hardware", "Generate Summary"):
    for label, text in (("ordinary", "esp32"), ("special", SPECIAL.replace("\n", " "))):
        rc, outputs, _, summary, log = run_workflow_step(name, f"workflow-{label}", text)
        check(f"{name}, {label} value: succeeds and nothing in it runs", rc == 0 and not os.path.exists(MARK),
              *log.splitlines()[-3:])
        if name == "Test Results Summary":
            check(f"{name}, {label} value: the summary shows it as it is", outputs.get("summary") ==
                  f"Build: {text}, Tests: {text}, Board: {text}, Build Type: {text}, Time: {text}s", str(outputs))
        if name == "Generate Summary":
            check(f"{name}, {label} value: the summary shows it as it is", all(
                line in summary.splitlines() for line in (f"- **Boards**: {text}", f"- **Build Types**: {text}",
                                                          f"- **Zephyr Version**: {text}", "- **Tests Enabled**: true",
                                                          "| Secret Scan (Gitleaks) | disabled (opt-in) |")),
                  *summary.splitlines())
    if os.path.exists(MARK):
        os.remove(MARK)

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
