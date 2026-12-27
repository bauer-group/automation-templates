"""Tests for the core of .github/firmware/firmware.py.

Each command runs against files that the real tools wrote (firmware-fixtures/), and
each rule that refuses something is shown to refuse it. The four "package" examples
are the ones other parts of the templates are written against.

Run:  python3 -I -X utf8 tools/tests/test_firmware.py   (no pytest required)
      pytest tools/tests/                               (also works)
"""
from __future__ import annotations

import base64
import contextlib
import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / ".github" / "firmware"
FIXTURES = Path(__file__).resolve().parent / "firmware-fixtures"
sys.path.insert(0, str(TOOL))

import firmware  # noqa: E402

COMMIT = "0123456789abcdef0123456789abcdef01234567"
HEAD_COMMIT = "fedcba9876543210fedcba9876543210fedcba98"


class Place:
    """An empty workspace with the environment of a job."""

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.workspace = self.root / "work"
        self.workspace.mkdir()
        self.env = {
            "GITHUB_WORKSPACE": str(self.workspace), "GITHUB_REPOSITORY": "owner/gateway", "GITHUB_SHA": COMMIT,
            "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main", "GITHUB_REF_NAME": "main",
            "GITHUB_REF_TYPE": "branch", "GITHUB_SERVER_URL": "https://github.com", "GITHUB_RUN_ID": "42",
            "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_EVENT_PATH": str(self.root / "event.json"),
            "FIRMWARE_PROJECT_DIR": str(self.workspace),
        }
        self.event({"repository": {"default_branch": "main"}})

    def event(self, value):
        (self.root / "event.json").write_text(json.dumps(value), encoding="utf-8")

    def write(self, name, content="", base=None):
        path = (base or self.workspace) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def run(self, *args, code=0, match="", **env):
        """Run a command. match must be in the messages."""
        summary, output = self.root / "summary.md", self.root / "output.txt"
        for path in (summary, output):
            path.write_text("", encoding="utf-8")
        kept = {key: value for key, value in os.environ.items() if not key.startswith(("GITHUB_", "INPUT_", "FIRMWARE_"))}
        streams = [io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="") for _ in range(2)]
        with mock.patch.dict(os.environ, {**kept, **self.env, **env, "GITHUB_STEP_SUMMARY": str(summary),
                                          "GITHUB_OUTPUT": str(output)}, clear=True), \
                contextlib.redirect_stdout(streams[0]), contextlib.redirect_stderr(streams[1]):
            try:
                result = firmware.main([str(arg) for arg in args])
            except SystemExit as exc:   # argparse
                result = exc.code
        out, err = (stream.seek(0) or stream.read() for stream in streams)
        assert result == code, f"{args[0]}: exit code {result}, expected {code}\n{out}{err}"
        assert match in err.replace("%25", "%"), f"{match!r} is not in the messages:\n{err}"
        assert not code or err.count("::error ") >= 1 or code == 2, f"no error message:\n{err}"
        found = re.findall(r"^([\w-]+)<<(\S+)\n(.*?)\n\2$", output.read_text(encoding="utf-8"), re.M | re.S)
        return SimpleNamespace(out=out, err=err, summary=summary.read_text(encoding="utf-8"),
                               outputs={name: value for name, _, value in found})

    def plan(self, platform="stm32", **options):
        axes = {"esp-idf": ("--target-env", "INPUT_TARGETS", "--config-env", "INPUT_CONFIGS"),
                "stm32": ("--config-env", "INPUT_PRESETS"), "platformio": ("--target-env", "INPUT_ENVIRONMENTS"),
                "zephyr": ("--target-env", "INPUT_BOARDS", "--config-env", "INPUT_CONFIGS")}
        defaults = {"INPUT_TARGETS": '["esp32c3"]', "INPUT_CONFIGS": '["default"]', "INPUT_PRESETS": '["Release"]',
                    "INPUT_ENVIRONMENTS": '["uno"]', "INPUT_BOARDS": '["nucleo_f767zi"]'}
        shutil.rmtree(self.workspace / "firmware-out", ignore_errors=True)   # as the first step of the job
        return self.run("plan", "--platform", platform, *axes[platform], **{**defaults, **options})


CASES = []


def case(description):
    """Register a test. It gets a Place, which is deleted afterwards."""
    def add(function):
        CASES.append((description, function))
        return function
    return add


def equal(found, expected):
    assert found == expected, f"\n  found    {found!r}\n  expected {expected!r}"


def key_text(name):
    return (FIXTURES / "keys" / f"{name}.pub.pem").read_text(encoding="utf-8")


# --- plan ---------------------------------------------------------------------------------

@case("plan: matrix, names and version of a normal build")
def plan_normal(place):
    place.write("sdkconfig.release")
    got = place.plan("esp-idf", INPUT_TARGETS='["esp32c3","esp32s3"]', INPUT_CONFIGS='["default","release"]').outputs
    equal(got["version"], "0.0.0-dev.g0123456")
    equal((got["project"], got["commit"], got["release-build"]), ("gateway", COMMIT, "false"))
    equal(json.loads(got["builds"]), ["esp32c3-default", "esp32c3-release", "esp32s3-default", "esp32s3-release"])
    equal(json.loads(got["matrix"])["include"][1],
          {"target": "esp32c3", "config": "release", "id": "esp32c3-release", "artifact": "gateway@esp32c3-release"})
    equal(got["artifact-pattern"], "firmware-gateway@*")
    equal(got["simulation-matrix"], '{"include":[]}')
    equal((got["public-key"], got["public-key-type"]), ("", ""))
    assert "\n" not in got["matrix"]


@case("plan: a template with one axis leaves the other part of the name out")
def plan_one_axis(place):
    equal(json.loads(place.plan("stm32", INPUT_PRESETS='["Debug"]').outputs["matrix"])["include"],
          [{"target": "", "config": "Debug", "id": "Debug", "artifact": "gateway@Debug"}])
    equal(json.loads(place.plan("platformio").outputs["builds"]), ["uno"])
    equal(json.loads(place.plan("zephyr", INPUT_BOARDS='["frdm/mcxn947/cpu0"]').outputs["builds"]),
          ["frdm-mcxn947-cpu0-default"])


@case("plan: the version comes from the input, else from the tag, else from the commit")
def plan_version(place):
    tag = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.4.0"}
    equal(place.plan(INPUT_VERSION="v2.0.0-rc.1", **tag).outputs["version"], "2.0.0-rc.1")
    equal(place.plan(**tag).outputs["version"], "1.4.0")
    for version in ("1.4", "1.4.0+7", "latest", "1.4.0 beta", "1.4.0\n1"):
        refused(place, "is not a version", INPUT_VERSION=version)
    refused(place, 'The tag "nightly" is not a version', GITHUB_REF_TYPE="tag", GITHUB_REF_NAME="nightly")


def refused(place, message, platform="stm32", code=1, **env):
    """plan fails with this message."""
    original = place.run
    with mock.patch.object(place, "run", lambda *args, **more: original(*args, code=code, match=message, **more)):
        return place.plan(platform, **env)


@case("plan: limits of the version in ESP-IDF and Zephyr")
def plan_version_limits(place):
    longest = "1.4.0-" + "a" * 25
    equal(place.plan("esp-idf", INPUT_VERSION=longest).outputs["version"], longest)
    refused(place, "ESP-IDF stores at most 31 characters", "esp-idf", INPUT_VERSION=longest + "a")
    place.plan("zephyr", INPUT_VERSION="255.0.255-rc.1")
    refused(place, "one byte", "zephyr", INPUT_VERSION="1.256.0")
    refused(place, "use 1.4.0-rc1", "zephyr", INPUT_VERSION="1.4.0-RC1")
    place.plan("stm32", INPUT_VERSION="1.256.0-RC1")


@case("plan: a pull request reports the pushed commit and never makes a release build")
def plan_pull_request(place):
    place.event({"pull_request": {"head": {"sha": HEAD_COMMIT}}})
    got = place.plan(GITHUB_EVENT_NAME="pull_request", INPUT_VERSION="1.4.0").outputs
    equal((got["commit"], got["release-build"]), (HEAD_COMMIT, "false"))
    equal(place.plan(GITHUB_EVENT_NAME="pull_request").outputs["version"], "0.0.0-dev.gfedcba9")
    equal(place.plan(GITHUB_EVENT_NAME="merge_group", INPUT_VERSION="1.4.0").outputs["release-build"], "false")
    equal(place.plan(INPUT_VERSION="1.4.0").outputs["release-build"], "true")


@case("plan: signing only for the events in the list")
def plan_signing_events(place):
    key = {"INPUT_SIGNING_PUBLIC_KEY": key_text("rsa-3072"), "INPUT_VERSION": "1.4.0"}
    for name in ("push", "workflow_dispatch", "schedule", "release", "repository_dispatch"):
        equal(place.plan("esp-idf", GITHUB_EVENT_NAME=name, **key).outputs["release-build"], "true")
    for name in ("pull_request_target", "issue_comment", "workflow_run", "an_event_of_tomorrow"):
        refused(place, f'Signing is not allowed for the event "{name}"', "esp-idf", GITHUB_EVENT_NAME=name, **key)
    place.plan("esp-idf", GITHUB_EVENT_NAME="workflow_run", INPUT_VERSION="1.4.0")
    place.plan("esp-idf", GITHUB_EVENT_NAME="pull_request", **key)


