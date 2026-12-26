"""Commands for ESP-IDF projects: size, version, signing and flash layout.

What a build really contains is read from its result, not from what was requested:
ESP-IDF ignores a target, a version or a signing option silently when the project
sets another one.
"""
from __future__ import annotations

import argparse
import re
import shutil
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional

import firmware


def read_build(build: Path, name: str) -> Dict[str, Any]:
    return firmware.read_json(build / name, "ESP-IDF build file")


# --- Files of the build ---------------------------------------------------------------------------

def build_path(args: argparse.Namespace) -> None:
    """The names of the app, the ELF file and the compiler differ between projects and chips."""
    value = read_build(args.build, "project_description.json").get(args.key)
    if not value:
        raise firmware.Failure(f"{args.build}/project_description.json has no {args.key}.", "Build")
    print(args.build / value)   # an absolute path stays as it is


def target(args: argparse.Namespace) -> None:
    built = firmware.read_config(args.sdkconfig).get("CONFIG_IDF_TARGET", "")
    if built != args.target:
        raise firmware.Failure(
            f"Requested {args.target}, but the project built {built or 'no known chip'}. Remove set(IDF_TARGET …) from "
            f"CMakeLists.txt or list only {built or 'the chip of the project'} in targets.", "Target")
    print(f"The project was built for {built}")


def simulation(args: argparse.Namespace) -> None:
    """The files that pytest-embedded reads, in the layout of the build directory."""
    flash = read_build(args.build, "flasher_args.json")
    config = firmware.read_config(args.build / "sdkconfig")
    project = read_build(args.build, "project_description.json")
    names = [*flash["flash_files"].values(), project["app_elf"], "project_description.json", "config/sdkconfig.json"]
    # "keep" or "detect" mean the flash chip on a board. The simulator has none, and would make
    # the flash just large enough for the files, too small for the partition table.
    if flash["flash_settings"]["flash_size"] in ("keep", "detect"):
        size = config.get("CONFIG_ESPTOOLPY_FLASHSIZE")
        if not size:
            raise firmware.Failure("The configuration has no CONFIG_ESPTOOLPY_FLASHSIZE.", "Simulation")
        old = flash["flash_settings"]["flash_size"]
        flash["flash_settings"]["flash_size"] = size
        flash["write_flash_args"] = [size if value == old else value for value in flash["write_flash_args"]]
    for name in names:
        source, copy = args.build / name, args.out / name
        if not source.is_file():
            raise firmware.Failure(f"The build has no file {name}.", "Simulation")
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, copy)
    firmware.write_json(args.out / "flasher_args.json", flash)
    print(f"{len(names) + 1} files for the simulation in {args.out}")


# --- Size --------------------------------------------------------------------------------------------

def size_idf(args: argparse.Namespace) -> None:
    space = firmware.smallest_app_partition(firmware.read_bytes(args.partition_table, "Partition table"))
    used = len(firmware.read_bytes(args.app, "App image")) + args.signature_bytes
    if used > space:
        signed = f" with its signature of {args.signature_bytes} bytes" if args.signature_bytes else ""
        raise firmware.Failure(f"The app has {used} bytes{signed}, the smallest app partition {space}.", "Size")
    regions = [{"name": "APP", "used": used, "total": space}]
    try:
        # A total of 0 means that ESP-IDF knows no limit, as for code in flash. APP covers that.
        regions += [{"name": entry["name"], "used": entry["used"], "total": entry["total"]}
                    for entry in firmware.read_json(args.json, "Size report")["layout"]]
    except (KeyError, TypeError) as exc:
        raise firmware.Failure(f"{args.json} is not the output of: idf.py size --format json2.", "Size") from exc
    for region in regions:
        print(f"{region['name']}: {region['used']} of {region['total'] or 'unknown'} bytes")
    firmware.save_regions(args.out, regions)


# --- Version -------------------------------------------------------------------------------------------

def app_info(args: argparse.Namespace) -> None:
    """The app descriptor (esp_app_desc_t) stands behind the image header and the first segment header."""
    data = firmware.read_bytes(args.app, "App image")
    if len(data) < 176 or struct.unpack_from("<I", data, 32)[0] != 0xABCD5432:
        raise firmware.Failure(f"{args.app} is not an app image of ESP-IDF: it has no app descriptor.", "Version")
    version, name, framework = (data[start:start + 32].split(b"\0")[0].decode("utf-8", "replace")
                                for start in (48, 80, 144))
    print(f"Project {name}, version {version}, ESP-IDF {framework}")
    if version != args.expect_version:
        raise firmware.Failure(f"The image reports version {version}, expected {args.expect_version}. Remove PROJECT_VER "
                               "from CMakeLists.txt and turn off CONFIG_APP_PROJECT_VER_FROM_CONFIG.", "Version")


