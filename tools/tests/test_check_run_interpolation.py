"""Tests for check_run_interpolation.

Every rule is shown to fire on a value that can carry text and to stay quiet
on one that cannot. A checker that reports nothing proves nothing unless it is
seen to fail - the last case breaks a copy of a real template.

Run:  python tools/tests/test_check_run_interpolation.py   (no pytest required)
      pytest tools/tests/                                  (also works)
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

import check_run_interpolation as cri  # noqa: E402

WORKFLOW = """\
on:
  workflow_call:
    inputs:
      text: {type: string}
      flag: {type: boolean}
      count: {type: number}
      mixed: {type: boolean}
      Upper: {type: boolean}
  workflow_dispatch:
    inputs:
      flag: {type: boolean}
      mixed: {type: string}
      pick: {type: choice, options: [a, b]}
      untyped: {description: a string}
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - name: Step
        run: |
          echo start
          echo "BODY"
"""
BODY_LINE = 22

COMPOSITE = """\
inputs:
  flag: {description: a string all the same, type: boolean}
runs:
  using: composite
  steps:
    - shell: bash
      run: echo "BODY"
"""


def messages(text):
    return [f"{f.line}: {f.message}" for f in cri.check_text(text)[1]]


def paste(expression, base=WORKFLOW):
    return base.replace("BODY", "${{ %s }}" % expression)


def step(lines):
    """A workflow with one step made of these lines, the first at line 5."""
    return ("on: push\njobs:\n  build:\n    steps:\n"
            + "".join(f"      {line}\n" for line in lines.split("\n")))


def case_values_that_can_carry_text_are_reported():
    for expression, ref in (
        ("inputs.text", None), ("inputs.pick", None), ("inputs.untyped", None),
        ("inputs.mixed", None),        # a string for one of the two triggers
        ("inputs.undeclared", None), ("INPUTS.text", "inputs.text"),
        ("inputs['text']", "inputs.text"),
        ("steps.a.outputs.b", None), ("needs.a.outputs.b", None),
        ("matrix.os", None), ("env.FOO", "env.foo"), ("secrets.TOKEN", "secrets.token"),
        ("vars.X", "vars.x"), ("strategy.job-index", None), ("job.container.id", None),
        ("github.event.pull_request.number", None), ("github.event.inputs.flag", None),
        ("github.head_ref", None), ("github.base_ref", None), ("github.ref", None),
        ("github.ref_name", None), ("github.workflow", None), ("github.actor", None),
        ("github.token", None), ("github['ref_name']", "github.ref_name"),
        ("github", None), ("toJSON(needs)", "needs"), ("needs.*.outputs.x", None),
        # Compared only, or behind an operator or a function: still reported.
        ("inputs.text == 'a' && 'yes' || 'no'", "inputs.text"),
        ("inputs.flag && inputs.text", "inputs.text"),
        ("format('{0}', inputs.text)", "inputs.text"),
        ("needs[matrix.job].result", "matrix.job"),
        ("contains('}}', inputs.text)", "inputs.text"),
        ("github.event.action\n          || 'none'", "github.event.action"),
    ):
        ref = ref or expression
        found = messages(paste(expression))
        assert len(found) == 1, (expression, found)
        assert found[0].startswith(f"{BODY_LINE}: ${{{{ "), found
        assert f"pastes {ref} into" in found[0], (expression, found)


def case_values_without_text_of_their_own_pass():
    for expression in (
        "inputs.flag", "inputs.count", "inputs.UPPER", "inputs['flag']", "!inputs.flag",
        "inputs.flag && format('--runtime {0}', inputs.count) || ''",
        "needs.a.result", "needs.*.result", "needs['a'].result", "steps.a.outcome", "steps.a.conclusion",
        "job.status", "runner.os", "runner.temp", "github.sha", "github.run_id", "github.run_number",
        "github.run_attempt", "github.event_name", "github.repository", "github.repository_owner",
        "github.server_url", "github.api_url", "github.workspace", "github.action_path",
        "hashFiles('**/inputs.text')", "'inputs.text'", "'it''s inputs.text'", "true", "1.5", "success()",
        "needs.a.result == 'success' && '✅ inputs.text' || '❌'",
    ):
        assert messages(paste(expression)) == [], (expression, messages(paste(expression)))


def case_composite_inputs_are_strings_and_types_are_per_workflow():
    assert messages(paste("inputs.flag", COMPOSITE)) == [
        "7: ${{ inputs.flag }} pastes inputs.flag into the script - pass it through env:"]
    assert messages(paste("github.action_path", COMPOSITE)) == []
    # Triggers without a mapping declare nothing.
    for on in ("push", "[push, workflow_dispatch]", "{workflow_dispatch: }"):
        text = f"on: {on}\njobs: {{a: {{steps: [{{run: 'echo ${{{{ inputs.flag }}}}'}}]}}}}\n"
        assert len(messages(text)) == 1, on


def case_only_scripts_are_checked():
    clean = step("""\
