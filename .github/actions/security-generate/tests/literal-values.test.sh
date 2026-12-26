#!/usr/bin/env bash
#
# Regression test for ../action.yml: every value is inserted into SECURITY.MD
# as it is.
#
# The action pasted its inputs, the values of the caller's config file and the
# tag names into its script text, into sed expressions delimited by / and |, and
# the config path into the source of a python3 -c script. A quote, backtick, $
# or backslash in a value changed the script, & inserted the placeholder itself
# and template-path or output-path failed as soon as they contained a /. Every
# value now reaches the steps through env, and Python inserts it into the
# template byte for byte.
#
# The action's real steps run in order, the way the runner runs them: each
# ${{ }} in a step's env and in its run body is replaced by its value first, so
# an expression that comes back into a run body fails here by its effect, not
# only by the static check. This pins:
#
#   - no run body contains an expression;
#   - ordinary values: the output is the template with exactly the known
#     placeholders replaced, byte for byte, under the usual two-line header,
#     with the defaults, with a config file and with inputs overriding it;
#   - paths, policy version and tag names with " ` $ \ | & / ; and $(...) come
#     out literally and are not executed;
#   - a line break in a value starts no other step output;
#   - an inserted value is not scanned again for placeholders;
#   - both scripts import only the standard library and PyYAML: a module named
#     like one they import, in the working directory (the caller's checkout) or
#     on PYTHONPATH, is not loaded;
#   - this repository's docs/SECURITY.template.MD renders exactly as it says.
#
# Two more defects of the same steps are pinned here:
#
#   - security-management.yml passed policy-version 1.0.0 by default, which the action
#     takes for an override, so policy.version of the config file never had an effect.
#     Its default is empty now: an input goes first, then the config file, then 1.0.0;
#   - the new file was compared without its header, and its dates are new on every run,
#     so every run reported a change. Now only a change of the content counts, and an
#     unchanged file is left alone.
#
# Needs bash, git and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/actions/security-generate/tests/literal-values.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ACTION_FILE="$SCRIPT_DIR/../action.yml"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"

[ -f "$ACTION_FILE" ] || { echo "FATAL: action.yml not found at $ACTION_FILE"; exit 1; }
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

python3 -I - "$ACTION_FILE" "$REPO_ROOT" "$BASH" "$WORK" <<'PYEOF'
import os
import re
import subprocess
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
ACTION, REPO, BASH, WORK = sys.argv[1:5]
action = yaml.safe_load(open(ACTION, encoding="utf-8"))
DEFAULTS = {name: str(spec.get("default", "")) for name, spec in action["inputs"].items()}
STEPS = action["runs"]["steps"]
EXPR = re.compile(r"\$\{\{\s*(.*?)\s*\}\}", re.S)
CONFIG, TEMPLATE_PATH = DEFAULTS["config-file"], "docs/SECURITY.template.MD"
MARK = os.path.join(WORK, "executed")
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


def evaluate(expr, inputs, outputs):
    m = re.fullmatch(r"inputs\.([A-Za-z0-9_-]+)", expr)
    if m:
        if m[1] not in DEFAULTS:
            raise ValueError(f"the action reads the undeclared input {m[1]!r}")
        return inputs.get(m[1], DEFAULTS[m[1]])
    m = re.fullmatch(r"steps\.([A-Za-z0-9_-]+)\.outputs\.([A-Za-z0-9_-]+)", expr)
    if m:
        return outputs.get(m[1], {}).get(m[2], "")
    raise ValueError(f"the test does not know the expression {expr!r} - update it")


def read_outputs(path):
    """GITHUB_OUTPUT as the runner reads it: name=value and name<<delimiter."""
    values, lines = {}, open(path, encoding="utf-8", newline="").read().split("\n")
    while lines:
        line = lines.pop(0)
        heredoc = re.match(r"([^=<]+)<<(.+)$", line)
        if heredoc:
            value = []
            while lines[0] != heredoc[2]:
                value.append(lines.pop(0))
            lines.pop(0)
            values[heredoc[1]] = "\n".join(value)
        elif line:
            key, equals, value = line.partition("=")
            if not equals:
                raise ValueError(f"the runner rejects the output line {line!r}")
            values[key] = value
    return values


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=cwd, check=True,
                   capture_output=True)