@case("plan: the types of a public key, as text and as a file")
def plan_key(place):
    for kind in ("rsa-3072", "ecdsa-p256", "ecdsa-p384"):
        got = place.plan("esp-idf", INPUT_SIGNING_PUBLIC_KEY=key_text(kind)).outputs
        equal((got["public-key-type"], got["public-key"]), (kind, key_text(kind).strip()))
    for kind in ("rsa-2048", "ecdsa-p192", "ed25519"):
        refused(place, "is of another type. This template supports only rsa-3072, ecdsa-p256, ecdsa-p384.", "esp-idf",
                INPUT_SIGNING_PUBLIC_KEY=key_text(kind))
        refused(place, "is of another type. This template supports only ecdsa-p256.", "zephyr",
                INPUT_SIGNING_PUBLIC_KEY=key_text(kind))
    refused(place, "is rsa-3072. This template supports only ecdsa-p256.", "zephyr",
            INPUT_SIGNING_PUBLIC_KEY=key_text("rsa-3072"))
    place.write("keys/gateway.pub.pem", key_text("ecdsa-p256"))
    place.write("app/CMakeLists.txt")
    got = place.plan("zephyr", INPUT_PROJECT_PATH="app", INPUT_SIGNING_PUBLIC_KEY="../keys/gateway.pub.pem").outputs
    equal(got["public-key-type"], "ecdsa-p256")
    refused(place, "does not exist in app", "zephyr", INPUT_PROJECT_PATH="app", INPUT_SIGNING_PUBLIC_KEY="keys/gateway.pub.pem")


@case("plan: a private, second, damaged or missing key is refused")
def plan_bad_key(place):
    good = key_text("ecdsa-p256")
    private = "-----BEGIN PRIVATE " + "KEY-----\nMIIB\n-----END PRIVATE " + "KEY-----"
    refused(place, "contains a private key", "esp-idf", INPUT_SIGNING_PUBLIC_KEY=private)
    refused(place, "contains a private key", "esp-idf", INPUT_SIGNING_PUBLIC_KEY=good + private)
    refused(place, "exactly one PEM block", "esp-idf", INPUT_SIGNING_PUBLIC_KEY=good + good)
    refused(place, "is damaged", "esp-idf", INPUT_SIGNING_PUBLIC_KEY=good.replace("MF", "M*", 1))
    place.write("empty.pem", "nothing here")
    refused(place, "found none", "esp-idf", INPUT_SIGNING_PUBLIC_KEY="empty.pem")


@case("plan: every path is relative to project-path and stays in the repository")
def plan_paths(place):
    place.write("firmware/host_test/main.c")
    place.write("tests/boot.robot")
    place.plan("esp-idf", INPUT_PROJECT_PATH="firmware", INPUT_HOST_TESTS="host_test", INPUT_SIMULATION_TESTS="../tests/boot.robot")
    for path in ("/etc", "C:/work", "firmware\\app"):
        refused(place, "must be a relative path", INPUT_PROJECT_PATH=path)
    refused(place, "leaves the repository", INPUT_PROJECT_PATH="..")
    refused(place, "leaves the repository", INPUT_PROJECT_PATH="firmware", INPUT_SIMULATION_TESTS="../../x.robot")
    refused(place, 'project-path "missing" does not exist in the repository.', INPUT_PROJECT_PATH="missing")
    refused(place, "is not a directory", INPUT_PROJECT_PATH="tests/boot.robot")
    refused(place, 'simulation-tests "firmware/x" does not exist in firmware. Every path is relative to project-path.',
            INPUT_PROJECT_PATH="firmware", INPUT_SIMULATION_TESTS="firmware/x")
    refused(place, 'host-tests "nope" does not exist', "esp-idf", INPUT_HOST_TESTS="nope")
    for name in ("west-manifest", "application-path"):
        refused(place, f'{name} "nope" does not exist', "zephyr", **{f"INPUT_{name.upper().replace('-', '_')}": "nope"})
    place.plan("stm32", INPUT_HOST_TESTS="a-preset")


@case("plan: a repository with a link to the outside is refused")
def plan_link(place):
    (place.root / "outside").mkdir()
    try:
        (place.workspace / "link").symlink_to(place.root / "outside", target_is_directory=True)
    except OSError:
        return   # Windows allows links only to administrators
    refused(place, "leaves the repository", INPUT_PROJECT_PATH="link")


@case("plan: project name given, from the directory and from the repository")
def plan_project(place):
    place.write("products/my gateway (2)/x")
    equal(place.plan(INPUT_PROJECT_PATH="products/my gateway (2)").outputs["project"], "my-gateway--2-")
    equal(place.plan(INPUT_PROJECT_NAME="a_b-c.d").outputs["project"], "a_b-c.d")
    equal(place.plan(GITHUB_REPOSITORY="owner/.github").outputs["project"], "github")
    refused(place, "Set project-name", GITHUB_REPOSITORY="owner/---")
    for name in ("a@b", "a/b", "-a", ".a", "a b", "a" * 65, "ä"):
        refused(place, "is not allowed", INPUT_PROJECT_NAME=name)


@case("plan: a list that is empty, not JSON, has doubles or a forbidden name")
def plan_lists(place):
    for value in ("", "Release", '"Release"', "[1]", '[""]', '{"a": 1}'):
        refused(place, "presets must be a JSON list of names", INPUT_PRESETS=value)
    refused(place, "presets is an empty list", INPUT_PRESETS="[]")
    refused(place, 'Two builds have the name "a-b"', INPUT_PRESETS='["a b","a-b"]')
    refused(place, "which is not allowed", INPUT_PRESETS='["a\\nb"]')
    refused(place, 'configs contains "../x"', "esp-idf", INPUT_CONFIGS='["../x"]')
    refused(place, 'configs contains "a;b"', "zephyr", INPUT_CONFIGS='["a;b"]')
    place.run("plan", "--platform", "esp-idf", "--target-env", "INPUT_TARGETS", "--target-pattern", "esp32([a-z]+[0-9]+)?",
              INPUT_TARGETS='["esp8266"]', code=1, match='targets contains "esp8266"')
    place.run("plan", "--platform", "stm32", code=2, match="--target-env or --config-env")
    place.plan(INPUT_PRESETS=json.dumps([f"p{i}" for i in range(256)]))
    refused(place, "at most 256", INPUT_PRESETS=json.dumps([f"p{i}" for i in range(257)]))


@case("plan: a configuration of ESP-IDF without its file is refused before the build")
def plan_configs(place):
    place.write("fw/sdkconfig.release")
    fw = {"INPUT_PROJECT_PATH": "fw"}
    place.plan("esp-idf", INPUT_CONFIGS='["default","release"]', **fw)
    refused(place, 'configs contains "debug", but the project has no file sdkconfig.debug.', "esp-idf",
            INPUT_CONFIGS='["release","debug"]', **fw)


@case("plan: a repository with one of our working directories is refused")
def plan_working_directories(place):
    place.write("firmware-build/x")
    refused(place, "The repository contains firmware-build")


@case("plan: a budget line for a build that does not exist")
def plan_budget(place):
    place.plan(INPUT_PRESETS='["Debug","Release"]', INPUT_SIZE_BUDGET="FLASH=90%\nDebug/FLASH=98%\nRel*/RAM=1K")
    refused(place, 'size-budget line 2: no build matches "debug"', INPUT_SIZE_BUDGET="FLASH=90%\ndebug/FLASH=98%")
    refused(place, "is not readable", INPUT_SIZE_BUDGET="FLASH<90%")


@case("plan: the simulation gets the emulator that supports the chip")
def plan_emulator(place):
    place.write("test_boot.py")
    chips = ["esp32", "esp32c3", "esp32s3", "esp32c5", "esp32c6", "esp32h2", "esp32p4", "esp32s31"]
    simulation = {"INPUT_SIMULATION_TESTS": "test_boot.py", "INPUT_TARGETS": json.dumps(chips)}
    got = json.loads(place.plan("esp-idf", **simulation).outputs["simulation-matrix"])["include"]
    equal([entry["emulator"] for entry in got], ["qemu"] * 3 + ["esp-emu"] * 5)
    equal(set(got[0]), {"target", "config", "id", "artifact", "emulator"})
    refused(place, "esp-emu does not support esp32.", "esp-idf", INPUT_EMULATOR="esp-emu", **simulation)
    simulation["INPUT_TARGETS"] = json.dumps(chips[1:])
    got = json.loads(place.plan("esp-idf", INPUT_EMULATOR="esp-emu", **simulation).outputs["simulation-matrix"])["include"]
    equal({entry["emulator"] for entry in got}, {"esp-emu"})
    refused(place, "qemu does not support esp32c5", "esp-idf", INPUT_EMULATOR="qemu", **simulation)
    refused(place, 'emulator "wokwi" is unknown', "esp-idf", INPUT_EMULATOR="wokwi", **simulation)
    simulation["INPUT_TARGETS"] = '["esp32s2","esp32c3"]'
    refused(place, "No emulator supports esp32s2. Leave it out with simulation-builds.", "esp-idf", **simulation)
    got = place.plan("esp-idf", INPUT_SIMULATION_BUILDS='["esp32c3-default"]', **simulation).outputs["simulation-matrix"]
    equal([entry["id"] for entry in json.loads(got)["include"]], ["esp32c3-default"])
    refused(place, "simulation-tests is empty, so nothing would be simulated", "esp-idf",
            INPUT_SIMULATION_BUILDS='["esp32c3-default"]')
    refused(place, 'simulation-builds names "esp32c3"', "esp-idf", INPUT_SIMULATION_BUILDS='["esp32c3"]', **simulation)
    got = json.loads(place.plan("stm32", INPUT_SIMULATION_TESTS="test_boot.py").outputs["simulation-matrix"])["include"]
    equal([entry["emulator"] for entry in got], ["renode"])


@case("plan: host-tests of PlatformIO is a list of environments")
def plan_platformio_tests(place):
    place.plan("platformio", INPUT_HOST_TESTS='["native"]')
    refused(place, "host-tests must be a JSON list", "platformio", INPUT_HOST_TESTS="native")
    refused(place, "host-tests is an empty list", "platformio", INPUT_HOST_TESTS="[]")


@case("plan: coverage-minimum without host tests would check nothing")
def plan_coverage(place):
    refused(place, "coverage-minimum is set, but host-tests is empty", INPUT_COVERAGE_MINIMUM="80")
    place.plan(INPUT_COVERAGE_MINIMUM="0")
    place.plan(INPUT_COVERAGE_MINIMUM="80", INPUT_HOST_TESTS="host-tests")


