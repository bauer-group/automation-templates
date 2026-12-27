#!/usr/bin/env python3
"""Shared tool of the firmware templates (esp32-, stm32-, platformio-, zephyr-build, firmware-release).

Naming, size checks, metadata and checksums have to be identical in all of them, so
they are here and not in the workflows. The core is in this file. The commands of one
vendor, and those of the release, are in firmware_<name>.py next to it and are loaded
from there.

Usage:  python3 -I firmware.py COMMAND [OPTIONS]        firmware.py --help lists the commands

Rules for every command:
  * exit code 0: fine. 1: a check failed. 2: the command was called in a wrong way
  * messages go to stderr as workflow commands, so that a printed value stays usable in $(...)
  * text goes to $GITHUB_STEP_SUMMARY and outputs to $GITHUB_OUTPUT; without them, to stdout
  * inputs of the workflow are read from INPUT_<NAME>, values of the job from FIRMWARE_<NAME>
  * a value of the project is escaped before it becomes Markdown or a workflow command

Python 3.10 or later, standard library only.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import fnmatch
import hashlib
import html
import importlib
import json
import os
import re
import secrets
import shlex
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ElementTree
from fractions import Fraction
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Callable, Dict, Iterable, Iterator, List, NamedTuple, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent

PLATFORMS = ("esp-idf", "stm32", "platformio", "zephyr")
# Folders the jobs create in the workspace. A repository must not contain them.
WORKING_DIRECTORIES = ("firmware-build", "firmware-out", "firmware-simulation", "firmware-reports",
                       "firmware-baseline", "firmware-cache", "firmware-in", "firmware-release")
MAX_BUILDS = 256   # GitHub's limit for one matrix

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
VERSION = re.compile(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?")
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")


# --- Results and messages -----------------------------------------------------------

class Failure(Exception):
    """A check failed: exit code 1. The message names the cause and the remedy."""

    def __init__(self, message: str, title: str = "Firmware") -> None:
        super().__init__(message)
        self.title = title


class WrongCall(Exception):
    """The command was called in a wrong way: exit code 2."""


def annotate(level: str, message: str, title: str = "Firmware", **where: object) -> None:
    """Print a workflow command. level: error, warning or notice; where: file, line, col."""
    def escape(value: object, prop: bool = True) -> str:
        text = str(value).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return text.replace(":", "%3A").replace(",", "%2C") if prop else text

    props = [f"{key}={escape(value)}" for key, value in where.items() if value is not None]
    print(f"::{level} {','.join(props + [f'title={escape(title)}'])}::{escape(message, False)}",
          file=sys.stderr, flush=True)


def warning(message: str, title: str = "Firmware") -> None:
    annotate("warning", message, title)


def md(text: object) -> str:
    """Text for one line or table cell of the summary, without any Markdown or HTML in it."""
    line = " ".join(str(text).split())
    return re.sub(r"([\\`*\[\]|~])", r"\\\1", html.escape(line, quote=False))


def code(text: object) -> str:
    """Text for the summary in a fixed-width font."""
    line = " ".join(str(text).split())
    return f"<code>{re.sub(r'([|`*_~[]|]|:|@|http)', lambda m: entities(m[0]), html.escape(line))}</code>"


def entities(text: str) -> str:
    return "".join(f"&#{ord(char)};" for char in text)


def table(head: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """A Markdown table. The cells are Markdown already: use md() or code() for them."""
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(line) + " |" for line in lines) + "\n"


def details(title: str, body: str) -> str:
    return f"<details><summary>{title}</summary>\n\n{body.rstrip()}\n\n</details>\n"


def write_summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text.rstrip("\n") + "\n\n")
    else:
        print(text)


def write_output(name: str, value: str) -> None:
    """Set a step output. Text of several lines is allowed."""
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        print(f"{name}={value}")
        return
    mark = f"firmware-{secrets.token_hex(8)}"   # unknown to whoever chose the value
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"{name}<<{mark}\n{value}\n{mark}\n")


def compact(value: object) -> str:
    """JSON on one line, for outputs."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


# --- Environment and files ----------------------------------------------------------

def env(name: str) -> str:
    """A variable that the workflow has to set."""
    value = os.environ.get(name, "")
    if not value:
        raise WrongCall(f"the environment variable {name} is not set")
    return value


def read_bytes(path: "os.PathLike[str] | str", what: str = "File") -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise Failure(f"{what} {path} cannot be read: {exc.strerror}.") from exc


def read_text(path: "os.PathLike[str] | str", what: str = "File") -> str:
    # Logs and map files can hold any bytes
    return read_bytes(path, what).decode("utf-8", errors="replace").replace("\r\n", "\n")


def read_json(path: "os.PathLike[str] | str", what: str = "File") -> Any:
    try:
        return json.loads(read_text(path, what))
    except ValueError as exc:
        raise Failure(f"{what} {path} is not valid JSON: {exc}.") from exc


def read_config(path: Path) -> Dict[str, str]:
    """The options of a generated sdkconfig or .config, without quotes. An option that is off is missing."""
    found = re.findall(r"^(CONFIG_\w+)=(.*)$", read_text(path, "Configuration"), re.M)
    return {name: value.strip().strip('"') for name, value in found}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def event() -> Dict[str, Any]:
    """The payload of the event that started the run."""
    path = os.environ.get("GITHUB_EVENT_PATH")
    return read_json(path, "Event file") if path and os.path.exists(path) else {}


def workspace() -> Path:
    return Path(os.environ.get("GITHUB_WORKSPACE") or ".").resolve()


def project_dir() -> Path:
    """The firmware project, as an absolute path."""
    return Path(os.environ.get("FIRMWARE_PROJECT_DIR") or ".").resolve()


def repository_of(directory: Path) -> Path:
    """The checkout that contains directory. Zephyr has it in a folder of the workspace."""
    for parent in (directory, *directory.parents):
        if (parent / ".git").exists():
            return parent
    return workspace()


def git(directory: Path, *args: str) -> str:
    # In a job container the files belong to another user; only -c switches the check off
    # without changing the configuration of the machine.
    command = ["git", "-c", "safe.directory=*", "-C", str(directory), *args]
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Failure(f"git {' '.join(args)} failed: {exc}.") from exc
    if done.returncode:
        raise Failure(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


# --- ELF files, linker maps, partition tables -------------------------------------------

class Section(NamedTuple):
    address: int
    size: int
    load_address: Optional[int]   # None: takes no space in the image (NOBITS, for example .bss)
    data: bytes


def elf_sections(path: "os.PathLike[str] | str") -> List[Section]:
    """The sections of a 32-bit ELF file that exist on the device (flag ALLOC)."""
    data = read_bytes(path, "ELF file")
    if data[:4] != b"\x7fELF":
        raise Failure(f"{path} is not an ELF file.")
    if data[4:5] != b"\x01":
        raise Failure(f"{path} is not a 32-bit ELF file. The firmware templates know only 32-bit targets.")
    order = "<" if data[5:6] == b"\x01" else ">"
    sections = []
    try:
        program_offset, section_offset = struct.unpack_from(order + "II", data, 28)
        program_size, programs, section_size, count = struct.unpack_from(order + "HHHH", data, 42)
        segments = [struct.unpack_from(order + "IIIIII", data, program_offset + i * program_size)
                    for i in range(programs)]
        for i in range(count):
            _, kind, flags, address, offset, size = struct.unpack_from(
                order + "IIIIII", data, section_offset + i * section_size)
            if not flags & 2 or not size:   # SHF_ALLOC
                continue
            if kind == 8:                   # SHT_NOBITS
                sections.append(Section(address, size, None, b""))
                continue
            load = address
            for segment, start, _, physical, file_size, _ in segments:
                if segment == 1 and start <= offset < start + max(file_size, 1):   # PT_LOAD
                    load = physical + offset - start
            sections.append(Section(address, size, load, data[offset:offset + size]))
    except struct.error as exc:
        raise Failure(f"{path} is a damaged ELF file: {exc}.") from exc
    return sections


# Regions that are not memory of the device: GNU ld's catch-all, and helpers of Zephyr's linker scripts
PSEUDO_REGIONS = {"*default*", "IDT_LIST", "SRAM0"}


def map_regions(path: "os.PathLike[str] | str") -> List[Tuple[str, int, int]]:
    """(name, start, length) of the memory regions in a map file of GNU ld."""
    found = re.search(r"^Memory Configuration$(.*?)^Linker script and memory map$",
                      read_text(path, "Map file"), re.M | re.S)
    regions = [(m[1], int(m[2], 16), int(m[3], 16)) for m in
               re.finditer(r"^(\S+)\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)", found[1] if found else "", re.M)]
    regions = [region for region in regions if region[0] not in PSEUDO_REGIONS and region[2]]
    if not regions:
        raise Failure(f"{path} names no memory region. It has to be a map file of the GNU linker (-Wl,-Map=…) "
                      "for a linker script with MEMORY.")
    return regions


def smallest_app_partition(table_data: bytes) -> int:
    """Size of the smallest partition that can hold the application, from a binary ESP32 partition table."""
    sizes = []
    for offset in range(0, len(table_data) - 31, 32):
        magic, kind, subtype, _, size = struct.unpack_from("<HBBII", table_data, offset)
        if magic != 0x50AA:
            break
        if kind == 0 and (subtype == 0 or 0x10 <= subtype < 0x20):   # factory, ota_0 to ota_15
            sizes.append(size)
    if not sizes:
        raise Failure("The partition table has no application partition.")
    return min(sizes)


# --- Public keys --------------------------------------------------------------------------

# Fixed first bytes and total length of a public key in DER form. RSA: public exponent 65537,
# which is what espsecure, imgtool and openssl create.
KEY_TYPES = {
    "rsa-3072": ("308201a2300d06092a864886f70d01010105000382018f003082018a0282018100", 422),
    "ecdsa-p256": ("3059301306072a8648ce3d020106082a8648ce3d03010703420004", 91),
    "ecdsa-p384": ("3076301006072a8648ce3d020106052b8104002203620004", 120),
}
PEM_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 ]+)-----(.*?)-----END \1-----", re.S)


