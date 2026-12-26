#!/usr/bin/env python3
"""Check that no free text is pasted into a run: script.

${{ }} in a run: body is replaced by the runner before the shell starts, so
the value becomes part of the script: a quote, a dollar sign, a backtick or a
newline in it changes what the script does. A value handed over in env: and
read as "$NAME" stays a value.

This parses every workflow, composite action and shipped example and reports
each ${{ }} in a run: body - and in the script: of actions/github-script -
that refers to anything but these, whose values cannot carry text of their
own:

  * inputs declared as boolean or number by the workflow (by every one of
    workflow_call and workflow_dispatch that declares the input); inputs of a
    composite action are strings, whatever their description says
  * needs.*.result, steps.*.outcome, steps.*.conclusion, job.status, runner.*
  * github.sha, run_id, run_number, run_attempt, event_name, repository,
    repository_owner, server_url, api_url, workspace, action_path
  * expressions without any context, such as hashFiles('...')

A reference counts wherever it stands in the expression, so
${{ inputs.mode == 'x' && 'a' || 'b' }} is reported for a string input too.

An input can also be a command that is meant to run. It then arrives through
env: and is run with eval or bash -c, which this reports as well: every
variable in the text that eval, sh -c, bash -c or Invoke-Expression runs.

Exemptions: a comment with a reason, naming what it allows, in the step or
directly above it. It holds for that step and that name only:

    # allow-in-run: $INPUT_TEST_COMMAND - the input is the command to run
    # allow-in-run: inputs.a, inputs.b - why this is safe

An exemption without a reason or without a match is reported.

Not covered: scripts handed to other actions, such as command: of
espressif/esp-idf-ci-action, which has no way to receive env: values.

Exit code 1 when anything is reported.

Usage:  python tools/check_run_interpolation.py [FILE ...]
        (default: .github/workflows/*.yml/*.yaml, .github/actions/**/action.yml/
        .yaml and every .yml/.yaml under github/workflows/examples/)
"""
from __future__ import annotations

import glob
import os
import re
import sys
from typing import Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = (".github/workflows/*.y*ml", ".github/actions/**/action.y*ml",
           "github/workflows/examples/**/*.y*ml")

# libyaml's parser reads the repository in a few seconds instead of twenty.
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

# A '}}' inside a string literal does not end the expression.
EXPRESSION = re.compile(r"\$\{\{((?:'[^']*'|(?!\}\})[^'])*)\}\}")
TOKEN = re.compile(r"\s*(?:(?P<string>'(?:[^']|'')*')|(?P<number>[+-]?(?:0x[0-9a-fA-F]+|\d+(?:\.\d+)?"
                   r"(?:[eE][+-]?\d+)?))|(?P<name>[A-Za-z_][\w-]*)|(?P<op>&&|\|\||[!=<>]=|[!<>()\[\].,*]))")
CONSTANTS = {"true", "false", "null", "nan", "infinity"}
SAFE_GITHUB = {"sha", "run_id", "run_number", "run_attempt", "event_name", "repository",
               "repository_owner", "server_url", "api_url", "workspace", "action_path"}
SAFE = re.compile(r"needs\.[^.]+\.result|steps\.[^.]+\.(?:outcome|conclusion)|job\.status"
                  r"|runner\.[^.]+|github\.(?:%s)" % "|".join(sorted(SAFE_GITHUB)))

ALLOW = re.compile(r"#\s*allow-in-run:\s*(.*)$")
ALLOWED = re.compile(r"([^\s,]+(?:\s*,\s*[^\s,]+)*)\s+-\s+(\S.*)$")
# eval as a command word (not `yq eval`), or the -c of a shell.
RUNS_TEXT = re.compile(r"""(?:^|[;&|({`!]|\b(?:then|do|else|if|elif|while|until)\s)\s*(?P<eval>eval)\s"""
                       r"""|(?<![\w.-])(?:ba|da|z|k)?sh(?:\s+-(?!\w*c\b)[\w-]+(?:\s+pipefail)?)*\s+-\w*c\s+"""
                       r"""|\b(?:Invoke-Expression|iex)\s""", re.M)
VARIABLE = re.compile(r"\$(?:\{[#!]?)?((?:env:)?[A-Za-z_]\w*|[0-9@*])")


class Step(NamedTuple):
    name: str
    body: str
    body_line: int      # first line of the file the body can start on
    raw: str            # the scalar as written, from body_line on
    comments: str       # the step's lines and the comment block above it
    line: int


class Finding(NamedTuple):
    line: int
    step: str
    message: str


