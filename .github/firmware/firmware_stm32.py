"""Commands of stm32-build.yml: what CMake and the linker leave open.

CubeMX decides the names of the presets and of the output files, so both are looked up
in the project instead of being an input.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any, List, NamedTuple, Optional

import firmware
from firmware import Failure, text_input

TOOLCHAIN = "arm-gnu-toolchain"
MAX_SPAN = 64 << 20   # larger than any flash the .bin could be written to
EM_ARM = 40


# --- stm32-check: the inputs only this template has ---------------------------------------

def check_toolchain(version: str, sha256: str) -> None:
    title = "Toolchain"
    if not re.fullmatch(r"\d+\.\d+\.rel\d+", version):
        raise Failure(f'toolchain-version "{version}" is not a version of the Arm GNU Toolchain like 16.2.rel1.', title)
    tool = firmware.read_json(firmware.HERE / "tools.json")[TOOLCHAIN]
    if version not in tool["versions"] and not sha256:
        address = tool["url"].replace("{version}", version)
        raise Failure(f"{version} is not in tools.json. Set toolchain-sha256 from the .sha256asc file of Arm: "
                      f"{address}.sha256asc. In tools.json: {', '.join(tool['versions'])}.", title)
    firmware.find_tool(TOOLCHAIN, version, sha256)   # refuses a checksum that is damaged or contradicts the table


def configure_presets(project: Path) -> List[str]:
    """The presets CMake offers here. CMake reads the files itself, because they can include others."""
    try:
        done = subprocess.run(["cmake", "--list-presets=configure"], cwd=project, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failure(f"cmake --list-presets failed: {exc}.", "CMake presets") from exc
    if done.returncode:
        raise Failure(f"CMake cannot read the presets: {' '.join(done.stderr.split())}", "CMake presets")
    return re.findall(r'^\s+"([^"]+)"', done.stdout, re.M)


def stm32_check(args: argparse.Namespace) -> None:
    del args
    check_toolchain(text_input("toolchain-version"), text_input("toolchain-sha256"))
    root = firmware.workspace()
    project = firmware.resolve_path(text_input("project-path") or ".", root, root, "project-path")
    if not (project / "CMakePresets.json").is_file():
        place = project.relative_to(root).as_posix()
        raise Failure(f"No CMakePresets.json in {'the repository' if place == '.' else place + '/'}. In CubeMX choose "
                      "Project Manager, Toolchain / IDE: CMake.", "CMake presets")
    present = configure_presets(project)
    wanted = [("presets", name) for name in firmware.json_list(text_input("presets"), "presets")]
    if text_input("host-tests"):
        wanted.append(("host-tests", text_input("host-tests")))
    for source, name in wanted:
        if name not in present:
            raise Failure(f'{source}: the preset "{name}" does not exist. Available: {", ".join(present) or "none"}.',
                          "CMake presets")
    print(f"Presets: {', '.join(name for _, name in wanted)}")


# --- stm32-image: the result of the build ---------------------------------------------------

class Program(NamedTuple):
    path: Path
    is_arm: bool


def read_program(path: Path) -> Optional[Program]:
    """An executable ELF file, or None for everything else, such as object files and libraries."""
    with open(path, "rb") as fh:
        head = fh.read(20)
    if len(head) < 20 or head[:4] != b"\x7fELF" or re.search(r"\.so(\.|$)", path.name):
        return None
    kind, machine = struct.unpack_from("<HH" if head[5] == 1 else ">HH", head, 16)
    # ET_EXEC, ET_DYN. A program for the PC is found on purpose, to name it in the message
    return Program(path, machine == EM_ARM) if kind in (2, 3) else None


def find_program(build: Path, out: Path) -> Path:
    programs = []
    for folder, folders, names in os.walk(build):
        # Downloaded projects, the test programs of CMake itself, and the copy of an earlier call
        folders[:] = [name for name in folders if name not in ("_deps", "CMakeFiles") and Path(folder, name) != out]
        programs += [found for name in names if (found := read_program(Path(folder, name)))]
    shown = ", ".join(sorted(program.path.relative_to(build).as_posix() for program in programs))
    if not programs:
        raise Failure("The build made no ELF file. The preset must build an executable, for example with "
                      "add_executable(<target> …) in the default target.", "Build")
    if len(programs) > 1:
        raise Failure(f"Found {len(programs)} ELF files: {shown}. This template builds one image per preset. "
                      "Use one preset per core.", "Build")
    if not programs[0].is_arm:
        raise Failure(f"{shown} is not a program for an Arm processor. Does the preset name the toolchain file "
                      "(toolchainFile)?", "Build")
    return programs[0].path


def find_map(elf: Path, build: Path) -> Path:
    # A relative -Map= counts from the folder in which the linker runs, which is the build folder with Ninja
    folders = list(dict.fromkeys((elf.parent, build)))
    for folder in folders:
        for name in (f"{elf.stem}.map", f"{elf.name}.map"):
            if (folder / name).is_file():
                return folder / name
    maps = [path for folder in folders for path in sorted(folder.glob("*.map"))]
    if len(maps) == 1:
        return maps[0]
    found = f"Several map files, and none is called {elf.stem}.map" if maps else "No linker map"
    raise Failure(f"{found}. Add target_link_options({elf.stem} PRIVATE -Wl,-Map={elf.stem}.map).", "Build")


def flash_address(elf: Path) -> int:
    """Where the content of the .bin file starts. A .bin holds no address, and every gap in it is filled."""
    parts = [(section.load_address, len(section.data)) for section in firmware.elf_sections(elf)
             if section.load_address is not None]
    if not parts:
        raise Failure(f"{elf.name} has no content for the flash.", "Build")
    start, end = min(address for address, _ in parts), max(address + size for address, size in parts)
    if end - start > MAX_SPAN:
        raise Failure(f"The image reaches from {start:#010x} to {end:#010x}, so the .bin file would have "
                      f"{(end - start) >> 20} MB. A section with content has a load address outside of the flash. In the "
                      'linker script, give it one with "AT > FLASH", or mark it (NOLOAD).', "Build")
    return start


def stm32_image(args: argparse.Namespace) -> None:
    elf = find_program(args.build, args.out)
    linker_map = find_map(elf, args.build)
    address = flash_address(elf)
    args.out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(elf, args.out / "app.elf")
    shutil.copyfile(linker_map, args.out / "app.map")
    print(f"ELF file {elf}, map file {linker_map}", file=sys.stderr)
    print(f"{address:#x}")


def register(commands: Any) -> None:
    firmware.add_command(commands, "stm32-check", stm32_check, "check the toolchain version and the CMake presets")
    command = firmware.add_command(commands, "stm32-image", stm32_image,
                                   "find the ELF and map file of a build and print the address for the .bin file")
    command.add_argument("--build", required=True, type=Path, metavar="DIR")
    command.add_argument("--out", required=True, type=Path, metavar="DIR", help="gets app.elf and app.map")