def parse_public_key(text: str, accepted: Sequence[str] = tuple(KEY_TYPES)) -> Tuple[str, bytes]:
    """(type, DER data) of the one public key in a PEM text. accepted: the types that the template can use."""
    title = "Signing key"
    if "PRIVATE KEY" in text:
        raise Failure("signing-public-key contains a private key. Replace this key now, everybody who can read the "
                      "repository or the log has it. Commit only the output of: openssl pkey -in key.pem -pubout", title)
    blocks = PEM_BLOCK.findall(text)
    if [kind for kind, _ in blocks] != ["PUBLIC KEY"]:
        raise Failure(f"signing-public-key must contain exactly one PEM block BEGIN PUBLIC KEY, found "
                      f"{', '.join(kind for kind, _ in blocks) or 'none'}. Create it with: "
                      "openssl pkey -in key.pem -pubout -out key.pub.pem", title)
    try:
        data = base64.b64decode("".join(blocks[0][1].split()), validate=True)
    except binascii.Error as exc:
        raise Failure(f"signing-public-key is damaged: {exc}.", title) from exc
    kind = next((name for name, (start, length) in KEY_TYPES.items()
                 if len(data) == length and data.hex().startswith(start)), "of another type")
    if kind not in accepted:
        raise Failure(f"signing-public-key is {kind}. This template supports only {', '.join(accepted)}.", title)
    return kind, data


def key_pem(data: bytes) -> str:
    text = base64.b64encode(data).decode()
    lines = [text[i:i + 64] for i in range(0, len(text), 64)]
    return "\n".join(["-----BEGIN PUBLIC KEY-----", *lines, "-----END PUBLIC KEY-----"])


# --- plan -------------------------------------------------------------------------------------

SIGNING_EVENTS = ("push", "workflow_dispatch", "schedule", "release", "repository_dispatch")
NO_RELEASE_EVENTS = ("pull_request", "merge_group")
# A pull request run checks out a merge commit; the commit to report is the one the author pushed.
PULL_REQUEST_EVENTS = ("pull_request", "pull_request_review", "pull_request_review_comment")

EMULATORS = {
    "qemu": ("esp32", "esp32c3", "esp32s3"),
    # esp-emu itself knows the first ESP32 as well, but pytest-embedded-espemu 2.12.0 refuses it
    "esp-emu": ("esp32c3", "esp32c5", "esp32c6", "esp32h2", "esp32p4", "esp32s3", "esp32s31"),
}

# Inputs with a path, per platform. All are relative to project-path.
PATH_INPUTS: Dict[str, Tuple[str, ...]] = {
    "esp-idf": ("host-tests", "simulation-tests"),
    "stm32": ("simulation-tests",),
    "platformio": (),
    "zephyr": ("west-manifest", "application-path", "host-tests", "simulation-tests"),
}


# Key types per platform, where the template does not support all of them
PLATFORM_KEYS = {"zephyr": ("ecdsa-p256",)}

# These names become a part of a file name: sdkconfig.<name>, <name>.conf
CONFIG_PATTERNS = {"esp-idf": r"[A-Za-z0-9][A-Za-z0-9._-]*", "zephyr": r"[A-Za-z0-9][A-Za-z0-9._-]*"}


def text_input(name: str) -> str:
    """An input of the workflow. Not set counts as empty: not every template has every input."""
    return os.environ.get(f"INPUT_{name.upper().replace('-', '_')}", "").strip()


def json_list(value: str, name: str) -> List[str]:
    try:
        items = json.loads(value)
    except ValueError:
        items = None
    if not isinstance(items, list) or not all(isinstance(item, str) and item for item in items):
        raise Failure(f"{name} must be a JSON list of names, for example '[\"a\", \"b\"]'. Got: {value}", "Input")
    return items


def resolve_version(platform: str) -> Tuple[str, bool]:
    """(version, whether somebody asked for it): the input, else the tag, else a development version."""
    given = text_input("version")
    tag = os.environ.get("GITHUB_REF_NAME", "") if os.environ.get("GITHUB_REF_TYPE") == "tag" else ""
    version = (given or tag).removeprefix("v")
    if not version:
        return f"0.0.0-dev.g{resolve_commit()[:7]}", False
    source = f'The input version "{given}"' if given else f'The tag "{tag}"'
    if not VERSION.fullmatch(version):
        raise Failure(f"{source} is not a version like 1.4.0 or 1.4.0-rc.1. "
                      "Build metadata with + is not possible, because Zephyr cannot store it.", "Version")
    if platform == "esp-idf" and len(version) > 31:
        raise Failure(f"ESP-IDF stores at most 31 characters of the version, {version} has {len(version)}.", "Version")
    if platform == "zephyr":
        numbers, _, suffix = version.partition("-")
        if any(int(number) > 255 for number in numbers.split(".")):
            raise Failure(f"Zephyr stores each number of the version in one byte (0 to 255), {version} does not fit.",
                          "Version")
        if suffix != suffix.lower():
            raise Failure(f"Zephyr allows only lower case letters in the suffix of a version: "
                          f"use {numbers}-{suffix.lower()}.", "Version")
    return version, True


def resolve_commit() -> str:
    if os.environ.get("GITHUB_EVENT_NAME") in PULL_REQUEST_EVENTS:
        head = ((event().get("pull_request") or {}).get("head") or {}).get("sha")
        if head:
            return head
    return env("GITHUB_SHA")


def resolve_path(value: str, base: Path, root: Path, name: str) -> Path:
    """The file or folder an input names. It must exist and stay inside the repository."""
    if PurePosixPath(value).is_absolute() or PureWindowsPath(value).drive or "\\" in value:
        raise Failure(f'{name} "{value}" must be a relative path with "/".', "Path")
    path = (base / value).resolve()
    if path != root and root not in path.parents:
        raise Failure(f'{name} "{value}" leaves the repository.', "Path")
    if not path.exists():
        place = base.relative_to(root).as_posix()
        where = "in the repository" if place == "." else f"in {place}"
        rule = "" if name == "project-path" else " Every path is relative to project-path."
        raise Failure(f'{name} "{value}" does not exist {where}.{rule}', "Path")
    return path


def resolve_project(project: Path, root: Path) -> str:
    given = text_input("project-name")
    if given:
        if not NAME.fullmatch(given):
            raise Failure(f'project-name "{given}" is not allowed: letters, digits, ".", "_" and "-", '
                          "at most 64 characters, the first one a letter or digit.", "Input")
        return given
    name = env("GITHUB_REPOSITORY").rpartition("/")[2] if project == root else project.name
    name = re.sub(r"^[^A-Za-z0-9]+", "", re.sub(r"[^A-Za-z0-9._-]", "-", name))[:64]
    if not name:
        raise Failure("No project name can be made from project-path. Set project-name.", "Input")
    return name


def build_id(target: str, config: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "-", "-".join(part for part in (target, config) if part))


def choose_emulator(platform: str, target: str, wanted: str) -> str:
    if platform != "esp-idf":
        return "renode"
    if wanted not in ("auto", *EMULATORS):
        raise Failure(f'emulator "{wanted}" is unknown. Use auto, {" or ".join(EMULATORS)}.', "Simulation")
    able = [name for name, chips in EMULATORS.items() if target in chips]
    if not able:
        raise Failure(f"No emulator supports {target}. Leave it out with simulation-builds.", "Simulation")
    if wanted == "auto":
        return able[0]
    if wanted not in able:
        raise Failure(f"{wanted} does not support {target}. Use emulator: auto, or leave the chip out with "
                      "simulation-builds.", "Simulation")
    return wanted


def matrix_axis(variable: Optional[str], pattern: Optional[str]) -> List[str]:
    """The names in a JSON list input, or one empty name for an axis the template does not have."""
    if not variable:
        return [""]
    name = variable.removeprefix("INPUT_").lower().replace("_", "-")
    items = json_list(os.environ.get(variable, "").strip(), name)
    if not items:
        raise Failure(f"{name} is an empty list, so there is nothing to build.", "Input")
    for item in items:
        if not item.isprintable() or (pattern and not re.fullmatch(pattern, item)):
            raise Failure(f'{name} contains "{item}", which is not allowed'
                          f'{f" (pattern {pattern})" if pattern else ""}.', "Input")
    return items


