"""Tests for .github/firmware/firmware_platformio.py: the commands of platformio-build.yml.

"pio" is replaced: it answers with what PlatformIO 6.2.0 writes. The build logs and the
metadata in firmware-fixtures/platformio/ are from real builds.

Run:  python3 -I -X utf8 tools/tests/test_firmware_platformio.py   (no pytest required)
      pytest tools/tests/                                          (also works)
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_firmware as core  # noqa: E402
from test_firmware import FIXTURES, equal  # noqa: E402

import firmware_platformio  # noqa: E402  (test_firmware adds its folder)

CASES = []


def case(description):
    def add(function):
        CASES.append((description, function))
        return function
    return add


UNO = {"platform": "atmelavr@5.1.0", "board": "uno", "framework": ["arduino"]}
C3 = {"platform": "espressif32@9.0.0", "board": "esp32-c3-devkitm-1", "framework": ["arduino"]}
NATIVE = {"platform": "native@1.2.1"}


class Pio:
    """Stand-in for the program pio, with a platformio.ini that has these environments."""

    def __init__(self, environments, default=None, noise="", lint=0):
        options = [["default_envs", default]] if default else []
        self.answer = noise + json.dumps([["platformio", options], ["env", [["x", "y"]]],
                                          *[[f"env:{name}", list(map(list, values.items()))]
                                            for name, values in environments.items()]])
        self.lint = lint
        self.calls = []

    def __call__(self, command, cwd, **_):
        self.calls.append((command, Path(cwd)))
        if "--lint" in command:
            return SimpleNamespace(returncode=self.lint, stdout=b"Error: unknown option bord")
        return SimpleNamespace(returncode=0, stdout=self.answer.encode())


def environments(place, pio, code=0, match="", project="fw", **inputs):
    (place.workspace / project).mkdir(exist_ok=True)
    place.write(f"{project}/platformio.ini")
    with mock.patch.object(firmware_platformio.subprocess, "run", pio):
        return place.run("platformio-environments", code=code, match=match, INPUT_PROJECT_PATH=project, **inputs)


def names(result):
    return json.loads(result.out)


# --- platformio.ini ---------------------------------------------------------------------------

@case("environments: default_envs, otherwise all without the native ones")
def chosen_environments(place):
    known = {"uno": UNO, "esp32c3": C3, "native": NATIVE, "pc": {"platform": "platformio/native"}}
    pio = Pio(known, default=["esp32c3", "native"], noise="A new version is available\n")
    equal(names(environments(place, pio)), ["esp32c3"])
    equal(pio.calls[0][1], place.workspace / "fw")
    equal(names(environments(place, Pio(known))), ["uno", "esp32c3"])
    equal(names(environments(place, Pio(known, default=["uno"]), INPUT_ENVIRONMENTS='["esp32c3"]')), ["esp32c3"])
    # Only the answer is on stdout, because the workflow passes it on
    equal(environments(place, Pio(known)).out.count("\n"), 1)


@case("environments: names that do not exist, and nothing to build")
def wrong_environments(place):
    known = Pio({"uno": UNO, "native": NATIVE})
    for inputs, message in (({"INPUT_ENVIRONMENTS": '["nano"]'}, 'environments contains "nano"'),
                            ({"INPUT_ENVIRONMENTS": '["nano"]'}, "It has: uno, native."),
                            ({"INPUT_ENVIRONMENTS": "uno"}, "environments must be a JSON list"),
                            ({"INPUT_ENVIRONMENTS": '["native"]'}, "Move it from environments to host-tests"),
                            ({"INPUT_HOST_TESTS": '["pc"]'}, 'host-tests contains "pc"')):
        environments(place, known, code=1, match=message, **inputs)
    environments(place, Pio({"native": NATIVE}), code=1, match="Nothing to build")
    environments(place, known, INPUT_HOST_TESTS='["native"]')


@case("environments: a project that PlatformIO cannot read")
def unreadable_project(place):
    environments(place, Pio({"uno": UNO}, lint=1), code=1, match="unknown option bord")
    broken = Pio({})
    broken.answer = "Traceback"
    environments(place, broken, code=1, match="not readable: Traceback")
    (place.workspace / "empty").mkdir()
    place.run("platformio-environments", code=1, match="No platformio.ini in empty/", INPUT_PROJECT_PATH="empty")
    place.run("platformio-environments", code=1, match="does not exist in the repository", INPUT_PROJECT_PATH="gone")
    for error, message in ((FileNotFoundError("pio"), "failed: pio"), (subprocess.TimeoutExpired("pio", 300), "timed out")):
        with mock.patch.object(firmware_platformio.subprocess, "run", side_effect=error):
            place.run("platformio-environments", code=1, match=message, INPUT_PROJECT_PATH="fw")


@case("environments: a platform that can change between two builds is a warning")
def moving_platform(place):
    fixed = ("espressif32@9.0.0", "platformio/espressif32 @ 9.0.0", "https://example.com/platform.zip",
             "https://github.com/platformio/platform-espressif32.git#v9.0.0", "file://platform")
    moving = ("espressif32", "espressif32@^9.0.0", "espressif32@~9.0.0", "espressif32@>9",
              "https://github.com/platformio/platform-espressif32.git")
    for platform in (*fixed, *moving):
        got = environments(place, Pio({"c3": {**C3, "platform": platform}})).err
        equal((platform, "without an exact version" in got), (platform, platform in moving))


@case("environments: ESP-IDF has only 31 characters for the version")
def version_length(place):
    longest = "1.4.0-" + "a" * 25
    espidf = Pio({"c3": {**C3, "framework": ["arduino", "espidf"]}})
    environments(place, espidf, INPUT_VERSION=longest)
    environments(place, espidf, code=1, match="at most 31 characters", INPUT_VERSION=longest + "a")
    environments(place, Pio({"c3": C3}), INPUT_VERSION=longest + "a")


@case("version: version.txt only for ESP-IDF")
def version_file(place):
    place.write("platformio.ini")
    file = place.workspace / "version.txt"

    def run(name, code=0, match=""):
        with mock.patch.object(firmware_platformio.subprocess, "run",
                               Pio({"uno": UNO, "c3": {**C3, "framework": ["espidf"]}})):
            return place.run("platformio-version", "--environment", name, code=code, match=match,
                             FIRMWARE_VERSION="1.4.0-rc.1").outputs

    equal((run("uno"), file.exists()), ({"version-field": "false"}, False))
    equal((run("c3"), file.read_text(encoding="utf-8")), ({"version-field": "true"}, "1.4.0-rc.1\n"))
    run("nano", code=2, match="has no environment nano")


# --- The finished build ---------------------------------------------------------------------------

def image(chip=5, version=b"1.4.0-rc.1", magic=0xABCD5432):
    """The start of an application image: header, segment header, application descriptor."""
    return struct.pack("<BBBBIBBBBH18xIIQ32s32s", 0xE9, 3, 2, 0x20, 0x40380000, 0, 0, 0, 0, chip, magic, 0, 0,
                       version, b"demo")


def esp32_build(place, app=None):
    text = (FIXTURES / "platformio/meta-esp32c3.json").read_text(encoding="utf-8")
    text = text.replace("/work", place.workspace.as_posix()).replace("/pio", (place.root / "pio").as_posix())
    place.write(".pio/build/esp32c3/firmware.bin", image() if app is None else app)
    return place.write("firmware-build/metadata.json", text)


@case("build: files, compiler and chip of an ESP32")
def build_esp32(place):
    metadata = esp32_build(place)
    folder = place.workspace / ".pio/build/esp32c3"
    got = place.run("platformio-build", "--metadata", metadata).outputs
    equal({name: Path(got[name]) for name in ("elf", "image")},
          {"elf": folder / "firmware.elf", "image": folder / "firmware.bin"})
    equal((got["chip"], got["flash-layout"]), ("esp32c3", "true"))
    assert got["compiler"].endswith("/riscv32-esp-elf-gcc") and got["symbol-reader"].endswith("/riscv32-esp-elf-nm"), got
    lines = place.run("platformio-flash-args", "--metadata", metadata).out.splitlines()
    equal(lines[::2], ["0x10000", "0x0", "0x8000", "0xe000"])
    equal([Path(line).name for line in lines[1::2]], ["firmware.bin", "bootloader.bin", "partitions.bin", "boot_app0.bin"])


@case("build: an AVR has no flash layout and no chip name")
def build_avr(place):
    text = (FIXTURES / "platformio/meta-uno.json").read_text(encoding="utf-8")
    metadata = place.write("meta.json", text.replace("/work", place.workspace.as_posix()))
    place.write(".pio/build/uno/firmware.hex")
    result = place.run("platformio-build", "--metadata", metadata)
    equal([result.outputs[name] for name in ("image", "chip", "flash-layout")], ["", "", "false"])
    assert "No factory image" in result.out and result.outputs["symbol-reader"].endswith("/avr-nm"), result.outputs
    equal(place.run("platformio-flash-args", "--metadata", metadata).out, "")


@case("build: an image without a known chip")
def build_unknown_chip(place):
    place.run("platformio-build", "--metadata", esp32_build(place, image(chip=77)), code=1, match="the number 77")
    place.run("platformio-build", "--metadata", esp32_build(place, b"\x00" * 100), code=1, match="is not an application image")


@case("protection: an espidf build that the device would refuse stops a release")
def protection(place):
    folder = place.workspace / ".pio/build/c3"

    def run(config, release="true", code=0, match=""):
        # The project can give this file another name, so the command has to look it up
        config_file = place.write("config/sdkconfig.mine", config)
        place.write(".pio/build/c3/project_description.json", json.dumps({"config_file": str(config_file)}))
        return place.run("platformio-protection", "--elf", folder / "firmware.elf", "--release", release, code=code,
                         match=match)

    plain = 'CONFIG_IDF_TARGET="esp32c3"\n# CONFIG_SECURE_BOOT is not set\nCONFIG_SECURE_BOOT_V2_RSA_SUPPORTED=y\n'
    equal(run(plain).err, "")
    for option, text in (("CONFIG_SECURE_SIGNED_APPS", "signed apps"), ("CONFIG_SECURE_BOOT", "Secure Boot"),
                         ("CONFIG_SECURE_FLASH_ENC_ENABLED", "flash encryption")):
        run(f"{plain}{option}=y\n", code=1, match=f"turns on {text} ({option}), but this template does not sign")
        got = run(f"{plain}{option}=y\n", "false")
        assert "::warning " in got.err and "esp32-build.yml" in got.err, got.err
    (folder / "project_description.json").unlink()
    place.run("platformio-protection", "--elf", folder / "firmware.elf", "--release", "true", code=1,
              match="project_description.json")


@case("size: the lines of a build log, and a log without them")
def size(place):
    out = place.root / "size.json"

    def run(log, **options):
        out.unlink(missing_ok=True)
        result = place.run("size-platformio", "--log", log, "--out", out, **options)
        return result, json.loads(out.read_text(encoding="utf-8"))["regions"] if out.exists() else None

    equal(run(FIXTURES / "platformio/run-esp32c3.txt")[1],
          [{"name": "Flash", "used": 276891, "total": 1310720}, {"name": "RAM", "used": 14104, "total": 327680}])
    equal(run(FIXTURES / "platformio/run-uno.txt", INPUT_SIZE_BUDGET="Flash=90%")[1][0]["used"], 1754)
    silent = place.write("build.log", "Linking\nRAM is large\n")
    result, regions = run(silent, INPUT_SIZE_BUDGET="# nothing\n")
    equal(regions, [])
    assert "::warning " in result.err and "reports no sizes" in result.err, result.err
    equal(run(silent, INPUT_SIZE_BUDGET="Flash=90%", code=1, match="size-budget cannot be checked")[1], None)


for _, _function in CASES:   # for pytest
    globals()["test_" + _function.__name__] = lambda function=_function: core.run_case(function)

if __name__ == "__main__":
    core.CASES[:] = CASES
    sys.exit(core.main())
