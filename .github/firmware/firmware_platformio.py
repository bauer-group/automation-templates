"""Commands for PlatformIO: the environments of platformio.ini, and what a build reports about itself.

The names of files, the offsets in flash and the compiler are different on each platform. They are read from
PlatformIO and from the finished image, never guessed.
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Tuple

import firmware
import firmware_esp

# Chip number in the header of an application image -> name for esptool (IMAGE_CHIP_ID in esptool 5.7.0)
CHIPS = {0: "esp32", 2: "esp32s2", 5: "esp32c3", 9: "esp32s3", 12: "esp32c2", 13: "esp32c6", 16: "esp32h2",
         18: "esp32p4", 20: "esp32c61", 23: "esp32c5", 25: "esp32h21", 28: "esp32h4", 31: "esp32e22", 32: "esp32s31"}


# --- platformio.ini -------------------------------------------------------------------------

def pio(project: Path, *args: str) -> str:
    """Output of a pio command in the project. PlatformIO resolves the inheritance in platformio.ini itself."""
    try:
        done = subprocess.run(["pio", *args], cwd=project, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise firmware.Failure(f"pio {' '.join(args)} failed: {exc}.", "PlatformIO") from exc
    text = done.stdout.decode("utf-8", errors="replace").strip()
    if done.returncode:
        raise firmware.Failure(f"pio {' '.join(args)} failed:\n{text[-2000:]}", "PlatformIO")
    return text


def read_project(project: Path) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    """(environment -> its options, default_envs)"""
    if not (project / "platformio.ini").is_file():
        raise firmware.Failure(f"No platformio.ini in {project.name}/. Set project-path to its directory.", "PlatformIO")
    # Messages of PlatformIO can come first; the answer is the last line
    answer = pio(project, "project", "config", "--json-output").rpartition("\n")[2]
    try:
        sections = {name: dict(options) for name, options in json.loads(answer)}
    except (ValueError, TypeError) as exc:
        raise firmware.Failure(f"The answer of pio project config is not readable: {answer[:500]}", "PlatformIO") from exc
    environments = {name.removeprefix("env:"): options for name, options in sections.items() if name.startswith("env:")}
    return environments, sections.get("platformio", {}).get("default_envs") or []


def is_native(options: Dict[str, Any]) -> bool:
    """platform = native: the program runs on the PC."""
    return re.fullmatch(r"(platformio/)?native(@.*)?", options.get("platform") or "") is not None


def is_fixed(platform: str) -> bool:
    """Whether the platform is the same one in every build: an exact version, or an address that does not move."""
    if platform.endswith(".git"):
        return False                   # a repository without #tag: its default branch
    return "://" in platform or re.search(r"@\s*\d+\.\d+\.\d+\S*$", platform) is not None


def uses_espidf(options: Dict[str, Any]) -> bool:
    return "espidf" in (options.get("framework") or [])


def print_environments(args: argparse.Namespace) -> None:
    del args
    root = firmware.workspace()
    project = firmware.resolve_path(firmware.text_input("project-path") or ".", root, root, "project-path")
    known, default = read_project(project)
    pio(project, "project", "config", "--lint")

    chosen = firmware.json_list(firmware.text_input("environments") or "[]", "environments")
    tests = firmware.json_list(firmware.text_input("host-tests") or "[]", "host-tests")
    for name, names in (("environments", chosen), ("host-tests", tests)):
        for environment in names:
            if environment not in known:
                raise firmware.Failure(f'{name} contains "{environment}", but platformio.ini has no such environment. '
                                       f"It has: {', '.join(known)}.", "Input")
    for environment in chosen:
        if is_native(known[environment]):
            raise firmware.Failure(f'"{environment}" has platform = native, so it gives no firmware. '
                                   "Move it from environments to host-tests.", "Input")
    if not chosen:
        chosen = [environment for environment in default or known if not is_native(known[environment])]
        if not chosen:
            raise firmware.Failure("Nothing to build: every environment has platform = native. This template needs one "
                                   "for a board; the native ones belong into host-tests.", "Input")

    version, _ = firmware.resolve_version("platformio")
    for environment in chosen:
        options = known[environment]
        if uses_espidf(options) and len(version) > 31:
            raise firmware.Failure(f"env:{environment} uses ESP-IDF, which stores at most 31 characters of the version. "
                                   f"{version} has {len(version)}.", "Version")
        platform = options.get("platform") or ""
        if not is_fixed(platform):
            firmware.warning(f"env:{environment} has platform = {platform} without an exact version, so the same commit "
                             "can give another firmware later. Write platform = <name>@<version>.", "PlatformIO")
    print(firmware.compact(chosen))


def hand_over_version(args: argparse.Namespace) -> None:
    """ESP-IDF reads its project version from version.txt; PlatformIO has no other way to set it."""
    project = firmware.project_dir()
    known, _ = read_project(project)
    if args.environment not in known:
        raise firmware.WrongCall(f"platformio.ini has no environment {args.environment}")
    has_field = uses_espidf(known[args.environment])
    if has_field:
        (project / "version.txt").write_text(firmware.env("FIRMWARE_VERSION") + "\n", encoding="utf-8", newline="\n")
    firmware.write_output("version-field", "true" if has_field else "false")


# --- The finished build ------------------------------------------------------------------------

def chip_of(image: Path) -> str:
    """The chip an application image of an ESP32 was built for."""
    data = firmware.read_bytes(image, "Application image")
    if len(data) < 24 or data[0] != 0xE9:
        raise firmware.Failure(f"{image} is not an application image of an ESP32.", "PlatformIO")
    number = struct.unpack_from("<H", data, 12)[0]
    if number not in CHIPS:
        raise firmware.Failure(f"{image} is for a chip with the number {number}, which this template does not know. "
                               f"It knows {', '.join(CHIPS.values())}.", "PlatformIO")
    return CHIPS[number]


def describe_build(args: argparse.Namespace) -> None:
    items = {item.role: item.path for item in firmware.platformio_items(args.metadata) if item.role != "flash-part"}
    environment = next(iter(firmware.read_json(args.metadata).values()))
    has_layout = bool((environment.get("extra") or {}).get("flash_images"))
    if not has_layout:
        print("No factory image: the platform reports no flash layout.")
    compiler = environment["cc_path"]
    for name, value in (("elf", items["elf"]), ("image", items.get("app", "")), ("compiler", compiler),
                        ("symbol-reader", re.sub(r"g?cc(\.exe)?$", r"nm\1", compiler)),
                        ("flash-layout", "true" if has_layout else "false"),
                        ("chip", chip_of(items["app"]) if has_layout else "")):
        firmware.write_output(name, str(value))


def print_flash_arguments(args: argparse.Namespace) -> None:
    """Offset and file of everything that is flashed, one value per line, for esptool merge-bin."""
    for item in firmware.platformio_items(args.metadata):
        if item.offset is not None:
            print(item.offset)
            print(item.path)


# Option of ESP-IDF -> what it makes the device refuse: an app that this template built
PROTECTIONS = {"CONFIG_SECURE_SIGNED_APPS": "signed apps", "CONFIG_SECURE_BOOT": "Secure Boot",
               "CONFIG_SECURE_FLASH_ENC_ENABLED": "flash encryption"}


def check_protection(args: argparse.Namespace) -> None:
    """The template neither signs nor encrypts, so a device that asks for it would refuse the firmware."""
    # The project can choose the name of its sdkconfig; ESP-IDF writes down which one it used
    config = firmware.read_config(Path(firmware_esp.read_build(args.elf.parent, "project_description.json")["config_file"]))
    active = [f"{text} ({option})" for option, text in PROTECTIONS.items() if config.get(option) == "y"]
    if active:
        message = (f"The configuration turns on {', '.join(active)}, but this template does not sign or encrypt. Use "
                   "esp32-build.yml for signed apps. No template supports Secure Boot or flash encryption yet.")
        if args.release == "true":
            raise firmware.Failure(message, "Signing")
        firmware.warning(f"{message} A release build stops here.", "Signing")


USAGE = re.compile(r"^(RAM|Flash):.*\(used (\d+) bytes from (\d+) bytes\)", re.M)


def size_platformio(args: argparse.Namespace) -> None:
    regions = {name: {"name": name, "used": int(used), "total": int(total)}
               for name, used, total in USAGE.findall(firmware.read_text(args.log, "Build log"))}
    if not regions:
        message = 'The build log has no line "Flash: … (used … bytes from … bytes)": the platform reports no sizes.'
        if firmware.parse_budget(firmware.text_input("size-budget")):
            raise firmware.Failure(f"{message} size-budget cannot be checked, remove it.", "Size budget")
        firmware.warning(message, "Size")
    firmware.save_regions(args.out, sorted(regions.values(), key=lambda region: region["name"]))


def register(commands: Any) -> None:
    firmware.add_command(commands, "platformio-environments", print_environments,
                         "check platformio.ini and print the environments to build")
    command = firmware.add_command(commands, "platformio-version", hand_over_version,
                                   "write version.txt for an environment with ESP-IDF")
    command.add_argument("--environment", required=True, metavar="NAME")
    for name, run, text in (("platformio-build", describe_build, "set the files and the chip of a build as outputs"),
                            ("platformio-flash-args", print_flash_arguments, "print the arguments of esptool merge-bin")):
        command = firmware.add_command(commands, name, run, text)
        command.add_argument("--metadata", required=True, type=Path, metavar="FILE")
    command = firmware.add_command(commands, "platformio-protection", check_protection,
                                   "refuse signed apps, Secure Boot and flash encryption of ESP-IDF")
    command.add_argument("--elf", required=True, type=Path, metavar="FILE", help="in the build directory of ESP-IDF")
    command.add_argument("--release", required=True, choices=("true", "false"))
    command = firmware.add_command(commands, "size-platformio", size_platformio, "read the memory use from a build log")
    command.add_argument("--log", required=True, type=Path)
    command.add_argument("--out", required=True, type=Path)