def plan(args: argparse.Namespace) -> None:
    root = workspace()
    present = [name for name in WORKING_DIRECTORIES if (root / name).exists()]
    if present:
        raise Failure(f"The repository contains {', '.join(present)}. The template creates folders with these names. "
                      "Rename them in the repository.", "Path")
    project = resolve_path(text_input("project-path") or ".", root, root, "project-path")
    if not project.is_dir():
        raise Failure(f'project-path "{text_input("project-path")}" is not a directory.', "Path")
    name = resolve_project(project, root)
    for path_input in PATH_INPUTS[args.platform]:
        if text_input(path_input):
            resolve_path(text_input(path_input), project, root, path_input)
    if args.platform == "platformio" and text_input("host-tests"):
        if not json_list(text_input("host-tests"), "host-tests"):
            raise Failure("host-tests is an empty list. Name an environment or leave the input out.", "Input")
    if text_input("coverage-minimum") not in ("", "0") and not text_input("host-tests"):
        raise Failure("coverage-minimum is set, but host-tests is empty. The coverage comes from the host tests.", "Input")

    version, requested = resolve_version(args.platform)
    commit = resolve_commit()
    event_name = env("GITHUB_EVENT_NAME")
    release = requested and event_name not in NO_RELEASE_EVENTS

    key_type = key_text = ""
    if text_input("signing-public-key"):
        given = text_input("signing-public-key")
        if "-----BEGIN" not in given:
            given = read_text(resolve_path(given, project, root, "signing-public-key"), "Public key")
        key_type, key_data = parse_public_key(given, PLATFORM_KEYS.get(args.platform, tuple(KEY_TYPES)))
        key_text = key_pem(key_data)
        if release and event_name not in SIGNING_EVENTS:
            raise Failure(f'Signing is not allowed for the event "{event_name}". '
                          f'Allowed: {", ".join(SIGNING_EVENTS)}.', "Signing")

    builds: Dict[str, Dict[str, str]] = {}
    for target in matrix_axis(args.target_env, args.target_pattern):
        for config in matrix_axis(args.config_env, CONFIG_PATTERNS.get(args.platform)):
            if args.platform == "esp-idf" and config != "default" and not (project / f"sdkconfig.{config}").is_file():
                raise Failure(f'configs contains "{config}", but the project has no file sdkconfig.{config}.', "Input")
            build = build_id(target, config)
            if build in builds:
                raise Failure(f'Two builds have the name "{build}". Remove the duplicate or rename one.', "Input")
            builds[build] = {"target": target, "config": config, "id": build, "artifact": f"{name}@{build}"}
    if len(builds) > MAX_BUILDS:
        raise Failure(f"{len(builds)} builds, GitHub allows at most {MAX_BUILDS} jobs in one matrix.", "Input")
    if list(builds) == [""]:
        raise WrongCall("plan needs --target-env or --config-env")
    for line in parse_budget(text_input("size-budget")):
        if line.build and not any(fnmatch.fnmatchcase(build, line.build) for build in builds):
            raise Failure(f'size-budget line {line.number}: no build matches "{line.build}". '
                          f'Builds: {", ".join(builds)}.', "Size budget")

    simulated = []
    chosen = json_list(text_input("simulation-builds") or "[]", "simulation-builds")
    if chosen and not text_input("simulation-tests"):
        raise Failure("simulation-builds is set, but simulation-tests is empty, so nothing would be simulated.", "Input")
    if text_input("simulation-tests"):
        chosen = chosen or list(builds)
        for build in chosen:
            if build not in builds:
                raise Failure(f'simulation-builds names "{build}", which is not built. '
                              f'Builds: {", ".join(builds)}.', "Simulation")
        for build in builds:
            if build in chosen:
                emulator = choose_emulator(args.platform, builds[build]["target"], text_input("emulator") or "auto")
                simulated.append({**builds[build], "emulator": emulator})

    print(f"{name} {version} ({'release build' if release else 'no release build'}), commit {commit}")
    for build in builds:
        print(f"  {build}")
    for output, value in (
            ("version", version), ("project", name), ("commit", commit),
            ("release-build", "true" if release else "false"),
            ("builds", compact(list(builds))), ("artifact-pattern", f"firmware-{name}@*"),
            ("matrix", compact({"include": list(builds.values())})),
            ("simulation-matrix", compact({"include": simulated})),
            ("public-key", key_text), ("public-key-type", key_type)):
        write_output(output, value)
    # For check-project, which compares it with the other calls of the templates in this run
    write_json(root / "firmware-out" / "project.json", {
        "project": name, "path": project.relative_to(root).as_posix(), "builds": list(builds),
        "attempt": env("GITHUB_RUN_ATTEMPT")})


def check_project(args: argparse.Namespace) -> None:
    """Stop when another call in this run makes artifacts with the same names. One would replace the other, silently.

    Every call leaves its project.json in an artifact before it reads those of all calls. So of two
    calls at the same time, at least one sees both. The files stay when a job runs again. Then this
    call is in the list more than once, but each time with another attempt.

    So two calls that make the same build are found only if both register in the same attempt. If one
    gets this far only after "Re-run failed jobs", it looks like the other one, run again.
    """
    own = read_json(args.own, "Project")
    calls = [read_json(path, "Project") for path in sorted(args.dir.rglob("project.json"))]
    if own not in calls:
        raise Failure("The list of projects in this run does not contain this one. Run the job again.", "Project name")
    paths = sorted({call["path"] for call in calls})
    if len(paths) > 1:
        raise Failure(f'{len(paths)} projects in this run have the name "{own["project"]}": {", ".join(paths)}. The '
                      "artifacts of one would replace those of the other. Set project-name to another name in each call.",
                      "Project name")
    for build in own["builds"]:
        attempts = [call["attempt"] for call in calls if build in call["builds"]]
        if len(set(attempts)) < len(attempts):
            raise Failure(f'Two calls in this run build "{build}" of the project "{own["project"]}" ({own["path"]}). One '
                          "artifact would replace the other. Set project-name to another name in each call.",
                          "Project name")
    print(f'No other project in this run has the name "{own["project"]}"')


# --- fetch ------------------------------------------------------------------------------------

DOWNLOAD_ATTEMPTS = 3


class Tool(NamedTuple):
    url: str
    sha256: str
    file: str


def find_tool(name: str, version: str, sha256: str = "") -> Tool:
    """Where to load a tool. A version that is not in tools.json needs its checksum from the caller."""
    tools = read_json(HERE / "tools.json")
    if name not in tools:
        raise WrongCall(f"tools.json has no tool {name}")
    if sha256 and not SHA256.fullmatch(sha256):
        raise Failure(f'The checksum "{sha256}" of {name} is not a SHA-256 value (64 hexadecimal digits).', "Download")
    known = tools[name]["versions"].get(version)
    if known:
        if sha256 and sha256 != known["sha256"]:
            raise Failure(f"The given checksum of {name} {version} is not the one in tools.json ({known['sha256']}). "
                          "Leave it out, or check where yours comes from.", "Download")
        return Tool(known["url"], known["sha256"], known["file"])
    url = tools[name].get("url", "").replace("{version}", version)
    if not sha256 or not url:
        remedy = ", so its checksum must be given" if url else ""
        raise Failure(f"{version} of {name} is not in tools.json{remedy}. "
                      f"In tools.json: {', '.join(tools[name]['versions'])}.", "Download")
    return Tool(url, sha256, url.rpartition("/")[2])


def download(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "automation-templates-firmware"})
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            # Any source is fine here, because the content is compared with a known checksum
            with urllib.request.urlopen(request, timeout=60) as answer, open(target, "wb") as fh:
                shutil.copyfileobj(answer, fh, 1 << 20)
            return
        except OSError as exc:   # URLError, HTTPError and time-outs are OSErrors
            if attempt == DOWNLOAD_ATTEMPTS:
                raise Failure(f"{url} could not be loaded: {exc}.", "Download") from exc
            print(f"{url}: {exc}, attempt {attempt} of {DOWNLOAD_ATTEMPTS}", file=sys.stderr)
            time.sleep(5 * attempt)


def fetch(name: str, version: str, dest: Path, sha256: str = "") -> Path:
    """The checked archive of a tool in dest. It is loaded only if it is not there."""
    tool = find_tool(name, version, sha256)
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / tool.file
    if target.exists() and sha256_file(target) != tool.sha256:
        warning(f"{target} from the cache has a wrong checksum and is loaded again.", "Download")
        target.unlink()
    if not target.exists():
        partial = target.with_name(target.name + ".part")
        download(tool.url, partial)
        found = sha256_file(partial)
        if found != tool.sha256:
            partial.unlink()
            raise Failure(f"{tool.url} has the checksum {found}, expected {tool.sha256}.", "Download")
        partial.replace(target)
    print(f"{name} {version}: checksum of {target} is right")
    return target


def fetch_command(args: argparse.Namespace) -> None:
    write_output("file", str(fetch(args.tool, args.version, args.dest, args.sha256)))


def fetch_key(args: argparse.Namespace) -> None:
    tool = find_tool(args.tool, args.version, args.sha256)
    print(f"firmware-dl/{args.tool}/{args.version}/{tool.sha256[:16]}")


# --- Sizes ------------------------------------------------------------------------------------

def check_size_object(size: Any, where: str) -> Dict[str, Any]:
    check_shape(size, SIZE_SHAPE, where)
    return size


def save_regions(path: Path, regions: List[Dict[str, Any]]) -> None:
    """Add regions to size.json, or replace those of the same name."""
    names = {region["name"] for region in regions}
    old = check_size_object(read_json(path), str(path))["regions"] if path.exists() else []
    size = {"schema": 1, "regions": [region for region in old if region["name"] not in names] + regions}
    write_json(path, check_size_object(size, str(path)))


def size_elf(args: argparse.Namespace) -> None:
    sections = elf_sections(args.elf)
    prefix = f"{args.image}:" if args.image else ""
    regions = []
    for name, start, length in map_regions(args.map):
        end = 0
        for section in sections:
            # Initialised data counts twice: in flash, where it is stored, and in RAM
            for address in {section.address, section.load_address} - {None}:
                if start <= address < start + length:
                    end = max(end, address + section.size - start)
        regions.append({"name": prefix + name, "used": end, "total": length})
        print(f"{prefix + name}: {end} of {length} bytes")
    save_regions(args.out, regions)


