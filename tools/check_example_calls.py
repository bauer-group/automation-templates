#!/usr/bin/env python3
"""Check the shipped examples against the templates they call.

The examples call templates the way a consumer copies them:
bauer-group/automation-templates/.github/workflows/<file>.yml@main. actionlint
cannot resolve a remote ref, so it no longer compares such a call with the
template, and the permission ceiling check in modules-validate-workflows.yml
reads .github/workflows only. GitHub refuses to start a run whose call does
not fit the template, so an example that drifted fails for everyone who
copies it.

This resolves every such call to the template in this checkout and reports:

  * a ref other than @main, a template that is missing or not reusable
  * with:/secrets: keys the template does not declare, required inputs or
    secrets not passed, a literal with: value of the wrong type
  * needs.<job>.outputs.<name> for an output the template does not declare
  * a scope the template's jobs request - including workflows they call in
    turn - that the caller does not grant

Exit code 1 when anything is reported.

Usage:  python tools/check_example_calls.py [FILE ...]
        (default: every .yml/.yaml under github/workflows/examples/)
"""
from __future__ import annotations

import glob
import os
import re
import sys
from typing import Dict, List, Optional

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = "github/workflows/examples"
CALL = re.compile(r"^(?:\./|bauer-group/automation-templates/)\.github/workflows/"
                  r"([\w.-]+\.ya?ml)(?:@(\S+))?$")
NEEDS_OUTPUT = re.compile(r"\bneeds\.([\w-]+)\.outputs\.([\w-]+)")
LEVEL = {"none": 0, "read": 1, "write": 2}
# What a caller without any permissions block gets when the repository default
# is "read repository contents and packages" - the same assumption as the
# ceiling check in modules-validate-workflows.yml.
RESTRICTED_DEFAULT = {"contents": "read", "packages": "read"}


def load(path: str):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def workflow_call(doc) -> Optional[dict]:
    """The workflow_call block ({} when it has no configuration), else None."""
    on = doc.get("on", doc.get(True)) if isinstance(doc, dict) else None  # YAML 1.1: on == True
    if on == "workflow_call" or (isinstance(on, list) and "workflow_call" in on):
        return {}
    if isinstance(on, dict) and "workflow_call" in on:
        return on["workflow_call"] or {}
    return None


def perms(value) -> Optional[Dict[str, str]]:
    """A permissions value as {scope: level}; '*' stands for read-all/write-all."""
    if value is None:
        return None
    if value in ("read-all", "write-all"):
        return {"*": value[:-4]}
    return {str(k): str(v) for k, v in (value or {}).items()}


def level(grant: Dict[str, str], scope: str) -> int:
    return LEVEL.get(grant.get(scope, grant.get("*", "none")), 0)


class Templates:
    def __init__(self, root: str) -> None:
        self.dir = os.path.join(root, ".github", "workflows")
        self._docs: Dict[str, object] = {}
        self._needs: Dict[str, Dict[str, str]] = {}

    def doc(self, name: str):
        if name not in self._docs:
            path = os.path.join(self.dir, name)
            self._docs[name] = load(path) if os.path.isfile(path) else None
        return self._docs[name]

    def needs(self, name: str, stack: tuple = ()) -> Dict[str, str]:
        """Every scope the template's jobs request, workflows they call included.

        A job's own block, else the workflow's, is what it requests. A called
        workflow can only narrow that, so a nested call counts only when its
        job sets no grant at all and inherits the caller's.
        """
        if name in self._needs:
            return self._needs[name]
        doc = self.doc(name)
        if not isinstance(doc, dict) or name in stack:
            return {}
        top = perms(doc.get("permissions"))
        need = dict(top or {})
        for job in (doc.get("jobs") or {}).values():
            if not isinstance(job, dict):
                continue
            grant = perms(job.get("permissions"))
            if grant is None:
                grant = top
            nested = CALL.match(str(job.get("uses") or ""))
            if grant is None and nested:
                grant = self.needs(nested.group(1), stack + (name,))
            for scope, lvl in (grant or {}).items():
                if LEVEL.get(lvl, 0) > LEVEL.get(need.get(scope, "none"), 0):
                    need[scope] = lvl
        self._needs[name] = need
        return need