# --- Two projects with the same name in one run ----------------------------------------------

def registered(place, *calls):
    """check-project of the last call, after all calls have left their project.json. A call: (path, builds, attempt)."""
    listed = place.root / "listed"
    shutil.rmtree(listed, ignore_errors=True)
    for number, (path, builds, attempt) in enumerate(calls):
        (place.workspace / path).mkdir(parents=True, exist_ok=True)
        place.plan(INPUT_PROJECT_PATH=path, INPUT_PRESETS=json.dumps(builds), GITHUB_RUN_ATTEMPT=str(attempt))
        own = place.workspace / "firmware-out/project.json"
        place.write(f"project-firmware@{number}/project.json", own.read_bytes(), listed)
    return own, listed


def project_check(place, *calls, code=0, match=""):
    own, listed = registered(place, *calls)
    place.run("check-project", "--own", own, "--dir", listed, code=code, match=match)


@case("check-project: two projects with the same name are refused, also after the run was started again")
def project_collision(place):
    gateway, sensor = "gateway/firmware", "sensor/firmware"
    message = f'2 projects in this run have the name "firmware": {gateway}, {sensor}.'
    project_check(place, (gateway, ["Release"], 1), (sensor, ["Release"], 1), code=1, match=message)
    project_check(place, (gateway, ["Release"], 1), (sensor, ["Debug"], 1), code=1, match="Set project-name")
    # "Re-run failed jobs" starts only the second call again. The file of the first one is still there
    project_check(place, (gateway, ["Release"], 1), (sensor, ["Release"], 1), (sensor, ["Release"], 2), code=1, match=message)


@case("check-project: the same project again is fine, but not the same build twice in one attempt")
def project_again(place):
    project_check(place, ("app/firmware", ["Release"], 1))
    project_check(place, ("app/firmware", ["Debug"], 1), ("app/firmware", ["Release"], 1))
    project_check(place, *[("app/firmware", ["Debug", "Release"], attempt) for attempt in (1, 2, 3)])
    twice = 'Two calls in this run build "Release" of the project "firmware" (app/firmware).'
    project_check(place, ("app/firmware", ["Debug", "Release"], 1), ("app/firmware", ["Release"], 1), code=1, match=twice)


@case("check-project: a list without the own project proves nothing")
def project_missing(place):
    own, listed = registered(place, ("app/firmware", ["Release"], 1))
    shutil.rmtree(listed)
    place.run("check-project", "--own", own, "--dir", listed, code=1, match="does not contain this one")


# --- Names that contain each other ----------------------------------------------------------

def names(place, project, target, config):
    place.write(f"sdkconfig.{config}")
    got = place.plan("esp-idf", INPUT_PROJECT_NAME=project, INPUT_TARGETS=json.dumps([target]),
                     INPUT_CONFIGS=json.dumps([config])).outputs
    build = json.loads(got["matrix"])["include"][0]
    return SimpleNamespace(artifact=f"firmware-{build['artifact']}", pattern=got["artifact-pattern"],
                           cache=f"firmware-size/{got['project']}/{build['id']}/")


@case("names: project gateway does not collect the files of gateway-mini")
def names_projects(place):
    one, other = names(place, "gateway", "esp32c3", "default"), names(place, "gateway-mini", "esp32c3", "default")
    assert fnmatch.fnmatchcase(one.artifact, one.pattern) and not fnmatch.fnmatchcase(other.artifact, one.pattern)
    assert not other.cache.startswith(one.cache)


@case("names: build c3 does not read the size of c3-debug")
def names_builds(place):
    got = place.plan("platformio", INPUT_ENVIRONMENTS='["c3","c3-debug"]').outputs
    one, other = json.loads(got["matrix"])["include"]
    assert one["artifact"] != other["artifact"]
    assert not f"firmware-size/x/{other['id']}/".startswith(f"firmware-size/x/{one['id']}/")


@case("names: a + b-c is not a-b + c")
def names_parts(place):
    one, other = names(place, "a", "b-c", "d"), names(place, "a-b", "c", "d")
    assert one.artifact != other.artifact and one.cache != other.cache
    assert not fnmatch.fnmatchcase(other.artifact, one.pattern) and not fnmatch.fnmatchcase(one.artifact, other.pattern)


# --- fetch --------------------------------------------------------------------------------------

@contextlib.contextmanager
def tool_table(place):
    """A tools.json with one tool whose archive is a local file."""
    folder = place.root / "tool"
    archive = place.write("compiler-1.0.tar.xz", b"an archive", folder)
    checksum = hashlib.sha256(b"an archive").hexdigest()
    table = {"compiler": {"repository": "owner/compiler", "url": folder.as_uri() + "/compiler-{version}.tar.xz",
                          "versions": {"1.0": {"url": archive.as_uri(), "sha256": checksum, "file": archive.name}}},
             "other": {"repository": "owner/other", "versions": {}}}
    place.write("tools.json", json.dumps(table), folder)
    with mock.patch.object(firmware, "HERE", folder), mock.patch.object(firmware.time, "sleep"):
        yield folder, checksum


@case("fetch: loads an archive, and checks one that is already there")
def fetch_archive(place):
    with tool_table(place) as (folder, checksum):
        target = place.workspace / "dl" / "compiler-1.0.tar.xz"
        got = place.run("fetch", "compiler", "1.0", "--dest", target.parent)
        equal((got.outputs["file"], target.read_bytes()), (str(target), b"an archive"))
        (folder / "compiler-1.0.tar.xz").rename(folder / "gone")
        place.run("fetch", "compiler", "1.0", "--dest", target.parent)      # not loaded again
        target.write_bytes(b"changed in the cache")
        place.run("fetch", "compiler", "1.0", "--dest", target.parent, code=1, match="wrong checksum and is loaded again")
        (folder / "gone").rename(folder / "compiler-1.0.tar.xz")
        place.run("fetch", "compiler", "1.0", "--dest", target.parent)
        equal(target.read_bytes(), b"an archive")
        equal(place.run("fetch-key", "compiler", "1.0").out.strip(), f"firmware-dl/compiler/1.0/{checksum[:16]}")


@case("fetch: a changed download is refused and does not stay on the disk")
def fetch_damaged(place):
    with tool_table(place) as (folder, _):
        (folder / "compiler-1.0.tar.xz").write_bytes(b"something else")
        place.run("fetch", "compiler", "1.0", "--dest", place.workspace / "dl", code=1, match="has the checksum")
        equal(list((place.workspace / "dl").iterdir()), [])


@case("fetch: a version that is not in the table needs its checksum")
def fetch_unknown(place):
    with tool_table(place) as (folder, _):
        place.write("compiler-2.0.tar.xz", b"new", folder)
        checksum = hashlib.sha256(b"new").hexdigest()
        base = ("fetch", "compiler", "2.0", "--dest", place.workspace / "dl")
        place.run(*base, "--sha256", checksum)
        place.run(*base, code=1, match="so its checksum must be given")
        place.run(*base, "--sha256", "abc", code=1, match="is not a SHA-256 value")
        place.run("fetch", "other", "2.0", "--dest", place.workspace / "dl", "--sha256", checksum, code=1,
                  match="2.0 of other is not in tools.json. In tools.json: ")
        place.run("fetch", "compiler", "1.0", "--dest", place.workspace / "dl", "--sha256", checksum, code=1,
                  match="is not the one in tools.json")
        place.run("fetch", "nothing", "1.0", "--dest", place.workspace / "dl", code=2, match="no tool nothing")


@case("fetch: a download that fails is tried three times")
def fetch_fails(place):
    with tool_table(place) as (folder, _):
        (folder / "compiler-1.0.tar.xz").unlink()
        got = place.run("fetch", "compiler", "1.0", "--dest", place.workspace / "dl", code=1, match="could not be loaded")
        equal(got.err.count("attempt "), 2)


@case("tools.json: every entry is complete")
def tools_table(_):
    tools = json.loads((TOOL / "tools.json").read_text(encoding="utf-8"))
    assert {"arm-gnu-toolchain", "renode", "esp-qemu-xtensa", "esp-qemu-riscv32", "esp-emu", "zephyr-sdk",
            "zephyr-toolchain-arm-zephyr-eabi", "zephyr-toolchain-riscv64-zephyr-elf"} <= tools.keys()
    for name, tool in tools.items():
        assert re.fullmatch(r"[\w-]+/[\w.-]+", tool["repository"]) and tool["versions"], name
        assert tool.keys() <= {"repository", "url", "versions"}, name
        for version, entry in tool["versions"].items():
            where = f"{name} {version}"
            equal((where, set(entry)), (where, {"url", "sha256", "file"}))
            assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]), where
            assert entry["url"].startswith("https://") and entry["url"].endswith("/" + entry["file"]), where
            assert version in entry["url"] and ("x86_64" in entry["file"] or name == "renode"), where
            assert tool.get("url", "").replace("{version}", version) in ("", entry["url"]), where


# --- Sizes ------------------------------------------------------------------------------------------

ELF, MAP = FIXTURES / "arm" / "version-used.elf", FIXTURES / "arm" / "version-used.map"


def write_size(place, *regions):
    value = {"schema": 1, "regions": [{"name": name, "used": used, "total": total} for name, used, total in regions]}
    return place.write("size.json", json.dumps(value), place.root)


@case("size-elf: initialised data counts in flash and in RAM, helper regions are left out")
def size_elf(place):
    out = place.root / "size.json"
    place.run("size-elf", "--elf", ELF, "--map", MAP, "--out", out)
    first = [{"name": "FLASH", "used": 104, "total": 65536}, {"name": "RAM", "used": 288, "total": 8192},
             {"name": "CCMRAM", "used": 0, "total": 4096}]
    equal(json.loads(out.read_text()), {"schema": 1, "regions": first})
    for _ in range(2):   # the second run replaces the regions, it does not add them again
        place.run("size-elf", "--elf", ELF, "--map", MAP, "--image", "mcuboot", "--out", out)
    equal([region["name"] for region in json.loads(out.read_text())["regions"]],
          ["FLASH", "RAM", "CCMRAM", "mcuboot:FLASH", "mcuboot:RAM", "mcuboot:CCMRAM"])