class BudgetLine(NamedTuple):
    number: int
    build: str
    region: str
    text: str

    def limit(self, total: int) -> Fraction:
        """The limit in bytes. A percentage needs the size of the region."""
        if self.text.endswith("%"):
            if not total:
                raise Failure(f"size-budget line {self.number}: the size of {self.region} is not known, so {self.text} "
                              "has no meaning. Use bytes, for example 480K.", "Size budget")
            return Fraction(self.text[:-1]) * total / 100
        factor = {"K": 1024, "M": 1024 * 1024}.get(self.text[-1].upper(), 1)
        return Fraction(self.text.rstrip("KkMm")) * factor


BUDGET_LINE = re.compile(r"(?:(?P<build>[^/=\s][^/=]*)/)?(?P<region>[^/=]*[^/=\s])\s*=\s*"
                         r"(?P<limit>\d+(?:\.\d+)?%|\d+[KkMm]?)")


def parse_budget(text: str) -> List[BudgetLine]:
    lines = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        found = BUDGET_LINE.fullmatch(line)
        if not found or (found["limit"].endswith("%") and not 0 < Fraction(found["limit"][:-1]) <= 100):
            raise Failure(f'size-budget line {number}: "{line}" is not readable. '
                          "Examples: FLASH=90%, RAM=61440, FLASH=480K, Debug/FLASH=98%.", "Size budget")
        lines.append(BudgetLine(number, (found["build"] or "").strip(), found["region"].strip(), found["limit"]))
    return lines


def budget_for(build: str, regions: List[Dict[str, Any]]) -> Dict[str, BudgetLine]:
    """Region -> the budget line that applies to it in this build."""
    names = {region["name"].casefold(): region["name"] for region in regions}
    chosen: Dict[str, BudgetLine] = {}
    lines = [line for line in parse_budget(text_input("size-budget"))
             if not line.build or fnmatch.fnmatchcase(build, line.build)]
    for line in sorted(lines, key=lambda line: not line.build):   # stable: with a build pattern first
        region = names.get(line.region.casefold())
        if region is None:
            raise Failure(f'size-budget line {line.number}: {build} has no region "{line.region}". '
                          f'Regions: {", ".join(names.values())}.', "Size budget")
        chosen.setdefault(region, line)
    return chosen


def size_table(size: Dict[str, Any], budget: Dict[str, BudgetLine], baseline: Optional[Path], checks: bool = True) -> str:
    before: Dict[str, int] = {}
    known = bool(baseline and baseline.exists())
    if known:
        old = check_size_object(read_json(baseline), str(baseline))
        before = {region["name"]: region["used"] for region in old["regions"]}
    branch = (event().get("repository") or {}).get("default_branch") or "main"
    rows = []
    for region in size["regions"]:
        name, used, total = region["name"], region["used"], region["total"]
        line = budget.get(name)
        limit = ""
        if line:
            limit = f"{'✅' if used <= line.limit(total) else '❌'} {line.text}"
        if not known:
            change = "no baseline yet"
        else:
            change = f"{used - before[name]:+,}" if name in before else "new"
        rows.append([md(name), f"{used:,}", f"{total:,}" if total else "", f"{100 * used / total:.1f}" if total else "",
                     limit, change])
    header = ["Region", "Used", "Total", "%", "Budget", f"Change to {md(branch)}"]
    if not checks:   # the job Sign has no budget and no baseline; the job Build has shown both
        header = header[:4]
    return table(header, [row[:len(header)] for row in rows])


def check_size(args: argparse.Namespace) -> None:
    size = check_size_object(read_json(args.size), str(args.size))
    budget = budget_for(args.build, size["regions"])
    over = []
    for region in size["regions"]:
        line = budget.get(region["name"])
        if not line:
            continue
        limit, used, total = line.limit(region["total"]), region["used"], region["total"]
        share = f" ({100 * used / total:.1f} % of {total})" if total else ""
        state = f"{region['name']} uses {used} bytes{share}, the limit is {line.text}"
        if used > limit:
            over.append(f"{state}: {used - int(limit)} bytes over budget")
            print(over[-1])
        else:
            print(f"{state}: ok")
    if not budget:
        print("No size budget for this build")
    if over:
        write_summary("**❌ Over budget**\n\n" + "\n".join(f"- {md(text)}" for text in over))
        raise Failure(f"{args.build}: " + "; ".join(over) + ".", "Size budget")


# --- firmware.json ----------------------------------------------------------------------------

class Nullable(NamedTuple):
    shape: Any


def check_shape(value: Any, shape: Any, where: str) -> None:
    """Compare a JSON value with a description: a type, a pattern, a set of values, a dict or a list of them."""
    if isinstance(shape, Nullable):
        if value is not None:
            check_shape(value, shape.shape, where)
    elif isinstance(shape, dict):
        if not isinstance(value, dict):
            raise Failure(f"{where} is not an object.", "Metadata")
        for key in shape.keys() - value.keys():
            raise Failure(f"{where}: {key} is missing.", "Metadata")
        for key in value.keys() - shape.keys():
            raise Failure(f"{where}: unknown key {key}.", "Metadata")
        for key, inner in shape.items():
            check_shape(value[key], inner, f"{where}: {key}")
    elif isinstance(shape, list):
        if not isinstance(value, list):
            raise Failure(f"{where} is not a list.", "Metadata")
        for number, item in enumerate(value, 1):
            check_shape(item, shape[0], f"{where} {number}")
    else:
        if isinstance(shape, re.Pattern):
            fits = isinstance(value, str) and shape.fullmatch(value) is not None
        elif isinstance(shape, (set, frozenset)):
            fits = any(value == allowed and type(value) is type(allowed) for allowed in shape)
        else:
            fits = type(value) is shape and (shape is not int or value >= 0)
        if not fits:
            raise Failure(f"{where} has the invalid value {compact(value)}.", "Metadata")


TEXT = re.compile(r"[^\x00-\x1f]+")          # one line, not empty
LINE = re.compile(r"[^\x00-\x1f]*")          # one line
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
# What the device expects -> the key type that fits
SCHEMES = {"esp-v2-rsa3072": "rsa-3072", "esp-v2-ecdsa-p256": "ecdsa-p256", "esp-v2-ecdsa-p384": "ecdsa-p384",
           "mcuboot-ecdsa-p256": "ecdsa-p256"}
ROLES = ("app", "app-hex", "factory", "bootloader", "partition-table", "ota-data", "flash-part", "elf", "map",
         "config", "sbom")
SIZE_SHAPE = {"schema": {1}, "regions": [{"name": TEXT, "used": int, "total": int}]}
# What imgtool needs besides the key. The values reach a command line, so nothing else is accepted.
SIGNING_PARAMETERS = {"version": re.compile(r"\d+\.\d+\.\d+\+\d+"), "header-size": re.compile(r"0x[0-9a-f]+|\d+"),
                      "slot-size": re.compile(r"0x[0-9a-f]+|\d+"), "align": re.compile(r"\d+")}
PACKAGE_SHAPE = {
    "schema": {1},
    "project": NAME,
    "version": VERSION,
    "platform": set(PLATFORMS),
    "target": LINE,
    "config": LINE,
    "build": FILE_NAME,
    "framework": {"name": TEXT, "version": TEXT},
    "toolchain": TEXT,
    "source": {"repository": re.compile(r"[\w.-]+/[\w.-]+"), "commit": COMMIT, "ref": TEXT,
               "submodules": [{"path": TEXT, "commit": COMMIT}]},
    "run": re.compile(r"https://\S+"),
    "template": COMMIT,
    "signing": {"state": {"none", "unsigned", "dev", "signed"}, "scheme": Nullable(set(SCHEMES)),
                "public-key-sha256": Nullable(SHA256), "parameters": Nullable(SIGNING_PARAMETERS)},
    "flash": {"chip": Nullable(re.compile(r"[a-z0-9]+")), "factory-erases-settings": bool},
    "size": SIZE_SHAPE,
    "files": [{"role": set(ROLES), "image": Nullable(NAME), "name": FILE_NAME,
               "offset": Nullable(re.compile(r"0x[0-9a-f]+")), "size": int, "sha256": SHA256}],
}


def check_package(package: Any, where: str) -> Dict[str, Any]:
    """Validate the content of a firmware.json."""
    check_shape(package, PACKAGE_SHAPE, where)
    signing = package["signing"]
    needs_key = signing["state"] in ("unsigned", "signed")
    if needs_key != bool(signing["scheme"]) or needs_key != bool(signing["public-key-sha256"]):
        raise Failure(f"{where}: the state {signing['state']} does not fit the scheme and key in signing.", "Metadata")
    if bool(signing["parameters"]) != str(signing["scheme"]).startswith("mcuboot-"):
        raise Failure(f"{where}: signing parameters belong to MCUboot, and MCUboot needs them.", "Metadata")
    names = [entry["name"] for entry in package["files"]]
    if len(set(names)) != len(names):
        raise Failure(f"{where} names a file twice.", "Metadata")
    return package


# --- package, resign, file ------------------------------------------------------------------------

class Item(NamedTuple):
    """One file of a package before it gets its name."""
    role: str
    path: Path
    offset: Optional[str] = None
    image: Optional[str] = None


