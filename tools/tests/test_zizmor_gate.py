"""Tests for .github/zizmor/zizmor_gate.py, the logic of modules-zizmor-scan.yml.

What matters most: an audit that did not happen, or not completely, must never look
like a clean one. Then that exactly the findings above both limits block, that the
exceptions of a repository are merged as documented and always visible, and that text
from an audited file can neither run a command of the runner nor break the summary.

zizmor is replaced by a script that answers what the test wants. The demo workflow
demo-zizmor.yml runs the real one.

Run:  python3 -I tools/tests/test_zizmor_gate.py   (Linux, needs PyYAML)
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
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("zizmor_gate", ROOT / ".github" / "zizmor" / "zizmor_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

# Counts its calls and answers from files: N.rc, N.out, N.err for the call number N, or without a number
# for every call. Records its arguments and environment.
STANDIN = """#!/bin/sh
cd "$(dirname "$0")"
n=$(($(cat calls 2>/dev/null || echo 0) + 1)); echo $n > calls
for arg in "$@"; do echo "$arg"; done > $n.args
env > $n.env
answer() { cat "$n.$1" 2>/dev/null || cat "$1" 2>/dev/null; }
answer out; answer err >&2
exit "$(answer rc || echo 0)"
"""


def entry(rule="rule-a", severity="High", confidence="High", path="./.github/workflows/a.yml", row=4,
          annotation="note", url="https://docs.zizmor.sh/audits/#rule-a", desc="description"):
    def location(kind, row):
        return {"symbolic": {"kind": kind, "annotation": annotation, "key": {"Local": {"verbatim_path": path}}},
                "concrete": {"location": {"start_point": {"row": row, "column": 2}}}}
    return {"ident": rule, "desc": desc, "url": url,
            "determinations": {"severity": severity, "confidence": confidence, "persona": "Regular"},
            "locations": [location("Hidden", 0), location("Primary", row)]}


class Configuration(unittest.TestCase):
    central = {"pins": {"config": {"policies": {"ours/*": "any", "*": "ref-pin"}}},
               "secrets": {"disable": True}, "third": {"ignore": ["a.yml"]}}

    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "zizmor.yml")
            path.write_text(text, encoding="utf-8")
            return gate.load_rules(path)

    def test_merge(self):
        own = {"pins": {"config": {"policies": {"*": "hash-pin", "x/y": "any"}}}, "secrets": {"disable": False},
               "third": {"ignore": ["a.yml", "b.yml:3"]}, "new": {"ignore": ["c.yml"]}}
        self.assertEqual(gate.merge(self.central, own), {
            "pins": {"config": {"policies": {"ours/*": "any", "*": "hash-pin", "x/y": "any"}}},
            "secrets": {"disable": False}, "third": {"ignore": ["a.yml", "b.yml:3"]}, "new": {"ignore": ["c.yml"]}})
        self.assertEqual(gate.merge(self.central, {}), self.central)

    def test_a_key_without_a_value_changes_nothing(self):
        own = {"pins": {"config": {"policies": None}}, "secrets": {"disable": None}}
        self.assertEqual(gate.merge(self.central, own), self.central)
        self.assertEqual(gate.deviations(self.central, own), [])

    def test_every_deviation_is_listed(self):
        for own, want in (
                ({"new": {"disable": True}}, ["new: switched off"]),
                ({"secrets": {"disable": False}}, ["secrets: switched on, the central rules have it off"]),
                ({"third": {"ignore": ["a.yml", "b.yml:3"]}}, ["third: ignored in b&#46;yml&#58;3"]),
                ({"pins": {"config": {"policies": {"*": "any"}}}},
                 ["pins: config&#46;policies&#46;&#42; set to &#34;any&#34; instead of &#34;ref-pin&#34;"]),
                ({"new": {"remap": {"severity": "low"}, "ignore": ["x.yml"]}},
                 ["new: remap&#46;severity set to &#34;low&#34;", "new: ignored in x&#46;yml"])):
            with self.subTest(own=own):
                self.assertEqual(gate.deviations(self.central, own), want)

    def test_a_long_ignore_list_is_cut(self):
        [line] = gate.deviations({}, {"new": {"ignore": [f"{number}.yml" for number in range(5000)]}})
        self.assertLess(len(line), 1000)
        self.assertIn("and 4980 more", line)

    def test_what_equals_the_central_rules_is_no_deviation(self):
        self.assertEqual(gate.deviations(self.central, self.central), [])
        self.assertEqual(gate.deviations(self.central, {"new": {"disable": False}, "pins": {}}), [])

    def test_files(self):
        self.assertEqual(self.load("# only a comment\n"), {})
        self.assertEqual(self.load("rules:\n"), {})
        self.assertEqual(self.load("rules: {a: }\n"), {"a": {}})
        for text in ("- a\n", "rules: [a]\n", "rules: {a: yes}\n", "rules: {a: {ignore: b.yml}}\n", "rule: {}\n",
                     "rules: [\n", "a: b: c\n"):
            with self.subTest(text=text), self.assertRaises(gate.GateError):
                self.load(text)

    def test_the_real_files(self):
        policy = gate.load_rules(gate.HERE / "policy.yml")
        self.assertEqual(policy["unpinned-uses"]["config"]["policies"], {"bauer-group/*": "any", "*": "ref-pin"})
        gate.load_rules(ROOT / ".github" / "zizmor.yml")
        release = gate.release()
        self.assertRegex(release["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(set(release["sha256"]), {"x86_64", "aarch64"})
        for digest in release["sha256"].values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")


class Findings(unittest.TestCase):
    def test_limits(self):
        def blocks(severity, confidence, fail_on, minimum):
            [finding] = gate.parse(json.dumps([entry(severity=severity, confidence=confidence)]))
            return gate.is_blocking(finding, fail_on, minimum)
        for severity, confidence, fail_on, minimum, want in (
                ("High", "High", "high", "medium", True), ("High", "Medium", "high", "medium", True),
                ("High", "Low", "high", "medium", False), ("Medium", "High", "high", "medium", False),
                ("Medium", "High", "medium", "medium", True), ("Low", "Low", "low", "low", True),
                ("Informational", "Low", "informational", "low", True),
                ("Informational", "High", "low", "low", False), ("High", "Medium", "low", "high", False),
                ("High", "High", "never", "low", False)):
            with self.subTest(severity=severity, confidence=confidence, fail_on=fail_on, minimum=minimum):
                self.assertIs(blocks(severity, confidence, fail_on, minimum), want)

    def test_order_place_and_duplicates(self):
        found = gate.parse(json.dumps([
            entry(severity="Low"), entry(severity="High", confidence="Low"), entry(severity="High"),
            entry(severity="High", path=".github/workflows/a.yml")]))
        self.assertEqual([(one.severity, one.confidence) for one in found],
                         [("high", "high"), ("high", "low"), ("low", "high")])
        self.assertEqual((found[0].path, found[0].line, found[0].column), (".github/workflows/a.yml", 5, 3))

    def test_unexpected_output_is_an_error(self):
        broken = entry()
        del broken["determinations"]
        no_place = entry()
        no_place["locations"] = []
        for output in ("", "nonsense", "null", "{}x", '{"a": 1}', "[1]", json.dumps([broken]), json.dumps([no_place]),
                       json.dumps([entry(severity="Unknown")]), json.dumps([entry(confidence="Unknown")])):
            with self.subTest(output=output), self.assertRaises(gate.GateError):
                gate.parse(output)

    def test_sarif(self):
        found = gate.parse(json.dumps([entry(severity="Low"), entry(path="a b/ä.yml"), entry(rule="rule-b")]))
        [run] = gate.sarif(found, "1.2.3")["runs"]
        self.assertEqual([rule["id"] for rule in run["tool"]["driver"]["rules"]], ["rule-a", "rule-b"])
        self.assertEqual(run["tool"]["driver"]["rules"][0]["properties"]["security-severity"], "8.0")
        self.assertEqual([result["level"] for result in run["results"]], ["error", "error", "warning"])
        self.assertIn("a%20b/%C3%A4.yml", json.dumps(run["results"]))


class Scan(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        (root / "repo" / "examples").mkdir(parents=True)
        os.chdir(root / "repo")
        self.bin = root / "bin"
        self.bin.mkdir()
        self.report = root / "report"
        (self.bin / "zizmor").write_text(STANDIN, encoding="utf-8")
        (self.bin / "zizmor").chmod(0o755)
        self.output, self.summary = root / "output", root / "summary"
        self.sleeps = []  # only of this script: subprocess waits with time.sleep as well
        for patch in (mock.patch.object(gate, "ZIZMOR", self.bin / "zizmor"),
                      mock.patch.object(gate, "REPORT", self.report),
                      mock.patch.object(gate, "time", mock.Mock(sleep=self.sleeps.append)),
                      mock.patch.dict(os.environ, {
                          "GITHUB_OUTPUT": str(self.output), "GITHUB_STEP_SUMMARY": str(self.summary),
                          "GH_TOKEN": "the-token", "GITHUB_TOKEN": "other-token", "ZIZMOR_CONFIG": "other.yml"})):
            patch.start()
            self.addCleanup(patch.stop)
        for name in [name for name in os.environ if name.startswith("INPUT_")]:
            del os.environ[name]

    def answer(self, *findings, rc=0, err="", call=""):
        for name, text in (("out", json.dumps(findings) if rc == 0 else ""), ("rc", str(rc)), ("err", err)):
            (self.bin / f"{call}{name}").write_text(text, encoding="utf-8")

    def scan(self, **inputs):
        """(exit code, log, outputs, summary)"""
        log = io.StringIO()
        with mock.patch.dict(os.environ, {f"INPUT_{name.upper()}": value for name, value in inputs.items()}), \
                contextlib.redirect_stdout(log):
            code = gate.main(["scan"])
        outputs = self.output.read_text(encoding="utf-8").splitlines() if self.output.exists() else []
        summary = self.summary.read_text(encoding="utf-8") if self.summary.exists() else ""
        return code, log.getvalue(), dict(line.split("=", 1) for line in outputs), summary

    def calls(self):
        path = self.bin / "calls"
        return int(path.read_text(encoding="utf-8")) if path.exists() else 0

    def arguments(self, call):
        return (self.bin / f"{call}.args").read_text(encoding="utf-8").splitlines()

    def assert_error(self, result, message):
        code, log, outputs, summary = result
        self.assertEqual((code, outputs, summary), (1, {}, ""))
        self.assertRegex(log, f"(?m)^::error title=zizmor::.*{message}")

    def test_passed(self):
        self.answer()
        code, log, outputs, summary = self.scan()
        self.assertEqual((code, outputs["status"], outputs["findings"], outputs["blocking"]), (0, "passed", "0", "0"))
        self.assertIn("No findings", summary)
        self.assertNotIn("::error", log)

    def test_blocked_has_all_outputs_and_a_report(self):
        self.answer(entry(), entry(severity="Medium"), entry(severity="High", confidence="Low"))
        code, log, outputs, summary = self.scan()
        self.assertEqual((code, outputs), (1, {"status": "blocked", "findings": "3", "blocking": "1", "high": "2",
                                               "medium": "1", "low": "0", "informational": "0"}))
        self.assertEqual({path.name for path in self.report.iterdir()}, {"zizmor.json", "zizmor.sarif", "config.yml"})
        self.assertIn("| high | 2 | 1 |", summary)
        self.assertIn("| yes | high | high | [rule-a](https://docs.zizmor.sh/audits/#rule-a) "
                      "| &#46;github/workflows/a&#46;yml:5 |", summary)
        self.assertRegex(log, r"(?m)^::error file=\.github/workflows/a\.yml,line=5,col=3,title=zizmor rule-a::")

    def test_never_blocks_nothing(self):
        self.answer(entry())
        code, log, outputs, _ = self.scan(fail_on="never")
        self.assertEqual((code, outputs["status"], outputs["blocking"]), (0, "findings", "0"))
        self.assertNotIn("::error", log)

    def test_blocking_annotations_come_first_and_long_lists_are_cut(self):
        self.answer(*[entry(confidence="Low", row=row) for row in range(60)], entry(severity="Medium", row=99))
        _, log, _, summary = self.scan(fail_on="medium")
        shown = [line for line in log.splitlines() if line.startswith(("::error", "::warning", "::notice"))]
        self.assertEqual(len(shown), 61)
        self.assertIn("line=100,", shown[0])
        self.assertEqual(summary.count("[rule-a]"), 50)
        self.assertIn("11 more are in the report", summary)

    def test_invalid_inputs(self):
        self.answer()
        for name, value in (("fail_on", "critical"), ("min_confidence", "never"), ("persona", "Regular"),
                            ("online_audits", "yes"), ("paths", "typo/*.yml"), ("paths", " \n"),
                            ("config", "typo.yml")):
            with self.subTest(name=name, value=value):
                self.assert_error(self.scan(**{name: value}), "")
        self.assertEqual(self.calls(), 0)

    def test_paths(self):
        self.answer()
        for name in ("examples/b.yml", "examples/a.yml", "-c.yml"):
            Path(name).write_text("", encoding="utf-8")
        self.scan(paths=".\n  examples/*.yml\n\n-c.yml\nexamples/a.yml\n")
        arguments = self.arguments(1)
        self.assertEqual(arguments[arguments.index("--"):],
                         ["--", ".", "./examples/a.yml", "./examples/b.yml", "./-c.yml"])

    def test_a_file_named_like_the_pattern_hides_no_other(self):
        self.answer()
        for name in ("examples/a", "examples/*"):
            Path(name).mkdir()
            Path(name, "x.yml").write_text("", encoding="utf-8")
            Path(name, "*.yml").write_text("", encoding="utf-8")
        self.scan(paths="examples/*/*.yml")
        arguments = self.arguments(1)
        self.assertEqual(arguments[arguments.index("--") + 1:],
                         ["./examples/*/*.yml", "./examples/*/x.yml", "./examples/a/*.yml", "./examples/a/x.yml"])

    @unittest.skipIf(sys.version_info < (3, 11), "glob cannot do that before Python 3.11")
    def test_two_stars_include_hidden_directories_but_not_git(self):
        self.answer()
        for name in (".github/actions/a", "sub/.github/b", ".git/c"):
            Path(name).mkdir(parents=True)
            Path(name, "action.yml").write_text("", encoding="utf-8")
        self.scan(paths="**/action.yml")
        arguments = self.arguments(1)
        self.assertEqual(arguments[arguments.index("--") + 1:],
                         ["./.github/actions/a/action.yml", "./sub/.github/b/action.yml"])

    def test_a_directory_without_anything_to_audit_is_an_error_next_to_others(self):
        self.answer()
        self.assert_error(self.scan(paths=".\nexamples"), "there is no workflow or action to audit in it")
        Path("examples/sub/.github").mkdir(parents=True)
        self.assertEqual(self.scan(paths=".\nexamples")[0], 0)
        self.assertEqual(self.scan(paths="examples/sub/.github")[0], 0)

    def test_nothing_to_audit(self):
        self.answer(rc=3)
        code, log, outputs, summary = self.scan()
        self.assertEqual((code, outputs["status"], outputs["findings"]), (0, "passed", "0"))
        self.assertIn("::notice title=zizmor::This repository has no workflow", log)
        self.assertIn("Nothing to audit", summary)
        self.assertNotIn("No findings", summary)
        self.assertTrue((self.report / "zizmor.sarif").exists())

    def test_nothing_to_audit_in_paths_that_were_asked_for(self):
        self.answer(rc=3)
        Path("examples/action.yml").write_text("", encoding="utf-8")
        self.assert_error(self.scan(paths="examples"), "zizmor found no workflow")

    def test_a_broken_file_fails_at_once_whatever_may_block(self):
        self.answer(rc=1, err=" INFO zizmor: x\nfatal: no audit was performed\nfailed to load a.yml\n%0A::error::x")
        self.assert_error(self.scan(fail_on="never"), "zizmor could not finish the audit.%0Afailed to load a.yml%0A%250A")
        # Without the network it is broken as well, so there is nothing to wait for
        self.assertEqual((self.calls(), self.sleeps), (2, []))

    def test_other_ways_to_fail(self):
        for rc in (2, 11, 101):
            self.answer(rc=rc)
            with self.subTest(rc=rc):
                self.assert_error(self.scan(online_audits="false"), "zizmor could not finish")
        self.answer()
        (self.bin / "out").write_text("[", encoding="utf-8")
        self.assert_error(self.scan(fail_on="never"), "Could not read the output")
        with mock.patch.object(gate, "ZIZMOR", self.bin / "missing"):
            self.assert_error(self.scan(fail_on="never"), "Could not start zizmor")
        with mock.patch.object(gate.subprocess, "run", side_effect=gate.subprocess.TimeoutExpired("zizmor", 1)):
            self.assert_error(self.scan(fail_on="never"), "did not finish")

    def test_a_broken_file_is_never_skipped(self):
        self.answer()
        self.scan()
        self.assertIn("--strict-collection", self.arguments(1))
        self.assertIn("--collect=all", self.arguments(1))  # also a committed file that .gitignore names

    def test_online_fails_for_good(self):
        self.answer(rc=1, err="request error while accessing GitHub API")
        self.answer(entry(), call="2.")
        code, log, outputs, summary = self.scan()
        self.assertEqual((code, outputs["status"], self.calls()), (1, "blocked", 4))
        self.assertEqual(self.sleeps, list(gate.RETRY_WAITS))
        self.assertEqual(["--offline" in self.arguments(call) for call in range(1, 5)], [False, True, False, False])
        self.assertRegex(log, "(?m)^::warning title=zizmor::.*are missing in this result.*request error")
        self.assertIn("online checks: incomplete", summary)
        self.assertIn("They are missing for: all files", summary)

    def test_no_waiting_for_a_repository_that_may_not_be_read(self):
        self.answer(rc=1, err="can't access o/r: missing or you have no access")
        self.answer(call="2.")
        code, log, outputs, summary = self.scan()
        self.assertEqual((code, outputs["status"], self.calls(), self.sleeps), (0, "incomplete", 2, []))
        self.assertIn("::warning title=zizmor::", log)
        self.assertIn("No findings, but the scan is not complete", summary)
        self.assertNotIn("✅", summary)

    def test_incomplete_fails_on_request(self):
        self.answer(rc=1, err="can't access o/r: missing or you have no access")
        self.answer(call="2.")
        code, log, outputs, _ = self.scan(fail_on_incomplete="true", fail_on="never")
        self.assertEqual((code, outputs["status"], outputs["blocking"]), (1, "incomplete", "0"))
        self.assertIn("::error title=zizmor::", log)
        self.answer()
        (self.bin / "2.out").unlink()
        self.assertEqual(self.scan(fail_on_incomplete="true")[0], 0)

    def test_one_unreadable_repository_costs_no_other_file_its_online_checks(self):
        done = "".join(f" INFO audit: zizmor: 🌈 completed ./{name}.yml\n" for name in ("a", "b"))
        self.answer(rc=1, err="can't access o/r: missing or you have no access")
        self.answer(entry(rule="offline"), err=done, call="2.")
        self.answer(entry(rule="offline"), entry(rule="online"), call="3.")
        code, log, outputs, summary = self.scan()
        self.assertEqual((code, outputs["status"], outputs["blocking"], self.calls()), (1, "blocked", "2", 4))
        self.assertEqual([self.arguments(call)[-1] for call in (3, 4)], ["./a.yml", "./b.yml"])
        self.assertRegex(log, r"(?m)^::warning title=zizmor::.*missing in this result for \./b\.yml\.")
        self.assertIn("They are missing for: &#46;/b&#46;yml", summary)
        self.assertEqual(len(json.loads((self.report / "zizmor.json").read_text(encoding="utf-8"))), 2)

    def test_online_works_the_second_time(self):
        self.answer(entry(), entry(rule="rule-b"))
        self.answer(rc=1, call="1.")
        self.answer(entry(), call="2.")
        _, log, outputs, summary = self.scan()
        self.assertEqual((outputs["findings"], self.calls(), len(self.sleeps)), ("2", 3, 1))
        self.assertNotIn("::warning", log)
        self.assertIn("online checks: on", summary)

    def test_token_and_environment(self):
        self.answer()
        self.scan()
        self.scan(online_audits="false")
        online, offline = ((self.bin / f"{call}.env").read_text(encoding="utf-8") for call in (1, 2))
        self.assertIn("GH_TOKEN=the-token\n", online)
        self.assertNotIn("the-token", offline)
        self.assertNotIn("--offline", self.arguments(1))
        self.assertIn("--offline", self.arguments(2))
        for text in (online, offline):
            self.assertNotIn("other-token", text)
            self.assertNotIn("ZIZMOR_CONFIG", text)
        with mock.patch.dict(os.environ, {"GH_TOKEN": ""}):
            code, log, *_ = self.scan()
        self.assertEqual(code, 1)
        self.assertIn("needs a token", log)

    def test_own_configuration(self):
        self.answer()
        Path(".github").mkdir()
        Path(".github/zizmor.yml").write_text("rules: {rule-x: {disable: true}}", encoding="utf-8")
        Path("other.yml").write_text("rules: {rule-y: {ignore: [a.yml]}}", encoding="utf-8")
        *_, summary = self.scan()
        self.assertIn("- rule-x: switched off", summary)
        rules = json.loads((self.report / "config.yml").read_text(encoding="utf-8"))["rules"]
        self.assertEqual((rules["rule-x"], rules["secrets-inherit"]), ({"disable": True}, {"disable": True}))
        self.assertIn(f"--config={self.report / 'config.yml'}", self.arguments(1))
        self.summary.unlink()
        *_, summary = self.scan(config="other.yml")
        self.assertIn("(other&#46;yml)", summary)
        self.assertIn("- rule-y: ignored in a&#46;yml", summary)
        self.assertNotIn("rule-x", summary)

    def test_text_from_the_repository_is_only_text(self):
        text = "a | b\n::error::x\r\n`c` <img src=x> [d](https://example.org) %0A ##[error]y"
        self.answer(entry(annotation=text, path=f"{text}.yml", url="https://example.org/) x"),
                    err=" INFO ::warning::from-stderr")
        Path("zizmor.yml").write_text(json.dumps({"rules": {text: {"ignore": [text]}}}), encoding="utf-8")
        _, log, outputs, summary = self.scan()
        # The runner ignores everything between ::stop-commands::TOKEN and ::TOKEN::
        token = log.split("::stop-commands::")[1].split("\n")[0]
        before, quoted, after = log.replace(f"::stop-commands::{token}", "@").replace(f"::{token}::", "@").split("@")
        self.assertIn("from-stderr", quoted)
        self.assertEqual(before.strip(), "::group::zizmor online, exit code 0")
        commands = [line for line in after.splitlines() if "::" in line or "##[" in line]
        self.assertEqual([line.split(" ")[0] for line in commands], ["::endgroup::", "::error"])
        self.assertIn("file=a | b%0A%3A%3Aerror%3A%3Ax%0D%0A", commands[1])
        self.assertIn("%250A", commands[1])
        self.assertEqual(outputs["findings"], "1")
        [row] = [line for line in summary.splitlines() if line.startswith("| yes |")]
        self.assertEqual(row.count("|"), 7)
        for mark in ("<img", "`c`", "[d]", "example.org", "##"):
            with self.subTest(mark=mark):
                self.assertNotIn(mark, summary.replace("## 🔒", ""))


class Install(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.binary = Path(folder.name, "bin", "zizmor")
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
            member = tarfile.TarInfo("zizmor")
            member.size = 7
            archive.addfile(member, io.BytesIO(b"program"))
        self.archive, self.urls, self.failures, self.sleeps = buffer.getvalue(), [], 0, []
        digest = hashlib.sha256(self.archive).hexdigest()
        for patch in (mock.patch.object(gate, "ZIZMOR", self.binary),
                      mock.patch.object(gate, "time", mock.Mock(sleep=self.sleeps.append)),
                      mock.patch.object(gate.urllib.request, "urlopen", self.urlopen),
                      mock.patch.object(gate.platform, "system", lambda: "Linux"),
                      mock.patch.object(gate, "release", lambda: {
                          "version": "1.2.3", "sha256": {"x86_64": digest, "aarch64": "0" * 64}})):
            patch.start()
            self.addCleanup(patch.stop)

    def urlopen(self, url, timeout):
        self.urls.append(url)
        if len(self.urls) <= self.failures:
            raise OSError("connection reset")
        return contextlib.closing(io.BytesIO(self.archive))

    def install(self, machine):
        log = io.StringIO()
        with mock.patch.object(gate.platform, "machine", lambda: machine), contextlib.redirect_stdout(log):
            return gate.main(["install"]), log.getvalue()

    def test_installed_after_two_failed_downloads(self):
        self.failures = 2
        self.assertEqual(self.install("x86_64")[0], 0)
        self.assertEqual(self.binary.read_bytes(), b"program")
        self.assertTrue(os.access(self.binary, os.X_OK))
        self.assertEqual(self.urls, ["https://github.com/zizmorcore/zizmor/releases/download/v1.2.3/"
                                     "zizmor-x86_64-unknown-linux-gnu.tar.gz"] * 3)

    def test_pip_never_comes_from_the_audited_repository(self):
        with mock.patch.object(gate, "yaml", None), \
                mock.patch.object(gate.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.assertEqual(self.install("x86_64")[0], 0)
        self.assertEqual(run.call_args.args[0][1:4], ["-I", "-m", "pip"])

    def test_three_failed_downloads(self):
        self.failures = 3
        code, log = self.install("x86_64")
        self.assertEqual((code, len(self.urls), len(self.sleeps)), (1, 3, 2))
        self.assertIn("::error title=zizmor::Could not download", log)

    def test_wrong_checksum_installs_nothing(self):
        code, log = self.install("arm64")
        self.assertEqual(code, 1)
        self.assertIn("::error title=zizmor::Checksum mismatch", log)
        self.assertFalse(self.binary.exists())

    def test_unknown_machine(self):
        code, log = self.install("riscv64")
        self.assertEqual((code, self.urls), (1, []))
        self.assertIn("runs-on", log)


class Workflow(unittest.TestCase):
    def test_the_directory_of_the_tool_is_checked_before_it_is_used(self):
        module = gate.yaml.safe_load((ROOT / ".github/workflows/modules-zizmor-scan.yml").read_text(encoding="utf-8"))
        steps = module["jobs"]["scan"]["steps"]
        [used] = [number for number, step in enumerate(steps)
                  if step.get("with", {}).get("path") == "zizmor-gate-checkout"]
        script = steps[used - 1]["run"]
        with tempfile.TemporaryDirectory() as folder:
            def code():
                return gate.subprocess.run(["bash", "-e", "-c", script], cwd=folder, capture_output=True).returncode
            self.assertEqual(code(), 0)
            Path(folder, "zizmor-gate-checkout").symlink_to("missing")
            self.assertEqual(code(), 1)

    def test_every_input_and_output_is_connected(self):
        module = gate.yaml.safe_load((ROOT / ".github/workflows/modules-zizmor-scan.yml").read_text(encoding="utf-8"))
        call, job = module[True]["workflow_call"], module["jobs"]["scan"]
        [scan] = [step for step in job["steps"] if step.get("id") == "scan"]
        passed = {name[6:].lower().replace("_", "-") for name in scan["env"] if name.startswith("INPUT_")}
        self.assertEqual(passed | {"artifact-name", "runs-on"}, set(call["inputs"]))
        self.assertEqual(set(job["outputs"]), set(call["outputs"]))
        self.assertEqual(set(job["outputs"]), {"status", "findings", "blocking", *gate.SEVERITIES})
        self.assertEqual((module["permissions"], job["permissions"]), ({"contents": "read"}, {"contents": "read"}))
        # The script has the same defaults, for a run without the workflow
        self.assertEqual({name: call["inputs"][name]["default"] for name in ("fail-on", "min-confidence", "persona")},
                         {"fail-on": "high", "min-confidence": "medium", "persona": "regular"})


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