def references(expression: str) -> Iterator[str]:
    """Every context reference of an expression as a dotted, lower-case path.

    ['name'] is the same as .name; an index computed at run time becomes *,
    and what it is computed from is a reference of its own.
    """
    tokens: List[Tuple[str, str]] = []
    position = 0
    text = expression.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise ValueError(f"cannot read the expression at {text[position:position + 20]!r}")
        tokens.append((match.lastgroup or "", match.group(match.lastgroup or 0)))
        position = match.end()

    index = 0
    while index < len(tokens):
        kind, value = tokens[index]
        after = tokens[index + 1][1] if index + 1 < len(tokens) else ""
        index += 1
        if kind != "name" or value.lower() in CONSTANTS or after == "(":
            continue
        path = [value.lower()]
        while index < len(tokens):
            if tokens[index][1] == "." and index + 1 < len(tokens):
                path.append(tokens[index + 1][1].lower())
                index += 2
            elif tokens[index][1] == "[":
                depth, end = 1, index + 1
                while end < len(tokens) and depth:
                    depth += {"[": 1, "]": -1}.get(tokens[end][1], 0)
                    end += 1
                inner = tokens[index + 1:end - 1]
                if len(inner) == 1 and inner[0][0] == "string":
                    path.append(inner[0][1][1:-1].replace("''", "'").lower())
                else:
                    path.append("*")
                    yield from references(" ".join(value for _, value in inner))
                index = end
            else:
                break
        yield ".".join(path)


def typed_inputs(doc: dict) -> Set[str]:
    """Inputs that can only be a boolean or a number."""
    on = doc.get("on", doc.get(True))  # YAML 1.1: on == True
    types: Dict[str, Set[str]] = {}
    for event in ("workflow_call", "workflow_dispatch"):
        block = on.get(event) if isinstance(on, dict) else None
        for name, spec in ((block or {}).get("inputs") or {}).items():
            types.setdefault(str(name).lower(), set()).add(str((spec or {}).get("type", "string")))
    return {name for name, seen in types.items() if seen <= {"boolean", "number"}}


def unsafe(expression: str, typed: Set[str]) -> List[str]:
    """The references of an expression whose value can be free text."""
    found = []
    for ref in references(expression):
        if ref.startswith("inputs.") and ref[len("inputs."):] in typed:
            continue
        if not SAFE.fullmatch(ref) and ref not in found:
            found.append(ref)
    return found


def member(node, key: str):
    """The value node of a mapping's key, else None."""
    if isinstance(node, yaml.MappingNode):
        for name, value in node.value:
            if name.value == key:
                return value
    return None


def step_nodes(root) -> Iterator[Tuple[str, yaml.MappingNode, int]]:
    lists = [("composite", member(member(root, "runs"), "steps"))]
    jobs = member(root, "jobs")
    if isinstance(jobs, yaml.MappingNode):
        lists += [(f"job '{name.value}'", member(job, "steps")) for name, job in jobs.value]
    for owner, steps in lists:
        for index, step in enumerate(steps.value if isinstance(steps, yaml.SequenceNode) else [], 1):
            if isinstance(step, yaml.MappingNode):
                yield owner, step, index


def script_node(step: yaml.MappingNode):
    run = member(step, "run")
    if run is not None:
        return run
    uses = member(step, "uses")
    if uses is not None and str(uses.value).startswith("actions/github-script@"):
        return member(member(step, "with"), "script")
    return None


def comment_scope(lines: List[str], step: yaml.MappingNode) -> str:
    """The lines of a step, with the comment block directly above it and
    without the one that belongs to the next step."""
    start, end, column = step.start_mark.line, step.end_mark.line, step.start_mark.column

    def outside(line: str) -> bool:
        text = line.strip()
        return not text or (text.startswith("#") and len(line) - len(line.lstrip()) < column)

    if step.end_mark.column and end < len(lines) and end == start:
        end += 1  # a flow mapping on one line
    while end > start + 1 and outside(lines[end - 1]):
        end -= 1
    while start > 0 and lines[start - 1].strip().startswith("#"):
        start -= 1
    return "\n".join(lines[start:end])


def steps_of(text: str) -> Iterator[Step]:
    lines = text.split("\n")

    def offset(mark) -> int:
        return sum(len(line) + 1 for line in lines[:mark.line]) + mark.column

    for owner, step, index in step_nodes(yaml.compose(text, Loader=LOADER)):
        script = script_node(step)
        if not isinstance(script, yaml.ScalarNode):
            continue
        name = member(step, "name")
        label = f"{owner} step {index}" + (f" '{name.value}'" if name is not None else "")
        yield Step(label, script.value, script.start_mark.line + 1,
                   text[offset(script.start_mark):offset(script.end_mark)],
                   comment_scope(lines, step), step.start_mark.line + 1)


def ran_text(body: str, start: int, whole_command: bool) -> str:
    """The text a command runs: the next word (-c) or the rest of the command
    (eval), without its single-quoted parts, which the shell does not expand."""
    out, quote, index = [], "", start
    while index < len(body):
        char = body[index]
        if quote:
            if char == quote:
                quote = ""
            elif char == "\\" and quote == '"':
                index += 1
            elif quote == '"':
                out.append(char)
        elif char in "'\"":
            quote = char
        elif char == "\\":
            index += 1
        elif char in ";|&\n)" or (char.isspace() and not whole_command and out):
            break
        else:
            out.append(char)
        if not quote and char == "'" and not whole_command:
            break
        index += 1
    return "".join(out)