FILE_OPTION = re.compile(r"(?P<role>[a-z-]+)=(?P<path>(?:(?!,image=).)+?)(?:@(?P<offset>0x[0-9A-Fa-f]+|\d+))?"
                         r"(?:,image=(?P<image>[A-Za-z0-9][A-Za-z0-9._-]*))?")
# Role -> what follows the base name. {ext} is the ending of the source file, {stem} its name.
ENDINGS = {
    "app": ".bin", "app-hex": ".hex", "factory": "-factory{ext}", "bootloader": "-bootloader{ext}",
    "partition-table": "-partition-table.bin", "ota-data": "-ota-data.bin", "flash-part": "-{stem}.bin",
    "elf": ".elf", "map": ".map", "config": ".config",
}
SBOM_ENDINGS = {"esp-idf": "-sbom.cdx.json", "zephyr": "-sbom.spdx.zip"}


def hex_offset(value: object) -> str:
    """0x… for a number or its text; vendor files contain both."""
    try:
        return hex(value if isinstance(value, int) else int(str(value), 0))
    except ValueError as exc:
        raise Failure(f"{value} is not an offset.", "Package") from exc


def parse_file_option(text: str) -> Item:
    found = FILE_OPTION.fullmatch(text)
    if not found or found["role"] not in ROLES:
        raise WrongCall(f"--file {text}: expected ROLE=PATH[@OFFSET][,image=NAME] with one of {', '.join(ROLES)}")
    offset = hex_offset(found["offset"]) if found["offset"] else None
    return Item(found["role"], Path(found["path"]), offset, found["image"])


def package_name(base: str, platform: str, item: Item) -> str:
    ending = SBOM_ENDINGS.get(platform) if item.role == "sbom" else ENDINGS[item.role]
    if ending is None:
        raise WrongCall(f"the template for {platform} has no SBOM")
    ext = item.path.suffix.lower()
    if "{ext}" in ending and ext not in (".bin", ".hex"):
        raise WrongCall(f"{item.path}: the role {item.role} is a .bin or .hex file")
    stem = re.sub(r"[^A-Za-z0-9._-]", "-", item.path.stem)
    return base + (f"-{item.image}" if item.image else "") + ending.format(ext=ext, stem=stem)


def check_files(items: Iterable[Item]) -> None:
    """Before the output directory is made, so that a failed call leaves nothing behind."""
    for item in items:
        if not item.path.is_file():
            raise Failure(f"The {item.role} file {item.path} does not exist.", "Package")


def add_file(out: Path, name: str, item: Item) -> Dict[str, Any]:
    target = out / name
    if target.exists():
        raise Failure(f"Two files of the package have the name {name}.", "Package")
    shutil.copyfile(item.path, target)
    return {"role": item.role, "image": item.image, "name": name, "offset": item.offset,
            "size": target.stat().st_size, "sha256": sha256_file(target)}


def new_directory(path: Path) -> Path:
    if path.exists() and any(path.iterdir()):
        raise Failure(f"{path} is not empty.", "Package")
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_package(out: Path, package: Dict[str, Any]) -> None:
    write_json(out / "firmware.json", check_package(package, "firmware.json"))
    write_checksums(out)
    for entry in package["files"]:
        print(f"{entry['sha256']}  {entry['name']}")


def write_checksums(directory: Path) -> None:
    """SHA256SUMS over all other files, in the format of sha256sum -c."""
    files = sorted(path for path in directory.iterdir() if path.is_file() and path.name != "SHA256SUMS")
    (directory / "SHA256SUMS").write_text("".join(f"{sha256_file(path)}  {path.name}\n" for path in files),
                                          encoding="utf-8", newline="\n")


def check_checksums(directory: Path) -> Dict[str, str]:
    """What sha256sum -c does, and that no file is missing in the list. Returns name -> checksum."""
    listed: Dict[str, str] = {}
    for line in read_text(directory / "SHA256SUMS", "Checksum file").splitlines():
        found = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9][A-Za-z0-9._-]*)", line)
        if not found:
            raise Failure(f"{directory / 'SHA256SUMS'} has the unreadable line {line}", "Checksum")
        listed[found[2]] = found[1]
    present = {path.name for path in directory.iterdir()} - {"SHA256SUMS"}
    for name in sorted(present ^ listed.keys()):
        raise Failure(f"{name} is {'not in SHA256SUMS' if name in present else 'missing'} in {directory}.", "Checksum")
    for name, expected in listed.items():
        if sha256_file(directory / name) != expected:
            raise Failure(f"{directory / name} does not have the checksum in SHA256SUMS.", "Checksum")
    return listed


def load_package(directory: Path) -> Dict[str, Any]:
    """Read a package and check it: metadata, checksums, and that both name the same files."""
    path = directory / "firmware.json"
    package = check_package(read_json(path, "Metadata"), str(path))
    listed = check_checksums(directory)
    for entry in package["files"]:
        if listed.pop(entry["name"], "") != entry["sha256"]:
            raise Failure(f"{directory / entry['name']} is not the file that firmware.json describes.", "Checksum")
    if listed.keys() != {"firmware.json"}:
        raise Failure(f"{directory} has files that firmware.json does not name: "
                      f"{', '.join(sorted(listed.keys() - {'firmware.json'}))}.", "Checksum")
    return package


def select_files(package: Dict[str, Any], role: str, image: Optional[str] = None) -> List[Dict[str, Any]]:
    return [entry for entry in package["files"] if entry["role"] == role and entry["image"] == image]


def idf_items(build: Path) -> List[Item]:
    """The files of an ESP-IDF build. Offsets differ between chips, so they come from the build."""
    project = read_json(build / "project_description.json", "ESP-IDF project description")
    flash = read_json(build / "flasher_args.json", "ESP-IDF flash arguments")
    known = {"app": "app", "bootloader": "bootloader", "partition-table": "partition-table", "otadata": "ota-data"}
    roles = {flash[key]["file"]: role for key, role in known.items() if key in flash}
    items = [Item(roles.get(file, "flash-part"), build / file, hex_offset(offset))
             for offset, file in sorted(flash["flash_files"].items(), key=lambda entry: int(entry[0], 0))]
    items.sort(key=lambda item: item.role != "app")
    elf = build / project["app_elf"]
    return items + [Item("elf", elf), Item("map", elf.with_suffix(".map")), Item("config", Path(project["config_file"]))]


def platformio_items(metadata: Path) -> List[Item]:
    """The files of a PlatformIO build, from "pio project metadata --json-output-path"."""
    data = read_json(metadata, "PlatformIO metadata")
    if not isinstance(data, dict) or len(data) != 1:
        raise Failure(f"{metadata} must describe exactly one environment.", "Package")
    environment = next(iter(data.values()))
    elf = Path(environment["prog_path"])
    extra = environment.get("extra") or {}
    app_offset = extra.get("application_offset")
    items = []
    if elf.with_suffix(".bin").is_file():
        items.append(Item("app", elf.with_suffix(".bin"), None if app_offset is None else hex_offset(app_offset)))
    if elf.with_suffix(".hex").is_file():
        items.append(Item("app-hex", elf.with_suffix(".hex")))
    if not items:
        raise Failure(f"The build has neither {elf.stem}.bin nor {elf.stem}.hex beside {elf}.", "Package")
    known = {"bootloader": "bootloader", "partitions": "partition-table", "partition-table": "partition-table",
             "boot_app0": "ota-data", "ota_data_initial": "ota-data"}
    for image in extra.get("flash_images") or []:
        path = Path(image["path"])
        items.append(Item(known.get(path.stem, "flash-part"), path, hex_offset(image["offset"])))
    items.append(Item("elf", elf))
    maps = sorted(elf.parent.glob("*.map"))   # not every platform writes one, and its name differs
    if len(maps) == 1:
        items.append(Item("map", maps[0]))
    return items


def template_commit() -> str:
    """The commit of the template repository this file was loaded from."""
    return git(HERE, "rev-parse", "HEAD").strip()


def submodules(repository: Path) -> List[Dict[str, str]]:
    if not (repository / ".gitmodules").is_file():
        return []
    lines = git(repository, "submodule", "status", "--recursive").splitlines()
    found = [re.fullmatch(r"[ +U-]?([0-9a-f]{40}) (.+?)(?: \([^()]*\))?", line) for line in lines]
    return [{"path": match[2], "commit": match[1]} for match in found if match]


