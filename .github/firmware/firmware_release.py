"""Commands of firmware-release.yml: check the packages of a run and make the assets of a GitHub release."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import firmware

# Everything that is written to the device, and what only a developer needs
FLASH_ROLES = ("app", "app-hex", "factory", "bootloader", "partition-table", "ota-data", "flash-part")
SYMBOL_ROLES = ("elf", "map")      # not config: it can contain credentials, for example of a network
SINGLE_ROLES = ("app", "app-hex", "factory", "sbom")   # also attached as single files
# At the start of the notes of a release that this workflow made. Invisible on the page of the release.
MARK = re.compile(r"<!-- firmware-release ([0-9a-f]{40}) -->")
AUTHOR = "github-actions[bot]"        # of everything that is made with the token of a workflow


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


def found_release(tag: str) -> Optional[Dict[str, Any]]:
    """The release with this tag, also when it is a draft. None: there is no such release."""
    command = ["gh", "release", "view", tag, "--json", "isDraft,body,author,assets"]
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise firmware.Failure(f"The release {tag} could not be read: {exc}.", "Release") from exc
    if done.returncode:
        if "release not found" in done.stderr.splitlines():
            return None
        raise firmware.Failure(f"The release {tag} could not be read: {done.stderr.strip()}", "Release")
    return json.loads(done.stdout)


def mark_of(found: Dict[str, Any]) -> Optional[str]:
    """The commit in the mark of this workflow. None: somebody else made the release.

    Generated notes contain titles of pull requests, which strangers write. So the mark counts only at the start,
    and only in a release that a workflow made.
    """
    mark = MARK.match(found["body"] or "")
    return mark[1] if mark and found["author"]["login"] == AUTHOR else None


def missing_assets(tag: str, attached: List[Dict[str, Any]], assets: List[Path]) -> List[Path]:
    """What a published release still needs. A file that is there may be on devices already, so it never changes."""
    there = {asset["name"]: asset for asset in attached}
    broken = [path.name for path in assets if there.get(path.name, {}).get("state", "uploaded") != "uploaded"]
    if broken:
        raise firmware.Failure(f"The upload of {', '.join(broken)} to the published release {tag} was interrupted. Delete "
                               "this file from the release and run the job again.", "Release")
    different = [path.name for path in assets
                 if path.name in there and there[path.name].get("digest") != f"sha256:{firmware.sha256_file(path)}"]
    if different:
        raise firmware.Failure(f"The release {tag} is published and has other content in {', '.join(different)}. A published "
                               "file is never replaced, because devices may already run it. Release a new version.",
                               "Release")
    return [path for path in assets if path.name not in there]


def release_state(args: argparse.Namespace) -> None:
    """Decide what to do with the release: print none, own (unfinished draft), foreign (draft) or published."""
    assets = sorted(args.assets.iterdir())
    found = found_release(args.tag)
    commit = mark_of(found) if found else None
    draft = found is not None and found["isDraft"]
    if commit not in (None, args.commit):
        advice = "Delete it and run the job again." if draft else "Release a new version."
        raise firmware.Failure(f"The {'draft' if draft else 'published release'} {args.tag} belongs to commit {commit[:7]}. "
                               f"{advice}", "Release")
    if found and not draft:
        assets = missing_assets(args.tag, found["assets"], assets)
    if args.upload_list:
        args.upload_list.write_text("".join(f"{path.as_posix()}\n" for path in assets), encoding="utf-8", newline="\n")
    print("none" if not found else "published" if not draft else "own" if commit else "foreign")


def register(commands: Any) -> None:
    command = firmware.add_command(commands, "release", release, "check the packages of a run and make the release assets")
    command.add_argument("--in", dest="input", required=True, type=Path, metavar="DIR")
    command.add_argument("--out", required=True, type=Path, metavar="DIR")
    command.add_argument("--version", required=True, help="expected version; empty: from --tag")
    command.add_argument("--tag", required=True)
    command.add_argument("--commit", required=True)
    command.add_argument("--symbols", required=True, choices=("true", "false"))
    command = firmware.add_command(commands, "release-state", release_state,
                                   "decide what to do with the release on GitHub, which gh reads")
    command.add_argument("--tag", required=True)
    command.add_argument("--commit", required=True)
    command.add_argument("--assets", required=True, type=Path, metavar="DIR", help="files that the release has to contain")
    command.add_argument("--upload-list", type=Path, metavar="FILE", help="write the files to upload, one per line")