# --- Signing --------------------------------------------------------------------------------------------

# Option of ESP-IDF -> what it makes the device ask for. No template can do these two yet
PROTECTIONS = {"CONFIG_SECURE_BOOT": "Secure Boot", "CONFIG_SECURE_FLASH_ENC_ENABLED": "flash encryption"}


def check_protection(config: Dict[str, str], release: str, protections: Dict[str, str], advice: str) -> None:
    """A release stops if a device would ask for more than the template does. Another build gets a warning."""
    active = [f"{text} ({option})" for option, text in protections.items() if config.get(option) == "y"]
    if active:
        message = (f"The configuration turns on {', '.join(active)}, but {advice} No template supports Secure Boot or "
                   "flash encryption yet.")
        if release == "true":
            raise firmware.Failure(message, "Signing")
        firmware.warning(f"{message} A release build stops here.", "Signing")


def signature_scheme(config: Dict[str, str]) -> Optional[str]:
    """What the device expects. None: no signature check in the firmware."""
    def enabled(name: str) -> bool:
        return config.get(f"CONFIG_SECURE_{name}") == "y"

    if not enabled("SIGNED_APPS"):
        return None
    if enabled("SIGNED_APPS_ECDSA_SCHEME"):
        raise firmware.Failure("The project uses app signing version 1 (CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME). This "
                               "template signs version 2 only. Set the minimum chip revision to 3.0 "
                               "(CONFIG_ESP32_REV_MIN_3) and CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME=y.", "Signing")
    if enabled("SIGNED_APPS_RSA_SCHEME"):
        return "esp-v2-rsa3072"
    if enabled("SIGNED_APPS_ECDSA_V2_SCHEME"):
        if enabled("BOOT_ECDSA_KEY_LEN_256_BITS"):
            return "esp-v2-ecdsa-p256"
        if enabled("BOOT_ECDSA_KEY_LEN_384_BITS"):
            return "esp-v2-ecdsa-p384"
        raise firmware.Failure("The project uses an ECDSA key of 192 bits, which is too weak. Set "
                               "CONFIG_SECURE_BOOT_ECDSA_KEY_LEN_256_BITS=y.", "Signing")
    raise firmware.Failure("The configuration builds signed apps with a scheme that this template does not know.",
                           "Signing")


def signing(args: argparse.Namespace) -> None:
    config = firmware.read_config(args.sdkconfig)
    check_protection(config, args.release, PROTECTIONS, "this template signs only the app. Turn it off.")
    if not args.key_type and args.release == "false" and config.get("CONFIG_SECURE_SIGNED_APPS") == "y":
        # A development build is not published, so it may go on. The state keeps it out of a release.
        firmware.warning("The firmware accepts only signed apps, but signing-public-key is empty. "
                         "A release build stops here.", "Signing")
        state, scheme = "dev", None
    else:
        state, scheme = ("unsigned" if args.key_type else "none"), signature_scheme(config)
        if scheme and not args.key_type:
            raise firmware.Failure("The firmware accepts only signed apps, but signing-public-key is empty.", "Signing")
        if args.key_type:
            check_key(config, scheme, args.key_type)
    print(f"Signing: {state}" + (f", the device expects {scheme}" if scheme else ""))
    firmware.write_output("state", state)
    firmware.write_output("scheme", scheme or "")


def check_key(config: Dict[str, str], scheme: Optional[str], key_type: str) -> None:
    if not scheme:
        raise firmware.Failure("signing-public-key is set, but the configuration does not build signed apps. Add "
                               "CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT=y and CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n.",
                               "Signing")
    if config.get("CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES") == "y":
        raise firmware.Failure("The build signs the app itself. Set CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n, so that "
                               "only the job Sign needs the key.", "Signing")
    if firmware.SCHEMES[scheme] != key_type:
        option = "RSA_SCHEME" if scheme == "esp-v2-rsa3072" else "ECDSA_V2_SCHEME"
        raise firmware.Failure(f"signing-public-key is {key_type}, but the firmware expects {firmware.SCHEMES[scheme]} "
                               f"(CONFIG_SECURE_SIGNED_APPS_{option}). Use a key of that type or change the scheme.",
                               "Signing")


# --- Flash layout ----------------------------------------------------------------------------------------