def make_package(args: argparse.Namespace) -> None:
    version, project, build = env("FIRMWARE_VERSION"), env("FIRMWARE_PROJECT"), env("FIRMWARE_BUILD")
    if build != build_id(args.target, args.config):
        raise WrongCall(f'FIRMWARE_BUILD is "{build}", but --target and --config make '
                        f'"{build_id(args.target, args.config)}"')
    framework, separator, framework_version = args.framework.partition("=")
    if not separator:
        raise WrongCall("--framework needs NAME=VERSION")
    signing: Dict[str, Any] = {"state": args.signing, "scheme": args.scheme, "public-key-sha256": None,
                               "parameters": None}
    if (args.signing == "unsigned") != bool(args.scheme and args.public_key):
        raise WrongCall("--scheme and --public-key belong to --signing unsigned, and only to it")
    if args.public_key:
        kind, data = parse_public_key(read_text(args.public_key, "Public key"))
        if SCHEMES[args.scheme] != kind:
            raise Failure(f"The key is {kind}, but the device expects {args.scheme}.", "Signing")
        signing["public-key-sha256"] = hashlib.sha256(data).hexdigest()
    if args.signing_parameters:
        signing["parameters"] = read_json(args.signing_parameters, "Signing parameters")

    items = [parse_file_option(text) for text in args.file]
    if args.idf_build:
        items = idf_items(args.idf_build) + items
    if args.platformio_metadata:
        items = platformio_items(args.platformio_metadata) + items
    single = [(item.role, item.image) for item in items if item.role != "flash-part"]
    for role, image in single:
        if single.count((role, image)) > 1:
            raise Failure(f"The package has two files with the role {role}{f' of {image}' if image else ''}.", "Package")
    if not {("app", None), ("app-hex", None)} & set(single):
        raise Failure("The package has no application (role app or app-hex).", "Package")
    if args.signing == "unsigned" and ("factory", None) in single:
        raise Failure("An unsigned package must not contain a factory image. Create it after signing.", "Package")

    check_files(items)

    server, repository = env("GITHUB_SERVER_URL"), env("GITHUB_REPOSITORY")
    size = check_size_object(read_json(args.size, "Size report"), str(args.size))
    source = {"repository": repository, "commit": env("FIRMWARE_COMMIT"), "ref": env("GITHUB_REF"),
              "submodules": submodules(repository_of(project_dir()))}
    template = template_commit()
    base = f"{project}-{version}-{build}"
    out = new_directory(args.out)
    files = [add_file(out, package_name(base, args.platform, item), item) for item in items]
    write_package(out, {
        "schema": 1, "project": project, "version": version, "platform": args.platform, "target": args.target,
        "config": args.config, "build": build, "framework": {"name": framework, "version": framework_version},
        "toolchain": args.toolchain, "source": source,
        "run": f"{server}/{repository}/actions/runs/{env('GITHUB_RUN_ID')}",
        "template": template, "signing": signing,
        # A factory image of an ESP32 starts at 0 and covers the partition with the settings (NVS)
        "flash": {"chip": args.chip, "factory-erases-settings": bool(args.chip)},
        "size": size, "files": files,
    })


def resign(args: argparse.Namespace) -> None:
    package = load_package(args.dir)
    if package["signing"]["state"] != "unsigned":
        raise Failure(f"The package has the signing state {package['signing']['state']}, expected unsigned.", "Signing")
    new = {}
    for item in map(parse_file_option, args.file):
        if item.role not in ("app", "app-hex", "factory") or item.image or item.role in new:
            raise WrongCall("resign takes one file each for app, app-hex and factory")
        new[item.role] = item
    for role in ("app", "app-hex"):
        if select_files(package, role) and role not in new:
            raise Failure(f"The package has a file with the role {role}, but no signed file for it was given.", "Signing")
        if role in new and not select_files(package, role):
            raise Failure(f"The package has no file with the role {role} to replace.", "Signing")
    check_files(new.values())
    tables = select_files(package, "partition-table")
    if tables and "app" in new:
        space = smallest_app_partition(read_bytes(args.dir / tables[0]["name"]))
        length = new["app"].path.stat().st_size
        if length > space:
            raise Failure(f"The signed app has {length} bytes, the smallest app partition {space}. "
                          "The signature needs 4096 bytes.", "Signing")

    out = new_directory(args.out)
    base = f"{package['project']}-{package['version']}-{package['build']}"
    files = []
    for entry in package["files"]:
        item = new.pop(entry["role"], None) if entry["image"] is None else None
        if item:
            files.append(add_file(out, entry["name"], item._replace(offset=item.offset or entry["offset"])))
        else:
            shutil.copyfile(args.dir / entry["name"], out / entry["name"])
            files.append(entry)
    files += [add_file(out, package_name(base, package["platform"], item), item) for item in new.values()]
    write_package(out, {**package, "signing": {**package["signing"], "state": "signed"}, "files": files})


def print_file(args: argparse.Namespace) -> None:
    package = load_package(args.dir)
    found = select_files(package, args.role, args.image)
    if len(found) != 1:
        of = f" of {args.image}" if args.image else ""
        raise Failure(f"The package has {len(found) or 'no'} file{'s' if found else ''} with the role {args.role}{of}, "
                      "expected one.", "Package")
    print(args.dir / found[0]["name"])


# --- summary ----------------------------------------------------------------------------------

SIGNING_TEXT = {
    "none": "none",
    "unsigned": "not signed, the job Sign does it in a release build",
    "dev": "⚠️ development key, not secret",
    "signed": "✅ signed",
}


def cache_hits(text: str) -> str:
    """Hits of the compiler cache, from ccache --print-stats."""
    counters = dict(line.split("\t")[:2] for line in text.splitlines() if "\t" in line)
    hits = sum(int(counters.get(key, 0)) for key in ("direct_cache_hit", "preprocessed_cache_hit"))
    calls = hits + int(counters.get("cache_miss", 0))
    return f"{hits} of {calls} hits" if calls else "not used"


def summary(args: argparse.Namespace) -> None:
    package = load_package(args.dir)
    budget = budget_for(package["build"], package["size"]["regions"]) if text_input("size-budget") else {}
    rows = []
    if args.ccache:
        rows.append(["Compiler cache", md(cache_hits(read_text(args.ccache, "ccache statistics")))])
    signing = package["signing"]
    rows.append(["Signing", SIGNING_TEXT[signing["state"]] + (f" ({code(signing['scheme'])})" if signing["scheme"] else "")])
    parts = [f"### 📦 {md(package['build'])} - {md(package['version'])}\n",
             size_table(package["size"], budget, args.baseline, signing["state"] != "signed"), table(["Build", ""], rows)]
    print(parts[1] + "\n" + parts[2])   # also in the log: "gh run view --log" does not show summaries
    files = [[code(entry["name"]), md(entry["role"]), entry["offset"] or "", f"{entry['size']:,}", code(entry["sha256"])]
             for entry in package["files"]]
    parts.append(details("Files and checksums", table(["File", "Role", "Offset", "Bytes", "SHA-256"], files)))
    if args.symbols:
        # "address size type name", sorted by size with the largest last
        symbols = [line.split(maxsplit=3) for line in read_text(args.symbols, "Symbol list").splitlines()]
        largest = [entry for entry in symbols if len(entry) == 4 and entry[1].isdigit()][:-11:-1]
        parts.append(details("Largest symbols", table(["Bytes", "Type", "Symbol"],
                     [[f"{int(entry[1]):,}", md(entry[2]), code(entry[3])] for entry in largest])))
    if args.flash and signing["state"] != "unsigned":   # a device does not start it before the job Sign is done
        text = f"<pre>{html.escape(args.flash)}</pre>"
        if package["flash"]["factory-erases-settings"] and select_files(package, "factory"):
            text += "\n\n⚠️ The factory image erases the settings on the device (NVS). For an update, flash the app only."
        parts.append(details("Flash", text))
    write_summary("\n".join(parts))


# --- Static analysis ----------------------------------------------------------------------------

# Code in the project folder that somebody else wrote: downloaded by a build, or copied in by CubeMX
VENDOR_FOLDERS = {"_deps", "managed_components", "Drivers", "Middlewares", ".pio"}
SOURCE_ENDINGS = (".c", ".cc", ".cpp", ".cxx", ".c++")


def path_pattern(line: str) -> "re.Pattern[str]":
    """A pattern of static-analysis-exclude. * stays in one folder, ** crosses folders."""
    parts = re.split(r"(\*\*/?|\*|\?)", line.strip().removeprefix("./").rstrip("/"))
    regex = {"**": ".*", "**/": "(?:.*/)?", "*": "[^/]*", "?": "[^/]"}
    return re.compile("".join(regex.get(part, re.escape(part)) for part in parts) + "(?:/.*)?")


class OwnFiles:
    """Decides which files belong to the project itself."""

    def __init__(self, root: Path, build: Optional[Path] = None) -> None:
        self.root = root.resolve()
        self.others = [workspace() / name for name in WORKING_DIRECTORIES]
        if build and build.resolve() != self.root:
            self.others.append(build.resolve())
        repository = repository_of(self.root)
        modules = repository / ".gitmodules"
        if modules.is_file():
            for path in re.findall(r"^\s*path\s*=\s*(.+?)\s*$", read_text(modules), re.M):
                module = (repository / path).resolve()
                if module != self.root and module not in self.root.parents:   # a project can be a submodule itself
                    self.others.append(module)
        lines = (line.partition("#")[0].strip() for line in text_input("static-analysis-exclude").splitlines())
        self.excluded = [path_pattern(line) for line in lines if line]

    def __contains__(self, path: Path) -> bool:
        path = path.resolve()
        if self.root not in path.parents or any(other in path.parents for other in self.others):
            return False
        return not (VENDOR_FOLDERS & set(path.relative_to(self.root).parts) or self.excludes(path))

    def excludes(self, path: Path) -> bool:
        """Whether static-analysis-exclude names this file."""
        path = path.resolve()
        return self.root in path.parents and \
            any(pattern.fullmatch(path.relative_to(self.root).as_posix()) for pattern in self.excluded)


def macro_command(entry: Dict[str, Any]) -> List[str]:
    """The call that prints the macros a compiler defines by itself, for the processor of this entry."""
    words = entry.get("arguments") or shlex.split(entry["command"])
    while Path(words[0]).stem == "ccache":
        words = words[1:]
    return [words[0], *(word for word in words[1:] if word.startswith("-m")), "-dM", "-E", "-x", "c", os.devnull]


def compiler_macros(entry: Dict[str, Any]) -> str:
    command = macro_command(entry)
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=60, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Failure(f"The compiler does not print its macros: {exc}.", "Static analysis") from exc
    # The list is for C. In a C++ file this macro would be wrong
    return "".join(f"{line}\n" for line in done.stdout.splitlines() if not line.startswith("#define __STDC_VERSION__ "))


