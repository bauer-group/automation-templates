"""Commands of firmware-release.yml: check the packages of a run and make the assets of a GitHub release."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import firmware

# Everything that is written to the device, and what only a developer needs
FLASH_ROLES = ("app", "app-hex", "factory", "bootloader", "partition-table", "ota-data", "flash-part")
SYMBOL_ROLES = ("elf", "map", "config")
SINGLE_ROLES = ("app", "app-hex", "factory", "sbom")   # also attached as single files
# In the notes of a draft that this workflow made. Invisible on the page of the release.
MARK = re.compile(r"<!-- firmware-release ([0-9a-f]{40}) -->")


def expected_version(version: str, tag: str) -> str:
    if not re.fullmatch(r"[^\s-]\S*", tag):   # it becomes an argument of gh
        raise firmware.Failure(f'"{tag}" is not the name of a tag.', "Release")
    text = (version or tag).strip().removeprefix("v")
    if not firmware.VERSION.fullmatch(text):
        source = f'version "{version}"' if version else f'tag "{tag}"'
        raise firmware.Failure(f"The {source} is not a version like v1.4.0. If the tag has another form, for example "
                               "gateway-v1.4.0, set the input version.", "Version")
    return text


def load_packages(directory: Path, pattern: str) -> List[Tuple[Path, Dict[str, Any]]]:
    folders = [directory] if (directory / "SHA256SUMS").is_file() else \
        sorted(path for path in directory.iterdir()) if directory.is_dir() else []
    if not folders:
        raise firmware.Failure(f'No artifact of this run matches "{pattern}". Build the firmware in the same run, and let '
                               "this job need the build. An unsigned build is called unsigned-firmware-….", "Release")
    packages = []
    for folder in folders:
        if not (folder / "firmware.json").is_file():
            # download-artifact makes no folder for a single artifact, so its name can be missing
            name = "The artifact" if folder == directory or folder.is_file() else f'The artifact "{folder.name}"'
            raise firmware.Failure(f'{name} matches "{pattern}", but has no firmware.json, so none of the firmware '
                                   "templates made it. Set artifact-pattern to the output of the build.", "Release")
        packages.append((folder, firmware.load_package(folder)))
    return packages


def check_packages(packages: List[Tuple[Path, Dict[str, Any]]], version: str, commit: str) -> None:
    states: Dict[str, Dict[str, str]] = {}
    for _, package in packages:
        name = f"{package['project']} {package['build']}"
        if package["version"] != version:
            raise firmware.Failure(f"{name} has the version {package['version']}, the release {version}. "
                                   "Pass the same version to the build.", "Version")
        if package["source"]["commit"] != commit:
            raise firmware.Failure(f"{name} was built from the commit {package['source']['commit'][:7]}, this run is for "
                                   f"{commit[:7]}.", "Release")
        state = package["signing"]["state"]
        if state == "unsigned":
            raise firmware.Failure(f"{name} waits for its signature. Release the artifacts of the job Sign: "
                                   "firmware-<project>@*.", "Signing")
        if state == "dev":
            raise firmware.Failure(f"The bootloader of {name} accepts a key that is not secret, so anybody can make an "
                                   "update for it. Set signing-public-key in the build.", "Signing")
        states.setdefault(package["project"], {})[state] = package["build"]
    for project, found in states.items():
        if len(found) > 1:
            raise firmware.Failure(f"{project} has signed and unsigned builds: {found['signed']} is signed, "
                                   f"{found['none']} is not.", "Signing")


def write_archive(target: Path, folder: Path, names: List[str]) -> None:
    """A ZIP file that depends only on its content: the same firmware gives the same checksum."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3               # Unix, also when made on Windows
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, firmware.read_bytes(folder / name))


def add_assets(out: Path, folder: Path, package: Dict[str, Any], symbols: bool) -> List[Tuple[str, str]]:
    """Copy and pack the files of one build. Returns (asset, content)."""
    base = f"{package['project']}-{package['version']}-{package['build']}"
    names = {role: [entry["name"] for entry in package["files"] if entry["role"] == role] for role in firmware.ROLES}
    flash = [name for role in FLASH_ROLES for name in names[role]]
    debug = [name for role in SYMBOL_ROLES for name in names[role]]
    assets = [(name, role) for role in SINGLE_ROLES for name in names[role]]
    assets.append((f"{base}.zip", "all files for flashing, firmware.json"))
    if symbols and debug:
        assets.append((f"{base}-symbols.zip", "ELF and map, for crash reports"))
    for name, _ in assets:
        if (out / name).exists():
            raise firmware.Failure(f"Two builds have a file with the name {name}. Set project-name in one of them.",
                                   "Release")
        if name == f"{base}.zip":
            write_archive(out / name, folder, [*flash, "firmware.json"])
        elif name == f"{base}-symbols.zip":
            write_archive(out / name, folder, debug)
        else:
            shutil.copyfile(folder / name, out / name)
    return assets


def release(args: argparse.Namespace) -> None:
    version = expected_version(args.version, args.tag)
    packages = load_packages(args.input, firmware.text_input("artifact-pattern") or "firmware-*@*")
    check_packages(packages, version, args.commit)
    out = firmware.new_directory(args.out)
    rows, assets = [], []
    for folder, package in packages:
        for name, content in add_assets(out, folder, package, args.symbols == "true"):
            assets.append(name)
            rows.append([firmware.code(name), firmware.md(content), f"{(out / name).stat().st_size:,}"])
    firmware.write_checksums(out)
    assets.append("SHA256SUMS")
    print(firmware.read_text(out / "SHA256SUMS"), end="")
    firmware.write_summary(f"### 🚀 Firmware {firmware.md(version)}\n\n" + firmware.table(["Asset", "Content", "Bytes"], rows))
    firmware.write_output("assets", firmware.compact(assets))
    firmware.write_output("prerelease", "true" if "-" in version else "false")


def release_state(args: argparse.Namespace) -> None:
    """Decide what to do with a release that exists: print published, own (unfinished draft) or foreign (draft)."""
    try:
        found = json.loads(sys.stdin.buffer.read())
        draft, notes = found["isDraft"], found["body"] or ""
    except (ValueError, KeyError, TypeError) as exc:
        raise firmware.WrongCall(f"the standard input is not the answer of gh release view: {exc}") from exc
    mark = MARK.search(notes)
    if not draft:
        print("published")
    elif not mark:
        print("foreign")
    elif mark[1] == args.commit:
        print("own")
    else:
        raise firmware.Failure(f"The draft {args.tag} belongs to commit {mark[1][:7]}. Delete it and run the job again.",
                               "Release")


def register(commands: Any) -> None:
    command = firmware.add_command(commands, "release", release, "check the packages of a run and make the release assets")
    command.add_argument("--in", dest="input", required=True, type=Path, metavar="DIR")
    command.add_argument("--out", required=True, type=Path, metavar="DIR")
    command.add_argument("--version", required=True, help="expected version; empty: from --tag")
    command.add_argument("--tag", required=True)
    command.add_argument("--commit", required=True)
    command.add_argument("--symbols", required=True, choices=("true", "false"))
    command = firmware.add_command(commands, "release-state", release_state,
                                   "decide what to do with a release: reads gh release view --json isDraft,body")
    command.add_argument("--tag", required=True)
    command.add_argument("--commit", required=True)