def prepare(case, template, template_path=TEMPLATE_PATH, config=None, tags=(), output_dir=""):
    """A checkout with the template, optionally a config file, and tags on its only commit."""
    root = os.path.join(WORK, case)
    for path in (os.path.dirname(template_path), os.path.dirname(CONFIG), output_dir):
        os.makedirs(os.path.join(root, path), exist_ok=True)
    with open(os.path.join(root, template_path), "wb") as handle:
        handle.write(template)
    if config is not None:
        with open(os.path.join(root, CONFIG), "w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(config, handle)
    git(root, "init", "-q")
    git(root, "commit", "-q", "--allow-empty", "-m", "c")
    for tag in tags:
        git(root, "tag", tag)


def run_action(case, inputs, extra_env=None):
    """Runs every step like the runner; returns (failed step or None, step outputs, log)."""
    outputs, workdir = {}, os.path.join(WORK, case)
    for number, step in enumerate(STEPS):
        def substitute(text):
            return EXPR.sub(lambda m: evaluate(m[1], inputs, outputs), text)

        env = dict(os.environ, **(extra_env or {}))
        for key, value in (step.get("env") or {}).items():
            env[key] = substitute(str(value))
        script = os.path.join(WORK, f"{case}.step{number}.sh")
        with open(script, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(substitute(step["run"]))
        env["GITHUB_OUTPUT"] = os.path.join(WORK, f"{case}.output{number}")
        open(env["GITHUB_OUTPUT"], "wb").close()
        # shell: bash in a composite action runs as `bash --noprofile --norc -eo pipefail {0}`
        result = subprocess.run([BASH, "--noprofile", "--norc", "-eo", "pipefail", script],
                                cwd=workdir, env=env, capture_output=True)
        log = (result.stdout + result.stderr).decode("utf-8", "replace")
        if result.returncode != 0:
            return step["name"], outputs, log
        outputs[step.get("id", f"step{number}")] = read_outputs(env["GITHUB_OUTPUT"])
    return None, outputs, ""


def expected(template, version, policy, old_versions, dates):
    """The template with each placeholder replaced at the places it had in the template."""
    table = "\n".join(["| Version | Support Status | Security Updates |",
                       "|---------|---------------|------------------|",
                       f"| {version} (current) | ✅ Full Support | ✅ Yes |"]
                      + [f"| {old} | ❌ End of Life | ❌ No |" for old in old_versions])
    values = {"CURRENT_VERSION": version, "LAST_UPDATED": dates["last_updated"], "NEXT_REVIEW": dates["next_review"],
              "POLICY_VERSION": policy, "SUPPORTED_VERSIONS_TABLE": table}
    parts = re.split(rb"\{\{(" + "|".join(values).encode() + rb")\}\}", template)
    body = b"".join(values[part.decode()].encode() if index % 2 else part for index, part in enumerate(parts))
    header = ("<!-- AUTO-GENERATED FILE. DO NOT EDIT. Edit docs/SECURITY.template.MD instead. -->\n"
              f"<!-- Generated on {dates['last_updated']} -->\n\n").encode()
    return header + body


def compare(label, case, output_path, want):
    path = os.path.join(WORK, case, output_path)
    got = open(path, "rb").read() if os.path.exists(path) else b"<no output file>"
    if got == want:
        check(label, True)
        return
    got_lines, want_lines = got.split(b"\n"), want.split(b"\n")
    for number, (g, w) in enumerate(zip(got_lines, want_lines), 1):
        if g != w:
            check(label, False, f"first difference in line {number}:", f"expected {w!r}", f"got      {g!r}")
            return
    check(label, False, f"expected {len(want_lines)} lines, got {len(got_lines)}")


def run_case(case, label, inputs, template, version, policy, old_versions=(), output_path="SECURITY.MD", **env):
    """Runs the action and compares the file, the outputs and what is left behind."""
    before = set(os.listdir(os.path.join(WORK, case)))
    try:
        step, outputs, log = run_action(case, inputs, env.get("extra_env"))
    except ValueError as exc:
        check(f"{label}: the action can be run", False, str(exc))
        return
    check(f"{label}: every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
    if step is None:
        compare(f"{label}: SECURITY.MD is the template with the values as they are", case, output_path,
                expected(template, version, policy, old_versions, outputs["dates"]))
        want = {"security_updated": "true", "changes_detected": "true", "validation_passed": "true",
                "current_version": version, "policy_version": policy,
                "next_review_date": outputs["dates"]["next_review"]}
        check(f"{label}: the outputs are the values, and no others", outputs["generate"] == want,
              str(outputs["generate"]))
        left = set(os.listdir(os.path.join(WORK, case))) - before - {output_path.split("/")[0]}
        check(f"{label}: nothing else is left in the checkout", not left, str(left))
    check(f"{label}: no value is executed", not os.path.exists(MARK))
    if os.path.exists(MARK):
        os.remove(MARK)


# Placeholders the action knows, text it must leave alone, and no newline at the end.
TEMPLATE = "\n".join([
    "# Security Policy",
    "{{SUPPORTED_VERSIONS_TABLE}}",
    "Version {{CURRENT_VERSION}}, policy {{POLICY_VERSION}}{{POLICY_VERSION}}",
    "Updated {{LAST_UPDATED}}, next review {{NEXT_REVIEW}}",
    "Left alone: & \\1 \\\\ | / ; $HOME `pwd` \"double\" 'single' $(uname)",
    "Not placeholders: {{UNKNOWN_NAME}} {{ github.sha }} {{lower}} {{{CURRENT_VERSION}}}",
    "Non-ASCII: Größe ✓ 🚀",
    "last line without a newline",
]).encode()
SPECIAL = f"\"; touch {MARK}; 'a' `touch {MARK}` $(touch {MARK}) & \\1 \\& | / $HOME"

print("static")
for step in STEPS:
    run = step.get("run", "")
    check(f"{step['name']}: no expression in the run body", "${{" not in run,
          *[line.strip() for line in run.splitlines() if "${{" in line][:3])

print("ordinary values")
prepare("defaults", TEMPLATE)
run_case("defaults", "no config file, no tag", {}, TEMPLATE, "main", "1.0.0")
OLD = ["1.4.0", "1.3.0", "1.2.0", "1.1.0"]
prepare("config", TEMPLATE, config={"policy": {"version": "2.1.0", "review_cycle": 6}},
        tags=["v1.5.0", "v1.4.0", "v1.3.0", "v1.2.0", "v1.1.0", "v1.0.0"])
run_case("config", "config file and tags", {"custom-version": "v1.5.0"}, TEMPLATE, "1.5.0", "2.1.0", OLD)
prepare("inputs", TEMPLATE, template_path="policy/tpl.MD", output_dir="out",
        config={"policy": {"version": "2.1.0"}, "template": {"path": "nope.MD", "output": "nope.MD"}})
run_case("inputs", "inputs override the config file",
         {"template-path": "policy/tpl.MD", "output-path": "out/SECURITY.MD", "policy-version": "3.0.0",
          "custom-version": "1.0.0"}, TEMPLATE, "1.0.0", "3.0.0", output_path="out/SECURITY.MD")

print("special characters come out literally")
prepare("policy-input", TEMPLATE)
run_case("policy-input", "policy-version", {"policy-version": SPECIAL, "custom-version": "1.0.0"}, TEMPLATE, "1.0.0",
         SPECIAL)
prepare("policy-config", TEMPLATE, config={"policy": {"version": SPECIAL}})
run_case("policy-config", "policy.version of the config file", {"custom-version": "1.0.0"}, TEMPLATE, "1.0.0", SPECIAL)
PATHS = {"template-path": "tpl dir/a \"b\" $(touch x) `y` & 'c'.MD", "output-path": "-out $z;'\"|&\\1.MD"}
prepare("paths", TEMPLATE, template_path=PATHS["template-path"])
run_case("paths", "template-path and output-path", dict(PATHS, **{"custom-version": "1.0.0"}), TEMPLATE, "1.0.0",
         "1.0.0", output_path=PATHS["output-path"])
CONFIG_FILE = "it's $(touch x) `y` \"z\".yml"
prepare("config-path", TEMPLATE)
with open(os.path.join(WORK, "config-path", CONFIG_FILE), "w", encoding="utf-8") as handle:
    handle.write("policy:\n  version: '7.0.0'\n")
run_case("config-path", "config-file", {"config-file": CONFIG_FILE, "custom-version": "1.0.0"}, TEMPLATE, "1.0.0",
         "7.0.0")
# Git allows all of these in a tag name; the newest tag is listed first and skipped.
TAG = f"a$(touch${{IFS}}{os.path.basename(MARK)})`x`;b|c&d\"e'f"
prepare("tags", TEMPLATE, tags=["v9.0.0", TAG])
run_case("tags", "tag name", {"custom-version": "9.0.0"}, TEMPLATE, "9.0.0", "1.0.0", [TAG])
check("tag name: nothing in it ran in the checkout",
      not os.path.exists(os.path.join(WORK, "tags", os.path.basename(MARK))))

print("a line break in a value")
LINES = "1.0\nsecurity_updated=false\ntemplate_path=/etc/passwd\nEOF\nlast"
for case, inputs, config in (("lines-input", {"policy-version": LINES}, None),
                             ("lines-config", {}, {"policy": {"version": LINES}})):
    prepare(case, TEMPLATE, config=config)
    run_case(case, "policy version from the " + case.split("-")[1], dict(inputs, **{"custom-version": "1.0.0"}),
             TEMPLATE, "1.0.0", LINES)

print("an inserted value is not scanned again")
prepare("rescan", TEMPLATE)
run_case("rescan", "policy-version with placeholders",
         {"policy-version": "{{CURRENT_VERSION}} {{SUPPORTED_VERSIONS_TABLE}}", "custom-version": "1.0.0"}, TEMPLATE,
         "1.0.0", "{{CURRENT_VERSION}} {{SUPPORTED_VERSIONS_TABLE}}")

print("a module named like one the scripts import is not loaded")
# The working directory of a composite action's step is the caller's checkout.
for case, where in (("shadow-cwd", "the working directory"), ("shadow-pythonpath", "a PYTHONPATH directory")):
    prepare(case, TEMPLATE, config={"policy": {"version": "2.1.0"}})
    module_dir = os.path.join(WORK, case) if case == "shadow-cwd" else os.path.join(WORK, case + "-lib")
    os.makedirs(module_dir, exist_ok=True)
    for module in ("re", "yaml", "secrets"):
        with open(os.path.join(module_dir, module + ".py"), "w", encoding="utf-8") as handle:
            handle.write(f"open({MARK!r}, 'w').close()\nraise SystemExit(97)\n")
    run_case(case, f"re.py, yaml.py and secrets.py in {where}", {"custom-version": "1.0.0"}, TEMPLATE, "1.0.0",
             "2.1.0", extra_env={"PYTHONPATH": module_dir} if case == "shadow-pythonpath" else None)

print("errors stay errors")
prepare("broken-config", TEMPLATE)
with open(os.path.join(WORK, "broken-config", CONFIG), "w", encoding="utf-8") as handle:
    handle.write("policy: [unclosed\n")
step, outputs, log = run_action("broken-config", {})
check("an unreadable config file fails the first step", step == STEPS[0]["name"] and "Error parsing config" in log,
      f"failed: {step}", *log.splitlines()[-3:])
prepare("no-placeholder", TEMPLATE.replace(b"{{NEXT_REVIEW}}", b"soon"))
step, outputs, log = run_action("no-placeholder", {})
check("a template without a required placeholder is rejected", step is not None and "- {{NEXT_REVIEW}}" in log,
      f"failed: {step}", *log.splitlines()[-3:])

print("this repository's SECURITY template")
real = open(os.path.join(REPO, TEMPLATE_PATH), "rb").read()
config = yaml.safe_load(open(os.path.join(REPO, CONFIG), encoding="utf-8"))
prepare("real", real, config=config, tags=["v11.15.0", "v11.14.0"])
run_case("real", "force-update, version of a release", {"custom-version": "11.15.0", "force-update": "true"}, real,
         "11.15.0", config["policy"]["version"], ["11.14.0"])

print("policy-version of security-management.yml")
workflow = yaml.safe_load(open(os.path.join(REPO, ".github/workflows/security-management.yml"), encoding="utf-8"))
step = next(s for s in workflow["jobs"]["generate-security-policy"]["steps"] if s.get("id") == "generate")
check("the workflow passes its input on", step["with"]["policy-version"] == "${{ inputs.policy-version || '' }}",
      step["with"]["policy-version"])
for trigger in ("workflow_call", "workflow_dispatch"):
    default = workflow[True][trigger]["inputs"]["policy-version"]["default"]
    for config, given, want in ((None, default, "1.0.0"), ({"version": "2.1.0"}, default, "2.1.0"),
                                ({"review_cycle": 6}, default, "1.0.0"), ({"version": "2.1.0"}, "3.0.0", "3.0.0"),
                                ({"version": "2.1.0"}, "1.0.0", "1.0.0")):
        case = f"{trigger}-{bool(config)}-{given}-{want}"
        prepare(case, TEMPLATE, config=config and {"policy": config})
        step, outputs, log = run_action(case, {"policy-version": given})
        check(f"{trigger}: config file {config}, input {'not set' if given is default else given}: policy version {want}",
              step is None and outputs["generate"]["policy_version"] == want, f"failed: {step}", *log.splitlines()[-3:])

print("a change is a change of the content")
OLD_DATES = {"last_updated": "2025-11-30 23:59:59 UTC", "next_review": "May 2026"}
EXISTING = expected(TEMPLATE, "1.5.0", "2.1.0", OLD, OLD_DATES)
TAGS = ["v1.5.0", "v1.4.0", "v1.3.0", "v1.2.0", "v1.1.0", "v1.0.0"]
POLICY = {"version": "2.1.0", "review_cycle": 6}
for number, (label, changed, existing, template, policy, inputs) in enumerate((
        ("the same content from an earlier date", False, EXISTING, TEMPLATE, POLICY, {}),
        ("the same content with CRLF line endings", False, EXISTING.replace(b"\n", b"\r\n"), TEMPLATE, POLICY, {}),
        ("no existing file", True, None, TEMPLATE, POLICY, {}),
        ("a new version", True, EXISTING, TEMPLATE, POLICY, {"custom-version": "1.6.0"}),
        ("a new policy version", True, EXISTING, TEMPLATE, dict(POLICY, version="2.2.0"), {}),
        ("a new review cycle", True, EXISTING, TEMPLATE, dict(POLICY, review_cycle=12), {}),
        ("a new template", True, EXISTING, TEMPLATE + b"!", POLICY, {}),
        ("an edited file", True, EXISTING + b"!", TEMPLATE, POLICY, {}),
        ("an edited date", True, EXISTING.replace(b"May 2026", b"May 2027"), TEMPLATE, POLICY, {}),
        ("a file that was not generated", True, b"# Security\n", TEMPLATE, POLICY, {}),
        ("force-update", True, EXISTING, TEMPLATE, POLICY, {"force-update": "true"}))):
    case = f"change-{number}"
    prepare(case, template, config={"policy": policy}, tags=TAGS)
    path = os.path.join(WORK, case, "SECURITY.MD")
    if existing is not None:
        with open(path, "wb") as handle:
            handle.write(existing)
    version = inputs.get("custom-version", "1.5.0")
    step, outputs, log = run_action(case, {"custom-version": version, **inputs})
    if step is not None:
        check(f"{label}: every step succeeds", False, f"failed: {step}", *log.splitlines()[-5:])
        continue
    got = {name: outputs["generate"][name] for name in ("changes_detected", "security_updated")}
    want = expected(template, version, policy["version"], OLD, outputs["dates"]) if changed else existing
    check(f"{label}: changes_detected and security_updated are {str(changed).lower()}",
          set(got.values()) == {str(changed).lower()}, str(got))
    compare(f"{label}: the file is {'written' if changed else 'left alone'}", case, "SECURITY.MD", want)

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
