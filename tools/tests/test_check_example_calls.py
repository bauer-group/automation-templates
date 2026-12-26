"""Tests for check_example_calls.

Every rule is shown to fire on a call GitHub would refuse to start (or, for
an action step, a with: key it would drop) and to stay quiet on one it
accepts. A checker that reports nothing proves nothing unless it is seen to
fail - the last cases break copies of a real example and a real template
against the real templates and actions.

Run:  python tools/tests/test_check_example_calls.py   (no pytest required)
      pytest tools/tests/                              (also works)
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

import check_example_calls as cec  # noqa: E402

REMOTE = "bauer-group/automation-templates/.github/workflows"
ACTIONS = "bauer-group/automation-templates/.github/actions"
PLAIN = "runs-on: ubuntu-latest\n    steps: [{run: 'true'}]"

# One template that exercises every part of the interface.
RELEASE = f"""
on:
  workflow_call:
    inputs:
      target-branch: {{type: string, required: true}}
      dry-run: {{type: boolean, default: false}}
      retries: {{type: number, required: false}}
      channel: {{type: string, required: true, default: stable}}
    secrets:
      NPM_TOKEN: {{required: true}}
      EXTRA: {{required: false}}
    outputs:
      version: {{value: x}}
permissions:
  contents: write
  issues: write
jobs:
  release:
    {PLAIN}
"""

GOOD_CALLER = f"""
on: push
jobs:
  release:
    uses: {REMOTE}/release.yml@main
    permissions: {{contents: write, issues: write}}
    with:
      target-branch: main
      dry-run: ${{{{ github.event_name != 'push' }}}}
    secrets:
      NPM_TOKEN: ${{{{ secrets.NPM_TOKEN }}}}
  after:
    needs: release
    runs-on: ubuntu-latest
    steps:
      - run: echo "${{{{ needs.release.outputs.version }}}}"
"""


# One composite action: a required input, one with a default, one optional.
NOTIFY = """
name: notify
inputs:
  token: {required: true}
  channel: {required: true, default: general}
  message: {required: false}
runs: {using: composite, steps: [{run: 'true', shell: bash}]}
"""

STEP_CALLER = f"""
on: push
jobs:
  notify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - name: Notify
        uses: {ACTIONS}/notify@main
        with:
          token: ${{{{ github.token }}}}
          message: done
"""


# A composite action whose second step uses another action of this repository.
COMPOSITE = f"""
name: release-notes
inputs:
  token: {{required: true}}
runs:
  using: composite
  steps:
    - run: 'true'
      shell: bash
    - uses: {ACTIONS}/notify@main
      with:
        token: ${{{{ inputs.token }}}}
        message: done
"""


def findings(templates: dict, caller: str, actions: dict = None, example: bool = True) -> list:
    """check_file() on `caller`, with `templates` as .github/workflows/ and
    `actions` ({path: action.yml text}) as .github/actions/."""
    root = Path(tempfile.mkdtemp(prefix="example-calls-"))
    try:
        files = {Path(".github/workflows") / n: t for n, t in templates.items()}
        files.update({Path(".github/actions") / n / "action.yml": t
                      for n, t in (actions or {}).items()})
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        example_file = root / "example.yml"
        example_file.write_text(caller, encoding="utf-8")
        return cec.check_file(str(example_file), cec.Templates(str(root)), example)
    finally:
        shutil.rmtree(root)


def expect(found: list, *needles: str) -> None:
    for needle in needles:
        assert any(needle in f for f in found), f"no finding with {needle!r} in {found}"


# --------------------------------------------------------------------------
# cases
# --------------------------------------------------------------------------
def case_matching_call_is_quiet():
    found = findings({"release.yml": RELEASE}, GOOD_CALLER)
    assert found == [], found


def case_missing_and_non_reusable_templates_are_reported():
    caller = f"""
on: push
jobs:
  gone:
    uses: {REMOTE}/modules-release-management.yml@main
  internal:
    uses: {REMOTE}/internal.yml@main
