"""Tests for the ESP-IDF commands of the firmware tool (.github/firmware/firmware_esp.py).

The fixtures in firmware-fixtures/idf/ come from builds with ESP-IDF v6.1.1. Each rule
that refuses something is shown to refuse it.

Run:  python3 -I -X utf8 tools/tests/test_firmware_esp.py   (no pytest required)
      pytest tools/tests/                                   (also works)
"""
from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # -I leaves the folder of the script out

from test_firmware import COMMIT, FIXTURES, Place, equal, key_text  # noqa: E402

IDF = FIXTURES / "idf"
SIGNED = (IDF / "sdkconfig.signed").read_text(encoding="utf-8")
CASES = []


def case(description):
    def add(function):
        CASES.append((description, function))
        return function
    return add


def app_image(version="1.4.0", name="demo_esp32", size=65536):
    """An app image as far as the app descriptor needs it: header, first segment header, descriptor."""
    descriptor = struct.pack("<I12x32s32s16s16s32s", 0xABCD5432, version.encode(), name.encode(), b"12:00:00",
                             b"Dec 26 2026", b"v6.1.1")
    return (b"\xe9" + bytes(31) + descriptor).ljust(size, b"\xff")


def build(place, sdkconfig=SIGNED, app=None):
    """A build directory with the files that the commands read."""
    folder = place.workspace / "firmware-build"
    for name in ("flasher_args.json", "project_description.json", "size-idf.json"):
        place.write(name, (IDF / name).read_bytes(), folder)
    place.write("partition_table/partition-table.bin", (IDF / "partition-table.bin").read_bytes(), folder)
    place.write("bootloader/bootloader.bin", b"\xe9boot", folder)
    place.write("ota_data_initial.bin", b"\xff" * 8192, folder)
    place.write("hello_world.bin", app or app_image(), folder)
    place.write("hello_world.elf", "elf", folder)
    place.write("hello_world.map", "map", folder)
    place.write("sdkconfig", sdkconfig, folder)
    place.write("config/sdkconfig.json", '{"IDF_TARGET": "esp32c3"}', folder)
    return folder


@case("esp-build-path: names from the project description, absolute paths stay")
def paths(place):
    folder = build(place)
    equal(place.run("esp-build-path", "--build", folder, "app_bin").out.strip(), str(folder / "hello_world.bin"))
    equal(place.run("esp-build-path", "--build", folder, "app_elf").out.strip(), str(folder / "hello_world.elf"))
    assert place.run("esp-build-path", "--build", folder, "c_compiler").out.strip().endswith("riscv32-esp-elf-gcc")
    place.write("project_description.json", "{}", folder)
    place.run("esp-build-path", "--build", folder, "app_bin", code=1, match="has no app_bin")


@case("esp-target: another chip than requested is refused")
def target(place):
    config = build(place) / "sdkconfig"
    place.run("esp-target", "--sdkconfig", config, "--target", "esp32c3")
    place.run("esp-target", "--sdkconfig", config, "--target", "esp32", code=1,
              match="Requested esp32, but the project built esp32c3. Remove set(IDF_TARGET …) from CMakeLists.txt or "
                    "list only esp32c3 in targets.")


@case("esp-app-info: the version of the image is compared, not the one that was requested")
def app_info(place):
    app = place.write("app.bin", app_image("1.4.0-rc.1"))
    assert "Project demo_esp32, version 1.4.0-rc.1, ESP-IDF v6.1.1" in \
        place.run("esp-app-info", "--app", app, "--expect-version", "1.4.0-rc.1").out
    place.run("esp-app-info", "--app", app, "--expect-version", "1.4.0", code=1,
              match="The image reports version 1.4.0-rc.1, expected 1.4.0. Remove PROJECT_VER")
    full = place.write("full.bin", app_image("1" * 32))   # no room for the closing zero
    place.run("esp-app-info", "--app", full, "--expect-version", "1" * 32)
    for content in (b"\xe9" * 400, b"\xe9short"):
        place.run("esp-app-info", "--app", place.write("other.bin", content), "--expect-version", "1.4.0", code=1,
                  match="no app descriptor")


