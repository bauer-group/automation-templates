"""Tests for linter_update.

It runs unattended once a week and writes to the issue tracker, so what matters is
when it stays quiet: no newer release, a release somebody already declined, assets
that are not uploaded yet. And that an existing issue is updated, never duplicated.
It also runs a release nobody has reviewed: that happens without a token, and the
job that writes the issue neither runs it nor trusts what the first job passes on.
gh is replaced; the tarball is a real one, holding a stand-in script. Every test of Run
applies to both linters.

Run:  python3 -I tools/tests/test_linter_update.py   (Linux, needs PyYAML)
"""
from __future__ import annotations

import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("linter_update", ROOT / "tools" / "linter_update.py")
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)

DEFAULT = "1.7.12"
MODULE = f"""\
on:
  workflow_call:
    inputs:
      actionlint-version: {{type: string, default: "{DEFAULT}"}}
      shellcheck-severity: {{type: string, default: warning}}
"""
CALLER = """\
jobs:
  validate:
    with:
      lint-paths: |
        .github/workflows/*.yml
        examples/*/*.yml
      ignore-patterns: |
        unknown permission scope "copilot-requests"
"""
ZIZMOR_CALLER = """\
jobs:
  workflow-security:
    with:
      paths: |
        .
        examples/*/*.yml
"""
OWN_CONFIG = "rules: {self-repository: {disable: true}}"
# Records its environment and arguments next to itself (it gets no other variable to
# tell it where), prints two findings and exits like the linter does.
STANDIN = """#!/bin/sh
env > "$0.env"
for arg in "$@"; do echo "$arg"; done > "$0.args"
rc=$(cat "$0.rc" 2>/dev/null || echo @CODE@)
[ "$rc" = @CODE@ ] && echo '@OUTPUT@' && echo '::set-output name=findings::7' >&2
exit "$rc"
"""
FREE_TEXT = "text-from-the-release"
ACTIONLINT_OUTPUT = f"a.yml:1:1: one\nb.yml:2:2: {FREE_TEXT}"
ZIZMOR_OUTPUT = json.dumps([{
    "ident": "rule", "desc": FREE_TEXT, "url": "https://docs.zizmor.sh/audits/#rule",
    "determinations": {"severity": "Low", "confidence": "Low"},
    "locations": [{"symbolic": {"kind": "Primary", "annotation": "", "key": {"Local": {"verbatim_path": "./a.yml"}}},
                   "concrete": {"location": {"start_point": {"row": line, "column": 0}}}}]} for line in (1, 2)])


def issue(number, state, version, title="old title", body=None, name="actionlint"):
    return {"number": number, "state": state, "title": title,
            "body": f"<!-- {name}-update: {version} -->\ntext" if body is None else body}


class Decide(unittest.TestCase):
    def test_versions(self):
        for latest, want in (("1.7.12", "none"), ("1.7.7", "none"), ("1.6.99", "none"), ("1.7.13", "create"),
                             ("1.8.0", "create"), ("2.0.0", "create"), ("nightly", "none"), ("1.8.0-rc1", "none"),
                             ("", "none")):
            with self.subTest(latest=latest):
                self.assertEqual(update.decide("actionlint", DEFAULT, latest, []), (want, None))

    def test_open_issue_is_updated_whatever_version_it_names(self):
        for version in ("1.7.13", "1.8.0"):
            self.assertEqual(update.decide("actionlint", DEFAULT, "1.8.0", [issue(7, "open", version)]), ("update", 7))

    def test_closed_issue(self):
        self.assertEqual(update.decide("actionlint", DEFAULT, "1.8.0", [issue(7, "closed", "1.8.0")]), ("none", None))
        self.assertEqual(update.decide("actionlint", DEFAULT, "1.8.0", [issue(7, "closed", "1.7.13")]), ("create", None))

    def test_unrelated_issues(self):
        others = [issue(1, "open", "", body="actionlint 1.8.0"), issue(2, "open", "", body="chore: release"),
                  {"number": 3, "state": "open", "title": "t", "body": None},
                  issue(4, "open", "1.7.13", name="zizmor")]
        self.assertEqual(update.decide("actionlint", DEFAULT, "1.8.0", others), ("create", None))


