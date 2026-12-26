"""Tests for actionlint_update.

It runs unattended once a week and writes to the issue tracker, so what matters is
when it stays quiet: no newer release, a release somebody already declined, assets
that are not uploaded yet. And that an existing issue is updated, never duplicated.
It also runs a release nobody has reviewed: that happens without a token, and the
job that writes the issue neither runs it nor trusts what the first job passes on.
gh is replaced; the tarball is a real one, holding a stand-in actionlint script.

Run:  python3 -I tools/tests/test_actionlint_update.py   (Linux, needs PyYAML)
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
spec = importlib.util.spec_from_file_location("actionlint_update", ROOT / "tools" / "actionlint_update.py")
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
# Records its environment and arguments next to itself (it gets no other variable to
# tell it where), prints two findings and exits like actionlint does.
STANDIN = """#!/bin/sh
env > "$0.env"
for arg in "$@"; do echo "$arg"; done > "$0.args"
rc=$(cat "$0.rc" 2>/dev/null || echo 1)
[ "$rc" = 1 ] && printf 'a.yml:1:1: one %s\\n::set-output name=findings::7\\n' "$FREE_TEXT"
exit "$rc"
"""
FREE_TEXT = "text-from-the-release"
STANDIN = STANDIN.replace("$FREE_TEXT", FREE_TEXT)


def issue(number, state, version, title="old title", body=None):
    return {"number": number, "state": state, "title": title,
            "body": f"<!-- actionlint-update: {version} -->\ntext" if body is None else body}


class Decide(unittest.TestCase):
    def test_versions(self):
        for latest, want in (("1.7.12", "none"), ("1.7.7", "none"), ("1.6.99", "none"), ("1.7.13", "create"),
                             ("1.8.0", "create"), ("2.0.0", "create"), ("nightly", "none"), ("1.8.0-rc1", "none"),
                             ("", "none")):
            with self.subTest(latest=latest):
                self.assertEqual(update.decide(DEFAULT, latest, []), (want, None))

    def test_open_issue_is_updated_whatever_version_it_names(self):
        for version in ("1.7.13", "1.8.0"):
            self.assertEqual(update.decide(DEFAULT, "1.8.0", [issue(7, "open", version)]), ("update", 7))

    def test_closed_issue(self):
        self.assertEqual(update.decide(DEFAULT, "1.8.0", [issue(7, "closed", "1.8.0")]), ("none", None))
        self.assertEqual(update.decide(DEFAULT, "1.8.0", [issue(7, "closed", "1.7.13")]), ("create", None))

    def test_unrelated_issues(self):
        others = [issue(1, "open", "", body="actionlint 1.8.0"), issue(2, "open", "", body="chore: release"),
                  {"number": 3, "state": "open", "title": "t", "body": None}]
        self.assertEqual(update.decide(DEFAULT, "1.8.0", others), ("create", None))


class Run(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = Path(self.dir.name)
        for name, text in ((update.MODULE, MODULE), (update.CALLER, CALLER), ("examples/x/a.yml", ""),
                           ("examples/not-matched.yml", "")):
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

    def gh(self, *args, stdin=None):
        self.calls.append(args)
        tarball, sums = f"actionlint_{self.latest}_linux_amd64.tar.gz", f"actionlint_{self.latest}_checksums.txt"
        if args[:2] == ("api", "repos/rhysd/actionlint/releases/latest"):
            return f"v{self.latest}\n"
        if "GET" in args:
            self.assertIn("state=all", args)
            return "".join(json.dumps(i) + "\n" for i in self.issues)
        if args[:2] == ("release", "view"):
            return "\n".join([tarball, sums] if self.assets is None else self.assets)
        if args[:2] == ("release", "download"):
            target = Path(args[args.index("-D") + 1])
            # Without mtime=0 the archive holds the current second, and so its checksum changes with every call
            with gzip.GzipFile(target / tarball, "wb", mtime=0) as packed, \
                    tarfile.open(fileobj=packed, mode="w") as archive:
                member = tarfile.TarInfo("actionlint")
                member.size = len(STANDIN)
                archive.addfile(member, io.BytesIO(STANDIN.encode()))
            self.digest = hashlib.sha256((target / tarball).read_bytes()).hexdigest()
            shown = "0" * 64 if self.bad_sum else self.digest
            (target / sums).write_text(f"{'1' * 64}  other.tar.gz\n{shown}  {tarball}\n", encoding="utf-8")
            return ""
        if args[1:3] in (("-X", "POST"), ("-X", "PATCH")):
            self.written.append((args[2], args[3], json.loads(stdin)))
            return "https://github.com/o/r/issues/1\n"
        raise AssertionError(f"unexpected gh call: {args}")

    def run_command(self, name, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            update.COMMANDS[name](*args)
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
            Path(f"{self.bin}/actionlint.rc").write_text(str(returncode), encoding="utf-8")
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
        self.assertIn(f"`{self.digest}`", sent["body"])
        self.assertIn("2 finding(s) in this repository", sent["body"])
        # The next run finds that issue: same content, so nothing is written.
        self.issues, self.written = [{"number": 9, "state": "open", **sent}], []
        self.assertIn("up to date", self.run_jobs())
        self.assertEqual(self.written, [])

    def test_lints_with_the_settings_of_the_validation_run(self):
        self.run_command("fetch", str(self.bin))
        self.run_command("lint", str(self.bin))
        self.assertEqual(Path(f"{self.bin}/actionlint.args").read_text(encoding="utf-8").splitlines(),
                         ["-oneline", "-ignore", 'unknown permission scope "copilot-requests"',
                          update.MODULE, update.CALLER, "examples/x/a.yml"])

    def test_the_release_gets_a_minimal_environment(self):
        self.run_command("fetch", str(self.bin))
        self.run_command("lint", str(self.bin))
        env = dict(line.split("=", 1) for line in
                   Path(f"{self.bin}/actionlint.env").read_text(encoding="utf-8").splitlines())
        # PWD, SHLVL, _ and OLDPWD are set by the stand-in's own shell.
        self.assertEqual(set(env) - {"PWD", "SHLVL", "_", "OLDPWD"}, {"PATH", "HOME", "SHELLCHECK_OPTS"})
        self.assertEqual(env["SHELLCHECK_OPTS"], "--severity=warning")
        self.assertNotEqual(env["HOME"], os.environ.get("HOME"))

    def test_the_release_never_runs_next_to_a_token(self):
        self.run_command("fetch", str(self.bin))
        for name in ("GH_TOKEN", "GITHUB_TOKEN"):
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: "t"}):
                with self.assertRaises(SystemExit) as caught:
                    self.run_command("lint", str(self.bin))
                self.assertIn("must not hold a token", str(caught.exception))
        self.assertFalse(Path(f"{self.bin}/actionlint.env").exists())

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
        self.issues = [issue(4, "closed", "1.7.13"), issue(7, "open", "1.7.14")]
        self.run_jobs()
        [(method, path, sent)] = self.written
        self.assertEqual((method, path), ("PATCH", "repos/{owner}/{repo}/issues/7"))
        self.assertIn("actionlint-update: 1.8.0", sent["body"])

    def test_closed_issue_for_this_release_stays_closed(self):
        self.issues = [issue(4, "closed", "1.8.0")]
        self.assertIn("Nothing to report", self.run_jobs())
        self.assertEqual(self.written, [])

    def test_missing_assets_do_not_fail_the_run(self):
        self.assets = ["actionlint_1.8.0_darwin_arm64.tar.gz"]
        self.assertIn("::warning", self.run_jobs())
        self.assertEqual((self.outputs(), self.written), ({}, []))

    def test_a_release_that_cannot_lint_is_reported(self):
        self.run_jobs(returncode=3)
        self.assertEqual(self.outputs()["findings"], "")
        self.assertIn("it could not lint this repository", self.written[0][2]["body"])

    def test_wrong_checksum_fails_and_writes_nothing(self):
        self.bad_sum = True
        os.environ["VERSION"], os.environ["FINDINGS"] = "1.8.0", "0"
        for command in (("fetch", str(self.bin)), ("report",)):
            with self.subTest(command=command[0]), self.assertRaises(SystemExit) as caught:
                self.run_command(*command)
            self.assertIn("does not match", str(caught.exception))
        self.assertEqual((self.outputs(), self.written), ({}, []))
        self.assertFalse(self.bin.exists())


class Workflow(unittest.TestCase):
    def setUp(self):
        text = (ROOT / ".github/workflows/actionlint-update.yml").read_text(encoding="utf-8")
        self.workflow = update.yaml.safe_load(text)
        self.lint, self.report = self.workflow["jobs"]["lint"], self.workflow["jobs"]["report"]

    def test_forks_and_timeouts(self):
        self.assertEqual(set(self.workflow["jobs"]), {"lint", "report"})
        self.assertEqual(self.lint["if"], "github.repository == 'bauer-group/automation-templates'")
        self.assertEqual((self.report["needs"], self.report["if"]), ("lint", "needs.lint.outputs.version != ''"))
        for job in (self.lint, self.report):
            self.assertIsInstance(job["timeout-minutes"], int)

    def test_only_the_job_that_never_runs_the_release_can_write(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertEqual(self.lint["permissions"], {"contents": "read"})
        self.assertEqual(self.report["permissions"], {"contents": "read", "issues": "write"})
        commands = [[re.search(r"actionlint_update\.py (\w+)", step["run"])[1] for step in job["steps"] if "run" in step]
                    for job in (self.lint, self.report)]
        self.assertEqual(commands, [["fetch", "lint"], ["report"]])

    def test_the_lint_step_is_last_and_holds_no_token(self):
        step = self.lint["steps"][-1]
        self.assertEqual((step["id"], step["if"]), ("lint", "steps.fetch.outputs.version != ''"))
        self.assertNotIn("env", step)
        self.assertNotIn("env", self.lint)
        self.assertNotIn("env", self.workflow)
        for job in (self.lint, self.report):
            [checkout] = [s for s in job["steps"] if "uses" in s]
            self.assertIs(checkout["with"]["persist-credentials"], False)

    def test_only_version_and_findings_cross_over_and_through_env(self):
        self.assertEqual(self.lint["outputs"], {"version": "${{ steps.fetch.outputs.version }}",
                                                "findings": "${{ steps.lint.outputs.findings }}"})
        env = self.report["steps"][-1]["env"]
        self.assertEqual({k: v for k, v in env.items() if "needs." in v},
                         {"VERSION": "${{ needs.lint.outputs.version }}",
                          "FINDINGS": "${{ needs.lint.outputs.findings }}"})
        for job in (self.lint, self.report):
            for step in job["steps"]:
                self.assertNotIn("${{", step.get("run", ""))

    def test_the_real_files_have_what_is_read(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(ROOT)
        self.assertIsNotNone(update.parse(update.default_version()))


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