def size(place, *options, app=None, **kwargs):
    folder = build(place, app=app)
    result = place.run("size-idf", "--json", folder / "size-idf.json", "--app", folder / "hello_world.bin",
                       "--partition-table", folder / "partition_table" / "partition-table.bin",
                       "--out", folder / "size.json", *options, **kwargs)
    if kwargs.get("code"):
        return result
    return {region["name"]: (region["used"], region["total"])
            for region in json.loads((folder / "size.json").read_text(encoding="utf-8"))["regions"]}


@case("size-idf: the app against its smallest partition, then the regions of ESP-IDF")
def sizes(place):
    regions = size(place)
    equal(list(regions), ["APP", "Flash Code", "DRAM", "Flash Data", "RTC SLOW"])
    equal(regions["DRAM"], (46688, 321296))
    equal(regions["Flash Code"], (61014, 0))
    used, space = regions["APP"]
    equal(used, 65536)
    # The signature is added later, but it is counted in every build
    equal(size(place, "--signature-bytes", "4096")["APP"], (65536 + 4096, space))
    size(place, "--signature-bytes", "4096", app=app_image(size=space - 4096))
    size(place, "--signature-bytes", "4096", app=app_image(size=space), code=1,
         match=f"The app has {space + 4096} bytes with its signature of 4096 bytes, the smallest app partition {space}.")


@case("size-idf: a report in another format is refused")
def size_format(place):
    folder = build(place)
    place.write("size-idf.json", "{}", folder)
    place.run("size-idf", "--json", folder / "size-idf.json", "--app", folder / "hello_world.bin", "--partition-table",
              folder / "partition_table" / "partition-table.bin", "--out", folder / "size.json", code=1,
              match="is not the output of: idf.py size --format json2")


def signing(place, text, key="rsa-3072", release="true", **kwargs):
    config = place.write("sdkconfig", text)
    return place.run("esp-signing", "--sdkconfig", config, "--key-type", key, "--release", release, **kwargs)


ECDSA = SIGNED.replace("CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME=y",
                       "CONFIG_SECURE_SIGNED_APPS_ECDSA_V2_SCHEME=y\nCONFIG_SECURE_BOOT_ECDSA_KEY_LEN_256_BITS=y")
PLAIN = 'CONFIG_IDF_TARGET="esp32c3"\n# CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT is not set\n'


@case("esp-signing: the scheme comes from the configuration")
def signing_schemes(place):
    equal(signing(place, SIGNED).outputs, {"state": "unsigned", "scheme": "esp-v2-rsa3072"})
    equal(signing(place, ECDSA, "ecdsa-p256").outputs, {"state": "unsigned", "scheme": "esp-v2-ecdsa-p256"})
    equal(signing(place, ECDSA.replace("256_BITS", "384_BITS"), "ecdsa-p384", "false").outputs,
          {"state": "unsigned", "scheme": "esp-v2-ecdsa-p384"})
    equal(signing(place, PLAIN, "").outputs, {"state": "none", "scheme": ""})


@case("esp-signing: a key that the device would not accept is refused")
def signing_keys(place):
    signing(place, SIGNED, "ecdsa-p256", code=1,
            match="signing-public-key is ecdsa-p256, but the firmware expects rsa-3072 (CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME). "
                  "Use a key of that type or change the scheme.")
    signing(place, ECDSA, "ecdsa-p384", code=1, match="expects ecdsa-p256 (CONFIG_SECURE_SIGNED_APPS_ECDSA_V2_SCHEME)")
    signing(place, ECDSA.replace("256_BITS", "192_BITS"), "ecdsa-p256", code=1, match="192 bits, which is too weak")


