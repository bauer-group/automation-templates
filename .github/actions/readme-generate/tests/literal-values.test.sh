#!/usr/bin/env bash
#
# Regression test for ../action.yml: every value is inserted into the README as
# it is.
#
# The "Generate README" step pasted its inputs, and the branch name from an
# earlier step, into its script text and into sed expressions delimited by |.
# A quote, backtick, $ or backslash in a value changed the script, | broke the
# expression and & inserted the placeholder itself, so documentation.yml had to
# reject such values. Every value now reaches the step through env, and Python
# inserts it into the template byte for byte.
#
# The action's real steps run in order, the way the runner runs them: each
# ${{ }} in a step's env and in its run body is replaced by its value first, so
# an expression that comes back into a run body fails here by its effect, not
# only by the static check. This pins:
#
#   - no run body contains an expression;
#   - values with " ` $ \ | & / ; line breaks (LF and CR) and $(...) come out
#     literally, in every project placeholder and in the branch name, and such
#     paths work;
#   - nothing else changes: the output is the template with exactly the known
#     placeholders replaced, byte for byte, under the usual two-line header;
#   - an inserted value is not scanned again for placeholders;
#   - an empty project value leaves its placeholder as it is;
#   - the generator imports only the standard library: a module named like one
#     it imports, in the working directory (the caller's checkout) or on
#     PYTHONPATH, is not loaded;
#   - this repository's docs/README.template.MD renders with documentation.yml's
#     default values exactly as the template says.
#
# Needs bash and python3 with PyYAML (both on ubuntu-latest).
#
# Usage: bash .github/actions/readme-generate/tests/literal-values.test.sh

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


def run_action(case, inputs, repository, ref_name, extra_env=None):
    """Runs every step like the runner; returns (failed step or None, step outputs, log)."""
    outputs, workdir = {}, os.path.join(WORK, case)
    base = dict(os.environ, GITHUB_REPOSITORY=repository, GITHUB_REF_NAME=ref_name, **(extra_env or {}))
    for number, step in enumerate(STEPS):
        def substitute(text):
            return EXPR.sub(lambda m: evaluate(m[1], inputs, outputs), text)

        env = dict(base)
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
        values = {}
        for line in open(env["GITHUB_OUTPUT"], encoding="utf-8").read().splitlines():
            key, _, value = line.partition("=")
            values[key] = value
        outputs[step.get("id", f"step{number}")] = values
    return None, outputs, ""


def expected_readme(template_path, template, outputs, repository, ref_name, project, literal=None):
    """The template with each known placeholder replaced by str.replace - correct as long as
    no value contains a placeholder; `literal` is one placeholder whose value does, and is
    put in by splitting the template around it."""
    owner, name = repository.split("/")
    dates = outputs["dates"]
    values = {
        "VERSION": outputs["version-info"]["current_version"],
        "DATE": dates["date"],
        "DATETIME": dates["datetime"],
        "YEAR": dates["year"],
        "REPO_FULL_NAME": repository,
        "REPO_URL": f"https://github.com/{repository}",
        "REPO_OWNER": owner,
        "REPO_NAME": name,
        "CURRENT_BRANCH": ref_name,
    }
    values.update({key: value for key, value in project.items() if value})

    def fill(text):
        for key, value in values.items():
            if key != literal:
                text = text.replace(b"{{" + key.encode() + b"}}", value.encode())
        return text

    if literal:
        body = values[literal].encode().join(fill(part) for part in template.split(b"{{" + literal.encode() + b"}}"))
    else:
        body = fill(template)
    header = (f"<!-- AUTO-GENERATED FILE. DO NOT EDIT. Edit {template_path} instead. -->\n"
              f"<!-- Generated on {dates['datetime']} -->\n\n").encode()
    return header + body


def prepare(case, template_path, template, output_path):
    for path in (template_path, output_path):
        os.makedirs(os.path.join(WORK, case, os.path.dirname(path)), exist_ok=True)
    with open(os.path.join(WORK, case, template_path), "wb") as handle:
        handle.write(template)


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


