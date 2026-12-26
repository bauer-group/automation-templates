#!/usr/bin/env python3
"""Run one step of a workflow file, to test that it really fails when it should.

A job that calls a reusable workflow cannot be allowed to fail, so a demo cannot show
that a gate turns red. This tool runs the same shell code outside of the workflow:

    python3 -I tools/run_workflow_step.py .github/workflows/stm32-build.yml build size-budget \\
      --env INPUT_SIZE_BUDGET=FLASH=1% --env FIRMWARE_BUILD=Release … \\
      --expect-failure 'FLASH .* over budget'

Everything around the code comes from the file as well, so that a test cannot drift away
from the workflow:
  * env: of the workflow, the job and the step; the step wins, as on GitHub. A fixed value is
    set by this tool. A value with an expression has to be given with --env. Forgetting one,
    or naming one that the workflow does not have, is an error.
  * working-directory: of the step or of defaults.run. An expression has to be given with
    --working-directory. The start is $GITHUB_WORKSPACE.
  * All other variables (GITHUB_*, RUNNER_TEMP, what a step wrote to $GITHUB_ENV) come from
    the environment of this tool.

if:, continue-on-error: and timeout-minutes: of the step are not used.

Exit code: that of the step. With --expect-failure 0 if the step failed and its output matches,
else 1. 2: wrong call.
"""
from __future__ import annotations

import argparse
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("run_workflow_step.py needs PyYAML: pip install pyyaml")


class WrongCall(Exception):
    pass


def find_step(workflow: dict, job_id: str, step_id: str) -> tuple:
    """(job, step) with these ids."""
    jobs = workflow.get("jobs") or {}
    if job_id not in jobs:
        raise WrongCall(f"no job {job_id}. Jobs: {', '.join(jobs)}")
    steps = [step for step in jobs[job_id].get("steps") or [] if step.get("id")]
    for step in steps:
        if step["id"] == step_id:
            return jobs[job_id], step
    raise WrongCall(f"no step {step_id} in the job {job_id}. Steps: {', '.join(step['id'] for step in steps) or 'none'}")


def step_environment(workflow: dict, job: dict, step: dict, given: dict) -> dict:
    declared = {**(workflow.get("env") or {}), **(job.get("env") or {}), **(step.get("env") or {})}
    unknown = sorted(given.keys() - declared.keys())
    if unknown:
        raise WrongCall(f"unknown name {', '.join(unknown)}. The workflow sets: {', '.join(sorted(declared))}")
    values = {}
    missing = []
    for name, value in declared.items():
        if "${{" not in value:
            if name in given:
                raise WrongCall(f"{name} has the fixed value {value!r} in the workflow and cannot be given")
            values[name] = value
        elif name in given:
            values[name] = given[name]
        else:
            missing.append(f"{name} ({value})")
    if missing:
        raise WrongCall(f"missing --env for {', '.join(missing)}")
    return values


def run_setting(workflow: dict, job: dict, step: dict, key: str) -> str:
    """shell or working-directory: of the step, else of the job's defaults, else of the workflow's."""
    for source in (step, *(((part.get("defaults") or {}).get("run") or {}) for part in (job, workflow))):
        if source.get(key):
            return source[key]
    return ""


def step_directory(declared: str, given: "str | None") -> Path:
    if given is not None and "${{" not in declared:
        raise WrongCall(f"working-directory is {declared!r} in the workflow and cannot be given")
    if given is None and "${{" in declared:
        raise WrongCall(f"missing --working-directory for {declared}")
    return Path(os.environ.get("GITHUB_WORKSPACE") or ".", given if given is not None else declared)


def run(command: list, directory: Path, environment: dict, expect: "str | None") -> int:
    if expect is None:
        return subprocess.run(command, cwd=directory, env=environment, stdin=subprocess.DEVNULL).returncode
    # The failure is planned, so its messages must not become annotations of a green run
    token = secrets.token_hex(16)
    print(f"::stop-commands::{token}", flush=True)
    process = subprocess.Popen(command, cwd=directory, env=environment, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    output = []
    for line in process.stdout:
        output.append(line.decode("utf-8", errors="replace"))
        print(output[-1], end="", flush=True)
    code = process.wait()
    print(f"\n::{token}::", flush=True)
    if code == 0:
        print("::error title=Expected failure::The step succeeded, but it should have failed.")
        return 1
    if not re.search(expect, "".join(output)):
        print(f"::error title=Expected failure::The step failed with code {code} as expected, but the output "
              f"does not match: {expect}".replace("%", "%25"))
        return 1
    print(f"The step failed with code {code}, as expected: {expect}")
    return 0


def main(argv: "list | None" = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Run one step of a workflow file", allow_abbrev=False)
    parser.add_argument("workflow", type=Path)
    parser.add_argument("job")
    parser.add_argument("step", metavar="STEP_ID")
    parser.add_argument("--env", action="append", default=[], metavar="NAME=VALUE")
    parser.add_argument("--working-directory", metavar="DIR")
    parser.add_argument("--expect-failure", metavar="REGEX")
    args = parser.parse_args(argv)
    try:
        given = {}
        for text in args.env:
            name, separator, value = text.partition("=")
            if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or name in given:
                raise WrongCall(f"--env needs NAME=VALUE, once for each name. Got: {name}")
            given[name] = value
        try:
            re.compile(args.expect_failure or "")
            # BaseLoader: every value stays the text that is in the file, as GitHub hands it over
            workflow = yaml.load(args.workflow.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        except (OSError, yaml.YAMLError, re.error) as exc:
            raise WrongCall(str(exc)) from exc
        job, step = find_step(workflow, args.job, args.step)
        body = step.get("run")
        if not body:
            raise WrongCall(f"the step {args.step} has no run:")
        if "${{" in body:
            raise WrongCall(f"the step {args.step} has an expression in run:. Move it to env:")
        if run_setting(workflow, job, step, "shell") != "bash":
            raise WrongCall(f"the step {args.step} does not set shell: bash, directly or in defaults.run")
        environment = {**os.environ, **step_environment(workflow, job, step, given)}
        directory = step_directory(run_setting(workflow, job, step, "working-directory"), args.working_directory)
        if not directory.is_dir():
            raise WrongCall(f"the working directory {directory} does not exist")
        bash = shutil.which("bash")
        if not bash:
            raise WrongCall("bash was not found")
    except WrongCall as exc:
        print(f"::error title=run_workflow_step::{exc}".replace("\n", "%0A"), file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder, "step.sh")
        script.write_text(body, encoding="utf-8", newline="\n")
        if args.expect_failure is not None:
            environment["GITHUB_STEP_SUMMARY"] = str(Path(folder, "summary.md"))   # not in the summary of a green run
        return run([bash, "--noprofile", "--norc", "-eo", "pipefail", script.as_posix()], directory, environment,
                   args.expect_failure)


if __name__ == "__main__":
    sys.exit(main())