class Run(unittest.TestCase):
    name = "actionlint"
    extra_env = {"SHELLCHECK_OPTS": "--severity=warning"}
    standin = STANDIN.replace("@CODE@", "1").replace("@OUTPUT@", ACTIONLINT_OUTPUT)

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = Path(self.dir.name)
        for name, text in ((update.ACTIONLINT_MODULE, MODULE), (update.ACTIONLINT_CALLER, CALLER),
                           (update.ZIZMOR_RELEASE, json.dumps({"version": DEFAULT, "sha256": {}})),
                           (update.ZIZMOR_CALLER, ZIZMOR_CALLER), (".github/zizmor.yml", OWN_CONFIG),
                           ("examples/x/a.yml", ""), ("examples/not-matched.yml", "")):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(root)
        self.bin = root / "bin"
        environ = mock.patch.dict(os.environ, {
            "GITHUB_OUTPUT": str(root / "output"), "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_REPOSITORY": "o/r", "SOME_VARIABLE": "x"})
        environ.start()
        self.addCleanup(environ.stop)
        for name in ("GH_TOKEN", "GITHUB_TOKEN", "VERSION", "FINDINGS"):
            os.environ.pop(name, None)
        self.latest, self.issues, self.assets, self.bad_sum = "1.8.0", [], None, False
        self.written, self.calls = [], []
        real, update.gh = update.gh, self.gh
        self.addCleanup(setattr, update, "gh", real)

    def issue(self, *args, **kwargs):
        return issue(*args, **kwargs, name=self.name)

    def gh(self, *args, stdin=None):
        self.calls.append(args)
        linter = update.LINTERS[self.name]
        tarballs = [tarball.format(version=self.latest) for tarball in linter.tarballs]
        # Without mtime=0 the archive holds the current second, and so its checksum changes with every call
        buffer = io.BytesIO()
        with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as packed, tarfile.open(fileobj=packed, mode="w") as archive:
            member = tarfile.TarInfo(self.name)
            member.size = len(self.standin)
            archive.addfile(member, io.BytesIO(self.standin.encode()))
        if args[:2] == ("api", f"repos/{linter.upstream}/releases/latest"):
            self.digests = [hashlib.sha256(buffer.getvalue()).hexdigest(), *["2" * 64] * (len(tarballs) - 1)]
            shown = ["0" * 64, *self.digests[1:]] if self.bad_sum else self.digests
            assets = [{"name": name, "digest": f"sha256:{digest}"} for name, digest in zip(tarballs, shown)]
            return json.dumps({"tag_name": f"v{self.latest}", "assets": assets if self.assets is None else self.assets})
        if "GET" in args:
            self.assertIn("state=all", args)
            return "".join(json.dumps(i) + "\n" for i in self.issues)
        if args[:2] == ("release", "download"):
            self.assertEqual(args[args.index("-p") + 1], tarballs[0])
            Path(args[args.index("-D") + 1], tarballs[0]).write_bytes(buffer.getvalue())
            return ""
        if args[1:3] in (("-X", "POST"), ("-X", "PATCH")):
            self.written.append((args[2], args[3], json.loads(stdin)))
            return "https://github.com/o/r/issues/1\n"
        raise AssertionError(f"unexpected gh call: {args}")

    def run_command(self, command, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            update.COMMANDS[command](self.name, *args)
        return out.getvalue()

    def outputs(self):
        path = Path("output")
        return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines()) if path.exists() else {}

    def run_jobs(self, returncode=None):
        """Both jobs, with the step and job conditions of the workflow."""
        log = self.run_command("fetch", str(self.bin))
        if "version" not in self.outputs():
            return log
        if returncode is not None:
            Path(f"{self.bin}/{self.name}.rc").write_text(str(returncode), encoding="utf-8")
        log += self.run_command("lint", str(self.bin))
        os.environ["VERSION"], os.environ["FINDINGS"] = self.outputs()["version"], self.outputs()["findings"]
        # The second job runs on a machine of its own.
        shutil.rmtree(self.bin)
        return log + self.run_command("report")

    def test_no_newer_release(self):
        self.latest, self.assets = DEFAULT, []
        self.assertIn("Nothing to report", self.run_jobs())
        self.assertEqual((self.outputs(), self.written), ({}, []))

    def test_new_release_opens_one_issue(self):
        self.run_jobs()
        [(method, path, sent)] = self.written
        self.assertEqual((method, path), ("POST", "repos/{owner}/{repo}/issues"))
        self.assertIn("1.8.0", sent["title"])
        for digest in self.digests:
            self.assertIn(f"`{digest}`", sent["body"])
        self.assertIn("2 finding(s) in this repository", sent["body"])
        # The next run finds that issue: same content, so nothing is written.
        self.issues, self.written = [{"number": 9, "state": "open", **sent}], []
        self.assertIn("up to date", self.run_jobs())
        self.assertEqual(self.written, [])

    def test_lints_with_the_settings_of_the_validation_run(self):
        self.run_command("fetch", str(self.bin))
        self.run_command("lint", str(self.bin))
        self.check_arguments(Path(f"{self.bin}/{self.name}.args").read_text(encoding="utf-8").splitlines())

    def check_arguments(self, arguments):
        self.assertEqual(arguments, ["-oneline", "-ignore", 'unknown permission scope "copilot-requests"',
                                     ".github/workflows/modules-validate-workflows.yml",
                                     ".github/workflows/workflow-security.yml",
                                     ".github/workflows/workflow-validation.yml", "examples/x/a.yml"])

    def test_the_release_gets_a_minimal_environment(self):
        self.run_command("fetch", str(self.bin))
        self.run_command("lint", str(self.bin))
        env = dict(line.split("=", 1) for line in
                   Path(f"{self.bin}/{self.name}.env").read_text(encoding="utf-8").splitlines())
        # PWD, SHLVL, _ and OLDPWD are set by the stand-in's own shell.
        self.assertEqual(set(env) - {"PWD", "SHLVL", "_", "OLDPWD"}, {"PATH", "HOME", *self.extra_env})
        self.assertEqual({name: env[name] for name in self.extra_env}, self.extra_env)
        self.assertNotEqual(env["HOME"], os.environ.get("HOME"))

    def test_the_release_never_runs_next_to_a_token(self):
        self.run_command("fetch", str(self.bin))
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "t"}):
                with self.assertRaises(SystemExit) as caught:
                    self.run_command("lint", str(self.bin))
                self.assertIn("must not hold a token", str(caught.exception))
        self.assertFalse(Path(f"{self.bin}/{self.name}.env").exists())

    def test_text_of_the_release_stays_in_the_log(self):
        log = self.run_jobs()
        # The runner ignores commands between ::stop-commands::TOKEN and ::TOKEN::.
        shown = re.search(r"^::stop-commands::([0-9a-f]{32})\n(.*)^::\1::$", log, re.S | re.M)
        self.assertIn(FREE_TEXT, shown[2])
        self.assertIn("::set-output", shown[2])
        self.assertNotIn(FREE_TEXT, log.replace(shown[0], ""))
        self.assertNotIn(FREE_TEXT, json.dumps(self.written))
        self.assertEqual(self.outputs(), {"version": "1.8.0", "findings": "2"})

    def test_report_rejects_invalid_outputs(self):
        for version, findings in (("", "2"), ("1.8", "2"), ("v1.8.0", "2"), ("1.8.0\n", "2"), ("1.8.0 x", "2"),
                                  ("1.8.0١", "2"), ("1.١.0", "2"), ("$(id)", "2"), ("1.8.0", "two"),
                                  ("1.8.0", "-1"), ("1.8.0", "2\n"), ("1.8.0", "2 @team"), ("1.8.0", "٢"),
                                  ("1.8.0", "1" * 7)):
            with self.subTest(version=version, findings=findings), \
                    mock.patch.dict(os.environ, {"VERSION": version, "FINDINGS": findings}):
                with self.assertRaises(SystemExit) as caught:
                    self.run_command("report")
                self.assertRegex(str(caught.exception), "VERSION is not|FINDINGS is not")
        self.assertEqual(self.calls, [])

    def test_report_only_accepts_the_latest_release(self):
        os.environ["VERSION"], os.environ["FINDINGS"] = "9.9.9", "0"
        self.assertIn("::warning", self.run_command("report"))
        self.assertEqual(self.written, [])

    def test_open_issue_for_an_older_release_is_updated(self):
        self.issues = [self.issue(4, "closed", "1.7.13"), self.issue(7, "open", "1.7.14")]
        self.run_jobs()
        [(method, path, sent)] = self.written
        self.assertEqual((method, path), ("PATCH", "repos/{owner}/{repo}/issues/7"))
        self.assertIn(f"{self.name}-update: 1.8.0", sent["body"])

    def test_closed_issue_for_this_release_stays_closed(self):
        self.issues = [self.issue(4, "closed", "1.8.0")]
        self.assertIn("Nothing to report", self.run_jobs())
        self.assertEqual(self.written, [])

    def test_missing_assets_do_not_fail_the_run(self):
        first = update.LINTERS[self.name].tarballs[0].format(version="1.8.0")
        for assets in ([], [{"name": "other.tar.gz", "digest": f"sha256:{'1' * 64}"}], [{"name": first, "digest": None}]):
            with self.subTest(assets=assets):
                self.assets = assets
                self.assertIn("::warning", self.run_jobs())
                self.assertEqual((self.outputs(), self.written), ({}, []))

    def test_a_release_that_cannot_lint_is_reported(self):
        self.run_jobs(returncode=3)
        self.assertEqual(self.outputs()["findings"], "")
        self.assertIn("it could not lint this repository", self.written[0][2]["body"])

    def test_wrong_checksum_fails_and_runs_nothing(self):
        self.bad_sum = True
        with self.assertRaises(SystemExit) as caught:
            self.run_command("fetch", str(self.bin))
        self.assertIn("does not match", str(caught.exception))
        self.assertEqual((self.outputs(), self.written), ({}, []))
        self.assertFalse(self.bin.exists())


