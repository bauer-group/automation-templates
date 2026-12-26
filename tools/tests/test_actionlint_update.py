"""Tests for actionlint_update.

It runs unattended once a week and writes to the issue tracker, so what matters is
when it stays quiet: no newer release, a release somebody already declined, assets
that are not uploaded yet. And that an existing issue is updated, never duplicated.
gh is replaced; the tarball is a real one, holding a stand-in actionlint script.

Run:  python3 -I tools/tests/test_actionlint_update.py   (Linux, needs PyYAML)
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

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
# Records what it was called with; prints two findings and exits like actionlint does.
STANDIN = """#!/bin/sh
{ echo "$SHELLCHECK_OPTS"; for arg in "$@"; do echo "$arg"; done; } > "$RECORD"
[ "${STANDIN_RC:-1}" = 1 ] && printf 'a.yml:1:1: one\\nb.yml:2:2: two\\n'
exit "${STANDIN_RC:-1}"
"""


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
        os.environ["RECORD"] = str(root / "record")
        os.environ.pop("STANDIN_RC", None)
        self.latest, self.issues, self.assets, self.bad_sum = "1.8.0", [], None, False
        self.written = []
        real, update.gh = update.gh, self.gh
        self.addCleanup(setattr, update, "gh", real)

    def gh(self, *args, stdin=None):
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
            with tarfile.open(target / tarball, "w:gz") as archive:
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

    def run_main(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(update.main(), 0)
        return out.getvalue()

    def test_no_newer_release(self):
        self.latest, self.assets = DEFAULT, []
        self.assertIn("Nothing to report", self.run_main())
        self.assertEqual(self.written, [])

    def test_new_release_opens_one_issue(self):
        self.run_main()
        [(method, path, sent)] = self.written
        self.assertEqual((method, path), ("POST", "repos/{owner}/{repo}/issues"))
        self.assertIn("1.8.0", sent["title"])
        self.assertIn(self.digest, sent["body"])
        self.assertIn("2 finding(s) in 3 files", sent["body"])
        # The next run finds that issue: same content, so nothing is written.
        self.issues, self.written = [{"number": 9, "state": "open", **sent}], []
        self.assertIn("up to date", self.run_main())
        self.assertEqual(self.written, [])

    def test_lints_with_the_settings_of_the_validation_run(self):
        self.run_main()
        self.assertEqual(Path("record").read_text(encoding="utf-8").splitlines(),
                         ["--severity=warning", "-oneline", "-ignore", 'unknown permission scope "copilot-requests"',
                          update.MODULE, update.CALLER, "examples/x/a.yml"])

    def test_open_issue_for_an_older_release_is_updated(self):
        self.issues = [issue(4, "closed", "1.7.13"), issue(7, "open", "1.7.14")]
        self.run_main()
        [(method, path, sent)] = self.written
        self.assertEqual((method, path), ("PATCH", "repos/{owner}/{repo}/issues/7"))
        self.assertIn("actionlint-update: 1.8.0", sent["body"])

    def test_missing_assets_do_not_fail_the_run(self):
        self.assets = ["actionlint_1.8.0_darwin_arm64.tar.gz"]
        self.assertIn("::warning", self.run_main())
        self.assertEqual(self.written, [])

    def test_a_release_that_cannot_lint_is_reported(self):
        os.environ["STANDIN_RC"] = "3"
        self.run_main()
        self.assertIn("could not lint this repository (exit code 3)", self.written[0][2]["body"])

    def test_wrong_checksum_fails_and_writes_nothing(self):
        self.bad_sum = True
        with self.assertRaises(SystemExit) as caught:
            self.run_main()
        self.assertIn("does not match", str(caught.exception))
        self.assertEqual(self.written, [])
        self.assertFalse(Path("record").exists())


class Workflow(unittest.TestCase):
    def test_forks_permissions_and_timeout(self):
        workflow = update.yaml.safe_load((ROOT / ".github/workflows/actionlint-update.yml").read_text(encoding="utf-8"))
        job = workflow["jobs"]["check"]
        self.assertEqual(job["if"], "github.repository == 'bauer-group/automation-templates'")
        self.assertEqual(job["permissions"], {"contents": "read", "issues": "write"})
        self.assertIsInstance(job["timeout-minutes"], int)

    def test_the_real_files_have_what_is_read(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(ROOT)
        self.assertIsNotNone(update.parse(update.module_inputs()["actionlint-version"]["default"]))


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
