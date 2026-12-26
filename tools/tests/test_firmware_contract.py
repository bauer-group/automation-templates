"""Contract of the firmware templates: what is the same in all of them stays the same.

Four build templates and one release workflow share inputs, job ids, step ids, cache
rules and the handling of the signing key. This test compares each file with the tables
below and with its documentation page. A change of a table is a change of the contract.

The first part checks the real files. The second part breaks copies of a small model
template (firmware-fixtures/contract/) and expects each rule to report it.

Run:  python3 -I -X utf8 tools/tests/test_firmware_contract.py   (needs PyYAML, no pytest)
      pytest tools/tests/                                        (also works)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Tuple

import yaml

ROOT = Path(__file__).resolve().parents[2]
MODEL = Path(__file__).resolve().parent / "firmware-fixtures" / "contract"

# --- The contract ----------------------------------------------------------------------------

E, S, P, Z = BUILDS = ("esp32-build", "stm32-build", "platformio-build", "zephyr-build")
RELEASE = "firmware-release"
TEMPLATES = (*BUILDS, RELEASE)


class Input(NamedTuple):
    name: str
    type: str
    default: str
    templates: Tuple[str, ...]
    description: str


COMMON_INPUTS = (
    Input("project-path", "string", ".", BUILDS,
          "Directory of the firmware project in the repository. Every other path is relative to it"),
    Input("project-name", "string", "", BUILDS,
          "Name in file and artifact names: letters, digits, dot, underscore, hyphen, at most 64. "
          "Empty: last part of project-path, or the repository name"),
    Input("version", "string", "", BUILDS,
          "Firmware version, for example 1.4.0. Empty: the tag without v, otherwise a development version"),
    Input("build-args", "string", "", (E, S, Z), "Extra CMake arguments. Quotes group words, nothing is executed"),
    Input("pre-build-command", "string", "", BUILDS,
          "Command to run in project-path before each build and test, for example a code generator"),
    Input("host-tests", "string", "", BUILDS,
          "Host tests to run. ESP32 and Zephyr: directory, relative to project-path. STM32: CMake preset. "
          "PlatformIO: JSON list of environments. Empty: none"),
    Input("coverage-minimum", "number", "0", (S, Z), "Minimum line coverage of the host tests in percent. 0: report only"),
    Input("simulation-tests", "string", "", (E, S, Z),
          "Test file or directory for the simulator, relative to project-path. Empty: none"),
    Input("simulation-builds", "string", "[]", (E, S, Z), "JSON list of the build names to simulate. Empty list: all"),
    Input("size-budget", "string", "", BUILDS,
          "One limit per line, for example FLASH=90%, RAM=60K or Debug/FLASH=98%. Over the limit fails the build"),
    Input("static-analysis", "boolean", "true", BUILDS,
          "Run cppcheck on the files of the project. Errors and warnings fail the build"),
    Input("static-analysis-exclude", "string", "", BUILDS,
          "Files that the static analysis leaves out: one pattern per line, relative to project-path"),
    Input("sbom", "boolean", "true", (E, Z), "Create a software bill of materials (SBOM) for each build"),
    Input("signing-public-key", "string", "", (E, Z),
          "Public key as a PEM file, relative to project-path, or as PEM text. Not empty: release builds are signed"),
    Input("signing-environment", "string", "", (E, Z),
          "GitHub environment of the signing job, for approvals and environment secrets"),
    Input("submodules", "string", "recursive", BUILDS, "Submodules to check out: recursive, true or false"),
    Input("artifact-retention-days", "number", "30", BUILDS, "Days to keep the uploaded artifacts"),
    Input("runs-on", "string", "ubuntu-24.04", TEMPLATES, "Runner label, or a JSON array of labels"),
    Input("timeout-minutes", "number", "45", BUILDS, "Time limit in minutes for each build, test and simulation job"),
)

# Name -> (type, default). None: required
OWN_INPUTS: Dict[str, Dict[str, Tuple[str, Optional[str]]]] = {
    E: {"idf-version": ("string", None), "targets": ("string", None), "configs": ("string", '["default"]'),
        "emulator": ("string", "auto")},
    S: {"toolchain-version": ("string", None), "toolchain-sha256": ("string", ""), "presets": ("string", '["Release"]')},
    P: {"platformio-version": ("string", "6.2.0"), "environments": ("string", "[]")},
    Z: {"boards": ("string", None), "configs": ("string", '["default"]'), "application-path": ("string", "app"),
        "toolchains": ("string", '["arm-zephyr-eabi"]'), "west-manifest": ("string", "west.yml"),
        "mcuboot": ("boolean", "false")},
    RELEASE: {"tag": ("string", None), "version": ("string", ""), "artifact-pattern": ("string", "firmware-*@*"),
              "attach-symbols": ("boolean", "true"), "attest": ("boolean", "true"), "dry-run": ("boolean", "false"),
              "timeout-minutes": ("number", "15")},
}

OUTPUTS = ("version", "project", "builds", "release-build", "artifact-pattern")
RELEASE_OUTPUTS = ("release-url", "assets", "attested", "published")
SECRET = "FIRMWARE_SIGNING_KEY_PEM"
SIGNING = (E, Z)

# Step ids per job. The failure tests of the demos run single steps by their id.
STEPS = {
    "prepare": ("plan", "project"),
    "build": ("pre-build", "build", "verify", "size", "package", "size-budget", "static-analysis"),
    "host-tests": ("pre-build", "host-tests"),
    "simulation": ("simulation",),
    "sign": ("sign", "verify-signature", "resign"),
    "gate": ("gate",),
}
JOBS = {
    E: ("prepare", "build", "host-tests", "simulation", "sign", "gate"),
    S: ("prepare", "build", "host-tests", "simulation", "gate"),
    P: ("prepare", "build", "host-tests", "gate"),
    Z: ("prepare", "build", "host-tests", "simulation", "sign", "gate"),
    RELEASE: ("release",),
}
MORE_STEPS = {(Z, "build"): ("bootloader",), (S, "host-tests"): ("coverage",), (Z, "host-tests"): ("coverage",),
              (RELEASE, "release"): ("assemble", "check", "attest", "publish")}
TIMEOUTS = {"prepare": "10", "sign": "15", "gate": "5"}      # the others: the input

RUNNER = "${{ startsWith(inputs.runs-on, '[') && fromJSON(inputs.runs-on) || inputs.runs-on }}"
SAVE_CONDITION = ("github.ref_type == 'branch' && (github.event_name == 'schedule' || "
                  "(contains(fromJSON('[\"push\",\"workflow_dispatch\"]'), github.event_name) && "
                  "github.ref_name == github.event.repository.default_branch))")
# Signs only what passed every configured test. A job that reached its time limit has the result cancelled, and
# !cancelled() does not see it (run 52025232002).
SIGN_CONDITION = ("!cancelled() && needs.build.result == 'success' && !contains(needs.*.result, 'failure') && "
                  "!contains(needs.*.result, 'cancelled') && inputs.signing-public-key != '' && "
                  "needs.prepare.outputs.release-build == 'true'")

# The first steps of every job. The second and third follow the checkout of the caller, if there is one.
CLEAN = {"name": "🧹 Clean Working Directories", "shell": "bash", "run": """\
set -euo pipefail
rm -rf firmware-tools-checkout firmware-build firmware-out firmware-simulation firmware-reports \\
  firmware-baseline firmware-cache firmware-in firmware-release