- name: ${{ inputs.text }}
  if: ${{ inputs.text }}
  env: {A: "${{ inputs.text }}"}   # ${{ inputs.text }}
  working-directory: ${{ inputs.text }}
  run: echo "$A"
- uses: actions/checkout@v7
  with: {ref: "${{ inputs.text }}", script: "${{ inputs.text }}"}
- uses: some/action@v1""")
    assert messages(clean) == []
    assert cri.check_text(clean)[0] == 1, "one script in this file"
    script = step("""\
- uses: actions/github-script@v9
  with:
    script: |
      const a = 1;
      console.log('${{ inputs.text }}');""")
    assert len(messages(script)) == 1 and messages(script)[0].startswith("9: "), messages(script)


def case_every_expression_is_reported_on_its_line():
    text = step("""\
- name: "Quoted \\u2705"
  run: "echo ${{ inputs.a }}"
- run: >-
    echo ${{ inputs.b }}
    ${{ inputs.c }} ${{ inputs.d }}
- run: |

    # a comment is part of the script: ${{ inputs.e }}
    echo "${{
      inputs.f }}\"""")
    found = [(f.line, f.message.split()[1]) for f in cri.check_text(text)[1]]
    assert found == [(6, "inputs.a"), (8, "inputs.b"), (9, "inputs.c"), (9, "inputs.d"),
                     (12, "inputs.e"), (13, "inputs.f")], found
    assert messages(text.replace("\n", "\r\n")) == messages(text), "line endings"


def case_running_the_text_of_a_variable_is_reported():
    for line, name in (
        ('eval "$CMD"', "$CMD"), ("if eval $CMD; then", "$CMD"), ('cd x && eval "${CMD:-true}"', "$CMD"),
        ('done < <(eval "find $P")', "$P"), ('bash -c "$CMD"', "$CMD"), ('sudo sh -ec "run ${CMD}"', "$CMD"),
        ('bash -e -o pipefail -c "$CMD"', "$CMD"), ("xargs -I{} bash -c $CMD", "$CMD"),
        ("Invoke-Expression $env:INPUT_CMD", "$env:INPUT_CMD"), ("iex $cmd", "$cmd"),
    ):
        found = messages(step(f"- run: |\n    true\n    {line}"))
        assert len(found) == 1, (line, found)
        assert found[0].startswith("7: ") and f"runs the text in {name} -" in found[0], (line, found)
    for line in (
        "yq eval '.a' \"$FILE\"", 'echo "eval $CMD"', "# eval $CMD", 'eval "$(ssh-agent -s)"',
        "eval 'echo $CMD'", 'eval "echo \\$CMD"', "bash -c 'echo \"$1\"' _ \"$VALUE\"", 'bash "$SCRIPT"',
        'bash script.sh -c "$FILE"', 'evaluate "$X"', 'eval "true"; echo "$CMD"', 'git push -c "$X"',
    ):
        assert messages(step(f"- run: |\n    {line}")) == [], (line, messages(step(f"- run: |\n    {line}")))


def case_an_exemption_needs_a_reason_and_holds_for_its_name_and_step():
    pasted = "- run: |\n    a ${{ inputs.a }}"
    # In the script, behind the command, in the step and directly above it.
    for text in (
        "- run: |\n    # allow-in-run: inputs.a - the input is a command\n    a ${{ inputs.a }}",
        "- run: |\n    a ${{ inputs.a }}  # allow-in-run: inputs.a - the input is a command",
        "- name: x\n  # allow-in-run: inputs.b, INPUTS.A - both are commands\n  run: ${{ inputs.a }} ${{ inputs.b }}",
        "# allow-in-run: inputs.a - the input is a command\n# more about it\n" + pasted,
        "- run: |\n    # allow-in-run: $CMD - the input is a command\n    eval \"$CMD\"",
    ):
        assert messages(step(text)) == [], (text, messages(step(text)))

    exempt = "# allow-in-run: inputs.a - the input is a command"
    # Another name in the same expression, and the same name in other steps.
    found = messages(step(f"{exempt}\n- run: a ${{{{ inputs.a || inputs.b }}}}"))
    assert len(found) == 1 and "pastes inputs.b into" in found[0], found
    for text in (f"{exempt}\n{pasted}\n{pasted}", f"{pasted}\n{exempt}\n{pasted}"):
        assert len(messages(step(text))) == 1, messages(step(text))
    # No reason: the comment is reported and exempts nothing.
    for comment in ("# allow-in-run: inputs.a", "# allow-in-run: inputs.a -", "# allow-in-run:",
                    "# allow-in-run: it is fine - really"):
        found = messages(step(f"{comment}\n{pasted}"))
        assert len(found) == 2 and any("NAME - reason" in f for f in found), (comment, found)
    found = messages(step(f"{exempt}\n- run: echo"))
    assert found == ["6: the exemption for inputs.a matches nothing in this step"], found


def case_unreadable_files_and_expressions_are_reported():
    assert "cannot be parsed" in messages("on: push\njobs: [")[0]
    assert "cannot read the expression" in messages(paste("inputs.flag ? 1 : 2"))[0]
    assert messages("- a list") == messages("") == messages("key: value") == []


def case_the_command_line_takes_a_file_list():
    with tempfile.TemporaryDirectory() as tmp:
        good, bad = Path(tmp, "good.yml"), Path(tmp, "bad.yml")
        good.write_text(paste("inputs.flag"), encoding="utf-8")
        bad.write_text(paste("inputs.text"), encoding="utf-8")
        for files, code, summary in (([good], 0, "1 file(s) with 1 script(s) checked, 0 finding(s)"),
                                     ([good, bad], 1, "2 file(s) with 2 script(s) checked, 1 finding(s)")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert cri.main([str(f) for f in files]) == code
            assert out.getvalue().splitlines()[-1] == summary, out.getvalue()
        assert f"line={BODY_LINE}::" in out.getvalue() or f"bad.yml:{BODY_LINE}: " in out.getvalue()


def case_the_defaults_cover_the_repository_and_a_broken_copy_fails():
    files = {cri.display(path) for path in cri.default_files(cri.ROOT)}
    for expected in (".github/workflows/docker-build.yml", ".github/actions/docker-build/action.yml",
                     "github/workflows/examples/security/manual-release.yml"):
        assert expected in files, expected
    template = Path(cri.ROOT, ".github/workflows/modules-validate-workflows.yml").read_text(encoding="utf-8")
    before = messages(template)
    line = template.split("\n").index("        run: |") + 1
    broken = template.replace("        run: |\n", "        run: |\n          echo '${{ inputs.args }}'\n", 1)
    added = [m for m in messages(broken) if m.startswith(f"{line + 1}: ")]
    assert len(messages(broken)) == len(before) + 1 and "pastes inputs.args into" in added[0], added


CASES = [
    ("values that can carry text are reported, wherever they stand",
     case_values_that_can_carry_text_are_reported),
    ("booleans, numbers, results and run metadata pass",
     case_values_without_text_of_their_own_pass),
    ("composite inputs are strings, typed inputs count per workflow",
     case_composite_inputs_are_strings_and_types_are_per_workflow),
    ("only run: and the script: of github-script are checked",
     case_only_scripts_are_checked),
    ("every expression is reported on its own line",
     case_every_expression_is_reported_on_its_line),
    ("eval, sh -c and Invoke-Expression of a variable are reported",
     case_running_the_text_of_a_variable_is_reported),
    ("an exemption needs a reason and holds for its name and step only",
     case_an_exemption_needs_a_reason_and_holds_for_its_name_and_step),
    ("unreadable files and expressions are reported",
     case_unreadable_files_and_expressions_are_reported),
    ("the command line takes a file list",
     case_the_command_line_takes_a_file_list),
    ("the defaults cover the repository, a broken copy of a template fails",
     case_the_defaults_cover_the_repository_and_a_broken_copy_fails),
]


def main() -> int:
    passed = failed = 0
    print("Testing check_run_interpolation\n")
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
