"""Tests for .github/firmware/firmware_stm32.py.

The programs come from the real compiler (firmware-fixtures/arm/). CMake is replaced: only
its answer is needed.

Run:  python3 -I -X utf8 tools/tests/test_firmware_stm32.py   (no pytest required)
      pytest tools/tests/                                     (also works)
"""
from __future__ import annotations

import shutil
import struct
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_firmware import FIXTURES, equal, run_case  # noqa: E402

import firmware_stm32  # noqa: E402

CASES = []


def case(description):
    """Register a test. It gets a Place, which is deleted afterwards."""
    def add(function):
        CASES.append((description, function))
        return function
    return add


ELF = FIXTURES / "arm" / "version-used.elf"
MAP = FIXTURES / "arm" / "version-used.map"

# cmake --list-presets=configure, 3.31. Hidden presets are not in it
PRESETS = """\
Available configure presets:

  "Debug"
  "Release"
  "host-tests" - Unit tests on the PC, without the microcontroller
"""


def check(place, answer=PRESETS, returncode=0, **options):
    values = {"INPUT_TOOLCHAIN_VERSION": "16.2.rel1", "INPUT_PRESETS": '["Release"]', "INPUT_PROJECT_PATH": "firmware"}
    done = SimpleNamespace(returncode=returncode, stdout=answer, stderr="CMake Error: broken\n  file\n")
    code, match = options.pop("code", 0), options.pop("match", "")
    with mock.patch.object(firmware_stm32.subprocess, "run", return_value=done):
        return place.run("stm32-check", code=code, match=match, **{**values, **options})


@case("stm32-check: known toolchain and presets")
def check_fine(place):
    place.write("firmware/CMakePresets.json", "{}")
    got = check(place, INPUT_PRESETS='["Debug", "Release"]', INPUT_HOST_TESTS="host-tests")
    assert "Presets: Debug, Release, host-tests" in got.out, got.out


@case("stm32-check: a preset that does not exist")
def check_presets(place):
    place.write("firmware/demo.ioc")
    check(place, code=1, match="No CMakePresets.json in firmware/. In CubeMX choose Project Manager")
    place.write("firmware/CMakePresets.json", "{}")
    check(place, INPUT_PRESETS='["release"]', code=1,
          match='presets: the preset "release" does not exist. Available: Debug, Release, host-tests.')
    check(place, INPUT_HOST_TESTS="tests", code=1, match='host-tests: the preset "tests" does not exist')
    check(place, answer="", code=1, match="Available: none")
    check(place, returncode=1, code=1, match="CMake cannot read the presets: CMake Error: broken file")
    with mock.patch.object(firmware_stm32.subprocess, "run", side_effect=FileNotFoundError("cmake")):
        place.run("stm32-check", INPUT_TOOLCHAIN_VERSION="16.2.rel1", INPUT_PRESETS='["a"]', INPUT_PROJECT_PATH="firmware",
                  code=1, match="cmake --list-presets failed")


@case("stm32-check: a toolchain that is not in tools.json needs a checksum")
def check_toolchains(place):
    place.write("firmware/CMakePresets.json", "{}")
    check(place, INPUT_TOOLCHAIN_VERSION="16.2.Rel1", code=1, match="is not a version of the Arm GNU Toolchain like 16.2.rel1")
    check(place, INPUT_TOOLCHAIN_VERSION="99.1.rel1", code=1,
          match="99.1.rel1 is not in tools.json. Set toolchain-sha256 from the .sha256asc file of Arm: https://")
    check(place, INPUT_TOOLCHAIN_VERSION="99.1.rel1", INPUT_TOOLCHAIN_SHA256="a" * 64)
    check(place, INPUT_TOOLCHAIN_VERSION="99.1.rel1", INPUT_TOOLCHAIN_SHA256="abc", code=1, match="not a SHA-256 value")
    check(place, INPUT_TOOLCHAIN_SHA256="a" * 64, code=1, match="is not the one in tools.json")