"""}
GET = {"name": "🧰 Get Firmware Tools", "uses": "actions/checkout@v7", "with": {
    "repository": "${{ job.workflow_repository }}", "ref": "${{ job.workflow_sha }}", "path": "firmware-tools-checkout",
    "sparse-checkout": ".github/firmware", "persist-credentials": "false"}}
LOAD = {"name": "🧰 Load Firmware Tools", "shell": "bash", "run": """\
set -euo pipefail
rm -rf "$RUNNER_TEMP/firmware-tools"
mv firmware-tools-checkout "$RUNNER_TEMP/firmware-tools"
echo "FIRMWARE_TOOLS=$RUNNER_TEMP/firmware-tools/.github/firmware" >> "$GITHUB_ENV"
"""}

# The last steps of the job prepare. Two projects with the same name would replace each other's artifacts.
REGISTER = [
    {"name": "📤 Register Project", "uses": "actions/upload-artifact@v7", "with": {
        "name": "project-${{ steps.plan.outputs.project }}@${{ job.check_run_id }}", "path": "firmware-out/project.json",
        "if-no-files-found": "error", "overwrite": "true", "retention-days": "30"}},
    {"name": "📥 Get Projects of This Run", "uses": "actions/download-artifact@v8", "with": {
        "pattern": "project-${{ steps.plan.outputs.project }}@*", "path": "firmware-in"}},
    {"name": "🔍 Check Project Name", "id": "project",
     "run": 'python3 -I "$FIRMWARE_TOOLS/firmware.py" check-project --own firmware-out/project.json --dir firmware-in'},
]

# Inputs with a path. host-tests is a path only in two templates.
PATHS = {"simulation-tests", "signing-public-key", "static-analysis-exclude", "application-path", "west-manifest"}
HOST_TESTS_PATH = (E, Z)
# Names that build tools read for their own purposes
RESERVED_NAMES = {"VERSION", "BOARD", "TARGET", "PLATFORM", "CONFIG", "ARCH"}


# --- Reading a template ----------------------------------------------------------------------

def load(text: str) -> Dict[str, Any]:
    # BaseLoader: every value stays the text that is in the file
    return yaml.load(text, Loader=yaml.BaseLoader)


def steps_of(workflow: Dict[str, Any]) -> Iterator[Tuple[str, Dict[str, Any], Dict[str, Any], str]]:
    """(job id, job, step, place for a message)"""
    for job_id, job in workflow["jobs"].items():
        for number, step in enumerate(job.get("steps") or [], 1):
            yield job_id, job, step, f"{job_id}, step {number} ({step.get('id') or step.get('name')})"


def own_checkout(step: Dict[str, Any]) -> bool:
    """A checkout of something else than the template repository."""
    return step.get("uses", "").startswith("actions/checkout@") and step != GET


def one_line(text: str) -> str:
    return " ".join(text.split())


# --- Rules -------------------------------------------------------------------------------------

def check_interface(name: str, workflow: Dict[str, Any]) -> Iterator[str]:
    call = workflow["on"]["workflow_call"]
    inputs = call.get("inputs") or {}
    own = OWN_INPUTS[name]
    common = {entry.name: entry for entry in COMMON_INPUTS if name in entry.templates and entry.name not in own}
    for missing in [*(common.keys() - inputs.keys()), *(own.keys() - inputs.keys())]:
        yield f"input {missing} is missing"
    for extra in inputs.keys() - common.keys() - own.keys():
        yield f"input {extra} is not in the contract"
    for key, value in inputs.items():
        kind, default = own.get(key) or ((common[key].type, common[key].default) if key in common else (None, None))
        if kind and value.get("type") != kind:
            yield f"input {key} has the type {value.get('type')}, the contract says {kind}"
        if kind and (value.get("required") == "true") != (default is None):
            yield f"input {key}: required does not match the contract"
        if kind and value.get("default") != default:
            yield f"input {key} has the default {value.get('default')!r}, the contract says {default!r}"
        description = one_line(value.get("description") or "")
        if key in common and description != common[key].description:
            yield f"input {key} is described differently than in the contract"
        if not description:
            yield f"input {key} has no description"
        is_path = key in PATHS or (key == "host-tests" and name in HOST_TESTS_PATH)
        if is_path and "relative to project-path" not in description:
            yield f'input {key} is a path, but its description does not say "relative to project-path"'
    expected = RELEASE_OUTPUTS if name == RELEASE else OUTPUTS
    if set(call.get("outputs") or {}) != set(expected):
        yield f"the outputs are not {', '.join(expected)}"
    if set(call.get("secrets") or {}) != ({SECRET} if name in SIGNING else set()):
        yield f"the secrets are not {SECRET if name in SIGNING else 'empty'}"


def check_unused(_: str, workflow: Dict[str, Any]) -> Iterator[str]:
    call = workflow["on"]["workflow_call"]
    text = yaml.safe_dump({key: value for key, value in workflow.items() if key != "on"}, width=10 ** 6)
    outputs = yaml.safe_dump(call.get("outputs") or {}, width=10 ** 6)
    for kind, names in (("input", call.get("inputs") or {}), ("secret", call.get("secrets") or {})):
        for name in names:
            if not re.search(rf"\b{kind}s\.{re.escape(name)}(?![\w-])", text):
                yield f"{kind} {name} is never used"
    for job_id, job in workflow["jobs"].items():
        for name in job.get("outputs") or {}:
            if not re.search(rf"\bneeds\.{job_id}\.outputs\.{re.escape(name)}(?![\w-])", text) and \
                    not re.search(rf"\bjobs\.{job_id}\.outputs\.{re.escape(name)}(?![\w-])", outputs):
                yield f"output {name} of the job {job_id} is never used"


def check_jobs(name: str, workflow: Dict[str, Any]) -> Iterator[str]:
    if workflow.get("permissions") != {"contents": "read"}:
        yield "the workflow does not set permissions: contents: read"
    if ((workflow.get("defaults") or {}).get("run") or {}).get("shell") != "bash":
        yield "the workflow does not set defaults.run.shell: bash"
    if tuple(workflow["jobs"]) != JOBS[name]:
        yield f"the jobs are not {', '.join(JOBS[name])}, in this order"
    release = {"contents": "write", "id-token": "write", "attestations": "write"}
    for job_id, job in workflow["jobs"].items():
        allowed = release if name == RELEASE else {"contents": "read"}
        if job.get("permissions") != allowed:
            yield f"{job_id}: the permissions are not {', '.join(f'{k}: {v}' for k, v in allowed.items())}"
        timeout = TIMEOUTS.get(job_id, "${{ inputs.timeout-minutes }}")
        if job.get("timeout-minutes") != timeout:
            yield f"{job_id}: timeout-minutes is not {timeout}"
        if job.get("runs-on") != RUNNER:
            yield f"{job_id}: runs-on is not the expression for one label or a JSON array"
        strategy = job.get("strategy")
        if strategy and strategy.get("fail-fast") != "false":
            yield f"{job_id}: the matrix has no fail-fast: false"
        found = [step["id"] for step in job.get("steps") or [] if "id" in step]
        for wanted in (*STEPS.get(job_id, ()), *MORE_STEPS.get((name, job_id), ())):
            if wanted not in found:
                yield f"{job_id}: the step id {wanted} is missing"
        # An attestation cannot be deleted, so a release that is refused has to stop before it
        if name == RELEASE and {"check", "attest"} <= set(found) and found.index("check") > found.index("attest"):
            yield f"{job_id}: the step check does not come before attest"
    if "sign" in workflow["jobs"]:
        sign = workflow["jobs"]["sign"]
        if set(sign.get("needs") or ()) != set(workflow["jobs"]) - {"sign", "gate"}:
            yield "sign: does not need all jobs before it"
        if one_line(sign.get("if", "")) != SIGN_CONDITION:
            yield "sign: runs under another condition than the contract"
    if "gate" in workflow["jobs"]:
        gate = workflow["jobs"]["gate"]
        others = set(workflow["jobs"]) - {"gate"}
        if set(gate.get("needs") or ()) != others:
            yield f"gate: does not need all other jobs ({', '.join(sorted(others))})"
        if gate.get("if") != "always()":
            yield "gate: if is not always()"


def check_common_steps(_: str, workflow: Dict[str, Any]) -> Iterator[str]:
    for job_id, job in workflow["jobs"].items():
        steps = job.get("steps") or []
        if steps[:1] != [CLEAN]:
            yield f"{job_id}: does not start with the step {CLEAN['name']} of the contract"
        rest = steps[2:] if len(steps) > 1 and own_checkout(steps[1]) else steps[1:]
        if rest[:2] != [GET, LOAD]:
            yield f"{job_id}: {GET['name']} and {LOAD['name']} are missing, changed or in the wrong place"
        if any(own_checkout(step) and step["with"].get("persist-credentials") != "false" for step in steps):
            yield f"{job_id}: the checkout does not set persist-credentials: false"
        # In this order: when two calls run at the same time, the second one to upload sees both
        if job_id == "prepare" and steps[-len(REGISTER):] != REGISTER:
            yield f"{job_id}: does not end with the steps from {REGISTER[0]['name']} to {REGISTER[-1]['name']} of the contract"


def check_scripts(_: str, workflow: Dict[str, Any]) -> Iterator[str]:
    if "continue-on-error" in yaml.safe_dump(workflow):
        yield "continue-on-error is used, so a failure would not be seen"
    for _job_id, job, step, place in steps_of(workflow):
        body = step.get("run", "")
        if re.search(r"\|\|\s*(true\b|:(\s|$))", body):
            yield f"{place}: || true hides a failure"
        if "${{" in body:
            yield f"{place}: has an expression in run:. Move it to env:"
        commands = [line for line in body.splitlines() if line.strip() and not line.lstrip().startswith("#")]
        if len(commands) > 1 and commands[0] != "set -euo pipefail":
            yield f"{place}: does not start with set -euo pipefail"
        # Inside a job container these give the path of the host. In shell code, $RUNNER_TEMP is right.
        if "container" in job and re.search(r"\$\{\{[^}]*(runner\.temp|github\.workspace)", yaml.safe_dump(step, width=10 ** 6)):
            yield f"{place}: runner.temp and github.workspace are wrong in a job container"
    for scope in (workflow, *workflow["jobs"].values(), *(step for _, _, step, _ in steps_of(workflow))):
        for variable, value in (scope.get("env") or {}).items():
            single = re.fullmatch(r"\$\{\{\s*inputs\.([\w-]+)\s*\}\}", value)
            if single and variable != f"INPUT_{single[1].upper().replace('-', '_')}":
                yield f"{variable}: the input {single[1]} must be passed as INPUT_{single[1].upper().replace('-', '_')}"
            if variable in RESERVED_NAMES:
                yield f"{variable}: other tools read a variable with this name"


def check_artifacts(_: str, workflow: Dict[str, Any]) -> Iterator[str]:
    """A second attempt of a job must replace its artifact. Otherwise the run has two with the same name, and
    download-artifact takes the one with the higher number, which can be the old one (seen in run 52004384691)."""
    for _job_id, _job, step, place in steps_of(workflow):
        if step.get("uses", "").startswith("actions/upload-artifact@") and step["with"].get("overwrite") != "true":
            yield f"{place}: the upload does not set overwrite: true"


def check_caches(_: str, workflow: Dict[str, Any]) -> Iterator[str]:
    for job_id, _job, step, place in steps_of(workflow):
        uses = step.get("uses", "")
        options = step.get("with") or {}
        if job_id in ("sign", "release") and ("cache" in uses or "cache" in options):
            yield f"{place}: a job with a key or write access must not use a cache"
        if not uses.startswith("actions/cache"):
            continue
        if not uses.startswith(("actions/cache/restore@", "actions/cache/save@")):
            yield f"{place}: actions/cache also saves on pull requests. Use restore and save"
        if "/save@" in uses:
            rest = one_line(step.get("if", "")).replace(SAVE_CONDITION, "", 1)
            if SAVE_CONDITION not in one_line(step.get("if", "")) or "||" in rest or "always()" in rest:
                yield f"{place}: saves a cache under another condition than the contract"
        key = options.get("key", "")
        if not re.fullmatch(r"\$\{\{\s*steps\.[^}]+\}\}", key):   # a key that another step made
            if not key.startswith("firmware-"):
                yield f"{place}: the cache key does not start with firmware-"
            if re.search(r"[^/]\$\{\{|\}\}[^/]", key):
                yield f"{place}: the parts of the cache key are not separated by /"
        for prefix in options.get("restore-keys", "").split("\n"):
            if prefix and (not prefix.startswith("firmware-") or not prefix.endswith("/")
                           or re.search(r"[^/]\$\{\{|\}\}[^/]", prefix)):
                yield f"{place}: the restore prefix {prefix} must have / between its parts and at its end"
        if re.search(r"(^|/)\.west(/|\s|$)", options.get("path", ""), re.M):
            yield f"{place}: .west must not be cached, it stops west init"


def check_secrets(name: str, workflow: Dict[str, Any]) -> Iterator[str]:
    for scope, place in [(workflow, "the workflow"), *((job, job_id) for job_id, job in workflow["jobs"].items())]:
        rest = {key: value for key, value in scope.items() if key not in ("on", "jobs", "steps")}
        if re.search(r"\bsecrets\b|github\.token|GH_TOKEN", yaml.safe_dump(rest)):
            yield f"{place}: a secret or token is visible to all steps"
    for job_id, _job, step, place in steps_of(workflow):
        text = yaml.safe_dump(step, width=10 ** 6)
        if re.search(r"\bsecrets\.", text) and (job_id, step.get("id")) != ("sign", "sign"):
            yield f"{place}: only the step sign may use a secret"
        if "github.token" in text and (name, step.get("id")) not in ((RELEASE, "check"), (RELEASE, "publish")):
            yield f"{place}: only the steps check and publish of the release may use the token"
        variables = step.get("env") or {}
        if "GH_TOKEN" in variables and variables.get("GH_REPO") != "${{ github.repository }}":
            yield f"{place}: GH_TOKEN without GH_REPO, gh would look for a checkout"
    for job_id in ("sign", "release"):
        job = workflow["jobs"].get(job_id)
        if not job:
            continue
        if job.get("cache-mode") != "none":
            yield f"{job_id}: does not set cache-mode: none"
        if any(own_checkout(step) for step in job["steps"]):
            yield f"{job_id}: checks out the code of the caller"
    if "sign" in workflow["jobs"] and workflow["jobs"]["sign"].get("environment") != "${{ inputs.signing-environment }}":
        yield "sign: environment is not the input signing-environment"


RULES = (check_interface, check_unused, check_jobs, check_common_steps, check_scripts, check_artifacts, check_caches,
         check_secrets)


def check_template(name: str, text: str) -> List[str]:
    workflow = load(text)
    return [message for rule in RULES for message in rule(name, workflow)]


# --- Documentation, demos, copies ------------------------------------------------------------------

def input_rows(page: str) -> Iterator[Tuple[str, str, Optional[str]]]:
    """(name, type, default) of the tables that start with Input, Type, Default. None: required."""
    inside = False
    for line in page.splitlines():
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))] if line.startswith("|") else []
        if cells[:3] == ["Input", "Type", "Default"]:
            inside = True
        elif not cells:
            inside = False
        elif inside and not cells[0].startswith("-"):
            default = cells[2].replace("\\|", "|")
            yield cells[0].strip("`"), cells[1].strip("`"), \
                None if "required" in default else "" if default == "empty" else default.strip("`")


def check_page(name: str, page: str) -> List[str]:
    """The page of a template documents its own inputs, and nothing else about an input is wrong."""
    known = {entry.name: (entry.type, entry.default) for entry in COMMON_INPUTS if name in entry.templates}
    known.update(OWN_INPUTS[name])
    rows = {row[0]: row[1:] for row in input_rows(page)}
    messages = [f"input {missing} is not in a table" for missing in OWN_INPUTS[name].keys() - rows.keys()]
    for key, value in rows.items():
        if key not in known:
            messages.append(f"the input {key} does not exist")
        elif value != known[key]:
            messages.append(f"input {key} is documented as {value}, the contract says {known[key]}")
    return messages


def check_overview(page: str) -> List[str]:
    rows = {row[0]: row[1:] for row in input_rows(page)}
    return [f"common input {entry.name}: {rows.get(entry.name, 'missing')}, the contract says {(entry.type, entry.default)}"
            for entry in COMMON_INPUTS if rows.get(entry.name) != (entry.type, entry.default)]


def check_demo(text: str) -> List[str]:
    messages = []
    workflow = load(text)
    if "continue-on-error" in yaml.safe_dump(workflow):
        messages.append("continue-on-error is used, so a failure would not be seen")
    for job_id, job in workflow["jobs"].items():
        called = re.fullmatch(r"\./\.github/workflows/([\w-]+)\.yml", job.get("uses", ""))
        options = job.get("with") or {}
        project = options.get("project-path", ".").strip("/")
        if not called or called[1] not in BUILDS or project == ".":
            continue
        for name in (*PATHS, *(["host-tests"] if called[1] in HOST_TESTS_PATH else [])):
            for line in options.get(name, "").splitlines():
                if line.strip().removeprefix("./").startswith(project + "/"):
                    messages.append(f"{job_id}: {name} repeats the project-path {project}")
    return messages


def check_copies(paths: List[Path]) -> List[str]:
    """All files of one name have the same content."""
    first: Dict[str, Path] = {}
    messages = []
    for path in sorted(paths):
        other = first.setdefault(path.name, path)
        if path.read_text(encoding="utf-8") != other.read_text(encoding="utf-8"):
            messages.append(f"{path} differs from {other}")
    return messages


# --- First part: the real files --------------------------------------------------------------------

def read(path: str) -> str:
    file = ROOT / path
    assert file.exists(), f"{path} does not exist"
    return file.read_text(encoding="utf-8")


def none(messages: List[str]) -> None:
    assert not messages, "\n       ".join(messages)


def real_copies() -> None:
    paths = [path for name in ("ringbuf.c", "ringbuf.h") for path in (ROOT / "demos").glob(f"*/**/{name}")
             if not {"build", ".pio", "managed_components"} & set(path.parts)]
    projects = {path.relative_to(ROOT / "demos").parts[0] for path in paths}
    missing = {"esp32", "stm32", "platformio", "zephyr"} - projects
    assert not missing, f"no ringbuf in demos/: {', '.join(sorted(missing))}"
    none(check_copies(paths))


def real_empty_key() -> None:
    """The caller has to pass the key even if it is stored in the environment, so both templates say that."""
    messages = []
    for name in (E, Z):
        steps = load(read(f".github/workflows/{name}.yml"))["jobs"]["sign"]["steps"]
        messages += re.findall(r'"(The secret FIRMWARE_SIGNING_KEY_PEM is empty\..*)"',
                               next(step["run"] for step in steps if step.get("id") == "sign"))
    assert len(messages) == 2 and messages[0] == messages[1], f"the messages differ: {messages}"
    assert "must pass it under secrets:" in messages[0], messages[0]
    assert messages[0] in read("docs/secrets-reference.md"), "docs/secrets-reference.md has another message"


def real_requirements() -> None:
    text = read(".github/firmware/requirements/zephyr-mcuboot.txt")
    packages = sorted(re.findall(r"^([\w.-]+)==", text, re.M))
    assert packages == ["cbor2", "imgtool"], f"zephyr-mcuboot.txt must contain cbor2 and imgtool only, not {packages}"


# --- Second part: every rule reports a broken copy of the model -------------------------------------

# (template, old text, new text, expected message). The old text is replaced once.
FIRST_JOB = "    runs-on: " + RUNNER + "\n    timeout-minutes: 10\n    permissions:\n      contents: read\n"
BROKEN = [
    (E, "        default: 'recursive'", "        default: 'true'", "input submodules has the default 'true'"),
    (E, "        type: number", "        type: string", "input artifact-retention-days has the type string"),
    (E, "Days to keep the uploaded artifacts", "Days", "artifact-retention-days is described differently"),
    (E, "Test file or directory for the simulator, relative to project-path.", "Test file.",
     'does not say "relative to project-path"'),
    (E, "      idf-version:\n        description: 'Own input'", "      idf-version:\n        description: ''",
     "input idf-version has no description"),
    (E, "      emulator:", "      simulator:", "input emulator is missing"),
    (E, "      emulator:", "      simulator:", "input simulator is not in the contract"),
    (E, "        required: true", "        required: false", "required does not match the contract"),
    (E, "      release-build:\n        description", "      is-release:\n        description", "the outputs are not version"),
    (E, "    secrets:\n      FIRMWARE_SIGNING_KEY_PEM:", "    secrets:\n      SIGNING_KEY:", "the secrets are not FIRMWARE_SIGNING"),
    (E, "          submodules: ${{ inputs.submodules }}\n", "", None),      # still used in the other jobs
    (E, "          INPUT_BUILD_ARGS: ${{ inputs.build-args }}\n", "", "input build-args is never used"),
    (E, "      FIRMWARE_KEY_TYPE: ${{ needs.prepare.outputs.public-key-type }}\n", "",
     "output public-key-type of the job prepare is never used"),
    (E, "\npermissions:\n  contents: read\n", "\n", "the workflow does not set permissions"),
    (E, "\ndefaults:\n  run:\n    shell: bash\n", "\n", "does not set defaults.run.shell"),
    (E, "\n  host-tests:\n", "\n  unit-tests:\n", "the jobs are not prepare, build, host-tests"),
    (E, FIRST_JOB, FIRST_JOB.replace("contents: read", "contents: write"), "prepare: the permissions are not contents: read"),
    (E, FIRST_JOB, FIRST_JOB.replace("    permissions:\n      contents: read\n", ""), "prepare: the permissions are not"),
    (E, FIRST_JOB, FIRST_JOB.replace("    timeout-minutes: 10\n", ""), "prepare: timeout-minutes is not 10"),
    (E, FIRST_JOB, FIRST_JOB.replace(RUNNER, "${{ inputs.runs-on }}"), "prepare: runs-on is not the expression"),
    (E, "      fail-fast: false\n", "", "build: the matrix has no fail-fast: false"),
    (E, "        id: size-budget\n", "        id: budget\n", "build: the step id size-budget is missing"),
    (E, "needs: [prepare, build, host-tests, simulation, sign]", "needs: [prepare, build, host-tests, sign]",
     "gate: does not need all other jobs"),
    (E, "    if: always()", "    if: success()", "gate: if is not always()"),
    (E, "!contains(needs.*.result, 'cancelled') && ", "", "sign: runs under another condition"),
    (E, " && !contains(needs.*.result, 'failure')", "", "sign: runs under another condition"),
    (E, "needs: [prepare, build, host-tests, simulation]", "needs: [prepare, build, host-tests]",
     "sign: does not need all jobs before it"),
    (E, " firmware-in firmware-release\n", " firmware-in\n", "prepare: does not start with the step"),
    (E, "          ref: ${{ job.workflow_sha }}", "          ref: main", "prepare: 🧰 Get Firmware Tools and"),
    (E, "          submodules: ${{ inputs.submodules }}\n          persist-credentials: false\n",
     "          submodules: ${{ inputs.submodules }}\n", "does not set persist-credentials: false"),
    (E, "        id: build\n", "        id: build\n        continue-on-error: true\n", "continue-on-error is used"),
    (E, "echo size", "echo size || true", "|| true hides a failure"),
    (E, "echo size", "'echo size || :'", "|| true hides a failure"),
    (E, "echo size", 'echo "${{ github.sha }}"', "has an expression in run:"),
    (E, "          set -euo pipefail\n          echo \"$MATRIX_TARGET", "          echo a\n          echo \"$MATRIX_TARGET",
     "does not start with set -euo pipefail"),
    (E, "          path: firmware-out/\n", "          path: ${{ runner.temp }}/firmware-out/\n", "are wrong in a job container"),
    (E, "          INPUT_BUILD_ARGS: ${{ inputs.build-args }}", "          BUILD_ARGS: ${{ inputs.build-args }}",
     "build-args must be passed as INPUT_BUILD_ARGS"),
    (E, "          MATRIX_TARGET: ${{ matrix.target }}", "          TARGET: ${{ matrix.target }}", "TARGET: other tools read"),
    (E, "          overwrite: true\n", "", "the upload does not set overwrite: true"),
    (E, "@${{ job.check_run_id }}", "", "prepare: does not end with the steps from 📤 Register Project"),
    (E, "          pattern: project-${{ steps.plan.outputs.project }}@*", "          pattern: project-*",
     "prepare: does not end with the steps from 📤 Register Project"),
    (E, "        id: project\n", "        id: names\n", "prepare: the step id project is missing"),
    (E, "actions/cache/restore@v6", "actions/cache@v6", "actions/cache also saves on pull requests"),
    (E, SAVE_CONDITION, "github.ref_type == 'branch'", "saves a cache under another condition"),
    (E, SAVE_CONDITION, SAVE_CONDITION + " || always()", "saves a cache under another condition"),
    (E, SAVE_CONDITION, "matrix.id != '' && " + SAVE_CONDITION, None),
    (E, "key: firmware-size/", "key: size/", "does not start with firmware-"),
    (E, "key: firmware-size/${{ needs.prepare.outputs.project }}/", "key: firmware-size-${{ needs.prepare.outputs.project }}/",
     "are not separated by /"),
    (E, "${{ matrix.id }}/\n\n", "${{ matrix.id }}\n\n", "the restore prefix"),
    (E, "          path: firmware-cache/ccache", "          path: |\n            zephyr\n            .west", ".west must not be"),
    (E, '        id: verify-signature\n        run: echo verify\n',
     "        id: verify-signature\n        uses: actions/cache/restore@v6\n        with:\n          key: firmware-x\n",
     "a job with a key or write access must not use a cache"),
    (E, "        id: resign\n        run: echo resign\n",
     "        id: resign\n        uses: actions/setup-python@v7\n        with:\n          cache: pip\n", "must not use a cache"),
    (E, "    cache-mode: none\n", "", "sign: does not set cache-mode: none"),
    (E, "        id: verify-signature\n        run: echo verify\n",
     "        id: verify-signature\n        uses: actions/checkout@v7\n        with:\n          persist-credentials: false\n",
     "sign: checks out the code of the caller"),
    (E, "        id: resign\n", "        id: resign\n        env:\n          KEY: ${{ secrets.FIRMWARE_SIGNING_KEY_PEM }}\n",
     "only the step sign may use a secret"),
    (E, "    environment: ${{ inputs.signing-environment }}\n",
     "    environment: ${{ inputs.signing-environment }}\n    env:\n      KEY: ${{ secrets.FIRMWARE_SIGNING_KEY_PEM }}\n",
     "sign: a secret or token is visible to all steps"),
    (E, "    environment: ${{ inputs.signing-environment }}\n", "", "environment is not the input signing-environment"),
    (E, "        id: size\n", "        id: size\n        env:\n          GH_REPO: ${{ github.repository }}\n"
     "          GH_TOKEN: ${{ github.token }}\n", "only the steps check and publish of the release"),
    (RELEASE, "          GH_REPO: ${{ github.repository }}\n", "", "GH_TOKEN without GH_REPO"),
    (RELEASE, "    cache-mode: none\n", "", "release: does not set cache-mode: none"),
    (RELEASE, "      id-token: write\n", "", "release: the permissions are not contents: write"),
    (RELEASE, "        id: assemble\n", "        id: collect\n", "release: the step id assemble is missing"),
    (RELEASE, "        id: attest\n", "        id: check\n", "release: the step id attest is missing"),
    (RELEASE, '      - name: "🔍 Check Release"\n',
     '      - name: "🔐 Early"\n        id: attest\n        run: echo early\n\n      - name: "🔍 Check Release"\n',
     "release: the step check does not come before attest"),
    (RELEASE, "        default: 'firmware-*@*'", "        default: 'firmware-*'", "input artifact-pattern has the default"),
]


def model(name: str) -> str:
    return (MODEL / f"{name}.yml").read_text(encoding="utf-8")


def model_is_clean() -> None:
    for name in (E, RELEASE):
        none(check_template(name, model(name)))


def broken_model(name: str, old: str, new: str, expected: Optional[str]) -> None:
    text = model(name)
    assert old in text, f"the model does not contain {old!r}"
    messages = check_template(name, text.replace(old, new, 1))
    if expected is None:
        none(messages)
    else:
        assert any(expected in message for message in messages), f"expected {expected!r}, got {messages}"


PAGE = """\
| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `idf-version` | string | **required** | Version |
| `targets` | string | **required** | Chips |
| `configs` | string | `["default"]` | Layers |
| `emulator` | string | `auto` | `qemu` \\| `esp-emu` |