"""
    found = findings({"internal.yml": f"on: push\njobs:\n  x:\n    {PLAIN}\n"}, caller)
    expect(found, "job 'gone' -> modules-release-management.yml: the template does not exist",
           "job 'internal' -> internal.yml: the template has no workflow_call trigger")


def case_undeclared_inputs_and_secrets_are_reported():
    caller = GOOD_CALLER.replace("      target-branch: main\n",
                                 "      target-branch: main\n      wait-interval: 15\n")
    caller = caller.replace("      NPM_TOKEN:", "      GITHUB_TOKEN: x\n      NPM_TOKEN:")
    found = findings({"release.yml": RELEASE}, caller)
    expect(found, "with.wait-interval is not an input", "secrets.GITHUB_TOKEN is not declared")
    assert len(found) == 2, found


def case_required_inputs_and_secrets_must_be_passed():
    caller = f"""
on: push
jobs:
  release:
    uses: {REMOTE}/release.yml@main
    permissions: {{contents: write, issues: write}}
"""
    found = findings({"release.yml": RELEASE}, caller)
    expect(found, "required input target-branch is not passed", "required secret NPM_TOKEN is not passed")
    # `channel` is required but has a default; EXTRA is optional.
    assert not any("channel" in f or "EXTRA" in f for f in found), found
    assert len(found) == 2, found

    inherited = findings({"release.yml": RELEASE},
                         caller.replace("    permissions:", "    secrets: inherit\n    permissions:"))
    assert not any("NPM_TOKEN" in f for f in inherited), inherited


def case_literal_values_must_match_the_input_type():
    caller = GOOD_CALLER.replace("      dry-run: ${{ github.event_name != 'push' }}\n",
                                 "      dry-run: 'yes'\n      retries: '3'\n")
    found = findings({"release.yml": RELEASE}, caller)
    expect(found, "with.dry-run: 'yes' is not a boolean", "with.retries: '3' is not a number")


def case_outputs_must_exist():
    caller = GOOD_CALLER.replace("needs.release.outputs.version", "needs.release.outputs.release-url")
    found = findings({"release.yml": RELEASE}, caller)
    expect(found, "needs.release.outputs.release-url: job 'release' calls a template without that output")


def case_the_ref_must_be_main():
    found = findings({"release.yml": RELEASE}, GOOD_CALLER.replace("release.yml@main", "release.yml@v1"))
    expect(found, "release.yml@main - the form a consumer copies")


def case_permissions_come_from_job_then_workflow_then_default():
    short_job = GOOD_CALLER.replace("{contents: write, issues: write}", "{contents: write}")
    expect(findings({"release.yml": RELEASE}, short_job),
           "requests issues: write, which the job does not grant")

    workflow_level = GOOD_CALLER.replace("    permissions: {contents: write, issues: write}\n", "")
    workflow_level = workflow_level.replace("jobs:", "permissions: {contents: read}\njobs:", 1)
    expect(findings({"release.yml": RELEASE}, workflow_level),
           "requests contents: write, issues: write, which the workflow does not grant")

    no_block = GOOD_CALLER.replace("    permissions: {contents: write, issues: write}\n", "")
    expect(findings({"release.yml": RELEASE}, no_block),
           "which the restricted default (no permissions block) does not grant")

    write_all = no_block.replace("jobs:", "permissions: write-all\njobs:", 1)
    assert findings({"release.yml": RELEASE}, write_all) == []


def case_nested_calls_count_unless_their_job_sets_a_grant():
    templates = {
        # No permissions anywhere: its jobs run with the caller's grant, so
        # what the workflows it calls request reaches the caller.
        "outer.yml": f"""
on: {{workflow_call: {{}}}}
jobs:
  remote-form:
    uses: {REMOTE}/signing.yml@main
  local-form:
    uses: ./.github/workflows/quality.yml
  capped:
    permissions: {{contents: read}}
    uses: {REMOTE}/capped.yml@main
""",
        "signing.yml": f"on: {{workflow_call: {{}}}}\njobs:\n  x:\n    permissions: {{id-token: write}}\n    {PLAIN}\n",
        "quality.yml": f"on: {{workflow_call: {{}}}}\npermissions: {{pull-requests: write}}\njobs:\n  x:\n    {PLAIN}\n",
        # Its request is capped by the calling job's own grant above.
        "capped.yml": f"on: {{workflow_call: {{}}}}\njobs:\n  x:\n    permissions: {{actions: write}}\n    {PLAIN}\n",
    }
    caller = f"""
on: push
jobs:
  call:
    uses: {REMOTE}/outer.yml@main
    permissions: {{contents: read}}
