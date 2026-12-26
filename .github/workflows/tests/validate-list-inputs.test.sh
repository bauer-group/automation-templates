#!/usr/bin/env bash
#
# Regression test for the list inputs and file lists of
# ../modules-validate-shellscript.yml and ../modules-validate-dockerfile.yml.
#
# The list inputs were read as JSON only. Four of them went through a process
# substitution, whose exit status bash ignores, so a plain value such as
# tests/fixtures/** was dropped without failing the run: nothing was excluded, and
# an additional file was never checked. Additional files were also searched for
# with find -name, which cannot match a path, and the files were passed on in one
# string separated by spaces, so a name with a space fell apart. This pins:
#
#   - a JSON array and plain text separated by newlines or commas give the same
#     result; a value that is neither stops the run with an error naming the input;
#   - patterns with ** and paths work, for exclusion and for additional files;
#   - an additional file or scan path that matches nothing is reported;
#   - names with spaces reach the linter in one piece and count once;
#   - what worked before still does: several directories or a glob in
#     scan-directory, a directory named vendor as scan path.
#
# The real steps run in order with their real expressions; shellcheck and hadolint
# are stubs that record their arguments and report no finding.
#
# Needs bash and python3 with PyYAML (all on ubuntu-latest).
#
# Usage: bash .github/workflows/tests/validate-list-inputs.test.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 -I -c 'import yaml' 2> /dev/null || { echo "FATAL: python3 with PyYAML is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir "$WORK/bin"
for tool in shellcheck hadolint; do
  # shellcheck disable=SC2016 # expanded by the stub
  printf '#!/usr/bin/env bash\nprintf "%%s\\n" "$@" >> "$STUB_LOG"\necho "[]"\n' > "$WORK/bin/$tool"
  chmod +x "$WORK/bin/$tool"
done

PATH="$WORK/bin:$PATH" python3 -I - "$SCRIPT_DIR/.." "$BASH" "$WORK" <<'PYEOF'
import json
import os
import re
import subprocess
import sys

import yaml

sys.stdout.reconfigure(encoding="utf-8")
WORKFLOWS, BASH, WORK = sys.argv[1:4]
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
    """The expressions these steps use: a chain of ||, a comparison with a string."""
    for part in expr.split("||"):
        part = part.strip()
        if part == "toJSON(inputs)":
            value = json.dumps(inputs)
        elif part[0] == "'":
            value = part[1:-1]
        elif part.startswith("inputs."):
            value = inputs[part[7:]]
        else:
            step, output = re.fullmatch(r"steps\.([\w-]+)\.outputs\.([\w-]+)", part).groups()
            value = outputs.get(step, {}).get(output, "")
        if value:
            break
    return str(value).lower() if isinstance(value, bool) else str(value)


def read_outputs(path):
    values, lines = {}, open(path, encoding="utf-8").read().split("\n")
    while lines:
        line = lines.pop(0)
        if "<<" in line:
            name, delimiter = line.split("<<", 1)
            value = []
            while lines[0] != delimiter:
                value.append(lines.pop(0))
            lines.pop(0)
            values[name] = "\n".join(value)
        elif line:
            name, _, values[name] = line.partition("=")
    return values


