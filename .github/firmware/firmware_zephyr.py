"""Commands of zephyr-build.yml: project check, version, SDK, bootloader and signing.

What a bootloader accepts is read from the finished build and not from the inputs: the
build is green as well when MCUboot contains the development key of its own repository.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import firmware
from firmware import Failure

MANIFEST_EXAMPLE = """\
manifest:
  remotes:
    - name: zephyrproject-rtos
      url-base: https://github.com/zephyrproject-rtos
  projects:
    - name: zephyr
      remote: zephyrproject-rtos
      revision: v4.5.1
      import:
        name-allowlist: [cmsis_6, hal_stm32]"""


# --- Project, before a build starts -------------------------------------------------------------

def check_revisions(manifest: Path) -> None:
    """A branch as revision builds something else tomorrow, and the caches would not notice it."""
    for revision in re.findall(r"^[^#\n]*?\brevision:\s*[\"']?([^\s\"',}]+)", firmware.read_text(manifest), re.M):
        if not re.fullmatch(r"[0-9a-f]{40}|.*\d+\.\d+.*", revision):
            firmware.warning(f'{manifest.name} uses the revision "{revision}", which is neither a tag nor a commit. '
                             "The same source can then give another firmware.", "West manifest")


def check_project(args: argparse.Namespace) -> None:
    del args
    root = firmware.workspace()
    given = firmware.text_input("project-path") or "."
    project = firmware.resolve_path(given, root, root, "project-path")
    name = firmware.text_input("west-manifest") or "west.yml"
    if not (project / name).is_file():
        raise Failure(f"{given} has no {name}. The template takes the version of Zephyr from this file. "
                      f"Example:\n{MANIFEST_EXAMPLE}", "West manifest")
    check_revisions(firmware.resolve_path(name, project, root, "west-manifest"))

    app_name = firmware.text_input("application-path") or "app"
    app = firmware.resolve_path(app_name, project, root, "application-path")
    if not (app / "CMakeLists.txt").is_file():
        raise Failure(f"application-path {app_name} has no CMakeLists.txt. It must be the directory of the "
                      "application, with CMakeLists.txt and prj.conf.", "Application")
    for config in firmware.json_list(firmware.text_input("configs") or '["default"]', "configs"):
        if config != "default" and not (app / f"{config}.conf").is_file():
            raise Failure(f'configs contains "{config}", but {app_name}/{config}.conf does not exist.', "Application")
    toolchains()
    if firmware.text_input("signing-public-key") and firmware.text_input("mcuboot") != "true":
        raise Failure("signing-public-key is set, but mcuboot is false. The signature is checked by the bootloader, "
                      "so set mcuboot: true.", "Signing")


def toolchains() -> List[str]:
    names = firmware.json_list(firmware.text_input("toolchains"), "toolchains")
    for name in names:
        if not re.fullmatch(r"[a-z0-9_-]+", name):
            raise Failure(f'toolchains contains "{name}", which is not allowed (pattern [a-z0-9_-]+).', "Input")
    if not names:
        raise Failure("toolchains is an empty list. Name at least one, for example arm-zephyr-eabi.", "Input")
    return names


# --- Version --------------------------------------------------------------------------------------

def write_version(args: argparse.Namespace) -> None:
    """The VERSION file is the only way that also reaches the image version of MCUboot."""
    if not firmware.VERSION.fullmatch(args.version):
        raise Failure(f"{args.version} is not a version like 1.4.0 or 1.4.0-rc.1.", "Version")
    numbers, _, suffix = args.version.partition("-")
    major, minor, patch = numbers.split(".")
    args.file.write_text(f"VERSION_MAJOR = {major}\nVERSION_MINOR = {minor}\nPATCHLEVEL = {patch}\nVERSION_TWEAK = 0\n"
                         f"EXTRAVERSION = {suffix}".rstrip() + "\n", encoding="utf-8", newline="\n")


def check_version(args: argparse.Namespace) -> None:
    found = re.search(r'^#define\s+APP_VERSION_STRING\s+"(.*)"', firmware.read_text(args.header, "Version header"), re.M)
    if not found or found[1] != args.expect_version:
        raise Failure(f"The build has the version {found[1] if found else 'none'}, expected "
                      f"{args.expect_version}. Do not set APP_VERSION_* in CMakeLists.txt or build-args.", "Version")
    print(f"The build has the version {found[1]}")


# --- SDK --------------------------------------------------------------------------------------------

def release_checksums(address: str, dest: Path) -> Dict[str, str]:
    file = dest / "sha256.sum"
    firmware.download(f"{address}/sha256.sum", file)
    lines = (line.split() for line in firmware.read_text(file).splitlines())
    return {parts[1].lstrip("*"): parts[0] for parts in lines if len(parts) == 2}


def sdk(args: argparse.Namespace) -> None:
    """Without --dest: the cache key. With --dest: load the SDK and the toolchains of the input."""
    version, table = args.version.strip(), firmware.read_json(firmware.HERE / "tools.json")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise Failure(f"{version} is not a version of the Zephyr SDK.", "Zephyr SDK")
    if version.startswith("0."):
        raise Failure(f"This version of Zephyr needs the SDK {version}, which is built differently. "
                      "The template supports Zephyr 4.4 and later.", "Zephyr SDK")
    known = version in table["zephyr-sdk"]["versions"]
    names = [f"zephyr-toolchain-{name}" for name in toolchains()]
    if known:
        for name in names:
            if version not in table.get(name, {"versions": {}})["versions"]:
                able = [tool.removeprefix("zephyr-toolchain-") for tool in table if tool.startswith("zephyr-toolchain-")]
                raise Failure(f"toolchains: the Zephyr SDK {version} has no {name.removeprefix('zephyr-toolchain-')}. "
                              f"It has: {', '.join(able)}.", "Zephyr SDK")
    if not args.dest:
        sums = [firmware.find_tool(name, version).sha256 for name in ("zephyr-sdk", *names)] if known else []
        joined = hashlib.sha256("".join(sums).encode()).hexdigest()[:16]
        # Nobody has checked an archive that is not in the table, so it must not get into a cache
        firmware.write_output("sdk-key", f"firmware-dl/zephyr-sdk/{version}/{joined}" if known else "")
        firmware.write_output("sdk-version", version)
        return
    args.dest.mkdir(parents=True, exist_ok=True)
    wanted = {sdk_file(version), *(toolchain_file(name.removeprefix("zephyr-toolchain-")) for name in names)}
    for path in args.dest.iterdir():
        # The workflow unpacks every archive in here, so nothing may stay that is not checked below
        if path.name not in wanted:
            path.unlink()
    if known:
        for name in ("zephyr-sdk", *names):
            firmware.fetch(name, version, args.dest)
        return
    firmware.warning(f"Zephyr SDK {version} is not in tools.json. It was checked only against the checksum file of "
                     "the same release.", "Zephyr SDK")
    address = f"https://github.com/{table['zephyr-sdk']['repository']}/releases/download/v{version}"
    sums = release_checksums(address, args.dest)
    for file in sorted(wanted):
        if file not in sums:
            raise Failure(f"The release {version} of the Zephyr SDK has no {file}.", "Zephyr SDK")
        firmware.download(f"{address}/{file}", args.dest / file)
        if firmware.sha256_file(args.dest / file) != sums[file]:
            raise Failure(f"{file} does not have the checksum in sha256.sum of its release.", "Zephyr SDK")
        print(f"{file}: OK")


def sdk_file(version: str) -> str:
    return f"zephyr-sdk-{version}_linux-x86_64_minimal.tar.xz"


def toolchain_file(name: str) -> str:
    return f"toolchain_gnu_linux-x86_64_{name}.tar.xz"


# --- Reading a build -----------------------------------------------------------------------------------

def domains(build: Path) -> "tuple[str, List[str]]":
    """(application, all images) of a sysbuild directory."""
    text = firmware.read_text(build / "domains.yaml", "Image list")
    default = re.search(r"^default:\s*(\S+)", text, re.M)
    names = re.findall(r"^\s*-\s+name:\s*(\S+)", text, re.M)
    if not default or default[1] not in names:
        raise Failure(f"{build / 'domains.yaml'} does not name the application.", "Build")
    return default[1], names


def compiled_key(image: Path) -> bytes:
    """The only public key inside a bootloader, from the C file that MCUboot generates out of the key file."""
    more = sorted(file.name for file in (image / "zephyr").glob("autogen-pubkey-*.c"))
    if more:   # MCUboot accepts a list of keys, and an image that fits any of them
        raise Failure(f"The bootloader trusts {len(more) + 1} keys, only that of signing-public-key is allowed. "
                      f"Remove the others from {KEY_OPTION}.", "Signing")
    text = firmware.read_text(image / "zephyr" / "autogen-pubkey.c", "Key of the bootloader")
    found = re.search(r"_pub_key\[\]\s*=\s*\{(.*?)\}", text, re.S)
    if not found:
        raise Failure(f"{image} contains no public key.", "Signing")
    return bytes(int(value, 16) for value in re.findall(r"0x([0-9a-fA-F]{2})\b", found[1]))


def development_keys(mcuboot: Path) -> Dict[bytes, str]:
    """Public key -> file, for the key pairs that everybody can read in the repository of MCUboot."""
    # Files with only a public key are there, too, for tests
    files = [file for file in sorted(mcuboot.glob("root-*.pem")) if "PRIVATE KEY" in firmware.read_text(file)]
    if not files:
        raise Failure(f"{mcuboot} has no root-*.pem, so a development key cannot be recognised.", "Signing")
    keys = {}
    for file in files:
        done = subprocess.run(["openssl", "pkey", "-in", file.name, "-pubout", "-outform", "DER"], cwd=mcuboot,
                              capture_output=True, timeout=60)
        if done.returncode:
            raise Failure(f"openssl cannot read {file}: {done.stderr.decode(errors='replace').strip()}", "Signing")
        keys[done.stdout] = file.name
    return keys


SIGN_OPTIONS = {"--version": "version", "--header-size": "header-size", "--slot-size": "slot-size", "--align": "align"}


def sign_parameters(ninja: Path) -> Dict[str, str]:
    """What the build passed to imgtool. The values depend on the board and on the version of Zephyr."""
    text = firmware.read_text(ninja, "Build file")
    calls = re.findall(r"imgtool(?:\.py)?\"? sign ((?:(?!&&).)*)", text)
    found: Optional[Dict[str, str]] = None
    for call in calls:
        words = iter(shlex.split(re.sub(r"\$(.)", r"\1", call)))
        values = {}
        for word in words:
            if word in SIGN_OPTIONS:
                values[SIGN_OPTIONS[word]] = next(words, "")
            elif word == "--key":
                next(words, "")
            elif word.startswith("-"):
                raise Failure(f"The build signs with the option {word}, which the signing job does not know. Remove the "
                              "MCUboot option that sets it (CONFIG_MCUBOOT_*, SB_CONFIG_MCUBOOT_MODE_*).", "Signing")
        if values.keys() != set(SIGN_OPTIONS.values()) or found not in (None, values):
            raise Failure(f"The signing parameters in {ninja} are not complete, or they differ between files.", "Signing")
        found = values
    if found is None:
        raise Failure(f"{ninja} does not sign the application, so the signing parameters are not known.", "Signing")
    firmware.check_shape(found, firmware.SIGNING_PARAMETERS, "Signing parameters")
    return found


# --- Bootloader and signing ---------------------------------------------------------------------------

KEY_OPTION = "CONFIG_BOOT_SIGNATURE_KEY_FILE"
# With these modes MCUboot always checks the image that it starts, and does not read CONFIG_BOOT_VALIDATE_SLOT0
# (loader.c of MCUboot in Zephyr 4.4.3 and 4.5.1). In all others that option decides.
MODES_THAT_ALWAYS_CHECK = ("CONFIG_BOOT_DIRECT_XIP", "CONFIG_BOOT_RAM_LOAD")
# With these options MCUboot trusts what the device stores, also when the image still contains a compiled key
KEYS_OF_THE_DEVICE = ("CONFIG_BOOT_HW_KEY", "CONFIG_BOOT_BUILTIN_KEY")


def check_key_use(config: Dict[str, str]) -> None:
    """The right key in the bootloader is worth nothing if the bootloader does not use it."""
    for option in KEYS_OF_THE_DEVICE:
        if config.get(option) == "y":
            raise Failure("The bootloader takes its key from the device and not from signing-public-key. "
                          f"Remove {option} from sysbuild/mcuboot.conf of the application.", "Bootloader")
    needed = {"CONFIG_BOOT_SIGNATURE_TYPE_ECDSA_P256": "does not check a signature with the key of signing-public-key"}
    if not any(config.get(mode) == "y" for mode in MODES_THAT_ALWAYS_CHECK):
        needed["CONFIG_BOOT_VALIDATE_SLOT0"] = "does not check the signature of the application at each start"
    for option, problem in needed.items():
        if config.get(option) != "y":
            raise Failure(f"The bootloader {problem}. Set {option}=y in sysbuild/mcuboot.conf of the application.",
                          "Bootloader")


def check_bootloader(args: argparse.Namespace) -> None:
    """The bootloader with the public key must be the one of the complete build in everything else."""
    expected, built = (firmware.read_config(path / "zephyr" / ".config") for path in (args.expected, args.built))
    wrong = [f"{name}: {expected.get(name, 'not set')} became {built.get(name, 'not set')}"
             for name in sorted(expected.keys() | built.keys())
             if name != KEY_OPTION and expected.get(name) != built.get(name)]
    check_key_use(built)
    if built.get(KEY_OPTION) != args.public_key:
        raise Failure(f"The bootloader must trust only the key of signing-public-key, but the project sets {KEY_OPTION}="
                      f"{built.get(KEY_OPTION, '')}. Remove this line, for example from sysbuild/mcuboot.conf.", "Bootloader")
    if wrong:
        raise Failure("The bootloader with your public key has another configuration than the one of the build. Put "
                      f"options of MCUboot into sysbuild/mcuboot.conf of the application. {'; '.join(wrong[:10])}.",
                      "Bootloader")
    trees = [firmware.read_text(path / "zephyr" / "zephyr.dts", "Devicetree") for path in (args.expected, args.built)]
    if trees[0] != trees[1]:
        raise Failure("The bootloader with your public key has another devicetree than the one of the build. Put changes "
                      "for MCUboot into sysbuild/mcuboot.overlay of the application.", "Bootloader")
    print("Both bootloaders differ in the key only")


def signing_state(build: Path, wanted: bool, public_key: Optional[Path], mcuboot: Path) -> str:
    app, images = domains(build / "main")
    config = firmware.read_config(build / "main" / app / "zephyr" / ".config")
    if config.get("CONFIG_TFM_BL2") == "y":
        # Trusted Firmware-M builds its own MCUboot, which none of the checks below sees
        if public_key:
            raise Failure("This board starts through Trusted Firmware-M, which has a bootloader of its own. "
                          "signing-public-key has no effect on it. Leave it empty.", "Signing")
        return "dev"
    if "mcuboot" not in images and config.get("CONFIG_BOOTLOADER_MCUBOOT") != "y":
        if wanted:
            raise Failure("mcuboot is true, but the build contains no MCUboot. Remove SB_CONFIG_BOOTLOADER_* from "
                          "sysbuild.conf and build-args.", "Signing")
        return "none"
    if not wanted:
        raise Failure("The build contains MCUboot, but the input mcuboot is false. Set mcuboot: true, so that the key is "
                      "checked. Remove SB_CONFIG_BOOTLOADER_MCUBOOT from sysbuild.conf and build-args: in sysbuild.conf "
                      "it also breaks Twister on native_sim.", "Signing")
    if "mcuboot" not in images:
        raise Failure("The application expects MCUboot, but the build does not contain it. Remove "
                      "CONFIG_BOOTLOADER_MCUBOOT from prj.conf, the input mcuboot sets it.", "Signing")
    if not public_key:
        return "dev"
    _, key = firmware.parse_public_key(firmware.read_text(public_key, "Public key"))
    public = development_keys(mcuboot).get(key)
    if public:
        raise Failure(f"signing-public-key is the development key {public} of MCUboot. Everybody has its private key.",
                      "Signing")
    check_key_use(firmware.read_config(build / "mcuboot" / "zephyr" / ".config"))
    if compiled_key(build / "mcuboot") != key:
        raise Failure("The bootloader contains another key than signing-public-key.", "Signing")
    return "unsigned"


def check_signing(args: argparse.Namespace) -> None:
    state = signing_state(args.build, args.mcuboot == "true", args.expect_public_key, args.mcuboot_source)
    if state == "unsigned":
        app, _ = domains(args.build / "main")
        parameters = sign_parameters(args.build / "main" / app / "build.ninja")
        firmware.write_json(args.out, parameters)
        print(f"Signing parameters: {firmware.compact(parameters)}")
    if state == "dev":
        firmware.warning("The bootloader accepts a key that is not secret. Set signing-public-key.", "Signing")
    print(f"Signing state: {state}")
    firmware.write_output("state", state)


def print_parameters(args: argparse.Namespace) -> None:
    parameters = firmware.load_package(args.dir)["signing"]["parameters"]
    if not parameters:
        raise Failure("The package has no signing parameters. It was not built for MCUboot.", "Signing")
    for name, value in parameters.items():
        firmware.write_output(name, value)


# --- Static analysis ------------------------------------------------------------------------------------

def preprocess(args: argparse.Namespace) -> None:
    """Lets the compiler of the build expand every file, for cppcheck.

    cppcheck cannot do it itself: it does not know -imacros, by which Zephyr passes the configuration,
    and it gives up at the macros of the devicetree. The compiler keeps the comments and the names of
    the files. So findings and "cppcheck-suppress" still belong to the right line.
    """
    extra = ("-include", str(firmware.HERE / "zephyr-analysis.h"))
    for number, entry in enumerate(firmware.read_json(args.input, "Compilation database")):
        words, command = iter(shlex.split(entry["command"])), []
        for word in words:
            if word in ("-o", "-MF", "-MT", "-MQ"):
                next(words, "")
            elif word not in ("-c", "-MD", "-MMD"):
                command.append(word)
        target = args.out / str(number) / Path(entry["file"]).name
        target.parent.mkdir(parents=True)
        done = subprocess.run([*command, *extra, "-E", "-C", "-o", str(target.resolve())], cwd=entry["directory"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=300)
        if done.returncode:
            raise Failure(f"{entry['file']} cannot be preprocessed: {done.stderr.strip()}", "Static analysis")
        # cppcheck overlooks a line marker with the flags of GCC and reports the wrong file and line then
        target.write_bytes(re.sub(rb'^(# \d+ ".*")( \d)+\r?$', rb"\1", target.read_bytes(), flags=re.M))


# --- Messages for a failed build ------------------------------------------------------------------------

def explain(args: argparse.Namespace) -> None:
    """Always fails: names the cause that the log shows, otherwise its last lines."""
    text = firmware.read_text(args.log, "Build log")
    board = os.environ.get("MATRIX_TARGET", "")
    if re.search(r"No board named '|Invalid BOARD; see above|Board qualifiers `|Invalid board (?:revision|qualifiers)", text):
        raise Failure(f"Zephyr does not know the board {board}. The names have the form board/soc, for example "
                      "nucleo_f767zi/stm32f767xx. The list: west boards. The log shows similar names.", "Board")
    compiler = re.search(r"C compiler (\S+?)/gnu/([\w-]+)/bin/\S+ not found", re.sub(r"\s+", " ", text))
    if compiler:
        raise Failure(f"The board {board} needs the toolchain {compiler[2]}. Add it to toolchains: "
                      f'\'["{compiler[2]}"]\'.', "Toolchain")
    last = [line for line in text.splitlines() if line.strip()][-8:]
    raise Failure("west build failed. The end of its output:\n" + "\n".join(last), "Build")


def register(commands: Any) -> None:
    firmware.add_command(commands, "zephyr-project", check_project, "check the manifest, the application and the inputs")

    command = firmware.add_command(commands, "zephyr-version", write_version, "write the file VERSION")
    command.add_argument("--version", required=True)
    command.add_argument("--file", required=True, type=Path)

    command = firmware.add_command(commands, "zephyr-app-version", check_version, "compare the version in the firmware")
    command.add_argument("--header", required=True, type=Path, help="app_version.h of the build")
    command.add_argument("--expect-version", required=True)

    command = firmware.add_command(commands, "zephyr-sdk", sdk, "make the cache key of the SDK, or load it")
    command.add_argument("--version", required=True, help="content of SDK_VERSION of Zephyr")
    command.add_argument("--dest", type=Path, metavar="DIR")

    command = firmware.add_command(commands, "zephyr-preprocess", preprocess, "let the compiler expand files for cppcheck")
    command.add_argument("--in", dest="input", required=True, type=Path, help="compile_commands.json")
    command.add_argument("--out", required=True, type=Path, metavar="DIR", help="must not exist yet")

    command = firmware.add_command(commands, "zephyr-explain", explain, "say why west build failed")
    command.add_argument("--log", required=True, type=Path)

    command = firmware.add_command(commands, "zephyr-bootloader", check_bootloader, "compare two builds of MCUboot")
    command.add_argument("--expected", required=True, type=Path, metavar="DIR", help="MCUboot of the complete build")
    command.add_argument("--built", required=True, type=Path, metavar="DIR", help="MCUboot with the public key")
    command.add_argument("--public-key", required=True, metavar="FILE", help="as it is written in the configuration")

    command = firmware.add_command(commands, "zephyr-signing", check_signing, "read from the build which key it accepts")
    command.add_argument("--build", required=True, type=Path, metavar="DIR")
    command.add_argument("--mcuboot", required=True, choices=("true", "false"), help="the input mcuboot")
    command.add_argument("--mcuboot-source", type=Path, default=Path("bootloader/mcuboot"), metavar="DIR")
    command.add_argument("--expect-public-key", type=Path, metavar="FILE")
    command.add_argument("--out", required=True, type=Path, help="file for the signing parameters")

    command = firmware.add_command(commands, "signing-parameters", print_parameters, "read them from firmware.json")
    command.add_argument("--dir", required=True, type=Path)
