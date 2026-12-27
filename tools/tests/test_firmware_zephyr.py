"""Tests for the Zephyr commands of the firmware tool (.github/firmware/firmware_zephyr.py).

Each rule that refuses something is shown to refuse it. The texts of build files are copied
from builds with Zephyr v4.5.1 and shortened. That they still look like this is shown by
demo-zephyr.yml, which runs the same commands on complete builds.

Run:  python3 -I -X utf8 tools/tests/test_firmware_zephyr.py   (needs openssl, no pytest)
      pytest tools/tests/                                      (also works)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))   # -I leaves the folder of the script out

from test_firmware import ROOT, Place, equal, firmware, key_text  # noqa: E402

MANIFEST = "manifest:\n  projects:\n    - name: zephyr\n      revision: v4.5.1\n"
CASES = []


def case(description):
    def add(function):
        CASES.append((description, function))
        return function
    return add


# --- Project -----------------------------------------------------------------------------------

def project(place, code=0, match="", **inputs):
    defaults = {"project_path": "fw", "west_manifest": "west.yml", "application_path": "app",
                "configs": '["default", "release"]', "toolchains": '["arm-zephyr-eabi"]', "mcuboot": "false"}
    return place.run("zephyr-project", code=code, match=match,
                     **{f"INPUT_{name.upper()}": value for name, value in {**defaults, **inputs}.items()})


def project_files(place):
    place.write("fw/west.yml", MANIFEST)
    place.write("fw/app/CMakeLists.txt")
    place.write("fw/app/release.conf")


@case("zephyr-project: a complete project passes without a message")
def project_good(place):
    project_files(place)
    equal(project(place).err, "")


@case("zephyr-project: a missing file is named before a build starts")
def project_missing(place):
    project_files(place)
    project(place, 1, "fw has no west-4.4.yml", west_manifest="west-4.4.yml")
    project(place, 1, "name-allowlist: [cmsis_6, hal_stm32]", west_manifest="west-4.4.yml")
    place.write("fw/src/main.c")
    project(place, 1, "application-path src has no CMakeLists.txt", application_path="src")
    project(place, 1, 'configs contains "debug", but app/debug.conf does not exist', configs='["debug"]')
    project(place, 1, "project-path", project_path="../other")


@case("zephyr-project: a branch as revision gives a warning, a tag or a commit does not")
def project_revision(place):
    project_files(place)
    for revision, warned in (("main", True), ("v4.5-branch", False), ("a" * 40, False), ("zephyr-v3.7.0-ncs1", False)):
        place.write("fw/west.yml", MANIFEST.replace("v4.5.1", revision))
        got = project(place)
        equal((revision, f'the revision "{revision}"' in got.err), (revision, warned))
    place.write("fw/west.yml", MANIFEST + "      # revision: main\n")
    equal(project(place).err, "")


@case("zephyr-project: inputs that cannot work together are refused")
def project_inputs(place):
    project_files(place)
    project(place, 1, "signing-public-key is set, but mcuboot is false", signing_public_key="x")
    project(place, signing_public_key="x", mcuboot="true")
    project(place, 1, 'toolchains contains "../x"', toolchains='["../x"]')
    project(place, 1, "toolchains is an empty list", toolchains="[]")


# --- Version --------------------------------------------------------------------------------------

@case("zephyr-version: the file VERSION")
def version(place):
    file = place.workspace / "VERSION"
    for given, extra in (("1.4.0", "EXTRAVERSION ="), ("2.0.1-rc.1", "EXTRAVERSION = rc.1")):
        place.run("zephyr-version", "--version", given, "--file", file)
        major, minor, patch = given.partition("-")[0].split(".")
        equal(file.read_text().splitlines(), [f"VERSION_MAJOR = {major}", f"VERSION_MINOR = {minor}",
                                              f"PATCHLEVEL = {patch}", "VERSION_TWEAK = 0", extra])
    place.run("zephyr-version", "--version", "1.4", "--file", file, code=1, match="1.4 is not a version")


@case("zephyr-app-version: another version in the firmware is refused")
def app_version(place):
    header = place.write("app_version.h", '#define APPVERSION 0x1\n#define APP_VERSION_STRING          "1.4.0-rc.1"\n')
    place.run("zephyr-app-version", "--header", header, "--expect-version", "1.4.0-rc.1")
    place.run("zephyr-app-version", "--header", header, "--expect-version", "1.4.0", code=1,
              match="has the version 1.4.0-rc.1, expected 1.4.0")
    place.run("zephyr-app-version", "--header", place.write("none.h"), "--expect-version", "1.4.0", code=1,
              match="has the version none")


# --- SDK --------------------------------------------------------------------------------------------

ARM, X86 = "zephyr-toolchain-arm-zephyr-eabi", "zephyr-toolchain-x86_64-zephyr-elf"
SDK_FILE = "zephyr-sdk-{}_linux-x86_64_minimal.tar.xz"
ARM_FILE = "toolchain_gnu_linux-x86_64_arm-zephyr-eabi.tar.xz"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def sdk_table():
    """A tools.json with one SDK, whose archives are small texts."""
    def entry(file):
        return {"repository": "o/sdk", "versions": {"1.0.1": {
            "url": f"https://example.com/{file}", "sha256": digest(file.encode()), "file": file}}}
    table = {"zephyr-sdk": entry(SDK_FILE.format("1.0.1")), ARM: entry(ARM_FILE)}
    return mock.patch.object(firmware, "read_json", lambda path, *rest: table)


def server(files):
    """Instead of the network: writes the content from files, otherwise the name of the file."""
    def download(url, target):
        name = url.rpartition("/")[2]
        target.write_bytes(files.get(name, name.encode()))
    return mock.patch.object(firmware, "download", download)


def sdk(place, version="1.0.1", toolchains='["arm-zephyr-eabi"]', load=True, **more):
    dest = ("--dest", place.workspace / "dl") if load else ()
    return place.run("zephyr-sdk", "--version", version, *dest, INPUT_TOOLCHAINS=toolchains, **more)


@case("zephyr-sdk: archives of a known version are loaded, checked and kept")
def sdk_known(place):
    with sdk_table(), server({}):
        sdk(place)
        equal(sorted(path.name for path in (place.workspace / "dl").iterdir()), sorted([SDK_FILE.format("1.0.1"), ARM_FILE]))
    with sdk_table(), server({name: b"loaded again" for name in (SDK_FILE.format("1.0.1"), ARM_FILE)}):
        sdk(place)   # nothing is loaded, otherwise its checksum would be wrong


@case("zephyr-sdk: a changed archive in the cache is loaded again, an unknown one is deleted")
def sdk_cache(place):
    place.write(f"dl/{ARM_FILE}", "changed")
    place.write("dl/toolchain_gnu_linux-x86_64_other.tar.xz", "unknown")
    with sdk_table(), server({}):
        sdk(place, match="wrong checksum and is loaded again")
        equal((place.workspace / "dl" / ARM_FILE).read_text(), ARM_FILE)
        equal(len(list((place.workspace / "dl").iterdir())), 2)


@case("zephyr-sdk: a wrong download is refused")
def sdk_wrong(place):
    with sdk_table(), server({ARM_FILE: b"wrong"}):
        sdk(place, code=1, match="expected " + digest(ARM_FILE.encode()))


@case("zephyr-sdk: the cache key depends on the version and on the toolchains")
def sdk_key(place):
    with sdk_table():
        equal(sdk(place, load=False).outputs, {"sdk-version": "1.0.1", "sdk-key": "firmware-dl/zephyr-sdk/1.0.1/" +
              digest((digest(SDK_FILE.format("1.0.1").encode()) + digest(ARM_FILE.encode())).encode())[:16]})
        equal(sdk(place, "9.0.0", load=False).outputs, {"sdk-version": "9.0.0", "sdk-key": ""})


@case("zephyr-sdk: an unknown version is checked against its release, with a warning")
def sdk_unknown(place):
    file = SDK_FILE.format("9.0.0")
    sums = f"{digest(file.encode())}  {file}\n{digest(ARM_FILE.encode())} *{ARM_FILE}\n"
    with sdk_table():
        with server({"sha256.sum": sums.encode()}):
            sdk(place, "9.0.0", match="Zephyr SDK 9.0.0 is not in tools.json")
        with server({"sha256.sum": sums.encode(), ARM_FILE: b"wrong"}):
            sdk(place, "9.0.0", code=1, match=f"{ARM_FILE} does not have the checksum")
        with server({"sha256.sum": b""}):
            sdk(place, "9.0.0", code=1, match="has no " + ARM_FILE)


@case("zephyr-sdk: a version or toolchain that cannot work is refused")
def sdk_refused(place):
    with sdk_table():
        sdk(place, "0.17.4", code=1, match="supports Zephyr 4.4 and later")
        sdk(place, "1.0/..", code=1, match="is not a version of the Zephyr SDK")
        sdk(place, toolchains='["x86_64-zephyr-elf"]', code=1, match="has no x86_64-zephyr-elf. It has: arm-zephyr-eabi.")


# --- Bootloader and signing ---------------------------------------------------------------------------

# Which images the bootloader accepts, and when it looks
KEY_USE = "CONFIG_BOOT_SIGNATURE_TYPE_ECDSA_P256=y\nCONFIG_BOOT_VALIDATE_SLOT0=y\n"
CONFIG = KEY_USE + 'CONFIG_BOOT_SWAP_USING_SCRATCH=y\nCONFIG_BOOT_SIGNATURE_KEY_FILE="{}"\n# CONFIG_BOOT_BANNER is not set\n'


@case("zephyr-bootloader: only the key file may differ, and it is the one of signing-public-key")
def bootloader(place):
    def write(name, config, dts="tree"):
        place.write(f"{name}/zephyr/.config", config)
        place.write(f"{name}/zephyr/zephyr.dts", dts)

    def run(code=0, match=""):
        place.run("zephyr-bootloader", "--expected", place.workspace / "a", "--built", place.workspace / "b",
                  "--public-key", "public.pem", code=code, match=match)

    write("a", CONFIG.format("ephemeral.pem"))
    write("b", CONFIG.format("public.pem"))
    run()
    write("b", CONFIG.format("public.pem").replace("SCRATCH", "MOVE"))
    run(1, "CONFIG_BOOT_SWAP_USING_SCRATCH: y became not set")
    write("b", CONFIG.format("public.pem"), "other tree")
    run(1, "another devicetree")
    # MCUboot accepts an image that fits any key in this list
    for keys in ("public.pem,other.pem", "other.pem,public.pem", "other.pem"):
        write("b", CONFIG.format(keys))
        run(1, f"the project sets CONFIG_BOOT_SIGNATURE_KEY_FILE={keys}. Remove")
    write("b", CONFIG.format("public.pem").replace("CONFIG_BOOT_SIGNATURE_KEY", "# CONFIG_BOOT_SIGNATURE_KEY"))
    run(1, "must trust only the key of signing-public-key")
    # Without a signature type MCUboot has no option for a key file at all, so the first message must be this one
    write("b", "CONFIG_BOOT_SIGNATURE_TYPE_NONE=y\n")
    run(1, "Set CONFIG_BOOT_SIGNATURE_TYPE_ECDSA_P256=y in sysbuild/mcuboot.conf")


NINJA = """build x: CUSTOM_COMMAND
  COMMAND = cd /w && /v/python -m west sign && /v/python /w/bootloader/mcuboot/scripts/imgtool.py sign --version 2.0.1+0 \
