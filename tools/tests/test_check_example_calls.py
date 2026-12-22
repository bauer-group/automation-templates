"""Tests for check_example_calls.

Every rule is shown to fire on a call GitHub would refuse to start and to
stay quiet on one it accepts. A checker that reports nothing proves nothing
unless it is seen to fail - the last case breaks a copy of a real example
against the real templates.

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


def findings(templates: dict, caller: str) -> list:
    """check_file() on `caller`, with `templates` as .github/workflows/."""
    root = Path(tempfile.mkdtemp(prefix="example-calls-"))
    try:
        for name, text in templates.items():
            path = root / ".github" / "workflows" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        example = root / "example.yml"
        example.write_text(caller, encoding="utf-8")
        return cec.check_file(str(example), cec.Templates(str(root)))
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