class RunZizmor(Run):
    name = "zizmor"
    extra_env = {}
    standin = STANDIN.replace("@CODE@", "0").replace("@OUTPUT@", ZIZMOR_OUTPUT)

    def check_arguments(self, arguments):
        self.assertIn("--strict-collection", arguments)
        self.assertIn("--offline", arguments)
        self.assertEqual(arguments[arguments.index("--"):], ["--", ".", "./examples/x/a.yml"])

    def test_a_result_that_cannot_be_read_is_not_a_number(self):
        self.standin = self.standin.replace('"ident"', '"id"')
        self.run_jobs()
        self.assertEqual(self.outputs()["findings"], "")


class Workflow(unittest.TestCase):
    def setUp(self):
        self.workflow = update.load(ROOT / ".github/workflows/linter-update.yml")
        self.pairs = [(name, self.workflow["jobs"][name], self.workflow["jobs"][f"{name}-report"])
                      for name in update.LINTERS]

    def test_forks_and_timeouts(self):
        self.assertEqual(len(self.workflow["jobs"]), 2 * len(self.pairs))
        for name, lint, report in self.pairs:
            self.assertEqual(lint["if"], "github.repository == 'bauer-group/automation-templates'")
            self.assertEqual((report["needs"], report["if"]), (name, f"needs.{name}.outputs.version != ''"))
            for job in (lint, report):
                self.assertIsInstance(job["timeout-minutes"], int)
                self.assertEqual(job["env"]["LINTER"], name)

    def test_only_the_job_that_never_runs_the_release_can_write(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        for _, lint, report in self.pairs:
            self.assertEqual(lint["permissions"], {"contents": "read"})
            self.assertEqual(report["permissions"], {"contents": "read", "issues": "write"})
            commands = [[re.search(r'linter_update\.py "\$LINTER" (\w+)', step["run"])[1]
                         for step in job["steps"] if "run" in step] for job in (lint, report)]
            self.assertEqual(commands, [["fetch", "lint"], ["report"]])

    def test_the_lint_step_is_last_and_holds_no_token(self):
        self.assertNotIn("env", self.workflow)
        for name, lint, report in self.pairs:
            step = lint["steps"][-1]
            self.assertEqual((step["id"], step["if"]), ("lint", "steps.fetch.outputs.version != ''"))
            self.assertNotIn("env", step)
            self.assertEqual(lint["env"], {"LINTER": name})
            for job in (lint, report):
                [checkout] = [s for s in job["steps"] if "uses" in s]
                self.assertIs(checkout["with"]["persist-credentials"], False)

    def test_only_version_and_findings_cross_over_and_through_env(self):
        for name, lint, report in self.pairs:
            self.assertEqual(lint["outputs"], {"version": "${{ steps.fetch.outputs.version }}",
                                               "findings": "${{ steps.lint.outputs.findings }}"})
            self.assertEqual(report["env"], {"LINTER": name, "VERSION": f"${{{{ needs.{name}.outputs.version }}}}",
                                             "FINDINGS": f"${{{{ needs.{name}.outputs.findings }}}}"})
            for step in [*lint["steps"], *report["steps"]]:
                self.assertNotIn("${{", step.get("run", ""))
                self.assertNotIn("needs.", str(step))

    def test_the_real_files_have_what_is_read(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(ROOT)
        for name, linter in update.LINTERS.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as work:
                self.assertIsNotNone(update.parse(linter.current()))
                command, _ = linter.command(Path("binary"), Path(work))
                self.assertIn("workflow-validation.yml" if name == "actionlint" else ".", " ".join(command))


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