| Other | Table |
| --- | --- |
| `nothing` | here |
"""


def pages() -> None:
    none(check_page(E, PAGE))
    none(check_page(E, PAGE.replace("| Other", "| Input | Type | Default |\n| --- | --- | --- |\n| `version` | string | empty |\n\n| Other")))
    for old, new, expected in (("`auto`", "`qemu`", "input emulator is documented as ('string', 'qemu')"),
                               ("| `targets` | string", "| `targets` | list", "input targets is documented as"),
                               ("| `configs` | string | `[\"default\"]` | Layers |\n", "", "input configs is not in a table"),
                               ("`emulator`", "`simulator`", "the input simulator does not exist"),
                               ("**required** | Chips", "empty | Chips", "input targets is documented as ('string', '')")):
        assert old in PAGE
        messages = check_page(E, PAGE.replace(old, new))
        assert any(expected in message for message in messages), f"expected {expected!r}, got {messages}"
    rows = "".join(f"| `{entry.name}` | {entry.type} | {f'`{entry.default}`' if entry.default else 'empty'} | x |\n"
                   for entry in COMMON_INPUTS)
    overview = "| Input | Type | Default | In |\n| --- | --- | --- | --- |\n" + rows
    none(check_overview(overview))
    assert check_overview(overview.replace("| `45` |", "| `60` |")) and len(check_overview("")) == len(COMMON_INPUTS)


DEMO = """\
jobs:
  main:
    uses: ./.github/workflows/esp32-build.yml
    with:
      project-path: demos/esp32
      host-tests: host_test
      signing-public-key: ../../keys/a.pem
  other:
    uses: ./.github/workflows/stm32-build.yml
    with:
      project-path: demos/stm32
      host-tests: demos/stm32/preset
