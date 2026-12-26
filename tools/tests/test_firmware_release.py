"""Tests for .github/firmware/firmware_release.py: the checks and the assets of firmware-release.yml.

The packages are made by firmware.py itself, so a change of its format is noticed here.
What happens with the release on GitHub is in .github/workflows/tests/firmware-release.test.sh.

Run:  python3 -I -X utf8 tools/tests/test_firmware_release.py   (no pytest required)
      pytest tools/tests/                                       (also works)
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_firmware as core  # noqa: E402
from test_firmware import COMMIT, HEAD_COMMIT, equal, package_stm32  # noqa: E402

CASES = []


def case(description):
    def add(function):
        CASES.append((description, function))
        return function
    return add


def stm32(place, project="gateway", **options):
    """An artifact as download-artifact leaves it."""
    folder = f"firmware-in/firmware-{project}@Release"
    package_stm32(place, out=folder, FIRMWARE_PROJECT=project, **options)
    return place.workspace / folder


def signed_esp32(place, project="sensor"):
    core.package_esp32(place, FIRMWARE_PROJECT=project)
    signed = place.write("signed.bin", b"signed app", place.root)
    factory = place.write("factory.bin", b"factory image", place.root)
    folder = place.workspace / f"firmware-in/firmware-{project}@esp32c3-release"
    folder.parent.mkdir(exist_ok=True)
    place.run("resign", "--dir", place.workspace / "firmware-out", "--out", folder,
              "--file", f"app={signed}", "--file", f"factory={factory}@0x0")
    return folder


def release(place, code=0, match="", tag="v1.4.0", version="", commit=COMMIT, symbols="true", out="firmware-release", **env):
    return place.run("release", "--in", place.workspace / "firmware-in", "--out", place.workspace / out, f"--tag={tag}",
                     f"--version={version}", "--commit", commit, "--symbols", symbols, code=code, match=match, **env)


def refused(place, message, **options):
    """The check fails, and nothing is left that a later step could publish."""
    release(place, code=1, match=message, **options)
    assert not (place.workspace / "firmware-release").exists(), "assets of a refused release"


def content(path):
    with zipfile.ZipFile(path) as archive:
        return sorted(archive.namelist())


@case("release: assets of a signed and an unsigned project")
def assets(place):
    stm32(place)
    signed_esp32(place)
    result = release(place)
    out = place.workspace / "firmware-release"
    one, two = "gateway-1.4.0-Release", "sensor-1.4.0-esp32c3-release"
    expected = [f"{one}.bin", f"{one}.hex", f"{one}.zip", f"{one}-symbols.zip", f"{two}.bin", f"{two}-factory.bin",
                f"{two}-sbom.cdx.json", f"{two}.zip", f"{two}-symbols.zip", "SHA256SUMS"]
    equal(json.loads(result.outputs["assets"]), expected)
    equal({path.name for path in out.iterdir()}, set(expected))
    equal(core.firmware.check_checksums(out).keys(), set(expected) - {"SHA256SUMS"})
    equal((out / f"{two}.bin").read_bytes(), b"signed app")
    equal(content(out / f"{one}.zip"), ["firmware.json", f"{one}.bin", f"{one}.hex"])
    equal(content(out / f"{one}-symbols.zip"), [f"{one}.elf", f"{one}.map"])
    equal(content(out / f"{two}.zip"), ["firmware.json", *sorted(f"{two}{ending}" for ending in (
        "-bootloader.bin", "-factory.bin", "-ota-data.bin", "-partition-table.bin", ".bin"))])
    equal(content(out / f"{two}-symbols.zip"), [f"{two}.config", f"{two}.elf", f"{two}.map"])
    equal(result.outputs["prerelease"], "false")
    assert all(name in result.summary for name in expected[:-1]), result.summary


@case("release: the same firmware gives the same checksums")
def reproducible(place):
    stm32(place)
    release(place, out="one")
    with mock.patch("time.time", return_value=2_000_000_000):
        release(place, out="two")
    equal(*((place.workspace / out / "SHA256SUMS").read_text(encoding="utf-8") for out in ("one", "two")))


@case("release: no symbols on request, and a version with a suffix is a prerelease")
def symbols(place):
    stm32(place, FIRMWARE_VERSION="1.4.0-rc.1")
    result = release(place, tag="v1.4.0-rc.1", symbols="false")
    assert "symbols" not in result.outputs["assets"] and ".elf" not in result.outputs["assets"], result.outputs
    equal(result.outputs["prerelease"], "true")


@case("release: a single artifact has no folder of its own")
def single_artifact(place):
    # download-artifact unpacks it directly into the target when only one name matches
    package_stm32(place, out="firmware-in", FIRMWARE_PROJECT="gateway")
    release(place)
    (place.workspace / "firmware-in/firmware.json").unlink()
    release(place, out="again", code=1, match='The artifact matches "firmware-*@*", but has no firmware.json')


@case("release: no artifact, or one that no template made")
def foreign_artifact(place):
    refused(place, 'No artifact of this run matches "firmware-x@*"', INPUT_ARTIFACT_PATTERN="firmware-x@*")
    stm32(place)
    place.write("firmware-in/firmware-pico@w/app.uf2")
    refused(place, 'The artifact "firmware-pico@w" matches "firmware-*@*"')


@case("release: a changed, additional or missing file")
def damaged(place):
    folder = stm32(place)
    file = folder / "gateway-1.4.0-Release.bin"
    before = file.read_bytes()
    file.write_bytes(b"changed")
    refused(place, "does not have the checksum")
    file.unlink()
    refused(place, "is missing")
    file.write_bytes(before)
    place.write("extra.txt", "x", folder)
    refused(place, "extra.txt is not in SHA256SUMS")


@case("release: another version or commit than the release")
def other_build(place):
    stm32(place)
    refused(place, "has the version 1.4.0, the release 1.5.0", tag="v1.5.0")
    refused(place, "was built from the commit 0123456, this run is for fedcba9", commit=HEAD_COMMIT)
    refused(place, "set the input version", tag="gateway-v1.4.0")
    refused(place, 'The version "1.4" is not a version', version="1.4")
    refused(place, "is not the name of a tag", tag="--draft=false", version="1.4.0")
    release(place, tag="gateway-v1.4.0", version="v1.4.0")


@case("release: only firmware that a device may run")
def signing(place):
    core.package_esp32(place, FIRMWARE_PROJECT="sensor")
    folder = place.workspace / "firmware-in"
    folder.mkdir()
    (place.workspace / "firmware-out").rename(folder / "unsigned-firmware-sensor@esp32c3-release")
    refused(place, "sensor esp32c3-release waits for its signature")


@case("release: a development key is refused")
def development_key(place):
    stm32(place, signing="dev")
    refused(place, "accepts a key that is not secret")


@case("release: signed and unsigned builds of one project")
def mixed(place):
    stm32(place, project="sensor")
    signed_esp32(place)
    refused(place, "sensor has signed and unsigned builds: esp32c3-release is signed, Release is not")


@case("release: two builds with the same file name")
def same_name(place):
    for folder in ("a", "b"):
        package_stm32(place, out=f"firmware-in/{folder}")
    release(place, code=1, match="Two builds have a file with the name demo-stm32-1.4.0-Release.bin")


@case("release-state: what a rerun may do with the release it finds")
def state(place):
    def ask(draft, notes, code=0, match="", text=None):
        answer = json.dumps({"isDraft": draft, "body": notes}, ensure_ascii=False) if text is None else text
        with mock.patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(answer.encode()))):
            return place.run("release-state", "--tag", "v1.4.0", "--commit", COMMIT, code=code, match=match).out.strip()

    mark = "<!-- firmware-release {} -->\n## What's Changed 🚀"
    equal(ask(True, mark.format(COMMIT)), "own")
    equal(ask(True, "My notes"), "foreign")
    equal(ask(True, None), "foreign")
    equal((ask(False, mark.format(COMMIT)), ask(False, mark.format(HEAD_COMMIT)), ask(False, "")), ("published",) * 3)
    ask(True, mark.format(HEAD_COMMIT), code=1, match="The draft v1.4.0 belongs to commit fedcba9. Delete it and run")
    ask(True, "", code=2, match="is not the answer of gh release view", text="HTTP 502")


for _, _function in CASES:   # for pytest
    globals()["test_" + _function.__name__] = lambda function=_function: core.run_case(function)

if __name__ == "__main__":
    core.CASES[:] = CASES
    sys.exit(core.main())