"""
    found = findings(templates, caller)
    expect(found, "requests id-token: write, pull-requests: write, which the job does not grant")
    assert not any("actions" in f for f in found), found

    granted = caller.replace("{contents: read}", "{contents: read, id-token: write, pull-requests: write}")
    assert findings(templates, granted) == []


def case_a_broken_copy_of_a_real_example_fails():
    root = TOOLS.parent
    example = root / "github/workflows/examples/release/simple-release.yml"
    templates = cec.Templates(str(root))
    assert cec.check_file(str(example), templates) == [], "the real example must pass first"

    doc = yaml.safe_load(example.read_text(encoding="utf-8"))
    release = doc["jobs"]["release"]
    del release["permissions"]                                   # falls back to contents: read
    release["with"]["branch"] = release["with"].pop("target-branch")
    release["uses"] = release["uses"].replace("modules-semantic-release.yml",
                                              "modules-release-management.yml")
    tmp = Path(tempfile.mkdtemp(prefix="example-calls-"))
    try:
        broken = tmp / "simple-release.yml"
        broken.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        expect(cec.check_file(str(broken), templates),
               "modules-release-management.yml: the template does not exist")
        release["uses"] = release["uses"].replace("modules-release-management.yml",
                                                  "modules-semantic-release.yml")
        broken.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        expect(cec.check_file(str(broken), templates),
               "with.branch is not an input of the template",
               "issues: write, pull-requests: write, which the workflow does not grant")
    finally:
        shutil.rmtree(tmp)


def case_matching_action_step_is_quiet():
    assert findings({}, STEP_CALLER, {"notify": NOTIFY}) == []
    # action.yaml is found as well; a trailing slash on the path is accepted.
    root = Path(tempfile.mkdtemp(prefix="example-calls-"))
    try:
        (root / ".github/actions/notify").mkdir(parents=True)
        (root / ".github/actions/notify/action.yaml").write_text(NOTIFY, encoding="utf-8")
        example = root / "example.yml"
        example.write_text(STEP_CALLER.replace("notify@main", "notify/@main"), encoding="utf-8")
        assert cec.check_file(str(example), cec.Templates(str(root))) == []
    finally:
        shutil.rmtree(root)


def case_missing_action_is_reported():
    caller = STEP_CALLER.replace("/notify@main", "/teams-notify@main")
    expect(findings({}, caller, {"notify": NOTIFY}),
           "job 'notify' step 2 -> actions/teams-notify: the action does not exist")


def case_action_inputs_must_be_declared_and_required_ones_passed():
    caller = STEP_CALLER.replace("          message: done\n",
                                 "          message: done\n          fail-on-issues: true\n")
    caller = caller.replace("          token: ${{ github.token }}\n", "")
    found = findings({}, caller, {"notify": NOTIFY})
    expect(found, "actions/notify: with.fail-on-issues is not an input of the action",
           "actions/notify: required input token is not passed")
    # `channel` is required but has a default; `message` is optional.
    assert not any("channel" in f or "message" in f for f in found), found
    assert len(found) == 2, found

    no_with = "\n".join(line for line in STEP_CALLER.splitlines()
                        if not line.startswith(("        with:", "          ")))
    expect(findings({}, no_with, {"notify": NOTIFY}), "required input token is not passed")


def case_action_literals_must_match_a_declared_type():
    typed = NOTIFY.replace("message: {required: false}",
                           "message: {required: false}\n  retries: {required: false, type: number}")
    caller = STEP_CALLER.replace("message: done", "message: done\n          retries: three")
    expect(findings({}, caller, {"notify": typed}), "with.retries: 'three' is not a number")
    # Without a declared type nothing is assumed.
    untyped = typed.replace(", type: number}", "}")
    assert findings({}, caller, {"notify": untyped}) == []


def case_examples_use_the_remote_form_at_main():
    for uses in (f"{ACTIONS}/notify@v1", f"{ACTIONS}/notify", "./.github/actions/notify"):
        caller = STEP_CALLER.replace(f"{ACTIONS}/notify@main", uses)
        found = findings({}, caller, {"notify": NOTIFY})
        expect(found, ".github/actions/notify@main - the form a consumer copies")
        assert len(found) == 1, (uses, found)


def case_templates_are_checked_against_the_local_action_whatever_the_ref():
    for uses in (f"{ACTIONS}/notify@v1", "./.github/actions/notify"):
        caller = STEP_CALLER.replace(f"{ACTIONS}/notify@main", uses)
        assert findings({}, caller, {"notify": NOTIFY}, example=False) == [], uses
        broken = caller.replace("message: done", "msg: done")
        assert findings({}, broken, {"notify": NOTIFY}, example=False) == [
            "job 'notify' step 2 -> actions/notify: with.msg is not an input of the action"], uses
    # A template's own workflow calls are not this check's business.
    call = f"on: push\njobs:\n  x:\n    uses: {REMOTE}/gone.yml@v1\n"
    assert findings({}, call, example=False) == []


def case_broken_copies_of_a_real_example_and_template_fail():
    root = TOOLS.parent
    templates = cec.Templates(str(root))
    example = root / "github/workflows/examples/makefile-build/comprehensive.yml"
    template = root / ".github/workflows/modules-pr-validation.yml"
    assert cec.check_file(str(example), templates) == [], "the real example must pass first"
    assert cec.check_file(str(template), templates, False) == [], "the real template must pass first"

    def step(doc, job, action):
        return next(s for s in doc["jobs"][job]["steps"] if action in str(s.get("uses")))

    tmp = Path(tempfile.mkdtemp(prefix="example-calls-"))
    try:
        doc = yaml.safe_load(example.read_text(encoding="utf-8"))
        license_step = step(doc, "security-compliance", "license-compliance")
        del license_step["with"]["token"]
        license_step["with"]["check-headers"] = True
        scan = step(doc, "security-compliance", "gitleaks-scan")
        scan["uses"] = "./.github/actions/gitleaks-scan"
        doc["jobs"]["security-compliance"]["steps"].append({"uses": f"{ACTIONS}/license-check@main"})
        broken = tmp / "comprehensive.yml"
        broken.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        expect(cec.check_file(str(broken), templates),
               "actions/license-compliance: required input token is not passed",
               "actions/license-compliance: with.check-headers is not an input of the action",
               "actions/gitleaks-scan: use it as bauer-group/automation-templates/"
               ".github/actions/gitleaks-scan@main",
               "actions/license-check: the action does not exist")

        doc = yaml.safe_load(template.read_text(encoding="utf-8"))
        license_step = step(doc, "pr-validation", "license-compliance")
        del license_step["with"]["token"]
        license_step["with"]["check-headers"] = True
        broken = tmp / "modules-pr-validation.yml"
        broken.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        expect(cec.check_file(str(broken), templates, False),
               "actions/license-compliance: required input token is not passed",
               "actions/license-compliance: with.check-headers is not an input of the action")
    finally:
        shutil.rmtree(tmp)


def case_composite_action_steps_are_checked_like_template_steps():
    # Shipped actions run from other repositories too: any ref of the remote
    # form is checked against the local action, as for a template.
    for uses in (f"{ACTIONS}/notify@main", f"{ACTIONS}/notify@v1"):
        composite = COMPOSITE.replace(f"{ACTIONS}/notify@main", uses)
        assert findings({}, composite, {"notify": NOTIFY}) == [], uses
    # A JavaScript or Docker action has no steps to check.
    assert findings({}, "name: js\nruns: {using: node24, main: index.js}\n") == []
    root = TOOLS.parent
    real = root / ".github/actions/docker-build/action.yml"
    assert cec.check_file(str(real), cec.Templates(str(root))) == [], "the real action must pass"


def case_composite_actions_must_not_use_the_local_form():
    # In a composite action ./ resolves in the caller's workspace, so the
    # step breaks for every repository but this one - and is still checked
    # against the local action.
    local = COMPOSITE.replace(f"{ACTIONS}/notify@main", "./.github/actions/notify")
    assert findings({}, local, {"notify": NOTIFY}) == [
        "composite step 2 -> actions/notify: use it as bauer-group/automation-templates/"
        ".github/actions/notify@main - a ./ path resolves in the workspace of the "
        "repository that runs the action"]
    broken = local.replace("message: done", "msg: done")
    found = findings({}, broken, {"notify": NOTIFY})
    expect(found, "a ./ path resolves in the workspace",
           "actions/notify: with.msg is not an input of the action")
    assert len(found) == 2, found
    # The rule is for composite actions only: a template's job step keeps ./.
    template_step = STEP_CALLER.replace(f"{ACTIONS}/notify@main", "./.github/actions/notify")
    assert findings({}, template_step, {"notify": NOTIFY}, example=False) == []


def case_broken_composite_action_steps_fail():
    broken = COMPOSITE.replace("        token: ${{ inputs.token }}\n", "")
    broken = broken.replace("message: done", "msg: done")
    assert findings({}, broken, {"notify": NOTIFY}) == [
        "composite step 2 -> actions/notify: required input token is not passed",
        "composite step 2 -> actions/notify: with.msg is not an input of the action"]
    gone = COMPOSITE.replace("/notify@main", "/teams-notify@main")
    assert findings({}, gone, {"notify": NOTIFY}) == [
        "composite step 2 -> actions/teams-notify: the action does not exist"]

    # A broken copy of a real composite action, against the real actions.
    root = TOOLS.parent
    doc = yaml.safe_load((root / ".github/actions/docker-build/action.yml").read_text(encoding="utf-8"))
    steps = doc["runs"]["steps"]
    attest = next(s for s in steps if "actions/sbom-attest@" in str(s.get("uses")))
    del attest["with"]["sbom-path"]
    attest["with"]["sbom-file"] = "sbom.json"
    attest["uses"] = "./.github/actions/sbom-attest"
    vex = next(s for s in steps if "actions/vex-generate@" in str(s.get("uses")))
    vex["uses"] = vex["uses"].replace("vex-generate", "vex-document")
    tmp = Path(tempfile.mkdtemp(prefix="example-calls-"))
    try:
        broken = tmp / "action.yml"
        broken.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        expect(cec.check_file(str(broken), cec.Templates(str(root))),
               "-> actions/sbom-attest: required input sbom-path is not passed",
               "-> actions/sbom-attest: with.sbom-file is not an input of the action",
               "-> actions/sbom-attest: use it as bauer-group/automation-templates/"
               ".github/actions/sbom-attest@main - a ./ path resolves",
               "-> actions/vex-document: the action does not exist")
    finally:
        shutil.rmtree(tmp)


CASES = [
    ("a call that fits the template is not reported", case_matching_call_is_quiet),
    ("a missing or non-reusable template is reported",
     case_missing_and_non_reusable_templates_are_reported),
    ("undeclared with: and secrets: keys are reported",
     case_undeclared_inputs_and_secrets_are_reported),
    ("required inputs and secrets must be passed; inherit covers secrets",
     case_required_inputs_and_secrets_must_be_passed),
    ("a literal value of the wrong type is reported",
     case_literal_values_must_match_the_input_type),
    ("needs.<job>.outputs.<name> must be an output of the template", case_outputs_must_exist),
    ("a ref other than @main is reported", case_the_ref_must_be_main),
    ("the grant comes from the job, the workflow, else the restricted default",
     case_permissions_come_from_job_then_workflow_then_default),
    ("nested calls count unless their job sets its own grant",
     case_nested_calls_count_unless_their_job_sets_a_grant),
    ("a broken copy of a real example fails against the real templates",
     case_a_broken_copy_of_a_real_example_fails),
    ("an action step that fits the action is not reported", case_matching_action_step_is_quiet),
    ("a step using a missing action is reported", case_missing_action_is_reported),
    ("action inputs must be declared; required ones without a default passed",
     case_action_inputs_must_be_declared_and_required_ones_passed),
    ("an action literal is type-checked only where the input declares a type",
     case_action_literals_must_match_a_declared_type),
    ("examples use an action as .../actions/<path>@main",
     case_examples_use_the_remote_form_at_main),
    ("templates are checked against the local action whatever the ref",
     case_templates_are_checked_against_the_local_action_whatever_the_ref),
    ("broken copies of a real example and template fail against the real actions",
     case_broken_copies_of_a_real_example_and_template_fail),
    ("composite action steps are checked against the local action whatever the ref",
     case_composite_action_steps_are_checked_like_template_steps),
    ("a composite action may not use ./.github/actions; a template may",
     case_composite_actions_must_not_use_the_local_form),
    ("broken steps of a composite action, synthetic and a real copy, fail",
     case_broken_composite_action_steps_fail),
]


def main() -> int:
    passed = failed = 0
    print("Testing check_example_calls\n")
    for desc, fn in CASES:
        try:
            fn()
        except AssertionError as exc:
            print(f"FAIL {desc}\n       {exc}")
            failed += 1
        except Exception as exc:  # pragma: no cover
            print(f"FAIL {desc}\n       unexpected {type(exc).__name__}: {exc}")
            failed += 1
        else:
            print(f"ok   {desc}")
            passed += 1
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


# pytest discovers these too
for _desc, _fn in CASES:
    globals()["test_" + _fn.__name__[len("case_"):]] = _fn

if __name__ == "__main__":
    sys.exit(main())