@case("esp-signing: a configuration that does not fit the signing job is refused")
def signing_configuration(place):
    signing(place, PLAIN, code=1, match="Add CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT=y and "
                                        "CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n.")
    signing(place, SIGNED + "CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=y\n", code=1, match="The build signs the app itself")
    signing(place, SIGNED.replace("APPS_RSA_SCHEME", "APPS_ECDSA_SCHEME"), code=1, match="app signing version 1")
    signing(place, SIGNED.replace("CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME=y\n", ""), code=1, match="does not know")


@case("esp-signing: Secure Boot and flash encryption stop a release, and warn in another build")
def signing_protection(place):
    for config, key, state in ((PLAIN, "", "none"), (SIGNED, "rsa-3072", "unsigned")):
        equal(signing(place, config, key).err, "")
        for option, text in (("CONFIG_SECURE_BOOT", "Secure Boot"), ("CONFIG_SECURE_FLASH_ENC_ENABLED", "flash encryption")):
            message = f"turns on {text} ({option}), but this template signs only the app"
            signing(place, f"{config}{option}=y\n", key, code=1, match=message)
            got = signing(place, f"{config}{option}=y\n", key, "false", match=message)
            assert "::warning " in got.err and "A release build stops here." in got.err, got.err
            equal(got.outputs["state"], state)
    signing(place, f"{PLAIN}CONFIG_SECURE_BOOT=y\nCONFIG_SECURE_FLASH_ENC_ENABLED=y\n", "", code=1,
            match="turns on Secure Boot (CONFIG_SECURE_BOOT), flash encryption (CONFIG_SECURE_FLASH_ENC_ENABLED), but")


@case("esp-signing: signed apps without a key stop a release, and mark a development build")
def signing_missing(place):
    signing(place, SIGNED, "", code=1, match="The firmware accepts only signed apps, but signing-public-key is empty.")
    got = signing(place, SIGNED, "", "false", match="::warning title=Signing::The firmware accepts only signed apps")
    equal(got.outputs, {"state": "dev", "scheme": ""})


def package(place, folder):
    """An unsigned package, as the job Build makes it."""
    place.write("size.json", '{"schema": 1, "regions": []}', folder)
    key = place.write("public.pem", key_text("rsa-3072"), place.root)
    description = json.loads((folder / "project_description.json").read_text(encoding="utf-8"))
    place.write("project_description.json", json.dumps({**description, "config_file": str(folder / "sdkconfig")}), folder)
    out = place.workspace / "firmware-in"
    place.run("package", "--out", out, "--platform", "esp-idf", "--target", "esp32c3", "--config", "release",
              "--framework", "esp-idf=v6.1.1", "--toolchain", "gcc 15", "--chip", "esp32c3", "--signing", "unsigned",
              "--scheme", "esp-v2-rsa3072", "--public-key", key, "--size", folder / "size.json", "--idf-build", folder,
              FIRMWARE_VERSION="1.4.0", FIRMWARE_PROJECT="demo", FIRMWARE_BUILD="esp32c3-release", FIRMWARE_COMMIT=COMMIT)
    return out


@case("esp-flash-args: every flash part with its offset, the signed app instead of the unsigned one")
def flash_args(place):
    out = package(place, build(place))
    base = out / "demo-1.4.0-esp32c3-release"
    lines = place.run("esp-flash-args", "--dir", out, "--replace", "app=signed.bin").out.splitlines()
    equal(lines, ["0x0", f"{base}-bootloader.bin", "0x8000", f"{base}-partition-table.bin",
                  "0xd000", f"{base}-ota-data.bin", "0x10000", "signed.bin"])
    equal(place.run("esp-flash-args", "--dir", out).out.splitlines()[-1], f"{base}.bin")
    for wrong in ("factory=x.bin", "app"):
        place.run("esp-flash-args", "--dir", out, "--replace", wrong, code=2, match="--replace")