def compile_commands(args: argparse.Namespace) -> None:
    entries = read_json(args.input, "Compilation database")
    own = OwnFiles(args.root, args.input.parent)
    kept = [entry for entry in entries
            if entry["file"].lower().endswith(SOURCE_ENDINGS) and Path(entry["directory"], entry["file"]) in own]
    print(f"{len(kept)} of {len(entries)} files are checked")
    if not kept:
        raise Failure("No file is left for the static analysis. Check static-analysis-exclude, or set "
                      "static-analysis: false.", "Static analysis")
    write_json(args.out, kept)
    if args.macros:
        args.macros.write_text(compiler_macros(kept[0]), encoding="utf-8", newline="\n")


class Finding(NamedTuple):
    severity: str
    rule: str
    message: str
    path: Optional[Path]
    line: int
    column: int


def cppcheck_findings(path: Path) -> Iterator[Finding]:
    root = parse_xml(path, "cppcheck report")
    if root.tag != "results":
        raise Failure(f"{path} is not a report of cppcheck.", "Static analysis")
    for error in root.iter("error"):
        place = error.find("location")
        spot = place.attrib if place is not None else {}
        yield Finding(error.get("severity", "error"), error.get("id", ""), error.get("msg", ""),
                      Path(spot["file"]) if spot.get("file") else None, int(spot.get("line", 0)), int(spot.get("column", 0)))


def platformio_findings(path: Path) -> Iterator[Finding]:
    names = {"high": "error", "medium": "warning"}
    runs = read_json(path, "Report of pio check")
    if not isinstance(runs, list) or not runs:
        raise Failure(f"{path} contains no result of pio check.", "Static analysis")
    for run in runs:
        defects = run.get("defects") or []
        if not run.get("succeeded") and not defects:
            raise Failure(f"{run.get('tool')} did not finish for {run.get('env')}.", "Static analysis")
        for defect in defects:
            file, severity = defect.get("file"), defect["severity"]
            yield Finding(names.get(severity, severity), defect.get("id") or defect.get("category") or "",
                          defect.get("message") or "", project_dir() / file if file and file != "unknown" else None,
                          int(defect.get("line") or 0), int(defect.get("column") or 0))


# After one of these, cppcheck leaves out the rest of the file, or the whole file
STOPPED = {"preprocessorErrorDirective", "syntaxError", "unknownMacro", "internalError", "internalAstError", "cppcheckError"}


def findings(args: argparse.Namespace) -> None:
    source = cppcheck_findings(args.cppcheck_xml) if args.cppcheck_xml else platformio_findings(args.platformio_json)
    root = project_dir()
    own, repository = OwnFiles(root), repository_of(root)
    rows, failed, skipped, stopped = [], 0, 0, []
    for finding in source:
        if finding.path is not None and finding.path not in own:
            skipped += 1
            if finding.rule in STOPPED and not own.excludes(finding.path):
                stopped.append(f"cppcheck stopped in {finding.path.as_posix()}, line {finding.line}: {finding.message}. Files of the "
                               "project that include it were not checked, or only in part.")
            continue
        serious = finding.severity in ("error", "warning")
        if finding.path is None and not serious:
            print(f"{finding.rule}: {finding.message}")   # about the analysis, not about the code
            continue
        name = finding.path.resolve().relative_to(repository).as_posix() if finding.path else ""
        annotate(finding.severity if serious else "notice", finding.message, f"Static analysis: {finding.rule}",
                 file=name or None, line=finding.line or None, col=finding.column or None)
        failed += serious
        rows.append([md(finding.severity), code(f"{name}:{finding.line}") if name else "", md(finding.message),
                     md(finding.rule)])
    if skipped:
        print(f"{skipped} finding(s) in code that is not part of the project, or excluded")
    stopped = list(dict.fromkeys(stopped))
    for message in stopped:
        warning(message, "Static analysis")
    if stopped:
        write_summary("### 🔍 Static analysis is not complete\n\n" + "\n".join(f"- ⚠️ {md(message)}" for message in stopped))
    if rows:
        shown = f"\n{len(rows) - 50} more in the log.\n" if len(rows) > 50 else ""
        write_summary("### 🔍 Static analysis\n\n" + table(["Severity", "Place", "Message", "Rule"], rows[:50]) + shown)
    print(f"{failed} error(s) and warning(s), {len(rows) - failed} notice(s)")
    if failed:
        raise Failure(f"{failed} finding(s) with the severity error or warning. Fix them, or mark a wrong finding with "
                      "// cppcheck-suppress <rule>.", "Static analysis")


# --- Tests and coverage ---------------------------------------------------------------------------

class TestCase(NamedTuple):
    name: str
    state: str          # passed, failed, skipped
    message: str = ""


def parse_xml(path: Path, what: str) -> "ElementTree.Element":
    # The standard library is enough: it loads no external entities, and the reports come from
    # tools that ran in the same job.
    try:
        return ElementTree.fromstring(read_bytes(path, what))
    except ElementTree.ParseError as exc:
        raise Failure(f"{what} {path} is not valid XML: {exc}.") from exc


def junit_cases(path: Path) -> Iterator[TestCase]:
    root = parse_xml(path, "Test report")
    if root.tag not in ("testsuites", "testsuite"):
        raise Failure(f"Test report {path} is not a JUnit file.", "Tests")
    for suite in root.iter("testsuite"):
        failed = 0
        for case in suite.findall("testcase"):
            # ctest writes the name of the test into both
            name = ".".join(dict.fromkeys(part for part in (case.get("classname"), case.get("name")) if part))
            problem = next((child for child in case if child.tag in ("failure", "error")), None)
            if problem is not None:
                failed += 1
                text = problem.get("message") or ""
                # ctest writes only "Failed"; the reason is in the output of the program
                output = (problem.text or case.findtext("system-out") or "").strip()
                yield TestCase(name, "failed", f"{text}: {output}" if output and output != text else text)
            elif case.find("skipped") is not None or case.get("status") in ("disabled", "notrun"):
                yield TestCase(name, "skipped")
            else:
                yield TestCase(name, "passed")
        # A suite that broke before its first test case names the error only in its attributes
        if suite.find("testsuite") is None:
            claimed = sum(int(suite.get(key) or 0) for key in ("failures", "errors"))
            for _ in range(claimed - failed):
                yield TestCase(suite.get("name") or path.name, "failed", "The suite reports an error without a test case.")


def report_tests(title: str, cases: List[TestCase]) -> None:
    count = {state: sum(case.state == state for case in cases) for state in ("passed", "failed", "skipped")}
    text = f"### 🧪 {md(title)}\n\n" + table(["Passed", "Failed", "Skipped"], [[str(value) for value in count.values()]])
    failures = [case for case in cases if case.state == "failed"]
    for case in failures:
        annotate("error", f"{case.name}: {case.message or 'failed'}"[:2000], title)
        text += f"\n- ❌ {code(case.name)}: {md(case.message[:500])}"
    write_summary(text)
    print(f"{title}: {count['passed']} passed, {count['failed']} failed, {count['skipped']} skipped")
    if failures:
        raise Failure(f"{len(failures)} test(s) failed: {', '.join(case.name for case in failures[:10])}.", title)
    if not count["passed"]:
        raise Failure("No test was executed.", title)


def junit(args: argparse.Namespace) -> None:
    report_tests(args.title, [case for path in args.files for case in junit_cases(path)])


def unity(args: argparse.Namespace) -> None:
    log = read_text(args.log, "Test log")
    totals = re.findall(r"^(\d+) Tests (\d+) Failures (\d+) Ignored\s*$", log, re.M)
    if not totals:
        raise Failure(f"{args.log} has no result line of Unity (N Tests M Failures K Ignored). The test program ended "
                      "too early, or it does not call UNITY_END().", args.title)
    tests, failures, ignored = (sum(map(int, column)) for column in zip(*totals))
    cases = [TestCase(name, "failed", f"{file}:{line}: {message or 'failed'}") for file, line, name, message in
             re.findall(r"^(.+?):(\d+):([^:]+):FAIL(?::[ ]?(.*))?$", log, re.M)]
    cases += [TestCase("unknown test", "failed", "Unity counted a failure without a message.")] * (failures - len(cases))
    cases += [TestCase("", "skipped")] * ignored + [TestCase("", "passed")] * (tests - failures - ignored)
    report_tests(args.title, cases)


def find_text(args: argparse.Namespace) -> None:
    # Read the whole version: 1.4.0 is not in 11.4.0 or 1.4.01, and 1.4.0-rc.1 is another version
    pattern = re.compile(rb"(?:[0-9]{1,9}\.){0,3}[0-9]{0,9}" + re.escape(args.text.encode()) + rb"(?:[.+_-]?[0-9A-Za-z])*")
    found = {match.decode() for section in elf_sections(args.elf) if section.load_address is not None
             for match in pattern.findall(section.data)}
    # No version starts with 01, so that 0 is the last byte of other data, directly before the text
    if found & {zero + text for text in (args.text, *args.also) for zero in ("", "0")}:
        print(f"The flash image contains {args.text}")
        return
    hint = args.hint or ("Use the macro FIRMWARE_VERSION in the code, for example in a start message. "
                         "A macro that is not used is only in the debug data.")
    longer = f", but {', '.join(sorted(found)[:3])}" if found else ""
    if found:   # a board name or a file name behind the version looks like the suffix of a pre-release
        hint += " If that is the right version, joined to other text: print it on its own, followed by a space."
    message = f"The flash image does not contain the version {args.text}{longer}. {hint}"
    if args.release == "true":
        raise Failure(message, "Version")
    warning(message, "Version")


