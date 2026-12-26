"""Tests for run_workflow_step.

A test that expects a failure is only worth something if it cannot pass for the wrong
reason, so most cases here are about the refusals: a renamed variable, a forgotten
value, a step that does not fail, or one that fails with another message.

Run:  python3 -I -X utf8 tools/tests/test_run_workflow_step.py   (no pytest required)
      pytest tools/tests/                                        (also works)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "run_workflow_step.py"

WORKFLOW = """\
on:
  workflow_call:
    inputs:
      text: {type: string}
env:
  FROM: workflow
  FIXED: 0x10
  ANSWER: yes
defaults:
  run:
    shell: bash
jobs:
  build:
    runs-on: ubuntu-24.04
    env:
      FROM: job
      INPUT_TEXT: ${{ inputs.text }}
    steps:
      - uses: actions/checkout@v7
      - id: show
        env:
          FROM: step
        run: |
          echo "from=$FROM fixed=$FIXED answer=$ANSWER text=$INPUT_TEXT outer=$OUTER dir=${PWD##*/}"
      - id: gate
        env:
          FROM: ${{ matrix.name }}
        run: |
          echo "::error title=Gate::$INPUT_TEXT is 100 % over budget" >&2
          echo "summary" >> "$GITHUB_STEP_SUMMARY"
          false | cat
          echo "not reached"
      - id: action
        uses: actions/cache@v6
      - id: expression
        run: echo "${{ inputs.text }}"
      - id: other-shell
        shell: pwsh
        run: echo hello
  elsewhere:
    defaults:
      run:
        working-directory: fixed
    steps:
      - id: fixed
        run: echo "dir=${PWD##*/}"
      - id: given
        working-directory: ${{ inputs.text }}
        run: echo "dir=${PWD##*/}"
"""


def call(*args, code=0, match="", workflow=WORKFLOW, **env):
    """Run the tool in a workspace that has the directories work, work/fixed and work/a."""
    with tempfile.TemporaryDirectory() as folder:
        workspace = Path(folder, "work")
        for name in ("fixed", "a"):
            (workspace / name).mkdir(parents=True)
        file, summary = Path(folder, "workflow.yml"), Path(folder, "summary.md")
        file.write_text(workflow, encoding="utf-8")
        summary.write_text("", encoding="utf-8")
        done = subprocess.run([sys.executable, "-I", str(TOOL), str(file), *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=folder, env={**os.environ, "OUTER": "outer", "FROM": "environment",
                              "GITHUB_WORKSPACE": str(workspace), "GITHUB_STEP_SUMMARY": str(summary), **env})
        output = done.stdout + done.stderr
        assert done.returncode == code, f"exit code {done.returncode}, expected {code}\n{output}"
        assert match in output, f"{match!r} is not in\n{output}"
        return output, summary.read_text(encoding="utf-8")


TEXT = ("--env", "INPUT_TEXT=a b=c")


def case_the_environment_comes_from_the_file():
    call("build", "show", *TEXT, match="from=step fixed=0x10 answer=yes text=a b=c outer=outer dir=work")


def case_a_missing_or_unknown_name_is_an_error():
    call("build", "show", code=2, match="missing --env for INPUT_TEXT (${{ inputs.text }})")
    call("build", "gate", *TEXT, code=2, match="missing --env for FROM")
    call("build", "show", *TEXT, "--env", "INPUT_TXT=a", code=2, match="unknown name INPUT_TXT")
    call("build", "show", *TEXT, "--env", "FIXED=1", code=2, match="has the fixed value '0x10'")
    call("build", "show", *TEXT, *TEXT, code=2, match="once for each name")
    call("build", "show", "--env", "INPUT_TEXT", code=2, match="needs NAME=VALUE")


def case_an_unknown_job_or_step_is_an_error():
    call("bild", "show", code=2, match="no job bild. Jobs: build, elsewhere")
    call("build", "shwo", code=2, match="no step shwo in the job build. Steps: show, gate")
    call("build", "action", code=2, match="has no run:")
    call("build", "other-shell", *TEXT, code=2, match="does not set shell: bash")
    call("build", "show", code=2, workflow="a: [", match="::error")


def case_an_expression_in_the_script_is_refused():
    call("build", "expression", *TEXT, code=2, match="has an expression in run:")


def case_the_working_directory_comes_from_the_file():
    call("elsewhere", "fixed", match="dir=fixed")
    call("elsewhere", "given", "--working-directory", "a", match="dir=a")
    call("elsewhere", "given", code=2, match="missing --working-directory")
    call("elsewhere", "fixed", "--working-directory", "a", code=2, match="cannot be given")
    call("elsewhere", "given", "--working-directory", "none", code=2, match="does not exist")


GATE = ("build", "gate", *TEXT, "--env", "FROM=x")


def case_the_step_runs_like_on_github():
    output, summary = call(*GATE, code=1, match="over budget")
    assert "not reached" not in output, "a failing command in a pipe must stop the step"
    assert summary == "summary\n"


def case_an_expected_failure_is_green():
    output, summary = call(*GATE, "--expect-failure", r"a b=c is \d+ % over budget", match="failed with code 1, as expected")
    lines = output.splitlines()
    assert lines[0].startswith("::stop-commands::"), "the planned error must not become an annotation"
    assert lines.index("::" + lines[0].rpartition("::")[2] + "::") > lines.index(
        "::error title=Gate::a b=c is 100 % over budget")
    assert summary == "", "the planned failure must not be in the summary"


def case_an_expected_failure_that_does_not_come_is_red():
    call("build", "show", *TEXT, "--expect-failure", "from", code=1, match="The step succeeded, but it should have failed")
    call(*GATE, "--expect-failure", "missing key", code=1, match="does not match: missing key")
    call(*GATE, "--expect-failure", "(", code=2)
    call("build", "gate", *TEXT, "--expect-failure", "FROM", code=2, match="missing --env")


CASES = [
    ("env: of workflow, job and step, the step wins, other variables from outside",
     case_the_environment_comes_from_the_file),
    ("a missing, unknown, fixed or double name is an error", case_a_missing_or_unknown_name_is_an_error),
    ("an unknown job or step, a step without bash code", case_an_unknown_job_or_step_is_an_error),
    ("an expression in run: is refused", case_an_expression_in_the_script_is_refused),
    ("working-directory comes from the file", case_the_working_directory_comes_from_the_file),
    ("the step runs like on GitHub and its exit code is returned", case_the_step_runs_like_on_github),
    ("--expect-failure: green when the step fails with this message", case_an_expected_failure_is_green),
    ("--expect-failure: red when it succeeds or fails for another reason",
     case_an_expected_failure_that_does_not_come_is_red),
]


def main() -> int:
    passed = failed = 0
    print("Testing run_workflow_step\n")
    for description, function in CASES:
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


# pytest discovers these too
for _, _function in CASES:
    globals()["test_" + _function.__name__[len("case_"):]] = _function

if __name__ == "__main__":
    sys.exit(main())