--header-size 0x200 --slot-size 0xc0000 --align 8 --key /t/ephemeral.pem /w/zephyr.bin /w/zephyr.signed.bin && \
/v/python /w/bootloader/mcuboot/scripts/imgtool.py sign --version 2.0.1+0 --header-size 0x200 --slot-size 0xc0000 \
--align 8 --key /t/ephemeral.pem /w/zephyr.hex /w/zephyr.signed.hex
"""


def der(pem):
    return subprocess.run(["openssl", "pkey", "-pubin", "-outform", "DER"], input=pem.encode(), check=True,
                          capture_output=True).stdout


def new_key():
    return subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"], check=True,
                          capture_output=True, text=True).stdout


def public(pem):
    return subprocess.run(["openssl", "pkey", "-pubout"], input=pem, check=True, capture_output=True, text=True).stdout


def sysbuild(place, images=("app",), config="", key="", ninja=NINJA, development="", bootloader=KEY_USE):
    build = "firmware-build"
    entries = "".join(f"  - name: {name}\n    build_dir: /w/{name}\n" for name in images)
    place.write(f"{build}/main/domains.yaml", f"default: app\nbuild_dir: /w\ndomains:\n{entries}flash_order:\n  - app\n")
    place.write(f"{build}/main/app/zephyr/.config", config)
    place.write(f"{build}/main/app/build.ninja", ninja)
    if key:
        place.write(f"{build}/mcuboot/zephyr/.config", bootloader)
        lines = ", ".join(f"0x{value:02x}" for value in der(key))
        place.write(f"{build}/mcuboot/zephyr/autogen-pubkey.c", f"const unsigned char ecdsa_pub_key[] = {{\n {lines},\n}};\n"
                    f"const unsigned int ecdsa_pub_key_len = {len(der(key))};\n")
    place.write("bootloader/mcuboot/root-ec-p256.pem", development or new_key())
    place.write("bootloader/mcuboot/root-ed25519-2-pub.pem", key_text("ed25519"))   # MCUboot has such a file, too


def signing(place, mcuboot, key="", code=0, match=""):
    options = ("--expect-public-key", place.write("public.pem", key)) if key else ()
    got = place.run("zephyr-signing", "--build", "firmware-build", "--mcuboot", mcuboot, "--out", place.root / "signing.json",
                    *options, code=code, match=match)
    return got.outputs.get("state")


def in_workspace(function):
    """The command gets relative paths in the workflow, too."""
    def run(place):
        before = os.getcwd()
        os.chdir(place.workspace)
        try:
            function(place)
        finally:
            os.chdir(before)
    run.__name__ = function.__name__
    return run


@case("zephyr-signing: an application without a bootloader needs no signature")
@in_workspace
def signing_none(place):
    sysbuild(place)
    equal(signing(place, "false"), "none")
    signing(place, "true", code=1, match="mcuboot is true, but the build contains no MCUboot")


@case("zephyr-signing: MCUboot without a key of the project is a development build")
@in_workspace
def signing_dev(place):
    sysbuild(place, ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n")
    equal(signing(place, "true", match="accepts a key that is not secret"), "dev")


@case("zephyr-signing: MCUboot that the workflow does not know about is refused")
@in_workspace
def signing_hidden(place):
    sysbuild(place, ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n")
    signing(place, "false", code=1, match="contains MCUboot, but the input mcuboot is false")
    sysbuild(place, ("app",), "CONFIG_BOOTLOADER_MCUBOOT=y\n")
    signing(place, "true", code=1, match="expects MCUboot, but the build does not contain it")


@case("zephyr-signing: a board with Trusted Firmware-M cannot use the key")
@in_workspace
def signing_tfm(place):
    sysbuild(place, ("app",), "CONFIG_TFM_BL2=y\n")
    equal(signing(place, "false", match="not secret"), "dev")
    signing(place, "true", key_text("ecdsa-p256"), code=1, match="starts through Trusted Firmware-M")


@case("zephyr-signing: with the public key in the bootloader, the parameters come from the build")
@in_workspace
def signing_unsigned(place):
    key = key_text("ecdsa-p256")
    sysbuild(place, ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n", key)
    equal(signing(place, "true", key), "unsigned")
    equal(json.loads((place.root / "signing.json").read_text()),
          {"version": "2.0.1+0", "header-size": "0x200", "slot-size": "0xc0000", "align": "8"})


@case("zephyr-signing: another key in the bootloader, and a key whose private half is public")
@in_workspace
def signing_wrong_key(place):
    images, config = ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n"
    private = new_key()
    sysbuild(place, images, config, public(private))
    signing(place, "true", key_text("ecdsa-p256"), code=1, match="contains another key than signing-public-key")
    sysbuild(place, images, config, public(private), development=private)
    signing(place, "true", public(private), code=1, match="is the development key root-ec-p256.pem of MCUboot")


@case("zephyr-signing: a second key in the bootloader is refused")
@in_workspace
def signing_second_key(place):
    key = key_text("ecdsa-p256")
    sysbuild(place, ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n", key)
    place.write("firmware-build/mcuboot/zephyr/autogen-pubkey-1.c", "const unsigned char ecdsa_pub_key_1[] = {};\n")
    signing(place, "true", key, code=1, match="The bootloader trusts 2 keys")


@case("zephyr-signing: a bootloader that does not use the key is refused")
@in_workspace
def signing_key_use(place):
    key = key_text("ecdsa-p256")

    def run(bootloader, code=0, match=""):
        sysbuild(place, ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n", key, bootloader=bootloader)
        return signing(place, "true", key, code=code, match=match)

    kind, start = KEY_USE.splitlines()
    off = "# {} is not set".format
    run(f"{off(kind[:-2])}\nCONFIG_BOOT_SIGNATURE_TYPE_NONE=y\n{start}\n", 1,
        "does not check a signature with the key of signing-public-key. Set CONFIG_BOOT_SIGNATURE_TYPE_ECDSA_P256=y in "
        "sysbuild/mcuboot.conf")
    unchecked = f"{kind}\n{off(start[:-2])}\n"
    # "Once" stores the result in the flash, where it can be changed like the application
    for mode in ("CONFIG_BOOT_SWAP_USING_OFFSET", "CONFIG_BOOT_UPGRADE_ONLY", "CONFIG_BOOT_FIRMWARE_LOADER",
                 "CONFIG_SINGLE_APPLICATION_SLOT_RAM_LOAD", "CONFIG_SINGLE_APPLICATION_SLOT=y\nCONFIG_BOOT_VALIDATE_SLOT0_ONCE"):
        run(f"{unchecked}{mode}=y\n", 1, "at each start. Set CONFIG_BOOT_VALIDATE_SLOT0=y in sysbuild/mcuboot.conf")
    # These modes always check, and the option changes nothing there. Zephyr 4.4 turns it off for the ESP32
    for mode in ("CONFIG_BOOT_DIRECT_XIP", "CONFIG_BOOT_RAM_LOAD"):
        equal((mode, run(f"{unchecked}{mode}=y\n")), (mode, "unsigned"))
    for option in ("CONFIG_BOOT_HW_KEY", "CONFIG_BOOT_BUILTIN_KEY"):
        run(f"{KEY_USE}{option}=y\n", 1, f"takes its key from the device and not from signing-public-key. Remove {option} from")


@case("zephyr-signing: signing parameters that the signing job cannot repeat are refused")
@in_workspace
def signing_parameters(place):
    key = key_text("ecdsa-p256")
    for ninja, match in ((NINJA.replace("--align 8", "--align 8 --pad", 1), "signs with the option --pad"),
                         (NINJA.replace("--slot-size 0xc0000", "--slot-size 0xd0000", 1), "differ between files"),
                         (NINJA.replace("--align 8 ", ""), "are not complete"),
                         ("rule x\n", "does not sign the application"),
                         (NINJA.replace("0x200", "'0x200;id'"), "header-size")):
        sysbuild(place, ("mcuboot", "app"), "CONFIG_BOOTLOADER_MCUBOOT=y\n", key, ninja)
        signing(place, "true", key, code=1, match=match)


# --- Static analysis ------------------------------------------------------------------------------------

@case("zephyr-preprocess: the compiler of the build expands each file with its own options")
def preprocess(place):
    compiler = place.write("cc.py", "import sys\nopen(sys.argv[-1], 'w').write(' '.join(sys.argv[1:-1])\n"
                           "    + '\\n# 1 \"a.h\" 1 3 4\\n# 7 \"main.c\" 2\\n# 9 \"main.c\"')\n")
    python = Path(sys.executable).as_posix()
    command = (f'"{python}" "{compiler.as_posix()}" -DNAME=\\"a\\" -Iinclude -imacros autoconf.h -MD -MT x.o -MF x.d -o x.o '
               "-c {}")
    database = place.write("cc.json", json.dumps([
        {"directory": str(place.workspace), "command": command.format(name), "file": name} for name in ("src/main.c", "b/main.c")]))
    place.run("zephyr-preprocess", "--in", database, "--out", place.workspace / "out")
    header = firmware.HERE / "zephyr-analysis.h"
    assert header.is_file(), header
    for number, name in enumerate(("src/main.c", "b/main.c")):
        equal((place.workspace / f"out/{number}/main.c").read_text(),
              f'-DNAME="a" -Iinclude -imacros autoconf.h {name} -include {header} -E -C -o\n# 1 "a.h"\n# 7 "main.c"\n# 9 "main.c"')
    compiler.write_text("import sys\nsys.exit('no such header')\n")
    place.run("zephyr-preprocess", "--in", database, "--out", place.workspace / "new", code=1,
              match="src/main.c cannot be preprocessed: no such header")


# --- Messages for a failed build ------------------------------------------------------------------------

@case("zephyr-explain: names the board, the toolchain, or shows the end of the log")
def explain(place):
    log = place.workspace / "build.log"

    def run(text, match):
        log.write_text(text, encoding="utf-8")
        place.run("zephyr-explain", "--log", log, code=1, match=match, MATRIX_TARGET="nucleo_x")

    for text in ("No board named 'nucleo_x' found.\n", "Invalid BOARD; see above.\n",
                 "Board qualifiers `/x` for board `nucleo_x` not found."):
        run(text, "Zephyr does not know the board nucleo_x")
    run("CMake Error:\n  C compiler\n  /t/zephyr-sdk-1.0.1/gnu/riscv64-zephyr-elf/bin/riscv64-zephyr-elf-gcc\n  not found - Please",
        "nucleo_x needs the toolchain riscv64-zephyr-elf")
    run("".join(f"line {number}\n" for number in range(30)), "line 22")


# --- The workflow ---------------------------------------------------------------------------------------

@case("zephyr-build.yml: the jobs build and host-tests set up the same workspace")
def same_workspace(place):
    text = (ROOT / ".github" / "workflows" / "zephyr-build.yml").read_text(encoding="utf-8")
    for name in ("🧰 Set Up Zephyr Workspace", "💾 Restore Zephyr SDK Archives", "🧰 Install Zephyr SDK"):
        steps = re.findall(rf'^      - name: "{name}"\n(.*?)\n+(?=^      (?:- |#))', text, re.M | re.S)
        equal((name, len(steps)), (name, 2))
        equal(steps[0], steps[1])


def run_case(function):
    with tempfile.TemporaryDirectory() as folder:
        function(Place(folder))


def main() -> int:
    passed = failed = 0
    print("Testing firmware_zephyr.py\n")
    for description, function in CASES:
        try:
            run_case(function)
        except Exception as exc:
            what = "" if isinstance(exc, AssertionError) else f"unexpected {type(exc).__name__}: "
            print(f"FAIL {description}\n       {what}{exc}")
            failed += 1
        else:
            print(f"ok   {description}")
            passed += 1
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


# pytest discovers these too
for _, _function in CASES:
    globals()["test_" + _function.__name__] = lambda function=_function: run_case(function)

if __name__ == "__main__":
    sys.exit(main())