def type_error(spec: dict, value) -> Optional[str]:
    if isinstance(value, str) and "${{" in value:
        return None  # decided at run time
    expected = (spec or {}).get("type")
    if expected == "boolean" and not isinstance(value, bool):
        return "boolean"
    if expected == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return "number"
    if expected == "string" and isinstance(value, (dict, list)):
        return "string"
    return None


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)


def check_file(path: str, templates: Templates) -> List[str]:
    doc = load(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("jobs"), dict):
        return []
    found: List[str] = []
    top = perms(doc.get("permissions"))
    outputs: Dict[str, set] = {}
    for jid, job in doc["jobs"].items():
        match = CALL.match(str(job.get("uses") or "")) if isinstance(job, dict) else None
        if not match:
            continue
        name, ref = match.groups()
        where = f"job '{jid}' -> {name}"
        if ref != "main":
            found.append(f"{where}: call it as bauer-group/automation-templates/"
                         f".github/workflows/{name}@main - the form a consumer copies")
        tdoc = templates.doc(name)
        call = workflow_call(tdoc)
        if call is None:
            found.append(f"{where}: " + ("the template has no workflow_call trigger"
                                         if tdoc is not None else "the template does not exist"))
            continue
        inputs = call.get("inputs") or {}
        secrets = call.get("secrets") or {}
        outputs[jid] = set(call.get("outputs") or {})

        given = job.get("with") or {}
        for key, value in given.items():
            wrong = type_error(inputs[key], value) if key in inputs else None
            if key not in inputs:
                found.append(f"{where}: with.{key} is not an input of the template")
            elif wrong:
                found.append(f"{where}: with.{key}: {value!r} is not a {wrong}")
        for key, spec in inputs.items():
            spec = spec or {}
            if spec.get("required") and "default" not in spec and key not in given:
                found.append(f"{where}: required input {key} is not passed")

        passed = job.get("secrets")
        if passed != "inherit":
            passed = passed or {}
            for key in passed:
                if key not in secrets:
                    found.append(f"{where}: secrets.{key} is not declared by the template")
            for key, spec in secrets.items():
                if (spec or {}).get("required") and key not in passed:
                    found.append(f"{where}: required secret {key} is not passed")

        grant, source = perms(job.get("permissions")), "the job"
        if grant is None:
            grant, source = top, "the workflow"
        if grant is None:
            grant, source = RESTRICTED_DEFAULT, "the restricted default (no permissions block)"
        short = sorted(f"{scope}: {lvl}" for scope, lvl in templates.needs(name).items()
                       if level(grant, scope) < LEVEL.get(lvl, 0))
        if short:
            found.append(f"{where}: requests {', '.join(short)}, which {source} does not grant")

    for text in strings(doc):
        for jid, out in NEEDS_OUTPUT.findall(text):
            if jid in outputs and out not in outputs[jid]:
                found.append(f"needs.{jid}.outputs.{out}: job '{jid}' calls a template "
                             "without that output")
    return sorted(set(found))


def main(argv: List[str]) -> int:
    files = argv or sorted(
        glob.glob(os.path.join(ROOT, EXAMPLES, "**", "*.yml"), recursive=True)
        + glob.glob(os.path.join(ROOT, EXAMPLES, "**", "*.yaml"), recursive=True))
    templates = Templates(ROOT)
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    total = 0
    for path in files:
        shown = os.path.relpath(path, ROOT).replace(os.sep, "/")
        for msg in check_file(path, templates):
            total += 1
            print(f"::error file={shown}::{msg}" if annotate else f"{shown}: {msg}")
    print(f"{len(files)} file(s) checked, {total} finding(s)")
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