# Placeholders the action knows, text it must leave alone, and no newline at the end.
TEMPLATE = "\n".join([
    "# {{PROJECT_NAME}} by {{COMPANY_NAME}}",
    "",
    "{{PROJECT_DESCRIPTION}}",
    "",
    "Contact {{CONTACT_EMAIL}} | docs {{DOCUMENTATION_URL}} | support {{SUPPORT_URL}}",
    "Version {{VERSION}} of {{DATE}} ({{DATETIME}}, {{YEAR}}), {{REPO_FULL_NAME}} on {{CURRENT_BRANCH}}",
    "Repository {{REPO_URL}}, owner {{REPO_OWNER}}, name {{REPO_NAME}}",
    "Twice in a row: {{PROJECT_NAME}}{{PROJECT_NAME}}",
    "Left alone: & \\1 \\\\ | / ; $HOME `pwd` \"double\" 'single' $(uname)",
    "Not placeholders: {{UNKNOWN_NAME}} {{ github.sha }} ${{ secrets.GITHUB_TOKEN }} {{lower}} {{{VERSION}}}",
    "Non-ASCII: Größe ✓ 🚀",
    "last line without a newline",
]).encode()

print("static")
for step in STEPS:
    run = step.get("run", "")
    check(f"{step['name']}: no expression in the run body", "${{" not in run,
          *[line.strip() for line in run.splitlines() if "${{" in line][:3])

print("special characters come out literally")
SPECIAL = {
    "project-name": 'Smith & Co | "Tools" / R&D',
    "company-name": "Back\\slash \\1 \\& \\\\ & | / ;",
    "project-description": "line one; `two` $HOME ${HOME}\nline two $(uname) and $((1 + 1))",
    "contact-email": "a&b|c/d;e@example.com",
    "documentation-url": "https://example.com/docs?a=1&b=2|c;d#e",
    "support-url": "'single' \"double\" \\$ \\` \\\" &\r\n\nafter a CRLF and an empty line\n",
}
# Git allows all of these in a branch name.
BRANCH = "feature/a&b|c$(uname);`x`\"q\"'s'"
REPOSITORY = "example-org/example.repo"
prepare("special", "docs/README.template.MD", TEMPLATE, "README.MD")
inputs = dict(SPECIAL, **{"custom-version": "2.3.4-rc.1+build.5", "force-update": "true"})
try:
    step, outputs, log = run_action("special", inputs, REPOSITORY, BRANCH)
except ValueError as exc:
    check("the action can be run", False, str(exc))
    sys.exit(1)
