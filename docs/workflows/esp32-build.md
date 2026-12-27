# 📟 ESP32 Build

Builds, tests, measures and signs firmware for the chips of Espressif with [ESP-IDF](https://docs.espressif.com/projects/esp-idf/), in the container image that Espressif publishes.

## What It Does

For each combination of chip and configuration, `esp32-build.yml`

* builds the project and then checks in the **finished image** that chip, version and signature scheme are the requested ones, because ESP-IDF drops such a setting without a word when the project sets another one
* measures the memory use, compares it with your limit and with the last build of `main`
* makes one file that programs a new device completely, a list of all components (SBOM), and `firmware.json` with offsets and checksums
* runs cppcheck on your files, your tests on the PC, and your firmware in a simulator
* signs a release in a job of its own, the only one that sees the key

It does not flash a real board, and it does not support hardware Secure Boot, flash encryption or Arduino without ESP-IDF. A release build with Secure Boot or flash encryption stops, another build gets a warning. For Arduino use [`platformio-build.yml`](platformio-build.md).

| ESP-IDF | State |
| --- | --- |
| v6.1.1 | Tested with every change of the template: ESP32-C3 and ESP32-S3 |
| v5.5.7 | Tested with every change of the template: ESP32-C6 |
| v5.4, v6.0 | Not tested by us. Their source contains the commands that the template uses |

All other chips of the chosen version should build as well, but we have not tried them.

## Quick Start

```yaml
name: "📟 Firmware"
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
jobs:
  firmware:
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/esp32-build.yml@main
    with:
      idf-version: v6.1.1
      targets: '["esp32c3"]'
      project-path: firmware    # leave it out if the project is in the root of the repository
```

* More examples: [`github/workflows/examples/esp32-build/`](../../github/workflows/examples/esp32-build/)
* A complete project: [`demos/esp32`](../../demos/esp32/), called by [`demo-esp32.yml`](../../.github/workflows/demo-esp32.yml)

In the settings of your repository, require the check **`firmware / ✅ Firmware Gate`** (`firmware` is the name of your job). It is green only when every requested job succeeded. The example `full.yml` calls the template twice: require both `development / ✅ Firmware Gate` and `release / ✅ Firmware Gate`. The names of the other jobs change with the lists of chips and configurations.

## What the Project Needs

**`sdkconfig.defaults` in the repository, not `sdkconfig`.** ESP-IDF generates `sdkconfig` for one chip, and the template ignores it. Run `idf.py save-defconfig` and commit the file it writes.

**One file for each further configuration.** The configuration `release` uses `sdkconfig.defaults`, then `sdkconfig.release`; the later file wins. ESP-IDF also reads the same names with the chip at the end, for example `sdkconfig.release.esp32c6`.

**No chip in the project.** Remove `set(IDF_TARGET …)` from `CMakeLists.txt`. The input `targets` decides.

**No version in the project.** Remove `PROJECT_VER` from `CMakeLists.txt`. The template passes the version to ESP-IDF, and the firmware reads it at runtime:

```c
#include "esp_app_desc.h"

printf("version %s\n", esp_app_get_description()->version);
```

The version is the input `version`, else the tag without `v`, else `0.0.0-dev.g<commit>`. ESP-IDF stores at most 31 characters of it.

**`dependencies.lock` in the repository,** if you use components of the registry. Otherwise each build can take other versions. The build warns when the file is missing or did not fit, and puts the right one into the artifact `reports-…@build@…`.

## Inputs

These are the inputs that only this template has. The others are the same in all firmware templates, see [Common Inputs](embedded-overview.md#common-inputs).

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `idf-version` | string | **required** | Tag of the image `espressif/idf`, for example `v6.1.1`. With a digest, the image can never change: `v6.1.1@sha256:…` |
| `targets` | string | **required** | JSON list of chips, for example `["esp32c3", "esp32s3"]` |
| `configs` | string | `["default"]` | JSON list of configurations. `default` uses only `sdkconfig.defaults` |
| `emulator` | string | `auto` | Simulator for `simulation-tests`: `qemu`, `esp-emu`, or `auto`, see [Simulation](#simulation) |

Every path is relative to `project-path`.

**Size limits.** The region `APP` compares the image with the smallest app partition, so `APP=90%` works for every chip. The names of the memory regions come from `idf.py size` and differ: the ESP32-C3 has `DRAM`, the ESP32-S3 and the ESP32-C6 have `DIRAM`. A pattern in front of the name limits a line to some builds:

```yaml
size-budget: |
  APP=90%
  esp32c3-*/DRAM=80%
  esp32s3-*/DIRAM=80%
```

`Flash Code` and `Flash Data` have no maximum of their own, so they accept a number of bytes but no percentage.

**Outputs:** `version`, `project`, `builds` (JSON list such as `["esp32c3-release"]`), `release-build`, and `artifact-pattern` for [`firmware-release.yml`](firmware-release.md).

## Host Tests

`host-tests` names the directory of an ESP-IDF project with [Unity](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/unit-tests.html) tests, for example `host_test`. The template builds it for the target `linux` and runs it as a normal program. Logic without hardware is tested this way in seconds.

`app_main` of the tests has to end the program, otherwise it is stopped after 5 minutes:

```c
void app_main(void)
{
    UNITY_BEGIN();
    unity_run_all_tests();
    exit(UNITY_END());
}
```

A run without a single test is an error.

## Simulation

`simulation-tests` names a file or directory with [pytest-embedded](https://docs.espressif.com/projects/pytest-embedded/) tests. They start the firmware in a simulator and read its serial output:

```python
import os

def test_boot(dut):
    dut.expect_exact(f"version {os.environ['FIRMWARE_VERSION']}", timeout=30)
```

The tests can read `FIRMWARE_VERSION`, `FIRMWARE_TARGET` and `FIRMWARE_CONFIG`.

The same file is meant for a board on your desk, too. We have [not tried this](embedded-overview.md#what-is-not-proven). On Linux or macOS, in the directory of the project, in a terminal where `idf.py` works:

```bash
idf.py set-target esp32c3
idf.py -DPROJECT_VER=1.4.0 build
python3 -m venv ~/board-test      # not into the Python of ESP-IDF, which has its own esptool
~/board-test/bin/pip install 'pytest-embedded-idf[serial]==2.12.0' esptool==5.7.0
FIRMWARE_VERSION=1.4.0 ~/board-test/bin/pytest --embedded-services esp,idf --target esp32c3 test_boot.py
```

The last command flashes the board and reads its serial port. It looks for the port itself; `--port /dev/ttyUSB0` names one. Use a configuration without signed apps: this build has no signature.

| Chip | `emulator: auto` takes | Tested by us |
| --- | --- | --- |
| ESP32-C3, ESP32-S3 | QEMU | yes |
| ESP32 | QEMU | no |
| ESP32-C6 | esp-emu | yes |
| ESP32-C5 | esp-emu | once, on 2026-12-26 |
| ESP32-H2, ESP32-P4, ESP32-S31 | esp-emu | no |
| ESP32-S2, ESP32-C2, ESP32-C61 | none, the run stops at the start | |

Leave out builds without a simulator with `simulation-builds: '["esp32c3-default"]'`.

A simulator replaces no board: sensors, timing, radio and power behave differently or are missing.

## Signing

With signed apps, a device installs an update over the air only if it carries a signature that fits the key of the firmware that is running.

> **Know the limits before you ship.** This is the option *Signed App Verification Without Hardware Secure Boot* of ESP-IDF. It protects updates over the air, not against somebody who writes to the flash with a cable. The device trusts exactly one key, that of the running firmware: there is no way to change the key later, and **if the key is lost, the devices accept no update any more**. See [Espressif's description](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/security/secure-boot-v2.html).

### 1. Choose the Type of Key

Set the scheme in the configuration of the release, for example in `sdkconfig.release`:

```text
CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT=y
CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n
```

The second line keeps the key out of the build. Without a line about the scheme, ESP-IDF chooses one that the chip supports.

| In the generated `sdkconfig` | Key |
| --- | --- |
| `CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME=y` | RSA with 3072 bits |
| `CONFIG_SECURE_SIGNED_APPS_ECDSA_V2_SCHEME=y` and `CONFIG_SECURE_BOOT_ECDSA_KEY_LEN_256_BITS=y` | ECDSA P-256 |
| `CONFIG_SECURE_SIGNED_APPS_ECDSA_V2_SCHEME=y` and `CONFIG_SECURE_BOOT_ECDSA_KEY_LEN_384_BITS=y` | ECDSA P-384 |

Tested by us: RSA on the ESP32-C3, P-256 on the ESP32-C6, and once P-384 on the ESP32-C5. The original ESP32 needs chip revision 3.0 (`CONFIG_ESP32_REV_MIN_3=y`), its older scheme is refused.

The build compares the scheme with your key, because the signing tool would sign with any key, and nobody would notice before the first update.

### 2. Create the Keys

On your own computer, not in a workflow:

```bash
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out firmware.pem   # RSA
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out firmware.pem # or ECDSA P-256
openssl pkey -in firmware.pem -pubout -out firmware.pub.pem
```

Commit `firmware.pub.pem`. Never commit `firmware.pem`: keep a copy offline, in two places.

### 3. Store the Private Key

Create an environment, for example `firmware-release`, under *Settings → Environments* **before the first run**. GitHub creates a missing one without any protection. Limit it to your release branch and your tags, add a reviewer if you want to approve each release, and store the content of `firmware.pem` in it as the secret `FIRMWARE_SIGNING_KEY_PEM`.

> **A limit to tags alone does not protect the key.** Everybody with write access can push a tag such as `v9.9.9` with a changed workflow, and that workflow gets the secret. So also add a rule under *Settings → Rules* that limits who may create the tags `v*`, or add a reviewer to the environment. A release branch needs its protection for the same reason.

Each key needs its own environment, for example `firmware-release-esp32` and `firmware-release-zephyr`, because the secret has the same name for both.

### 4. Call the Template

```yaml
    with:
      configs: '["release"]'
      signing-public-key: keys/firmware.pub.pem
      signing-environment: firmware-release
    secrets:
      FIRMWARE_SIGNING_KEY_PEM: ${{ secrets.FIRMWARE_SIGNING_KEY_PEM }}
```

The line under `secrets:` is needed although the key is in the environment: without it, the key is empty in the template. If you pass it this way, GitHub takes the value of the environment ([documentation](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#using-inputs-and-secrets-in-a-reusable-workflow)). `secrets: inherit` works as well, but hands over all your secrets.

Only a **release build** is signed: a run on a tag, or with the input `version`. A pull request never is. Its artifact has another name, `unsigned-firmware-…`, so that no release can contain it by accident.

> **An unsigned build of this configuration does not start.** ESP-IDF looks for the signature at the start and stops with `This app is not signed`, because the device could never be updated. For development, build a second configuration without signed apps. In the simulator the template signs its copy with a key that it makes there and throws away.

### What Is Proven

| | |
| --- | --- |
| The signature is valid for `signing-public-key`, another key is refused | Checked in every run of the demo |
| The signed image for a new device starts | Checked in esp-emu in every run of the demo |
| A device refuses an update with a wrong signature | **Not proven by us.** It needs a board |
| A key from the secret of an environment that allows only certain tags or branches | Tried on 2026-12-27 in a private repository: a tag is signed, a pull request does not get the key, a wrong or empty key stops the run. Our CI does not repeat it: the demo makes a new key in each run. **Not proven by us:** an environment with a reviewer |

What else nobody has tried: [What Is Not Proven](embedded-overview.md#what-is-not-proven).

## Files and Flashing

The artifact `firmware-<project>@<chip>-<configuration>` contains, with the name `<project>-<version>-<build>` in front:

| File | For |
| --- | --- |
| `-factory.bin` | A new device: everything in one file, for address `0x0` |
| `.bin` | An update over the air |
| `-bootloader.bin`, `-partition-table.bin`, `-ota-data.bin` | The parts, with their offsets in `firmware.json` |
| `.elf` | Decoding a crash. Keep it for every version you ship |
| `.map`, `.config`, `-sbom.cdx.json` | Memory layout, complete configuration, components with versions. **Keep passwords out of the configuration:** they are readable here and in the binary |
| `firmware.json`, `SHA256SUMS` | Description and checksums. Check with `sha256sum -c SHA256SUMS` |

```bash
pip install esptool

# New device. This erases the settings stored on it (NVS)
esptool --chip esp32c3 write-flash 0x0 gateway-1.4.0-esp32c3-release-factory.bin

# New firmware on a device that keeps its settings. Your offsets are in firmware.json.
# ota-data makes the device start the first app partition, where the new app is written.
esptool --chip esp32c3 write-flash \
  0x10000 gateway-1.4.0-esp32c3-release-ota-data.bin \
  0x20000 gateway-1.4.0-esp32c3-release.bin
```

The factory image starts in the simulator in every run of the demo. We have not tried the two commands on a board.

## Error Messages

| Message | Cause and remedy |
| --- | --- |
| `Requested esp32s3, but the project built esp32c3` | `CMakeLists.txt` or `sdkconfig.defaults` sets the chip. Remove it there |
| `The image reports version 1, expected 1.4.0` | The project sets its own version. Remove `PROJECT_VER`, turn off `CONFIG_APP_PROJECT_VER_FROM_CONFIG` |
| `ESP-IDF stores at most 31 characters of the version` | Use a shorter version |
| `configs contains "release", but the project has no file sdkconfig.release` | Add the file, or correct `configs` |
| `The build ignores a committed sdkconfig` | Run `idf.py save-defconfig` and commit `sdkconfig.defaults` |
| `No emulator supports esp32s2` | Leave the build out with `simulation-builds` |
| `APP uses … over budget` | The app is larger than your limit. The summary lists the ten largest symbols |
| `… has no region "FLSH"` | A typing error in `size-budget`. The message lists the names |
| `signing-public-key is set, but the configuration does not build signed apps` | Add the two lines of [step 1](#1-choose-the-type-of-key) |
| `signing-public-key is ecdsa-p256, but the firmware expects rsa-3072` | Key and scheme differ. Use a key of the named type or change the scheme |
| `The firmware accepts only signed apps, but signing-public-key is empty` | A release would not start. Add the key, or turn signed apps off |
| `The build signs the app itself` | Set `CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES=n` |
| `The project uses app signing version 1` | Original ESP32: set `CONFIG_ESP32_REV_MIN_3=y` and `CONFIG_SECURE_SIGNED_APPS_RSA_SCHEME=y` |
| `The configuration turns on Secure Boot …`, `… flash encryption …` | No template supports it yet. Turn off the option that the message names |
| `The app has … bytes with its signature …, the smallest app partition …` | The signature needs 4096 bytes. Make the app smaller or the partitions larger |
| `The private key does not belong to signing-public-key` | The secret holds another key than the one in the repository |
| `The secret FIRMWARE_SIGNING_KEY_PEM is empty` | Pass it under `secrets:` of the calling job, even if it is stored in the environment. If you do, check the name of the secret and `signing-environment` |
| `The test program ended with code 124` | The tests did not end. Call `exit()` at the end of `app_main` |
| `The build changed dependencies.lock` | Warning. Commit the file from the artifact with the reports |

## Duration

Measured on 2026-12-26 on `ubuntu-24.04` runners of GitHub, with the small demo (about 480 files to compile):

| Job | Time |
| --- | --- |
| Build, first run | 2:11 to 2:46 minutes for each combination, all at the same time. Loading the image takes 1:10 to 1:40 of it, the compiler 0:22 to 0:50 |
| Build, with the compiler cache of `main` | 1:51 to 2:31 minutes. More than 99 % of the files came from the cache, the compiler step took 0:12 to 0:21 |
| Host tests | 1:20 to 1:50 minutes, almost all of it for loading the image |
| Simulation | 0:17 to 1:05 minutes for each build |
| Signing | 0:14 to 0:22 minutes for each build |

From push to result the demo needs about 5 minutes and 28 minutes of runner time, for seven builds and its own tests. For the ESP32-C3 the uploaded artifact has 1.7 MB (2.1 MB signed), the app 167 KB, the factory image 298 KB. A compiler cache takes about 12 MB for each build.

A larger project gains more from the cache, because the time for loading the image stays the same.

## Updating ESP-IDF

1. Read the migration guide of the new version.
2. Change `idf-version` on a branch and open a pull request. The run shows whether the project still builds, whether the tests pass, and in the summary how the size changed.
3. Commit `dependencies.lock` if the run warns about it. `idf.py update-dependencies` looks for newer components.

The version is only in your repository. A change of this template never changes your compiler.