"""


def demos() -> None:
    none(check_demo(DEMO))
    for old, new, expected in (("host_test", "demos/esp32/host_test", "main: host-tests repeats the project-path"),
                               ("../../keys", "./demos/esp32/keys", "main: signing-public-key repeats"),
                               ("  other:\n", "  other:\n    continue-on-error: true\n", "continue-on-error is used")):
        messages = check_demo(DEMO.replace(old, new, 1))
        assert any(expected in message for message in messages), f"expected {expected!r}, got {messages}"


def copies() -> None:
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder, name, "ringbuf.c") for name in ("a", "b")]
        for file in files:
            file.parent.mkdir()
            file.write_text("same", encoding="utf-8")
        none(check_copies(files))
        files[1].write_text("other", encoding="utf-8")
        assert len(check_copies(files)) == 1


def cases() -> Iterator[Tuple[str, Any]]:
    for name in TEMPLATES:
        yield f"{name}.yml follows the contract", \
            lambda name=name: none(check_template(name, read(f".github/workflows/{name}.yml")))
        yield f"docs/workflows/{name}.md documents its inputs", \
            lambda name=name: none(check_page(name, read(f"docs/workflows/{name}.md")))
        demo = name.replace("-build", "")
        yield f"demo-{demo}.yml follows the contract", \
            lambda demo=demo: none(check_demo(read(f".github/workflows/demo-{demo}.yml")))
    yield "docs/workflows/embedded-overview.md documents the common inputs", \
        lambda: none(check_overview(read("docs/workflows/embedded-overview.md")))
    yield "the ringbuf files of the demos are equal", real_copies
    yield "esp32-build and zephyr-build give the same advice when the key is empty", real_empty_key
    yield "zephyr-mcuboot.txt adds two packages only", real_requirements
    yield "self-test: the model follows the contract", model_is_clean
    for number, change in enumerate(BROKEN, 1):
        yield f"self-test {number}: {change[3] or 'an allowed change'}", lambda change=change: broken_model(*change)
    yield "self-test: a page that differs is reported", pages
    yield "self-test: a demo that breaks the path rule is reported", demos
    yield "self-test: a copy that differs is reported", copies


def main() -> int:
    passed = failed = 0
    print("Testing the contract of the firmware templates\n")
    for description, function in cases():
        try:
            function()
        except Exception as exc:
            what = "" if isinstance(exc, AssertionError) else f"unexpected {type(exc).__name__}: "
            print(f"FAIL {description}\n       {what}{exc}")
            failed += 1
        else:
            print(f"ok   {description}")
            passed += 1
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


def test_contract() -> None:   # for pytest
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