@case("size-elf: files that are no 32-bit ELF file or no map file")
def size_elf_wrong(place):
    def attempt(elf, map_file, message):
        place.run("size-elf", "--elf", elf, "--map", map_file, "--out", place.root / "s.json", code=1, match=message)

    data = ELF.read_bytes()
    attempt(place.write("text.elf", "hello"), MAP, "is not an ELF file")
    attempt(place.write("host.elf", data[:4] + b"\x02" + data[5:]), MAP, "is not a 32-bit ELF file")
    attempt(place.write("cut.elf", data[:60]), MAP, "damaged ELF file")
    attempt(place.root / "none.elf", MAP, "cannot be read")
    attempt(ELF, place.write("no.map", "LD_VERSION"), "names no memory region")


@case("size table: budget and change")
def size_table(place):
    size = json.loads(write_size(place, ("FLASH", 900, 1000), ("RAM", 10, 0)).read_text(encoding="utf-8"))
    with mock.patch.dict(os.environ, INPUT_SIZE_BUDGET="flash = 90%\nRAM=5"):
        budget = firmware.budget_for("Release", size["regions"])
    text = firmware.size_table(size, budget, None)
    assert "| FLASH | 900 | 1,000 | 90.0 | ✅ 90% | no baseline yet |" in text, text
    assert "| RAM | 10 |  |  | ❌ 5 |" in text, text
    old = place.write("old.json", json.dumps({"schema": 1, "regions": [{"name": "FLASH", "used": 1000, "total": 1000}]}))
    text = firmware.size_table(size, {}, old)
    assert "Change to main" in text and "| -100 |" in text and "| new |" in text, text


@case("check-size: over budget fails, exactly on the limit does not")
def check_size_limits(place):
    size = write_size(place, ("FLASH", 1024, 2048), ("RAM", 100, 200))

    def check(budget, message="", build="Release"):
        return place.run("check-size", "--size", size, "--build", build, code=1 if message else 0,
                         match=message, INPUT_SIZE_BUDGET=budget)

    for budget in ("", "FLASH=50%", "FLASH=1024", "FLASH=1K", "FLASH=1M", "# FLASH=1", "FLASH=1K # comment"):
        check(budget)
    check("FLASH=49.9%", "FLASH uses 1024 bytes (50.0 % of 2048), the limit is 49.9%")
    check("FLASH=1023", "1 bytes over budget")
    got = check("FLASH=1%\nRAM=1%", "FLASH uses")
    assert "RAM uses" in got.err and "Over budget" in got.summary
    check("FLASH=1%\nRel*/FLASH=60%")                                    # the line for the build wins
    check("FLASH=1%\nDebug/FLASH=60%", "limit is 1%")
    check("Debug/FLASH=1%\nDebug/FLASH=99%", "limit is 1%", "Debug")      # the first one of them


@case("check-size: a mistake in the budget cannot switch it off")
def check_size_mistakes(place):
    size = write_size(place, ("FLASH", 1024, 0))
    for budget, message in (("FLSH=90%", 'has no region "FLSH". Regions: FLASH.'), ("FLASH=90%", "is not known"),
                            ("FLASH=101%", "is not readable"), ("FLASH=0%", "is not readable"),
                            ("FLASH", "is not readable"), ("FLASH=9 0%", "is not readable"), ("=90%", "is not readable"),
                            ("FLASH=1.5K", "is not readable"), ("FLASH=1\nFLASH=x", "line 2")):
        place.run("check-size", "--size", size, "--build", "a", code=1, match=message, INPUT_SIZE_BUDGET=budget)
    broken = place.write("broken.json", '{"schema": 1, "regions": [{"name": "FLASH", "used": -1, "total": 1}]}')
    place.run("check-size", "--size", broken, "--build", "a", code=1, match="used has the invalid value -1")


# --- package, resign, file --------------------------------------------------------------------------

def packing(place, project, version, build):
    return {"FIRMWARE_PROJECT": project, "FIRMWARE_VERSION": version, "FIRMWARE_BUILD": build, "FIRMWARE_COMMIT": COMMIT}