def flash_args(args: argparse.Namespace) -> None:
    """Offset and file of each part, for esptool merge-bin."""
    package = firmware.load_package(args.dir)
    replaced = {}
    for text in args.replace:
        role, separator, path = text.partition("=")
        if not separator or not firmware.select_files(package, role):
            raise firmware.WrongCall(f"--replace {text}: expected ROLE=PATH with a role of the package")
        replaced[role] = path
    parts = [entry for entry in package["files"] if entry["offset"] and entry["role"] != "factory"]
    for entry in sorted(parts, key=lambda entry: int(entry["offset"], 0)):
        print(entry["offset"])
        print(replaced.get(entry["role"], args.dir / entry["name"]))


# --- Component manager --------------------------------------------------------------------------------------

def lock_content(text: str) -> str:
    """dependencies.lock without what the component manager writes for each chip and version of ESP-IDF.

    That is the chip, the version of ESP-IDF, and the version of the file format at its end.
    """
    return re.sub(r"^((?:target|version):.*\n?|  idf:\n(?:    .*\n?)*)", "", text.replace("\r\n", "\n"), flags=re.M)


def locks(args: argparse.Namespace) -> None:
    """Warn when the build used other components than the committed lock files say."""
    project = firmware.project_dir()
    committed = set(firmware.git(project, "ls-files", "--", "dependencies.lock*").split())
    changed: List[Path] = []
    for path in sorted(project.glob("dependencies.lock*")):
        content = lock_content(firmware.read_text(path))
        if path.name in committed:
            if content == lock_content(firmware.git(project, "show", f"HEAD:./{path.name}")):
                print(f"{path.name}: unchanged")
                continue
            problem = "The build changed {0}, so it used other components than the repository says."
        elif re.search(r"^  \S+:$", content, re.M):
            problem = "{0} is not in the repository, so each build can use other versions of the components."
        else:
            continue   # the project uses no component of the registry
        changed.append(path)
        firmware.warning(f"{problem.format(path.name)} Commit the new file, it is in the artifact with the reports.",
                         "Components")
    for path in changed:
        args.out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, args.out / path.name)


# --- Command line -------------------------------------------------------------------------------------------

def register(commands: Any) -> None:
    add = firmware.add_command

    command = add(commands, "esp-build-path", build_path, "print the path of the app, the ELF file or the compiler")
    command.add_argument("--build", required=True, type=Path, metavar="DIR")
    command.add_argument("key", choices=("app_bin", "app_elf", "c_compiler"))

    command = add(commands, "esp-target", target, "check for which chip an ESP-IDF project was built")
    command.add_argument("--sdkconfig", required=True, type=Path, metavar="FILE")
    command.add_argument("--target", required=True, metavar="CHIP")

    command = add(commands, "esp-simulation", simulation, "collect the files of an ESP-IDF build for the simulator")
    command.add_argument("--build", required=True, type=Path, metavar="DIR")
    command.add_argument("--out", required=True, type=Path, metavar="DIR")

    command = add(commands, "size-idf", size_idf, "add the memory use of an ESP-IDF build to size.json")
    command.add_argument("--json", required=True, type=Path, metavar="FILE", help="from idf.py size --format json2")
    command.add_argument("--app", required=True, type=Path, metavar="FILE")
    command.add_argument("--partition-table", required=True, type=Path, metavar="FILE")
    command.add_argument("--signature-bytes", type=int, default=0, metavar="N",
                         help="what the signature adds to an app that is signed later")
    command.add_argument("--out", required=True, type=Path, metavar="FILE")

    command = add(commands, "esp-app-info", app_info, "check the version in an app image of ESP-IDF")
    command.add_argument("--app", required=True, type=Path, metavar="FILE")
    command.add_argument("--expect-version", required=True, metavar="VERSION")

    command = add(commands, "esp-signing", signing, "check that the configuration fits the signing key")
    command.add_argument("--sdkconfig", required=True, type=Path, metavar="FILE")
    command.add_argument("--key-type", required=True, choices=("", *sorted(set(firmware.SCHEMES.values()))),
                         help="from plan; empty: signing was not requested")
    command.add_argument("--release", required=True, choices=("true", "false"))

    command = add(commands, "esp-flash-args", flash_args, "print offset and path of each flash part of a package")
    command.add_argument("--dir", required=True, type=Path)
    command.add_argument("--replace", action="append", default=[], metavar="ROLE=PATH")

    command = add(commands, "esp-locks", locks, "compare dependencies.lock with the committed file")
    command.add_argument("--out", required=True, type=Path, metavar="DIR", help="for the lock files that differ")