def coverage(args: argparse.Namespace) -> None:
    given = text_input("coverage-minimum") or "0"
    if not re.fullmatch(r"\d+(\.\d+)?", given) or Fraction(given) > 100:
        raise Failure(f"coverage-minimum must be a number from 0 to 100, got {given}.", "Coverage")
    root = parse_xml(args.cobertura, "Coverage report")
    covered, valid = (int(root.get(key) or 0) for key in ("lines-covered", "lines-valid"))
    if root.tag != "coverage" or not valid:
        raise Failure("The coverage report contains no lines. Build the tests with --coverage, and check the filters.",
                      "Coverage")
    share = Fraction(covered * 100, valid)
    enough = share >= Fraction(given)
    text = f"Line coverage {float(share):.1f} % ({covered} of {valid} lines), minimum {given} %"
    write_summary(f"{'✅' if enough else '❌'} {text}")
    print(text)
    if not enough:
        raise Failure(f"{text}.", "Coverage")


# --- gate -----------------------------------------------------------------------------------------

JOB_NAMES = {"prepare": "🔧 Prepare", "build": "🏗️ Build", "host-tests": "🧪 Host Tests", "simulation": "🧪 Simulation",
             "sign": "🔐 Sign"}


def gate(args: argparse.Namespace) -> None:
    del args
    try:
        needs, expected = json.loads(env("FIRMWARE_NEEDS")), json.loads(env("FIRMWARE_EXPECTED"))
    except ValueError as exc:
        raise WrongCall(f"FIRMWARE_NEEDS and FIRMWARE_EXPECTED must be JSON: {exc}") from exc
    if not expected or needs.keys() != expected.keys() or not all(type(value) is bool for value in expected.values()):
        raise WrongCall(f"the gate needs {', '.join(needs)}, but expects {', '.join(expected)}")
    rows, wrong = [], []
    for job, wanted in expected.items():
        result = needs[job]["result"]
        if wanted and result == "success":
            text = "✅ Passed"
        elif not wanted and result == "skipped":
            text = "⚪ Not needed in this run"
        else:
            text = {"cancelled": "⏹️ Cancelled", "failure": "❌ Failed", "skipped": "❌ Did not run"}.get(
                result, "❌ Ran, but was not requested" if result == "success" else "❌ Unknown result")
            wrong.append(f"{job}: {result}")
        rows.append([JOB_NAMES.get(job, md(job)), text])
        print(f"{job}: {result}, expected {'success' if wanted else 'skipped'}")
    write_summary("### Firmware checks\n\n" + table(["Check", "Result"], rows))
    if wrong:
        raise Failure(f"Not as requested: {', '.join(wrong)}.", "Firmware gate")


# --- Command line -----------------------------------------------------------------------------------

def add_command(commands: Any, name: str, run: Callable[[argparse.Namespace], None], text: str) -> argparse.ArgumentParser:
    """Register a command. The vendor modules use this, too."""
    parser = commands.add_parser(name, help=text, description=text, allow_abbrev=False)
    parser.set_defaults(run=run)
    return parser


def register(commands: Any) -> None:
    command = add_command(commands, "plan", plan, "check the inputs and make version, names and matrices")
    command.add_argument("--platform", required=True, choices=PLATFORMS)
    command.add_argument("--target-env", metavar="VAR", help="variable with the JSON list of targets")
    command.add_argument("--config-env", metavar="VAR", help="variable with the JSON list of configurations")
    command.add_argument("--target-pattern", metavar="RE")

    command = add_command(commands, "check-project", check_project, "check that no other call in the run has the same names")
    command.add_argument("--own", required=True, type=Path, metavar="FILE", help="project.json, written by plan")
    command.add_argument("--dir", required=True, type=Path, help="the project.json files of all calls in this run")

    command = add_command(commands, "fetch", fetch_command, "load a tool of tools.json and check it")
    command.add_argument("--dest", required=True, type=Path, metavar="DIR")
    key = add_command(commands, "fetch-key", fetch_key, "print the cache key of a tool")
    for parser in (command, key):
        parser.add_argument("tool", metavar="TOOL")
        parser.add_argument("version", metavar="VERSION")
        parser.add_argument("--sha256", default="", metavar="HEX", help="for a version that is not in tools.json")

    command = add_command(commands, "size-elf", size_elf, "add the memory use of an ELF file to size.json")
    command.add_argument("--elf", required=True, type=Path)
    command.add_argument("--map", required=True, type=Path)
    command.add_argument("--image", metavar="NAME", help="prefix for a second image, for example mcuboot")
    command.add_argument("--out", required=True, type=Path)

    command = add_command(commands, "check-size", check_size, "compare the sizes with size-budget")
    command.add_argument("--size", required=True, type=Path)
    command.add_argument("--build", required=True, metavar="ID")

    command = add_command(commands, "package", make_package, "name the files of a build and describe them")
    command.add_argument("--out", required=True, type=Path, metavar="DIR")
    command.add_argument("--platform", required=True, choices=PLATFORMS)
    command.add_argument("--target", required=True)
    command.add_argument("--config", required=True)
    command.add_argument("--framework", required=True, metavar="NAME=VERSION")
    command.add_argument("--toolchain", required=True, metavar="TEXT")
    command.add_argument("--signing", required=True, choices=("none", "unsigned", "dev"))
    command.add_argument("--scheme", choices=sorted(SCHEMES))
    command.add_argument("--public-key", type=Path, metavar="FILE")
    command.add_argument("--signing-parameters", type=Path, metavar="FILE")
    command.add_argument("--size", required=True, type=Path, metavar="FILE")
    command.add_argument("--chip")
    command.add_argument("--file", action="append", default=[], metavar="ROLE=PATH[@OFFSET][,image=NAME]")
    command.add_argument("--idf-build", type=Path, metavar="DIR", help="take the files of an ESP-IDF build")
    command.add_argument("--platformio-metadata", type=Path, metavar="FILE", help="take the files of a PlatformIO build")

    command = add_command(commands, "resign", resign, "put signed files into an unsigned package")
    command.add_argument("--dir", required=True, type=Path)
    command.add_argument("--out", required=True, type=Path, metavar="DIR")
    command.add_argument("--file", action="append", default=[], metavar="ROLE=PATH[@OFFSET]")

    command = add_command(commands, "file", print_file, "print the path of one file of a package")
    command.add_argument("--dir", required=True, type=Path)
    command.add_argument("--role", required=True, choices=ROLES)
    command.add_argument("--image", metavar="NAME")

    command = add_command(commands, "summary", summary, "write the summary of a build")
    command.add_argument("--dir", required=True, type=Path)
    command.add_argument("--baseline", type=Path, help="size.json of the default branch; may be missing")
    command.add_argument("--ccache", type=Path, metavar="FILE", help="output of ccache --print-stats")
    command.add_argument("--symbols", type=Path, metavar="FILE", help="output of nm -S --size-sort -t d")
    command.add_argument("--flash", metavar="TEXT", help="command that writes the firmware to the device")

    command = add_command(commands, "compile-commands", compile_commands, "reduce a compilation database to own files")
    command.add_argument("--in", dest="input", required=True, type=Path)
    command.add_argument("--root", required=True, type=Path, metavar="DIR")
    command.add_argument("--out", required=True, type=Path)
    command.add_argument("--macros", type=Path, metavar="FILE",
                         help="gets the macros the compiler defines by itself, for cppcheck --include")

    command = add_command(commands, "findings", findings, "show the findings of the static analysis")
    source = command.add_mutually_exclusive_group(required=True)
    source.add_argument("--cppcheck-xml", type=Path, metavar="FILE")
    source.add_argument("--platformio-json", type=Path, metavar="FILE")

    command = add_command(commands, "junit", junit, "show and check JUnit reports")
    command.add_argument("--title", required=True)
    command.add_argument("files", nargs="+", type=Path, metavar="FILE")

    command = add_command(commands, "unity", unity, "show and check the output of a Unity test program")
    command.add_argument("--title", required=True)
    command.add_argument("--log", required=True, type=Path)

    command = add_command(commands, "find-text", find_text, "check that the flash image contains the version")
    command.add_argument("--text", required=True)
    command.add_argument("--also", action="append", default=[], metavar="TEXT", help="another way to write the same version")
    command.add_argument("--elf", required=True, type=Path)
    command.add_argument("--release", required=True, choices=("true", "false"))
    command.add_argument("--hint", help="what to do in this kind of project when the text is missing")

    command = add_command(commands, "coverage", coverage, "check the line coverage against coverage-minimum")
    command.add_argument("--cobertura", required=True, type=Path, metavar="FILE")

    add_command(commands, "gate", gate, "compare the result of each job with what was requested")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="firmware.py", description="Shared tool of the firmware templates",
                                     allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    register(commands)
    # -I keeps the script's folder out of the module path, and a module's "import firmware"
    # must return this module, not load the file a second time.
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    sys.modules.setdefault("firmware", sys.modules[__name__])
    for path in sorted(HERE.glob("firmware_*.py")):
        importlib.import_module(path.stem).register(commands)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        args.run(args)
    except Failure as exc:
        sys.stdout.flush()
        annotate("error", str(exc), exc.title)
        return 1
    except WrongCall as exc:
        sys.stdout.flush()
        annotate("error", f"firmware.py {args.command}: {exc}", "Wrong call")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