@case("esp-simulation: the layout of the build, with a flash size the simulator can use")
def simulation(place):
    folder, out = build(place), place.workspace / "firmware-simulation"
    place.run("esp-simulation", "--build", folder, "--out", out)
    files = sorted(path.relative_to(out).as_posix() for path in out.rglob("*") if path.is_file())
    equal(files, ["bootloader/bootloader.bin", "config/sdkconfig.json", "flasher_args.json", "hello_world.bin",
                  "hello_world.elf", "ota_data_initial.bin", "partition_table/partition-table.bin",
                  "project_description.json"])
    equal(json.loads((out / "flasher_args.json").read_text()), json.loads((IDF / "flasher_args.json").read_text()))

    # ESP-IDF writes "keep" as soon as the apps are signed with RSA
    text = (IDF / "flasher_args.json").read_text(encoding="utf-8").replace('"4MB"', '"keep"')
    place.write("flasher_args.json", text, folder)
    place.run("esp-simulation", "--build", folder, "--out", out, code=1, match="no CONFIG_ESPTOOLPY_FLASHSIZE")
    place.write("sdkconfig", SIGNED + 'CONFIG_ESPTOOLPY_FLASHSIZE="8MB"\n', folder)
    place.run("esp-simulation", "--build", folder, "--out", out)
    flash = json.loads((out / "flasher_args.json").read_text())
    equal(flash["flash_settings"]["flash_size"], "8MB")
    equal(flash["write_flash_args"], ["--flash-mode", "dio", "--flash-size", "8MB", "--flash-freq", "80m"])
    (folder / "hello_world.elf").unlink()
    place.run("esp-simulation", "--build", folder, "--out", out, code=1, match="no file hello_world.elf")


LOCK = """\
dependencies:
  espressif/cjson:
    component_hash: abc
    source:
      registry_url: https://components.espressif.com/
      type: service
    version: 1.7.19~2
  idf:
    source:
      type: idf
    version: 6.1.1
direct_dependencies:
- espressif/cjson
- idf
manifest_hash: def
target: esp32c3
version: 2.0.0
"""


@case("esp-locks: another chip or ESP-IDF version is no difference, another component is")
def locks(place):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.autocrlf=false",
                        "-C", str(place.workspace), *args], check=True, capture_output=True)

    project = place.workspace / "firmware"
    reports = place.workspace / "firmware-reports"
    lock = place.write("dependencies.lock", LOCK, project)
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "x")

    def run(text, match=""):
        lock.write_text(text, encoding="utf-8", newline="\n")
        shutil.rmtree(reports, ignore_errors=True)
        result = place.run("esp-locks", "--out", reports, FIRMWARE_PROJECT_DIR=str(project), match=match)
        equal("::warning" in result.err, bool(match))
        return sorted(path.name for path in reports.glob("*"))

    equal(run(LOCK), [])
    equal(run(LOCK.replace("target: esp32c3", "target: esp32s3").replace("6.1.1", "5.5.7")
              .replace("\nversion: 2.0.0", "\nversion: 3.0.0")), [])
    equal(run(LOCK.replace("1.7.19~2", "1.7.20"), "The build changed dependencies.lock"), ["dependencies.lock"])
    equal(run(LOCK.replace("manifest_hash: def", "manifest_hash: 123"), "changed dependencies.lock"), ["dependencies.lock"])
    lock.unlink()
    git("add", "-A")
    git("commit", "-q", "-m", "y")
    equal(run(LOCK, "dependencies.lock is not in the repository"), ["dependencies.lock"])
    # A project without components of the registry has nothing to pin
    equal(run("dependencies:\n  idf:\n    source:\n      type: idf\n    version: 6.1.1\nmanifest_hash: d\n"
              "target: esp32c3\nversion: 2.0.0\n"), [])


def run_case(function):
    with tempfile.TemporaryDirectory() as folder:
        function(Place(folder))


def main() -> int:
    passed = failed = 0
    print("Testing firmware_esp.py\n")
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