check("every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
if step is None:
    compare("the README is the template with the values inserted as they are", "special", "README.MD",
            expected_readme("docs/README.template.MD", TEMPLATE, outputs, REPOSITORY, BRANCH,
                            {key.upper().replace("-", "_"): value for key, value in SPECIAL.items()}))
    generate = outputs.get("generate", {})
    check("readme_updated and changes_detected are true",
          (generate.get("readme_updated"), generate.get("changes_detected")) == ("true", "true"), str(generate))
    check("current_version is the custom version", generate.get("current_version") == "2.3.4-rc.1+build.5",
          str(generate))
    check("the unknown placeholder is reported", generate.get("unresolved_found") == "true", str(generate))
    check("the temporary file is removed", not os.path.exists(os.path.join(WORK, "special", "README.MD.tmp")))

print("special characters in the paths")
TEMPLATE_PATH = "tpl dir/R&D $x;`y`.template.MD"
OUTPUT_PATH = "out dir/READ ME & $z;.MD"
prepare("paths", TEMPLATE_PATH, TEMPLATE, OUTPUT_PATH)
step, outputs, log = run_action("paths", {"template-path": TEMPLATE_PATH, "output-path": OUTPUT_PATH,
                                          "project-name": "Plain", "custom-version": "1.0.0"}, REPOSITORY, "main")
check("every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
if step is None:
    compare("the README is written to the output path, naming the template path", "paths", OUTPUT_PATH,
            expected_readme(TEMPLATE_PATH, TEMPLATE, outputs, REPOSITORY, "main",
                            {"PROJECT_NAME": "Plain", "COMPANY_NAME": DEFAULTS["company-name"]}))

print("an inserted value is not scanned again")
VALUE = "{{COMPANY_NAME}} and {{VERSION}}"
prepare("rescan", "docs/README.template.MD", TEMPLATE, "README.MD")
step, outputs, log = run_action("rescan", {"project-name": VALUE, "company-name": "ACME", "custom-version": "1.0.0"},
                                REPOSITORY, "main")
check("every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
if step is None:
    compare("{{PROJECT_NAME}} becomes the value, placeholders in it stay", "rescan", "README.MD",
            expected_readme("docs/README.template.MD", TEMPLATE, outputs, REPOSITORY, "main",
                            {"PROJECT_NAME": VALUE, "COMPANY_NAME": "ACME"}, literal="PROJECT_NAME"))

print("an empty project value leaves its placeholder")
prepare("empty", "docs/README.template.MD", TEMPLATE, "README.MD")
step, outputs, log = run_action("empty", {"project-name": "", "custom-version": "1.0.0"}, REPOSITORY, "main")
check("every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
if step is None:
    compare("only {{COMPANY_NAME}} (default BAUER GROUP) of the project placeholders is replaced", "empty",
            "README.MD", expected_readme("docs/README.template.MD", TEMPLATE, outputs, REPOSITORY, "main",
                                         {"COMPANY_NAME": DEFAULTS["company-name"]}))

print("a module named like one the generator imports is not loaded")
# The working directory of a composite action's step is the caller's checkout.
# re.py stands for any file there that is named like a standard module; the
# generator must still use the standard library's.
for case, where in (("shadow-cwd", "the working directory"), ("shadow-pythonpath", "a PYTHONPATH directory")):
    prepare(case, "docs/README.template.MD", TEMPLATE, "README.MD")
    marker = os.path.join(WORK, case, "module-from-" + case + "-was-imported")
    module_dir = os.path.join(WORK, case) if case == "shadow-cwd" else os.path.join(WORK, case + "-lib")
    os.makedirs(module_dir, exist_ok=True)
    with open(os.path.join(module_dir, "re.py"), "w", encoding="utf-8") as handle:
        handle.write(f"open({marker!r}, 'w').close()\nraise SystemExit(97)\n")
    extra = {"PYTHONPATH": module_dir} if case == "shadow-pythonpath" else None
    step, outputs, log = run_action(case, {"project-name": "Plain", "custom-version": "1.0.0"}, REPOSITORY, "main",
                                    extra_env=extra)
    check(f"re.py in {where}: every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
    check(f"re.py in {where}: it is not imported", not os.path.exists(marker))
    if step is None:
        compare(f"re.py in {where}: the README is the same", case, "README.MD",
                expected_readme("docs/README.template.MD", TEMPLATE, outputs, REPOSITORY, "main",
                                {"PROJECT_NAME": "Plain", "COMPANY_NAME": DEFAULTS["company-name"]}))

print("this repository's README template")
workflow = yaml.safe_load(open(os.path.join(REPO, ".github/workflows/documentation.yml"), encoding="utf-8"))
call_inputs = workflow[True]["workflow_call"]["inputs"]  # PyYAML reads the key `on` as True
PROJECT_INPUTS = ["project-name", "company-name", "project-description", "contact-email", "documentation-url",
                  "support-url"]
project = {key: call_inputs[key]["default"] for key in PROJECT_INPUTS}
real = open(os.path.join(REPO, "docs/README.template.MD"), "rb").read()
prepare("real", "docs/README.template.MD", real, "README.MD")
step, outputs, log = run_action("real", dict(project, **{"custom-version": "11.14.0", "force-update": "true"}),
                                "bauer-group/automation-templates", "main")
check("every step succeeds", step is None, f"failed: {step}", *log.splitlines()[-5:])
if step is None:
    compare("README.MD is the template with documentation.yml's defaults", "real", "README.MD",
            expected_readme("docs/README.template.MD", real, outputs, "bauer-group/automation-templates", "main",
                            {key.upper().replace("-", "_"): value for key, value in project.items()}))

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