def content(directory):
    """Names without the base name, and the metadata."""
    package = json.loads((directory / "firmware.json").read_text(encoding="utf-8"))
    base = f"{package['project']}-{package['version']}-{package['build']}"
    files = {path.name for path in directory.iterdir()}
    equal({entry["name"] for entry in package["files"]} | {"firmware.json", "SHA256SUMS"}, files)
    for line in (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        checksum, name = line.split("  ")
        equal(hashlib.sha256((directory / name).read_bytes()).hexdigest(), checksum)
    return {name.removeprefix(base) for name in files - {"firmware.json", "SHA256SUMS"}}, package


def offsets(package):
    return {entry["role"]: entry["offset"] for entry in package["files"] if entry["offset"]}


def idf_build(place):
    """firmware-build as ESP-IDF leaves it, with the real metadata and small images."""
    build = place.workspace / "firmware-build"
    for name in ("bootloader/bootloader.bin", "ota_data_initial.bin", "hello_world.bin", "hello_world.elf",
                 "hello_world.map", "sdkconfig", "sbom.cdx.json"):
        place.write(name, f"content of {name}", build)
    place.write("partition_table/partition-table.bin", (FIXTURES / "idf/partition-table.bin").read_bytes(), build)
    shutil.copy(FIXTURES / "idf/flasher_args.json", build)
    text = (FIXTURES / "idf/project_description.json").read_text(encoding="utf-8")
    place.write("project_description.json", text.replace("/work/firmware-build/plain", build.as_posix()), build)
    write_size(place, ("APP", 100, 1048576))
    return build


def package_esp32(place, *more, code=0, match="", scheme="esp-v2-rsa3072", key="rsa-3072", **env):
    build = idf_build(place)
    return place.run("package", "--out", place.workspace / "firmware-out", "--platform", "esp-idf", "--target", "esp32c3",
                     "--config", "release", "--framework", "esp-idf=v6.1.1", "--toolchain", "riscv32-esp-elf-gcc 15.2.0",
                     "--chip", "esp32c3", "--signing", "unsigned", "--scheme", scheme, "--public-key",
                     FIXTURES / f"keys/{key}.pub.pem", "--size", place.root / "size.json", "--idf-build", build,
                     "--file", f"sbom={build / 'sbom.cdx.json'}", *more, code=code, match=match,
                     **{**packing(place, "demo-esp32", "1.4.0", "esp32c3-release"), **env})


@case("package example 1: ESP32, first unsigned, then signed")
def package_example_esp32(place):
    package_esp32(place)
    out = place.workspace / "firmware-out"
    files, package = content(out)
    expected = {".bin", "-bootloader.bin", "-partition-table.bin", "-ota-data.bin", ".elf", ".map", ".config", "-sbom.cdx.json"}
    equal(files, expected)
    equal(offsets(package), {"app": "0x10000", "bootloader": "0x0", "partition-table": "0x8000", "ota-data": "0xd000"})
    key = hashlib.sha256(base64.b64decode("".join(key_text("rsa-3072").splitlines()[1:-1]))).hexdigest()
    equal(package["signing"], {"state": "unsigned", "scheme": "esp-v2-rsa3072", "public-key-sha256": key, "parameters": None})
    equal(package["flash"], {"chip": "esp32c3", "factory-erases-settings": True})
    equal(package["framework"], {"name": "esp-idf", "version": "v6.1.1"})
    equal(package["source"], {"repository": "owner/gateway", "commit": COMMIT, "ref": "refs/heads/main", "submodules": []})
    equal(package["run"], "https://github.com/owner/gateway/actions/runs/42")
    equal(package["size"]["regions"][0]["name"], "APP")
    assert re.fullmatch(r"[0-9a-f]{40}", package["template"])

    signed = place.write("signed.bin", b"signed app", place.root)
    factory = place.write("factory.bin", b"factory image", place.root)
    final = place.workspace / "final"
    place.run("resign", "--dir", out, "--out", final, "--file", f"app={signed}", "--file", f"factory={factory}@0x0")
    files, after = content(final)
    equal(files, expected | {"-factory.bin"})
    equal(after["signing"], {**package["signing"], "state": "signed"})
    equal(offsets(after), {**offsets(package), "factory": "0x0"})
    equal((final / "demo-esp32-1.4.0-esp32c3-release.bin").read_bytes(), b"signed app")
    equal([entry for entry in after["files"] if entry["role"] == "elf"], [e for e in package["files"] if e["role"] == "elf"])


def package_stm32(place, *files, code=0, match="", out="firmware-out", signing="none", **env):
    write_size(place, ("FLASH", 100, 1000))
    for ending in ("bin", "hex", "elf", "map"):
        place.write(f"firmware-build/demo.{ending}", ending)
    build = place.workspace / "firmware-build"
    files = files or [f"{role}={build}/demo.{ending}" for role, ending in
                      (("app", "bin"), ("app-hex", "hex"), ("elf", "elf"), ("map", "map"))]
    options = [part for file in files for part in ("--file", file)]
    return place.run("package", "--out", place.workspace / out, "--platform", "stm32", "--target", "", "--config",
                     "Release", "--framework", "cmake=3.28.3", "--toolchain", "arm-none-eabi-gcc 16.2.1", "--signing", signing,
                     "--size", place.root / "size.json", *options, code=code, match=match,
                     **{**packing(place, "demo-stm32", "1.4.0", "Release"), **env})


@case("package example 2: STM32")
def package_example_stm32(place):
    package_stm32(place)
    files, package = content(place.workspace / "firmware-out")
    equal(files, {".bin", ".hex", ".elf", ".map"})
    equal((package["build"], package["target"], package["config"]), ("Release", "", "Release"))
    equal(package["signing"], {"state": "none", "scheme": None, "public-key-sha256": None, "parameters": None})
    equal(package["flash"], {"chip": None, "factory-erases-settings": False})


@case("package example 3: PlatformIO, ESP32 and AVR")
def package_example_platformio(place):
    def metadata(name):
        text = (FIXTURES / f"platformio/{name}").read_text(encoding="utf-8")
        text = text.replace("/work", place.workspace.as_posix()).replace("/pio", (place.root / "pio").as_posix())
        return place.write(name, text, place.root)

    def package(target, *more):
        place.run("package", "--out", place.workspace / target, "--platform", "platformio", "--target", target, "--config", "",
                  "--framework", "platformio=6.2.0", "--toolchain", "gcc", "--signing", "none", "--size",
                  place.root / "size.json", "--platformio-metadata", metadata(f"meta-{target}.json"), *more,
                  **packing(place, "demo-platformio", "1.4.0", target))
        return content(place.workspace / target)

    write_size(place, ("Flash", 100, 1000))
    for name in ("firmware.bin", "firmware.elf", "bootloader.bin", "partitions.bin", "hello_world.map"):
        place.write(f".pio/build/esp32c3/{name}", name)
    place.write("pio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin", "ota", place.root)
    factory = place.write("firmware-build/factory.bin", "factory")
    files, result = package("esp32c3", "--chip", "esp32c3", "--file", f"factory={factory}@0x0")
    equal(files, {".bin", "-bootloader.bin", "-partition-table.bin", "-ota-data.bin", ".elf", ".map", "-factory.bin"})
    equal(offsets(result), {"app": "0x10000", "bootloader": "0x0", "partition-table": "0x8000", "ota-data": "0xe000",
                            "factory": "0x0"})
    for name in ("firmware.hex", "firmware.elf"):
        place.write(f".pio/build/uno/{name}", name)
    files, result = package("uno")
    equal((files, offsets(result)), ({".hex", ".elf"}, {}))


SIGNING_JSON = {"version": "2.0.1+0", "header-size": "0x400", "slot-size": "786432", "align": "1"}


def package_zephyr(place, *more, code=0, match="", parameters=None):
    write_size(place, ("FLASH", 100, 1000), ("mcuboot:FLASH", 10, 100))
    for image in ("app", "mcuboot"):
        for name in ("zephyr.bin", "zephyr.hex", "zephyr.elf", "zephyr.map", ".config"):
            place.write(f"firmware-build/{image}/{name}", f"{image} {name}")
    place.write("firmware-build/sbom.zip", "zip")
    app, boot = (place.workspace / "firmware-build" / image for image in ("app", "mcuboot"))
    files = [f"app={app}/zephyr.bin", f"app-hex={app}/zephyr.hex", f"elf={app}/zephyr.elf", f"map={app}/zephyr.map",
             f"config={app}/.config", f"sbom={app.parent}/sbom.zip", f"bootloader={boot}/zephyr.hex,image=mcuboot",
             f"elf={boot}/zephyr.elf,image=mcuboot", f"map={boot}/zephyr.map,image=mcuboot",
             f"config={boot}/.config,image=mcuboot"]
    place.write("signing.json", json.dumps(SIGNING_JSON if parameters is None else parameters), place.root)
    options = [part for file in files for part in ("--file", file)]
    return place.run("package", "--out", place.workspace / "firmware-out", "--platform", "zephyr", "--target", "nucleo_f767zi",
                     "--config", "release", "--framework", "zephyr=v4.5.1", "--toolchain", "arm-zephyr-eabi-gcc",
                     "--signing", "unsigned", "--scheme", "mcuboot-ecdsa-p256", "--public-key",
                     FIXTURES / "keys/ecdsa-p256.pub.pem", "--signing-parameters", place.root / "signing.json",
                     "--size", place.root / "size.json", *options, *more, code=code, match=match,
                     **packing(place, "demo-zephyr", "2.0.1", "nucleo_f767zi-release"))


@case("package example 4: Zephyr with MCUboot, first unsigned, then signed")
def package_example_zephyr(place):
    package_zephyr(place)
    out = place.workspace / "firmware-out"
    files, package = content(out)
    expected = {".bin", ".hex", ".elf", ".map", ".config", "-sbom.spdx.zip", "-mcuboot-bootloader.hex", "-mcuboot.elf",
                "-mcuboot.map", "-mcuboot.config"}
    equal(files, expected)
    equal(package["signing"]["parameters"], SIGNING_JSON)
    new = [f"{role}={place.write(name, 'signed ' + name, place.root)}" for role, name in
           (("app", "app.signed.bin"), ("app-hex", "app.signed.hex"), ("factory", "factory.hex"))]
    final = place.workspace / "final"
    place.run("resign", "--dir", out, "--out", final, *(part for file in new for part in ("--file", file)))
    files, after = content(final)
    equal((files, after["signing"]["state"]), (expected | {"-factory.hex"}, "signed"))
    path = place.run("file", "--dir", final, "--role", "bootloader", "--image", "mcuboot").out.strip()
    equal(Path(path).read_bytes(), b"mcuboot zephyr.hex")
    equal(Path(place.run("file", "--dir", final, "--role", "app-hex").out.strip()).read_bytes(), b"signed app.signed.hex")


@case("package: the submodules are in the metadata")
def package_submodules(place):
    def git(folder, *args):
        subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=", "-c", "protocol.file.allow=always",
                        "-c", "commit.gpgsign=false", "-C", str(folder), *args], check=True, capture_output=True)

    library = place.write("a.c", "", place.root / "library").parent
    for folder in (library, place.workspace):
        git(folder, "init", "-q")
    git(library, "add", ".")
    git(library, "commit", "-qm", "library")
    git(place.workspace, "submodule", "add", "-q", library.as_uri(), "lib/x")
    package_stm32(place)
    [module] = content(place.workspace / "firmware-out")[1]["source"]["submodules"]
    commit = subprocess.run(["git", "-C", str(library), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
    equal(module, {"path": "lib/x", "commit": commit.stdout.strip()})
    place.write(".gitmodules", "[other]\n")
    package_stm32(place, out="broken", code=1, match="git submodule status --recursive failed")


@case("package: wrong files are refused")
def package_wrong_files(place):
    build = place.workspace / "firmware-build"
    app = f"app={build}/demo.bin"
    package_stm32(place, app, f"elf={build}/none.elf", code=1, match="does not exist")
    assert not (place.workspace / "firmware-out").exists(), "a failed call must leave nothing behind"
    package_stm32(place, app, app, out="a", code=1, match="two files with the role app.")
    package_stm32(place, f"elf={build}/demo.elf", out="b", code=1, match="no application")
    package_stm32(place, app, f"flash-part={build}/demo.bin", f"flash-part={build}/demo.bin", out="c", code=1,
                  match="Two files of the package have the name")
    package_stm32(place)
    package_stm32(place, code=1, match="is not empty")


@case("package: a wrong call has the exit code 2")
def package_wrong_call(place):
    build = place.workspace / "firmware-build"
    for option in ("demo.bin", "image=demo.bin", "app=", "app=demo.bin,image=a b"):
        package_stm32(place, option, code=2, match="expected ROLE=PATH")
    package_stm32(place, f"factory={build}/demo.elf", f"app={build}/demo.bin", code=2, match="is a .bin or .hex file")
    package_stm32(place, f"sbom={build}/demo.elf", f"app={build}/demo.bin", out="b", code=2, match="has no SBOM")
    package_stm32(place, FIRMWARE_BUILD="Debug", code=2, match='make "Release"')
    package_stm32(place, "--framework", code=2)
    place.run("package", "--out", place.root / "o", "--platform", "stm32", "--target", "", "--config", "Release",
              "--framework", "cmake", "--toolchain", "gcc", "--signing", "none", "--size", place.root / "size.json",
              **packing(place, "demo", "1.4.0", "Release"), code=2, match="--framework needs NAME=VERSION")
    package_stm32(place, FIRMWARE_VERSION="", code=2, match="FIRMWARE_VERSION is not set")
    package_stm32(place, signing="unsigned", code=2, match="belong to --signing unsigned")
    package_stm32(place, signing="signed", code=2, match="invalid choice")


@case("package: key and scheme must fit, and an unsigned package has no factory image")
def package_signing(place):
    package_esp32(place, key="ecdsa-p256", code=1, match="The key is ecdsa-p256, but the device expects esp-v2-rsa3072")
    factory = place.write("factory.bin", "x", place.root)
    package_esp32(place, "--file", f"factory={factory}", code=1, match="must not contain a factory image")
    package_esp32(place, scheme="esp-v2-ecdsa-p384", key="ecdsa-p384")


@case("package: signing parameters are checked, because they reach a command line")
def package_parameters(place):
    for change, message in (({"align": "1; rm x"}, "align has the invalid value"), ({"align": 1}, "align has the invalid"),
                            ({"version": "2.0.1"}, "version has the invalid"), ({"extra": "1"}, "unknown key extra")):
        shutil.rmtree(place.workspace / "firmware-out", ignore_errors=True)
        package_zephyr(place, parameters={**SIGNING_JSON, **change}, code=1, match=message)
    shutil.rmtree(place.workspace / "firmware-out", ignore_errors=True)
    package_zephyr(place, parameters={}, code=1, match="is missing")


@case("package: metadata of a build that does not fit")
def package_vendor_metadata(place):
    write_size(place, ("Flash", 1, 2))
    base = ("package", "--out", place.workspace / "out", "--platform", "platformio", "--target", "uno", "--config", "",
            "--framework", "platformio=6.2.0", "--toolchain", "gcc", "--signing", "none", "--size", place.root / "size.json")
    two = place.write("two.json", '{"a": {}, "b": {}}')
    env = packing(place, "p", "1.4.0", "uno")
    place.write("x.bin")
    extra = {"prog_path": str(place.workspace / "x.elf"), "extra": {"application_offset": "later"}}
    odd = place.write("odd.json", json.dumps({"uno": extra}))
    place.run(*base, "--platformio-metadata", odd, code=1, match="later is not an offset", **env)
    (place.workspace / "x.bin").unlink()
    place.run(*base, "--platformio-metadata", two, code=1, match="exactly one environment", **env)
    one = place.write("one.json", json.dumps({"uno": {"prog_path": str(place.workspace / "x.elf")}}))
    place.run(*base, "--platformio-metadata", one, code=1, match="neither x.bin nor x.hex", **env)


@case("resign: refuses what does not belong to an unsigned package")
def resign_wrong(place):
    package_esp32(place)
    source, out = place.workspace / "firmware-out", place.workspace / "final"
    app = place.write("signed.bin", b"x", place.root)

    def attempt(message, *files, code=1, directory=source):
        place.run("resign", "--dir", directory, "--out", out, *(part for file in files for part in ("--file", file)),
                  code=code, match=message)

    attempt("no signed file for it was given")
    attempt("no file with the role app-hex to replace", f"app={app}", f"app-hex={app}")
    attempt("does not exist", f"app={place.root}/none.bin")
    attempt("takes one file each", f"app={app}", f"app={app}", code=2)
    attempt("takes one file each", f"elf={app}", code=2)
    shutil.rmtree(out, ignore_errors=True)
    package_stm32(place, out="plain")
    attempt("signing state none, expected unsigned", f"app={app}", directory=place.workspace / "plain")


@case("resign: a signed app that is larger than its partition is refused")
def resign_too_large(place):
    package_esp32(place)
    out = place.workspace / "final"
    command = ("resign", "--dir", place.workspace / "firmware-out", "--out", out, "--file")
    large = place.write("large.bin", bytes(1048576 + 1), place.root)
    place.run(*command, f"app={large}", code=1, match="has 1048577 bytes, the smallest app partition 1048576")
    exact = place.write("exact.bin", bytes(1048576), place.root)
    place.run(*command, f"app={exact}")


@case("partition table: only partitions for an application count")
def partition_table(_):
    def entry(kind, subtype, size):
        return struct.pack("<HBBII16sI", 0x50AA, kind, subtype, 0, size, b"x", 0)

    end = struct.pack("<H", 0xEBEB) + bytes(30)
    data = entry(1, 2, 0x100) + entry(0, 0x20, 0x200) + entry(0, 0x11, 0x3000) + entry(0, 0x10, 0x2000) + end + entry(0, 0, 1)
    equal(firmware.smallest_app_partition(data), 0x2000)
    try:
        firmware.smallest_app_partition(entry(1, 2, 0x100) + end)
    except firmware.Failure as exc:
        assert "no application partition" in str(exc)
    else:
        raise AssertionError("a table without an application was accepted")


@case("file: one path, or an error")
def file_command(place):
    package_stm32(place)
    out = place.workspace / "firmware-out"
    equal(place.run("file", "--dir", out, "--role", "app").out, f"{out / 'demo-stm32-1.4.0-Release.bin'}\n")
    place.run("file", "--dir", out, "--role", "factory", code=1, match="has no file with the role factory")
    place.run("file", "--dir", out, "--role", "app", "--image", "mcuboot", code=1, match="with the role app of mcuboot")
    place.run("file", "--dir", out, "--role", "binary", code=2, match="invalid choice")


@case("file: several files with one role are an error")
def file_several(place):
    build = place.workspace / "firmware-build"
    package_stm32(place, f"app={build}/demo.bin", f"flash-part={place.write('a.bin', 'a')}",
                  f"flash-part={place.write('b.bin', 'b')}")
    place.run("file", "--dir", place.workspace / "firmware-out", "--role", "flash-part", code=1, match="has 2 files")


@case("a package that was changed is refused")
def package_changed(place):
    package_stm32(place)
    good = place.workspace / "firmware-out"
    name = "demo-stm32-1.4.0-Release.bin"

    def attempt(message, change):
        copy = place.root / "copy"
        shutil.rmtree(copy, ignore_errors=True)
        shutil.copytree(good, copy)
        change(copy)
        place.run("file", "--dir", copy, "--role", "app", code=1, match=message)

    def metadata(change, sums=True):
        def apply(folder):
            package = json.loads((folder / "firmware.json").read_text(encoding="utf-8"))
            change(package)
            firmware.write_json(folder / "firmware.json", package)
            if sums:
                firmware.write_checksums(folder)
        return apply

    def swap(folder):
        (folder / name).write_bytes(b"other")
        firmware.write_checksums(folder)

    def add(folder):
        (folder / "extra.bin").write_bytes(b"x")
        firmware.write_checksums(folder)

    def remove(folder):
        (folder / name).unlink()
        firmware.write_checksums(folder)

    attempt("does not have the checksum in SHA256SUMS", lambda folder: (folder / name).write_bytes(b"other"))
    attempt("is missing in", lambda folder: (folder / name).unlink())
    attempt("is not in SHA256SUMS", lambda folder: (folder / "extra.bin").write_bytes(b"x"))
    attempt("unreadable line", lambda folder: (folder / "SHA256SUMS").write_text("0  ../x\n"))
    attempt("cannot be read", lambda folder: (folder / "SHA256SUMS").unlink())
    attempt("cannot be read", lambda folder: (folder / "firmware.json").unlink())
    attempt("is not valid JSON", lambda folder: (folder / "firmware.json").write_text("{"))
    attempt("is not the file that firmware.json describes", swap)
    attempt("is not the file that firmware.json describes", remove)
    attempt("files that firmware.json does not name: extra.bin", add)
    attempt("does not have the checksum", metadata(lambda p: p.update(version="9.9.9"), sums=False))
    for message, change in (
            ("run is missing", lambda p: p.pop("run")),
            ("unknown key time", lambda p: p.update(time="now")),
            ('schema has the invalid value 2', lambda p: p.update(schema=2)),
            ('schema has the invalid value true', lambda p: p.update(schema=True)),
            ("version has the invalid value", lambda p: p.update(version="1.4")),
            ("source is not an object", lambda p: p.update(source=[])),
            ("files is not a list", lambda p: p.update(files={})),
            ('files 1: name has the invalid value "../x"', lambda p: p["files"][0].update(name="../x")),
            ("names a file twice", lambda p: p["files"].append(p["files"][0])),
            ("does not fit the scheme and key", lambda p: p["signing"].update(state="signed")),
            ("signing parameters belong to MCUboot", lambda p: p["signing"].update(parameters=SIGNING_JSON))):
        attempt(message, metadata(change))


# --- summary ------------------------------------------------------------------------------------------

@case("summary: sizes, cache, files and symbols, and a flash command only for a package that a device starts")
def summary(place):
    package_esp32(place)
    out = place.workspace / "firmware-out"
    options = ("--ccache", FIXTURES / "arm/ccache-stats.txt", "--symbols", FIXTURES / "arm/symbols.txt", "--flash",
               "esptool write-flash 0x0 <file>")
    got = place.run("summary", "--dir", out, *options, INPUT_SIZE_BUDGET="APP=90%")
    assert "| Compiler cache | 1 of 2 hits |" in got.out and "| APP | 100 |" in got.out, got.out
    text = got.summary
    for part in ("### 📦 esp32c3-release - 1.4.0", "| APP | 100 | 1,048,576 | 0.0 | ✅ 90% | no baseline yet |",
                 "| Compiler cache | 1 of 2 hits |", "| Signing | not signed, the job Sign does it in a release build (<code>esp-v2-rsa3072</code>) |",
                 "| <code>demo-esp32-1.4.0-esp32c3-release.bin</code> | app | 0x10000 |",
                 "| 256 | b | <code>buffer</code> |"):
        assert part in text, f"{part!r} is not in\n{text}"
    assert text.index("buffer") < text.index("<code>main</code>"), "the largest symbol comes first"
    assert "write-flash" not in text and "NVS" not in text, text
    app = place.write("signed.bin", "x", place.root)
    place.run("resign", "--dir", out, "--out", place.workspace / "final", "--file", f"app={app}", "--file", f"factory={app}@0")
    text = place.run("summary", "--dir", place.workspace / "final", "--flash",
                     "esptool write-flash 0x0 <file>").summary
    assert "| Region | Used | Total | % |\n" in text and "no baseline yet" not in text, text
    assert "✅ signed" in text and "esptool write-flash 0x0 &lt;file&gt;" in text and "erases the settings on the device (NVS)" in text, text


@case("summary: text of the project cannot become Markdown, HTML or a command")
def escaping(place):
    evil = "a|b`c<img src=x>[d](http://e)\n::error::x @team"
    for text in (firmware.md(evil), firmware.code(evil)):
        assert "\n" not in text and "<img" not in text, text
        assert not re.search(r"(?<!\\)\||(?<!\\)`|(?<!\\)\[", text), text
    assert "http://" not in firmware.code(evil) and "@" not in firmware.code(evil)
    log = place.write("log", "x.c:1:a::error::b%0A:FAIL: 100%\n1 Tests 1 Failures 0 Ignored\n")
    err = place.run("unity", "--title", "T,x:y", "--log", log, code=1).err
    for line in err.splitlines():
        assert line.startswith("::error title=T%2Cx%3Ay::"), line


# --- Static analysis -----------------------------------------------------------------------------------

@case("compile-commands: keeps only the files of the project")
def compile_commands(place):
    build = place.workspace / "firmware-build"
    place.write(".git/config")
    place.write(".gitmodules", '[submodule "x"]\n\tpath = lib/x\n\turl = https://example.com/x\n')
    names = ["src/main.c", "src/a.CPP", "src/start.s", "src/gen/out.c", "Drivers/hal.c", "lib/x/x.c", "../other.c",
             "managed_components/y/y.c", "app/Middlewares/m.c", "firmware-build/gen.c", "firmware-build/_deps/z.c", "lib/own.c"]
    database = [{"directory": str(build), "file": f"../{name}", "command": "cc"} for name in names]
    database.append({"directory": str(build), "file": str(place.workspace / "src/absolute.c"), "command": "cc"})
    place.write("compile_commands.json", json.dumps(database), build)

    def kept(exclude=""):
        out = build / "filtered.json"
        out.unlink(missing_ok=True)
        place.run("compile-commands", "--in", build / "compile_commands.json", "--root", place.workspace, "--out", out,
                  INPUT_STATIC_ANALYSIS_EXCLUDE=exclude)
        return [Path(entry["file"]).name for entry in json.loads(out.read_text(encoding="utf-8"))]

    equal(kept(), ["main.c", "a.CPP", "out.c", "own.c", "absolute.c"])
    equal(kept("src/gen\n# comment\n"), ["main.c", "a.CPP", "own.c", "absolute.c"])
    equal(kept("src/*.c"), ["a.CPP", "out.c", "own.c"])
    equal(kept("**/*.c"), ["a.CPP"])
    equal(kept("./src/**"), ["own.c"])
    place.run("compile-commands", "--in", build / "compile_commands.json", "--root", place.workspace, "--out",
              build / "none.json", INPUT_STATIC_ANALYSIS_EXCLUDE="**", code=1, match="No file is left")


@case("compile-commands: the macros of the compiler, for cppcheck")
def compile_commands_macros(place):
    flags = ["-DX=\"a b\"", "-mcpu=cortex-m4", "-mthumb", "-O2", "-std=c++17", "-o", "a.o", "-c", "a.cpp"]
    expected = ["arm-gcc", "-mcpu=cortex-m4", "-mthumb", "-dM", "-E", "-x", "c", os.devnull]
    equal(firmware.macro_command({"command": "/usr/bin/ccache arm-gcc " + " ".join(flags)}), expected)
    equal(firmware.macro_command({"arguments": ["arm-gcc", *flags]}), expected)

    source = place.write("main.c")
    database = place.write("db.json", json.dumps([{"directory": str(place.workspace), "file": str(source), "command": "cc"}]))
    call = ("compile-commands", "--in", database, "--root", place.workspace, "--out", place.root / "f.json",
            "--macros", place.root / "macros.h")
    answer = SimpleNamespace(stdout="#define __GNUC__ 16\n#define __STDC_VERSION__ 202311L\n#define __arm__ 1\n")
    with mock.patch.object(firmware.subprocess, "run", return_value=answer):
        place.run(*call)
    equal((place.root / "macros.h").read_text(encoding="utf-8"), "#define __GNUC__ 16\n#define __arm__ 1\n")
    with mock.patch.object(firmware.subprocess, "run", side_effect=FileNotFoundError("cc")):
        place.run(*call, code=1, match="does not print its macros")


@case("findings: cppcheck that stopped in a header of somebody else is not silent")
def findings_stopped(place):
    place.write(".git/config")

    def report(folder, rule="preprocessorErrorDirective"):
        path = (place.workspace / folder / "cmsis_compiler.h").as_posix()
        error = f'<error id="{rule}" severity="error" msg="#error Unknown compiler."><location file="{path}" line="215"/></error>'
        return place.write("e.xml", f"<results><errors>{error * 2}</errors></results>", place.root)

    got = place.run("findings", "--cppcheck-xml", report("Drivers"), match="Files of the project that include it")
    equal(got.err.count("::warning "), 1)
    assert "is not complete" in got.summary and "Unknown compiler" in got.summary, got.summary
    equal(place.run("findings", "--cppcheck-xml", report("Drivers", "nullPointer")).err, "")
    equal(place.run("findings", "--cppcheck-xml", report("lib"), INPUT_STATIC_ANALYSIS_EXCLUDE="lib").err, "")


@case("findings: cppcheck")
def findings_cppcheck(place):
    text = (FIXTURES / "arm/cppcheck.xml").read_text(encoding="utf-8")
    place.write(".git/config")
    env = {"FIRMWARE_PROJECT_DIR": str(place.workspace / "app")}

    def report(path, severity="error"):
        value = text.replace('file="check.c"', f'file="{path}"').replace('severity="error"', f'severity="{severity}"')
        return place.write("cppcheck.xml", value, place.root)

    own = (place.workspace / "app/src/check.c").as_posix()
    got = place.run("findings", "--cppcheck-xml", report(own), code=1, match="1 finding(s) with the severity", **env)
    assert "::error file=app/src/check.c,line=7,col=18,title=Static analysis%3A arrayIndexOutOfBounds::" in got.err, got.err
    assert "arrayIndexOutOfBounds" in got.summary and "app/src/check.c&#58;7" in got.summary, got.summary
    got = place.run("findings", "--cppcheck-xml", report(own, "warning"), code=1, **env)
    assert "::warning file=" in got.err
    got = place.run("findings", "--cppcheck-xml", report(own, "performance"), **env)
    assert "::notice file=" in got.err
    place.run("findings", "--cppcheck-xml", report(own), INPUT_STATIC_ANALYSIS_EXCLUDE="src/ch*", **env)
    got = place.run("findings", "--cppcheck-xml", report(own.replace("app/src", "app/Drivers")), **env)
    assert "1 finding(s) in code that is not part of the project" in got.out
    place.run("findings", "--cppcheck-xml", place.write("e.xml", '<results><errors><error id="syntaxError" severity="error" '
              'msg="broken"/></errors></results>'), code=1, match="broken", **env)
    got = place.run("findings", "--cppcheck-xml", place.write("e.xml", '<results><errors><error id="checkersReport" '
                    'severity="information" msg="Active checkers"/></errors></results>'), **env)
    equal((got.err, got.summary), ("", ""))
    # An #error in a header of the vendor ends the analysis of the project file that includes it
    got = place.run("findings", "--cppcheck-xml", place.write("e.xml", '<results><errors><error id="preprocessorErrorDirective" '
                    'severity="error" msg="#error unknown compiler"><location file="sdk/toolchain.h" line="68" column="0"/>'
                    '</error></errors></results>'), match="cppcheck stopped in sdk/toolchain.h, line 68: #error unknown compiler", **env)
    assert "::warning " in got.err and "::error " not in got.err, got.err
    place.run("findings", "--cppcheck-xml", place.write("e.xml", "<other/>"), code=1, match="not a report of cppcheck")
    place.run("findings", "--cppcheck-xml", place.write("e.xml", "<results>"), code=1, match="not valid XML")
    place.run("findings", "--cppcheck-xml", place.root / "none.xml", code=1, match="cannot be read")


@case("findings: pio check")
def findings_platformio(place):
    text = (FIXTURES / "platformio/check-uno.json").read_text(encoding="utf-8").replace("/work", place.workspace.as_posix())
    got = place.run("findings", "--platformio-json", place.write("c.json", text, place.root), code=1, match="1 finding(s)")
    assert "::error file=src/main.cpp,line=2,col=50," in got.err and got.err.count("::notice ") == 3, got.err
    got = place.run("findings", "--platformio-json", place.write("c.json", text.replace('"high"', '"medium"'), place.root), code=1)
    assert "::warning file=src/main.cpp" in got.err
    place.run("findings", "--platformio-json", place.write("c.json", text, place.root), INPUT_STATIC_ANALYSIS_EXCLUDE="src")
    broken = json.dumps([{"env": "uno", "tool": "cppcheck", "succeeded": False}])
    place.run("findings", "--platformio-json", place.write("c.json", broken), code=1, match="cppcheck did not finish for uno")
    place.run("findings", "--platformio-json", place.write("c.json", "[]"), code=1, match="contains no result")


# --- Tests and coverage -----------------------------------------------------------------------------------

@case("junit: passed, failed and skipped tests of ctest and PlatformIO")
def junit(place):
    got = place.run("junit", "--title", "Host tests", FIXTURES / "arm/ctest-passed.xml", FIXTURES / "platformio/native.xml")
    assert "Host tests: 2 passed, 0 failed, 1 skipped" in got.out, got.out
    assert "| 2 | 0 | 1 |" in got.summary
    got = place.run("junit", "--title", "Host tests", FIXTURES / "arm/ctest-failed.xml", code=1,
                    match="1 test(s) failed: refuses.")
    assert "expected <1>, got 0" in got.err and "&lt;1&gt;" in got.summary, got.summary
    assert "refuses.refuses" not in got.err, "ctest writes the name twice"
    got = place.run("junit", "--title", "Host tests", FIXTURES / "platformio/native-failed.xml", code=1, match="2 test(s) failed")
    assert "Expected 1 Was 2" in got.err and "SIGHUP" in got.err


@case("junit: no executed test, no JUnit file, and an error without a test case")
def junit_wrong(place):
    def attempt(text, message):
        place.run("junit", "--title", "T", place.write("r.xml", text), code=1, match=message)

    attempt('<testsuite name="s" tests="0"/>', "No test was executed")
    attempt('<testsuite><testcase name="a"><skipped/></testcase></testsuite>', "No test was executed")
    attempt('<testsuites><testsuite name="boot" errors="1"/></testsuites>', "boot: The suite reports an error")
    attempt("<html/>", "is not a JUnit file")
    attempt("no xml", "is not valid XML")
    place.run("junit", "--title", "T", FIXTURES / "arm/ctest-passed.xml", place.root / "none.xml", code=1, match="cannot be read")


@case("unity: result lines of a test program")
def unity(place):
    def check(text, code=0, match=""):
        return place.run("unity", "--title", "Host tests", "--log", place.write("unity.log", text), code=code, match=match)

    got = check("a.c:3:test_a:PASS\r\n-----\r\n3 Tests 0 Failures 1 Ignored \r\nOK\r\n")
    assert "2 passed, 0 failed, 1 skipped" in got.out, got.out
    check("a.c:3:test_a:FAIL: Expected 1 Was 2\n1 Tests 1 Failures 0 Ignored\nFAIL\n", 1, "test_a: a.c:3: Expected 1 Was 2")
    check("2 Tests 1 Failures 0 Ignored\n", 1, "1 test(s) failed")
    check("a.c:3:test_a:PASS\nabort()\n", 1, "has no result line")
    check("0 Tests 0 Failures 0 Ignored\n", 1, "No test was executed")


@case("find-text: a version in the debug data only is not in the firmware")
def find_text(place):
    def check(text, elf, release="true", code=0, match="", **more):
        return place.run("find-text", "--text", text, "--elf", elf, "--release", release, code=code, match=match, **more)

    unused = FIXTURES / "arm/version-unused.elf"
    assert b"1.4.0" in unused.read_bytes(), "the fixture must contain the version somewhere"
    check("1.4.0", ELF)
    check("1.4.0", unused, code=1, match="does not contain the version 1.4.0")
    assert "::warning " in check("1.4.0", unused, "false").err
    for part in ("1.4", "4.0", "1.4.0-rc.1"):
        check(part, ELF, code=1, match=f"does not contain the version {part}")
    place.run("find-text", "--text", "9", "--elf", ELF, "--release", "true", "--hint", "Do this.", code=1, match=". Do this.")


@case("find-text: a longer version is another version, and the message names it")
def find_text_longer(place):
    start = b"demo 1.4.0\n\0"

    def check(text, code=0, match="", *more):
        # Other text in the same place, which ends with a zero byte as every C string
        data = ELF.read_bytes()
        assert data.count(start) == 1 and len(text) < len(start), text
        elf = place.write("app.elf", data.replace(start, text.encode().ljust(len(start), b"\0")))
        return place.run("find-text", "--text", "1.4.0", "--elf", elf, "--release", "true", *more, code=code, match=match)

    for longer in ("1.4.0-rc.1", "1.4.0-dev", "1.4.0a", "1.4.0+g123", "1.4.0_2", "1.4.0+0"):
        check(longer, 1, f"does not contain the version 1.4.0, but {longer}. ")
    check("1.4.0+0", 0, "", "--also", "1.4.0+0")
    check("11.4.0", 1, "does not contain the version 1.4.0, but 11.4.0. ")
    check("101.4.0", 1, "but 101.4.0. ")
    check("3.1.4.0", 1, "but 3.1.4.0. ")
    # The right version, but the tool cannot tell a board from the suffix of a pre-release
    joined = "Use the macro. If that is the right version, joined to other text: print it on its own, followed by a space."
    check("1.4.0-F407", 1, f"but 1.4.0-F407. {joined}", "--hint", "Use the macro.")
    assert "joined to other text" not in check("no", 1, "does not contain the version 1.4.0. Use").err
    # The last byte of a table of numbers can be 0x30. This came from a real build
    for text in ("01.4.0", "v1.4.0", "fw 1.4.0.", "1.4.0, x", "fw=1.4.0 a"):
        check(text)


@case("coverage: against the minimum")
def coverage(place):
    report = FIXTURES / "arm/cobertura.xml"    # 62.5 %
    for minimum in ("", "0", "62.5"):
        got = place.run("coverage", "--cobertura", report, INPUT_COVERAGE_MINIMUM=minimum)
        assert "✅ Line coverage 62.5 % (5 of 8 lines)" in got.summary, got.summary
    got = place.run("coverage", "--cobertura", report, INPUT_COVERAGE_MINIMUM="63", code=1, match="minimum 63 %")
    assert "❌" in got.summary
    for minimum in ("101", "-1", "many"):
        place.run("coverage", "--cobertura", report, INPUT_COVERAGE_MINIMUM=minimum, code=1, match="must be a number from 0 to 100")
    place.run("coverage", "--cobertura", place.write("c.xml", '<coverage lines-valid="0"/>'), code=1, match="contains no lines")


# --- gate -------------------------------------------------------------------------------------------------

@case("gate: green only when each job did what was requested")
def gate(place):
    def check(needs, expected, code=0, match=""):
        return place.run("gate", code=code, match=match, FIRMWARE_NEEDS=json.dumps({job: {"result": result, "outputs": {}}
                         for job, result in needs.items()}), FIRMWARE_EXPECTED=json.dumps(expected))

    good = {"prepare": "success", "build": "success", "sign": "skipped"}
    expected = {"prepare": True, "build": True, "sign": False}
    text = check(good, expected).summary
    assert "| 🏗️ Build | ✅ Passed |" in text and "| 🔐 Sign | ⚪ Not needed in this run |" in text, text
    for job, result, icon in (("build", "failure", "❌ Failed"), ("build", "cancelled", "⏹️ Cancelled"),
                              ("build", "skipped", "❌ Did not run"), ("build", "strange", "❌ Unknown result"),
                              ("sign", "success", "❌ Ran, but was not requested"), ("sign", "failure", "❌ Failed")):
        got = check({**good, job: result}, expected, 1, f"Not as requested: {job}: {result}")
        assert icon in got.summary, got.summary
    check(good, {"prepare": True, "build": True}, 2, "but expects")
    check(good, {**expected, "sign": "false"}, 2, "but expects")
    check({}, {}, 2, "but expects")
    place.run("gate", FIRMWARE_NEEDS="{", FIRMWARE_EXPECTED="{}", code=2, match="must be JSON")
    place.run("gate", code=2, match="FIRMWARE_NEEDS is not set")


# --- The program itself --------------------------------------------------------------------------------------

@case("the program loads the module of each vendor, and prints a value without the messages")
def program(place):
    folder = place.root / "tools"
    folder.mkdir()
    shutil.copy(TOOL / "firmware.py", folder)
    place.write("firmware_demo.py", """
import firmware

def answer(args):
    if args.wrong:
        raise firmware.Failure("It is wrong.", "Demo")
    firmware.warning("a message, 100 %")
    print("value")

def register(commands):
    firmware.add_command(commands, "demo", answer, "a demo").add_argument("--wrong", action="store_true")
""", folder)

    def start(*args):
        return subprocess.run([sys.executable, "-I", str(folder / "firmware.py"), *args], capture_output=True, text=True,
                              encoding="utf-8", cwd=place.workspace)

    done = start("demo")
    equal((done.returncode, done.stdout, done.stderr), (0, "value\n", "::warning title=Firmware::a message, 100 %25\n"))
    done = start("demo", "--wrong")
    equal((done.returncode, done.stdout, done.stderr), (1, "", "::error title=Demo::It is wrong.\n"))
    equal(start("unknown").returncode, 2)
    equal(start().returncode, 2)
    assert "demo" in start("--help").stdout


@case("without the files of GitHub, text and outputs go to stdout")
def program_stdout(place):
    got = subprocess.run([sys.executable, "-I", str(TOOL / "firmware.py"), "coverage", "--cobertura",
                          str(FIXTURES / "arm/cobertura.xml")], capture_output=True, text=True, encoding="utf-8",
                         env={key: value for key, value in os.environ.items() if not key.startswith(("GITHUB_", "INPUT_"))})
    assert got.returncode == 0 and "✅ Line coverage" in got.stdout, got


@case("apt-install.sh: installs what is missing, three attempts")
def apt_install(place):
    stand_ins = {
        "dpkg-query": '[ "${@: -1}" = ccache ] && printf installed || exit 1',
        "id": "echo 1000", "sleep": 'echo "sleep $1" >> "$LOG"',
        "sudo": 'echo "sudo $*" >> "$LOG"; exec "$@"', "env": 'shift; exec "$@"',
        "apt-get": 'echo "$*" >> "$LOG"; [ "$(grep -c "install -y" "$LOG")" -ge "$GOOD" ] || '
                   'case "$*" in *download-only*) ;; *install*) exit 100 ;; esac',
    }
    tools = place.root / "bin"
    for name, body in stand_ins.items():
        place.write(name, f"#!/bin/bash\n{body}\n", tools).chmod(0o755)

    def install(*packages, good=1):
        log = place.write("log", "", place.root)
        done = subprocess.run([shutil.which("bash"), "-c", 'PATH="$PWD:$PATH" exec bash "$@"', "-",
                               (TOOL / "apt-install.sh").as_posix(), *packages], capture_output=True, text=True,
                              encoding="utf-8", cwd=tools, env={**os.environ, "LOG": log.as_posix(), "GOOD": str(good)})
        return done.returncode, log.read_text(encoding="utf-8"), done.stderr

    code, log, _ = install("ccache")
    equal((code, log), (0, ""))
    code, log, _ = install("ccache", "cppcheck", "g++")
    assert code == 0 and log.rstrip().endswith("install -y -qq --no-install-recommends cppcheck g++"), log
    assert "sudo env DEBIAN_FRONTEND=noninteractive apt-get" in log, log
    # A server that does not answer must not cost the whole job, and the installation must not be stopped
    assert "sudo timeout -k 10 120 apt-get" in log and "sudo timeout -k 10 300 apt-get" in log, log
    assert "timeout" not in log[log.index("sudo env"):].splitlines()[0], log
    code, log, err = install("cppcheck", good=99)
    equal((code, log.count("sudo env"), log.count("sleep")), (1, 3, 2))
    assert "could not be installed: cppcheck" in err
    code, log, _ = install("cppcheck", good=5)   # sudo and apt-get both write a line: the third attempt works
    equal((code, log.count("sudo env")), (0, 3))
    equal(install("-o=x")[0], 2)


def run_case(function):
    with tempfile.TemporaryDirectory() as folder:
        function(Place(folder))


def main() -> int:
    passed = failed = 0
    print("Testing firmware.py\n")
    for description, function in CASES:
        try:
            run_case(function)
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
    globals()["test_" + _function.__name__] = lambda function=_function: run_case(function)

if __name__ == "__main__":
    sys.exit(main())