def ran_variables(body: str) -> Iterator[Tuple[int, str, str]]:
    """(offset, command, $NAME) for every variable that is run as a script."""
    for match in RUNS_TEXT.finditer(body):
        line_start = body.rfind("\n", 0, match.start()) + 1
        if body[line_start:match.start() + 1].lstrip().startswith("#"):
            continue
        command = "eval" if match.group("eval") else match.group(0).split()[0]
        whole = command not in ("sh", "bash", "dash", "zsh", "ksh")
        for name in dict.fromkeys(VARIABLE.findall(ran_text(body, match.end(), whole))):
            yield match.end() - 1, command, f"${name}"


def exemptions(step: Step) -> Tuple[Dict[str, bool], List[str]]:
    """{name: used yet} and what is wrong with the exemption comments."""
    names: Dict[str, bool] = {}
    wrong = []
    for line in step.comments.splitlines():
        comment = ALLOW.search(line)
        if not comment:
            continue
        match = ALLOWED.match(comment.group(1).strip())
        if not match:
            wrong.append(f"write the exemption as '# allow-in-run: NAME - reason', not "
                         f"{comment.group(0).strip()!r}")
            continue
        names.update((name.strip().lower(), False) for name in match.group(1).split(","))
    return names, wrong


def check_step(step: Step, typed: Set[str]) -> List[Finding]:
    allowed, wrong = exemptions(step)
    found = [Finding(step.line, step.name, message) for message in wrong]

    def permitted(name: str) -> bool:
        if name.lower() not in allowed:
            return False
        allowed[name.lower()] = True
        return True

    # Lines come from the scalar as written; a quoted scalar can differ from
    # its value, then every expression is reported on the scalar's first line.
    expressions = [m.group(1) for m in EXPRESSION.finditer(step.body)]
    written = [step.body_line + step.raw.count("\n", 0, m.start()) for m in EXPRESSION.finditer(step.raw)]
    if len(written) != len(expressions):
        written = [step.body_line] * len(expressions)
    for line, expression in zip(written, expressions):
        shown = " ".join(expression.split())
        try:
            bad = [ref for ref in unsafe(expression, typed) if not permitted(ref)]
        except ValueError as error:
            found.append(Finding(line, step.name, f"${{{{ {shown} }}}}: {error}"))
            continue
        if bad:
            found.append(Finding(line, step.name, f"${{{{ {shown} }}}} pastes {', '.join(bad)} into the "
                                                  "script - pass it through env:"))
    block = step.raw[:1] in "|>"
    for offset, command, name in ran_variables(step.body):
        if not permitted(name):
            line = step.body_line + (step.body.count("\n", 0, offset) + 1 if block else 0)
            found.append(Finding(line, step.name, f"{command} runs the text in {name} - if it is meant to be a "
                                                  f"command, add '# allow-in-run: {name} - reason'"))
    for name, used in allowed.items():
        if not used:
            found.append(Finding(step.line, step.name, f"the exemption for {name} matches nothing in this step"))
    return found


def check_text(text: str) -> Tuple[int, List[Finding]]:
    """(scripts looked at, findings) of one workflow or action file."""
    try:
        doc = yaml.load(text, Loader=LOADER)
        steps = list(steps_of(text)) if isinstance(doc, dict) else []
    except yaml.YAMLError as error:
        return 0, [Finding(1, "file", f"cannot be parsed: {' '.join(str(error).split())}")]
    typed = typed_inputs(doc) if steps and "runs" not in doc else set()
    return len(steps), sorted(f for step in steps for f in check_step(step, typed))


def default_files(root: str) -> List[str]:
    return [path for pattern in DEFAULT
            for path in sorted(glob.glob(os.path.join(root, pattern), recursive=True))
            if path.endswith((".yml", ".yaml"))]


def display(path: str) -> str:
    try:
        shown = os.path.relpath(path, ROOT)
    except ValueError:  # another drive
        shown = path
    return shown.replace(os.sep, "/")


def main(argv: Optional[List[str]] = None) -> int:
    files = argv or default_files(ROOT)
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    scripts = total = 0
    for path in files:
        with open(path, encoding="utf-8") as fh:
            count, found = check_text(fh.read())
        scripts += count
        total += len(found)
        for line, step, message in found:
            text = f"{step}: {message}"
            if annotate:
                text = text.replace("%", "%25")
                print(f"::error file={display(path)},line={line}::{text}")
            else:
                print(f"{display(path)}:{line}: {text}")
    print(f"{len(files)} file(s) with {scripts} script(s) checked, {total} finding(s)")
    return 1 if total else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):  # step names carry emoji, a Windows console may not
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