def run(workflow, linter, given):
    """Every step up to the linter. Returns the exit status, the files and options the
    linter was given, the outputs of all steps, the summary and the log."""
    doc = yaml.safe_load(open(os.path.join(WORKFLOWS, workflow), encoding="utf-8"))
    declared = doc[True]["workflow_call"]["inputs"]
    assert not set(given) - set(declared), given
    inputs = {name: given.get(name, spec["default"]) for name, spec in declared.items()}
    outputs, log, rc, calls = {}, "", 0, os.path.join(WORK, "calls")
    summary = os.path.join(WORK, "summary")
    for path in (calls, summary):
        open(path, "wb").close()
    for step in next(iter(doc["jobs"].values()))["steps"]:
        condition = step.get("if", "")
        if "run" not in step or (rc and condition != "always()"):
            continue
        if "no-files" in condition:
            no_files = next(o["no-files"] for o in outputs.values() if "no-files" in o)
            if (no_files == "true") != ("== 'true'" in condition):
                continue
        output = os.path.join(WORK, "output")
        open(output, "wb").close()
        env = dict(os.environ, GITHUB_OUTPUT=output, GITHUB_STEP_SUMMARY=summary, STUB_LOG=calls)
        for name, value in (step.get("env") or {}).items():
            env[name] = EXPR.sub(lambda m: evaluate(m[1], inputs, outputs), str(value))
        script = os.path.join(WORK, "step.sh")
        with open(script, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(EXPR.sub(lambda m: evaluate(m[1], inputs, outputs), step["run"]))
        result = subprocess.run([BASH, "--noprofile", "--norc", "-eo", "pipefail", script], cwd=TREE, env=env,
                                capture_output=True)
        log += (result.stdout + result.stderr).decode("utf-8", "replace")
        rc = rc or result.returncode
        outputs[step.get("id", step["name"])] = read_outputs(output)
    arguments = open(calls, encoding="utf-8").read().splitlines()
    files = sorted({a for a in arguments if a.startswith((".", "/"))})
    # hadolint takes the value of an option as an argument of its own
    options = [a for a in arguments if not a.startswith((".", "/", "--format")) and a not in ("json", "tty")]
    merged = {name: value for o in outputs.values() for name, value in o.items()}
    return rc, files, options, merged, open(summary, encoding="utf-8").read(), log


def case(label, given, files, options=None, warning=None):
    rc, got, got_options, outputs, _, log = run(WORKFLOW, LINTER, given)
    files = sorted("./" + f for f in files)
    ok = (rc == 0 and got == files and outputs.get("files-checked") == str(len(files))
          and outputs.get("passed") == "true" and (options is None or got_options[:len(options)] == options)
          and (("::warning" in log and warning in log) if warning else "::warning" not in log))
    check(label, ok, f"exit {rc}, files-checked {outputs.get('files-checked')}", f"expected files {files}",
          f"got files      {got}", f"options {got_options}", *log.splitlines()[-4:])


def rejected(name):
    for value in ('["a"', '{"a": 1}', '"a"', "[1]", '["a\\nb"]'):
        rc, files, _, _, summary, log = run(WORKFLOW, LINTER, {name: value})
        check(f"{name}: {value} stops the run", rc != 0 and not files and f"::error title={name}::" in log
              and "Validation Passed" not in summary, f"exit {rc}, files {files}", *log.splitlines()[-3:])


def tree(name, files):
    root = os.path.join(WORK, name)
    for path in files:
        os.makedirs(os.path.dirname(os.path.join(root, path)), exist_ok=True)
        open(os.path.join(root, path), "w").close()
    return root


WORKFLOW, LINTER = "modules-validate-shellscript.yml", "shellcheck"
SCRIPTS = ["run.sh", "my scripts/do it.sh", "tests/unit.sh", "tests/fixtures/bad.sh", "tests/fixtures/deep/er.sh"]
TREE = tree("scripts", SCRIPTS + ["share/completion/tool.bash", "share/completion/my tool.bash", "share/a.sh.tpl",
                                  "node_modules/m/m.sh", "README.md"])
NO_FIXTURES = SCRIPTS[:3]

print(f"{WORKFLOW}: exclude-patterns")
case("no list input: every .sh file outside node_modules", {}, SCRIPTS)
for value in ("tests/fixtures/**", '["tests/fixtures/**"]', "**/fixtures/**", "./tests/fixtures/", "\ntests/fixtures/**\n"):
    case(f"{value!r}", {"exclude-patterns": value}, NO_FIXTURES)
for value in ("tests/unit.sh, tests/fixtures/**", "tests/unit.sh\ntests/fixtures/**\n",
              '["tests/unit.sh", "tests/fixtures/**"]'):
    case(f"{value!r}", {"exclude-patterns": value}, NO_FIXTURES[:2])
case("a pattern with a space", {"exclude-patterns": "my scripts/*"}, [SCRIPTS[0]] + SCRIPTS[2:])

print(f"{WORKFLOW}: additional-files")
for value, found in (("share/completion/tool.bash", ["tool.bash"]), ('["share/completion/tool.bash"]', ["tool.bash"]),
                     ("./share/completion/tool.bash", ["tool.bash"]), ("share/completion/my tool.bash", ["my tool.bash"]),
                     ("*.bash", ["tool.bash", "my tool.bash"]), ("share/**/*.bash", ["tool.bash", "my tool.bash"]),
                     ("share/completion/**/tool.bash", ["tool.bash"]), ("**/tool.bash", ["tool.bash"])):
    case(f"{value!r}", {"additional-files": value}, SCRIPTS + ["share/completion/" + f for f in found])
case("two entries", {"additional-files": "*.sh.tpl, share/completion/tool.bash"},
     SCRIPTS + ["share/a.sh.tpl", "share/completion/tool.bash"])
case("a path outside of scan-paths", {"additional-files": "share/a.sh.tpl", "scan-paths": "tests"},
     SCRIPTS[2:] + ["share/a.sh.tpl"])
case("* does not cross a directory", {"additional-files": "share/*"}, SCRIPTS + ["share/a.sh.tpl"])
case("a file that is found already counts once", {"additional-files": "tests/unit.sh"}, SCRIPTS)
case("a missing file is reported", {"additional-files": "share/completion/gone.bash"}, SCRIPTS,
     warning="share/completion/gone.bash")
case("a pattern without a match is reported", {"additional-files": "*.zsh"}, SCRIPTS, warning="*.zsh")
case("exclude-patterns apply as well", {"additional-files": "share/completion/tool.bash", "exclude-patterns": "share/**"},
     SCRIPTS, warning="share/completion/tool.bash")

print(f"{WORKFLOW}: scan paths")
case("scan-paths as plain text", {"scan-paths": "my scripts\nrun.sh"}, SCRIPTS[:2])
case("scan-paths as JSON", {"scan-paths": '["my scripts/", "run.sh"]'}, SCRIPTS[:2])
case("overlapping scan-paths count a file once", {"scan-paths": "tests, ./tests/unit.sh"}, SCRIPTS[2:])
case("an empty array is no scan-paths", {"scan-paths": "[]", "scan-directory": "tests"}, SCRIPTS[2:])
case("scan-directory with a space", {"scan-directory": "my scripts"}, SCRIPTS[1:2])
case("two directories in scan-directory", {"scan-directory": "tests share"}, SCRIPTS[2:])
case("a glob in scan-directory", {"scan-directory": "te*"}, SCRIPTS[2:])
case("a missing path is reported", {"scan-paths": "tests, gone"}, SCRIPTS[2:], warning="'gone'")

print(f"{WORKFLOW}: options")
for value in ("SC1091,SC2034", "SC1091\nSC2034", '["SC1091", "SC2034"]'):
    case(f"exclude-codes {value!r}", {"exclude-codes": value, "external-sources": False}, SCRIPTS,
         ["--severity=warning", "--exclude=SC1091,SC2034"])
case("enable-optional as plain text", {"enable-optional": "require-variable-braces, deprecate-which"}, SCRIPTS,
     ["--severity=warning", "--external-sources", "--enable=require-variable-braces,deprecate-which"])
case("empty arrays add no option", {"exclude-codes": "[]", "enable-optional": "[]", "shell-dialect": "bash"}, SCRIPTS,
     ["--severity=warning", "--shell=bash", "--external-sources", "--severity=warning"])

print(f"{WORKFLOW}: unusable values")
for name in ("exclude-patterns", "additional-files", "scan-paths", "exclude-codes", "enable-optional"):
    rejected(name)

WORKFLOW, LINTER = "modules-validate-dockerfile.yml", "hadolint"
FILES = ["Dockerfile", "my service/Dockerfile", "web/Dockerfile.dev", "web/app.Dockerfile"]
TREE = tree("dockerfiles", FILES + ["vendor/lib/Dockerfile", "web/Containerfile", "web/lint config.yaml"])
print(f"{WORKFLOW}: files")
case("no list input: every Dockerfile outside vendor", {}, FILES)
case("scan-paths as plain text", {"scan-paths": "my service, web"}, FILES[1:])
case("scan-paths as JSON", {"scan-paths": '["my service/", "Dockerfile"]'}, FILES[:2])
case("vendor as scan path", {"scan-paths": '["vendor/lib"]'}, ["vendor/lib/Dockerfile"])
case("not recursive", {"recursive": False}, FILES[:1])
for value in ("Dockerfile, Containerfile", "Dockerfile\nContainerfile", '["Dockerfile", "Containerfile"]'):
    case(f"dockerfile-patterns {value!r}", {"dockerfile-patterns": value}, FILES[:2] + ["web/Containerfile"])
case("a pattern with a slash is reported", {"dockerfile-patterns": "web/Dockerfile.dev, Dockerfile"}, FILES[:2],
     warning="web/Dockerfile.dev")

print(f"{WORKFLOW}: options")
for name, option in (("ignore-rules", "--ignore"), ("trusted-registries", "--trusted-registry"),
                     ("override-error", "--error"), ("override-warning", "--warning"), ("override-info", "--info"),
                     ("override-style", "--style")):
    for value in ("one, two", '["one", "two"]'):
        case(f"{name} {value!r}", {name: value}, FILES,
             ["--failure-threshold", "warning", option, "one", option, "two"])
case("config-file with a space", {"config-file": "web/lint config.yaml"}, FILES,
     ["--failure-threshold", "warning", "--config", "web/lint config.yaml"])
case("a missing config-file is reported", {"config-file": "gone.yaml"}, FILES, warning="gone.yaml")
summary = run(WORKFLOW, LINTER, {"ignore-rules": "DL3008\nDL3013"})[4]
check("the summary names the ignored rules in one row", "| **Ignored Rules** | `DL3008, DL3013` |" in summary.splitlines(),
      *[line for line in summary.splitlines() if "Ignored" in line])

print(f"{WORKFLOW}: unusable values")
for name in ("scan-paths", "dockerfile-patterns", "ignore-rules", "trusted-registries", "override-error",
             "override-warning", "override-info", "override-style"):
    rejected(name)

print()
print("all checks passed" if failed == 0 else f"{failed} check(s) failed")
sys.exit(1 if failed else 0)
PYEOF