def build(place, *elf_names, maps=("demo.map",)):
    """A build folder with copies of the real program."""
    folder = place.workspace / "firmware-build"
    shutil.rmtree(folder, ignore_errors=True)
    for name in elf_names:
        place.write(name, ELF.read_bytes(), folder)
    for name in maps:
        place.write(name, MAP.read_bytes(), folder)
    place.write("CMakeFiles/3.31/CompilerIdC/a.out", ELF.read_bytes(), folder)
    place.write("_deps/unity-build/test.elf", ELF.read_bytes(), folder)
    place.write("notes.elf", "not a program", folder)
    place.write("short", b"\x7fELF", folder)
    return folder


def image(place, folder, **options):
    return place.run("stm32-image", "--build", folder, "--out", folder / "image", **options)


@case("stm32-image: finds the program and its map file")
def image_found(place):
    for elf, linker_map in (("demo.elf", "demo.map"), ("demo", "demo.map"), ("demo.elf", "demo.elf.map"),
                            ("demo.elf", "output.map"), ("app/demo.elf", "demo.map"), ("app/demo.elf", "app/demo.map")):
        folder = build(place, elf, maps=(linker_map,))
        got = image(place, folder)
        equal(got.out, "0x8000000\n")   # only the address: the step reads it with $(...)
        assert linker_map in got.err.replace("\\", "/"), got.err
        equal((folder / "image/app.elf").read_bytes(), ELF.read_bytes())
        equal((folder / "image/app.map").read_bytes(), MAP.read_bytes())
        image(place, folder)   # its own copy is not a second program


@case("stm32-image: none or several programs, or one for another processor")
def image_programs(place):
    image(place, build(place), code=1, match="The build made no ELF file")
    image(place, build(place, "cm4.elf", "sub/cm7.elf"), code=1,
          match="Found 2 ELF files: cm4.elf, sub/cm7.elf. This template builds one image per preset. Use one preset per core.")
    folder = build(place)
    data = bytearray(ELF.read_bytes())
    struct.pack_into("<H", data, 18, 62)   # EM_X86_64
    place.write("demo.elf", bytes(data), folder)
    image(place, folder, code=1, match="demo.elf is not a program for an Arm processor")
    folder = build(place, "demo.elf")
    place.write("plugin.so.1", ELF.read_bytes(), folder)
    image(place, folder)


@case("stm32-image: no map file, or no clear one")
def image_maps(place):
    image(place, build(place, "demo.elf", maps=()), code=1,
          match="No linker map. Add target_link_options(demo PRIVATE -Wl,-Map=demo.map).")
    image(place, build(place, "demo.elf", maps=("a.map", "b.map")), code=1, match="none is called demo.map")


@case("stm32-image: a section with content outside of the flash")
def image_address(place):
    folder = build(place)
    data = bytearray(ELF.read_bytes())
    offset, size, count = struct.unpack_from("<I", data, 28)[0], *struct.unpack_from("<HH", data, 42)
    moved = 0
    for index in range(count):   # the load address of .data becomes its address in RAM
        at = offset + index * size
        kind, _, virtual, physical, stored = struct.unpack_from("<IIIII", data, at)
        if kind == 1 and stored and virtual != physical:
            struct.pack_into("<I", data, at + 12, virtual)
            moved += 1
    assert moved, "the fixture has no initialised data"
    place.write("demo.elf", bytes(data), folder)
    image(place, folder, code=1, match="reaches from 0x08000000 to 0x200000")


def main() -> int:
    failed = 0
    print("Testing firmware_stm32.py\n")
    for description, function in CASES:
        try:
            run_case(function)
        except Exception as exc:
            print(f"FAIL {description}\n       {type(exc).__name__}: {exc}")
            failed += 1
        else:
            print(f"ok   {description}")
    print(f"\n{len(CASES) - failed} passed, {failed} failed")
    return 1 if failed else 0


# pytest discovers these too
for _, _function in CASES:
    globals()["test_" + _function.__name__] = lambda function=_function: run_case(function)

if __name__ == "__main__":
    sys.exit(main())
