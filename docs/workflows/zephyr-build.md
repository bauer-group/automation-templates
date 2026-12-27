# ⚡ Zephyr Build

Builds, tests, measures and signs firmware with the real-time operating system [Zephyr](https://docs.zephyrproject.org/).

## What It Does

For each combination of board and configuration, `zephyr-build.yml`

* loads exactly the versions of Zephyr, its modules and its SDK that belong to your `west.yml`, and checks the SDK against a known checksum
* builds the application, on request with the bootloader MCUboot, and then reads **from the finished build** which version and which key it contains, because Zephyr does not complain if the bootloader accepts a key that everybody has
* measures the memory use of application and bootloader, compares it with your limit and with the last build of `main`
* makes a list of all components (SBOM), a report about hardening options, and `firmware.json` with checksums
* runs cppcheck on your files, your tests with Twister on the PC, and your firmware in the simulator Renode
* signs a release in a job of its own, the only one that sees the key

It does not flash a real board. It does not support

* a workspace where Zephyr contains the application, or where another repository holds the manifest
* signed releases with encrypted images, a security counter or the mode "overwrite only" of MCUboot. The build stops with a message if the project sets one of them

| Zephyr | SDK | State |
| --- | --- | --- |
| v4.5.1 | 1.0.1 | Tested with every change of the template: `nucleo_f767zi`, `qemu_cortex_m3` |
| v4.4.3 | 1.0.1 | Tested on 2026-12-26 and then every week: `nucleo_f767zi` with MCUboot, tests and simulator |
| v4.3 and older | 0.17 | Not supported: their SDK is packed in another way. The run says so |

Other boards of the chosen version should build as well. We tried one with a RISC-V processor once (`qemu_riscv32`, on 2026-12-26). **Not tested:** boards that start through Trusted Firmware-M, their names end in `/ns`.

## Quick Start

```yaml
name: "⚡ Firmware"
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
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["nucleo_f767zi"]'
```

* More examples: [`github/workflows/examples/zephyr-build/`](../../github/workflows/examples/zephyr-build/)
* A complete project: [`demos/zephyr`](../../demos/zephyr/), called by [`demo-zephyr.yml`](../../.github/workflows/demo-zephyr.yml)

In the settings of your repository, require the check **`firmware / ✅ Firmware Gate`** (`firmware` is the name of your job). It is green only when every requested job succeeded. The names of the other jobs change with the lists of boards and configurations.

## What the Project Needs

```text
west.yml                which Zephyr, which modules
app/
  CMakeLists.txt
  prj.conf              used by every configuration
  release.conf          added for the configuration "release"
  src/main.c
tests/                  unit tests, if you have some
```

**`west.yml` in your repository.** It is the only place that names the version of Zephyr. Zephyr has dozens of modules with several gigabytes; name the ones that you need:

```yaml
manifest:
  remotes:
    - name: zephyrproject-rtos
      url-base: https://github.com/zephyrproject-rtos
  projects:
    - name: zephyr
      remote: zephyrproject-rtos
      revision: v4.5.1          # a tag or a commit, not a branch
      import:
        name-allowlist:
          - cmsis_6             # every Arm Cortex-M
          - hal_stm32           # the vendor of your chip
          - mcuboot             # these four only for mcuboot: true
          - mbedtls
          - tf-psa-crypto
          - zcbor
```

If the build misses a header of a vendor, a module is missing in this list. `west list` in a complete workspace shows all names.

**No version in the project.** The template writes the file `VERSION` of the application before each build, and Zephyr passes it on, also to MCUboot. The firmware reads it at runtime:

```c
#include <zephyr/app_version.h>

printk("version %s\n", APP_VERSION_STRING);
```

The version is the input `version`, else the tag without `v`, else `0.0.0-dev.g<commit>`. MCUboot stores only the numbers: for it, `1.4.0-rc.1` is `1.4.0`.

For builds on your desk, commit a file `VERSION` beside `prj.conf`. Without it, Zephyr makes no `app_version.h`, and the lines above do not compile. In a run, the template replaces the file.

```text
VERSION_MAJOR = 0
VERSION_MINOR = 0
PATCHLEVEL = 0
VERSION_TWEAK = 0
EXTRAVERSION = dev
```

**The same workspace on your desk.** Zephyr and its modules lie *beside* your repository. Install the packages of the operating system first, as in the section *Install dependencies* of [Zephyr's guide](https://docs.zephyrproject.org/latest/develop/getting_started/index.html). Then:

```bash
mkdir gateway-workspace && cd gateway-workspace
python3 -m venv .venv && source .venv/bin/activate
pip install west
git clone https://github.com/<owner>/gateway repo
west init -l repo                      # west.yml elsewhere: west init -l --mf <directory>/west.yml repo
west update                            # Zephyr and the modules in your west.yml
west packages pip --install            # the Python packages of Zephyr
west sdk install -t arm-zephyr-eabi    # the compilers, with the same names as in the input toolchains
west build -b nucleo_f767zi repo/app
west twister -T repo/tests -p native_sim
```

We ran these commands on 2026-12-26 in a new Ubuntu 24.04, with the [demo](../../demos/README.md#run-a-demo-on-your-computer). It needs about 7 GB of disk space.

## Inputs

These are the inputs that only this template has. The others are the same in all firmware templates, see [Common Inputs](embedded-overview.md#common-inputs).

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `boards` | string | **required** | JSON list of boards, for example `["nucleo_f767zi"]` or `["nrf5340dk/nrf5340/cpuapp"]`. `west boards` lists them |
| `configs` | string | `["default"]` | JSON list of configurations. `default` uses only `prj.conf`; `release` also reads `release.conf` in the directory of the application |
| `application-path` | string | `app` | Directory of the application, with `CMakeLists.txt` and `prj.conf` |
| `toolchains` | string | `["arm-zephyr-eabi"]` | JSON list of compilers of the Zephyr SDK that your boards need, for example `["arm-zephyr-eabi", "riscv64-zephyr-elf"]` |
| `west-manifest` | string | `west.yml` | Manifest that names the version of Zephyr. A second file, for example `west-4.4.yml`, builds the same source with another version |
| `mcuboot` | boolean | `false` | Build the bootloader MCUboot, too, and one image with both for a new device |

Every path is relative to `project-path`.

**`build-args`** go to CMake, for example `-DCONFIG_LOG=y` or `-DSHIELD=x_nucleo_iks01a3`. Do not switch MCUboot on this way or in `sysbuild.conf`: use the input `mcuboot`, otherwise the build stops, because nobody would check the key.

**Size limits.** Zephyr calls the regions `FLASH` and `RAM` on most boards; the summary of a build lists all. With MCUboot, `FLASH` of the application is its partition and not the whole chip, and the bootloader has a name in front:

```yaml
size-budget: |
  FLASH=90%
  RAM=80%
  mcuboot:FLASH=95%
```

**Outputs:** `version`, `project`, `builds` (JSON list such as `["nucleo_f767zi-release"]`), `release-build`, and `artifact-pattern` for [`firmware-release.yml`](firmware-release.md).

**Static analysis.** The compiler of the build expands your files first, because cppcheck cannot read the devicetree macros of Zephyr. We compared the result with 15 samples of Zephyr: 14 had no wrong finding, one had one. Mark a wrong finding in the line above it with `// cppcheck-suppress <rule>`.

## Host Tests

`host-tests` names a directory with [ztest](https://docs.zephyrproject.org/latest/develop/test/ztest.html) tests for [Twister](https://docs.zephyrproject.org/latest/develop/test/twister.html). The platform `native_sim` builds a test as a program for the PC, so logic without hardware is tested in seconds:

```yaml
# tests/ringbuf/testcase.yaml
tests:
  gateway.ringbuf:
    platform_allow: [native_sim]
    integration_platforms: [native_sim]
```

* Twister runs a test on its `integration_platforms`. The line coverage is measured on `native_sim` only.
* **Twister leaves files in directories named `tests` or `samples` out of the coverage.** Keep the code that you test somewhere else, for example in `lib`.
* `coverage-minimum: 80` fails the run below 80 %.
* A run without a single test is an error.

Example: [`demos/zephyr/tests`](../../demos/zephyr/tests/).

## Simulation

`simulation-tests` names a [Robot Framework](https://robotframework.org/) file, or a directory with such files, for [Renode](https://renode.readthedocs.io/en/latest/introduction/testing.html). Renode runs the firmware of the board without the board, and the test reads its serial port. The template sets these variables:

| Variable | Content |
| --- | --- |
| `${ELF}` | The application |
| `${HEX}` | Bootloader and application, only with `mcuboot: true` |
| `${VERSION}`, `${BUILD}`, `${BOARD}` | For example `1.4.0`, `nucleo_f767zi-release`, `nucleo_f767zi` |

Your file loads the right description of the board. Copy [`boot.robot`](../../demos/zephyr/simulation/boot.robot) and change the `.repl` file and the serial port in it.

Tested by us: `nucleo_f767zi`. Renode has descriptions of [many other boards](https://renode.readthedocs.io/en/latest/introduction/supported-boards.html). Leave out builds that it does not know with `simulation-builds: '["nucleo_f767zi-default"]'`.

A simulator replaces no board: sensors, timing, radio and power behave differently or are missing.

## Signing

With MCUboot, a device starts an application only if it carries a signature that fits the public key inside the bootloader. That holds for an update, too.

> **Know the limits before you ship.** The bootloader trusts exactly one key, and it stays on the device: **if the private key is lost or stolen, you can replace it only by flashing the bootloader with a cable.** The signature protects updates. It does not protect against somebody who writes to the flash with a debugger; for this, lock the debug port of your chip.

### 1. Create the Keys

On your own computer, not in a workflow. The template accepts ECDSA P-256:

```bash
openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out firmware.pem
openssl pkey -in firmware.pem -pubout -out firmware.pub.pem
```

Commit `firmware.pub.pem`. Never commit `firmware.pem`: keep a copy offline, in two places.

### 2. Store the Private Key

Create an environment, for example `firmware-release`, under *Settings → Environments* **before the first run**. GitHub creates a missing one without any protection. Limit it to your release branch and your tags, add a reviewer if you want to approve each release, and store the content of `firmware.pem` in it as the secret `FIRMWARE_SIGNING_KEY_PEM`.

> **A limit to tags alone does not protect the key.** Everybody with write access can push a tag such as `v9.9.9` with a changed workflow, and that workflow gets the secret. So also add a rule under *Settings → Rules* that limits who may create the tags `v*`, or add a reviewer to the environment. A release branch needs its protection for the same reason.

Each key needs its own environment, for example `firmware-release-esp32` and `firmware-release-zephyr`, because the secret has the same name for both.

### 3. Call the Template

```yaml
    with:
      boards: '["nucleo_f767zi"]'
      mcuboot: true
      signing-public-key: keys/firmware.pub.pem
      signing-environment: firmware-release
    secrets:
      FIRMWARE_SIGNING_KEY_PEM: ${{ secrets.FIRMWARE_SIGNING_KEY_PEM }}
```

The line under `secrets:` is needed although the key is in the environment: without it, the key is empty in the template. If you pass it this way, GitHub takes the value of the environment ([documentation](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows#using-inputs-and-secrets-in-a-reusable-workflow)). `secrets: inherit` works as well, but hands over all your secrets.

Only a **release build** is signed: a run on a tag, or with the input `version`. A pull request never is. Its artifact has another name, `unsigned-firmware-…`, so that no release can contain it by accident. The bootloader in it already has your public key.

Options for MCUboot belong into `sysbuild/mcuboot.conf` in the directory of the application, changes of its devicetree into `sysbuild/mcuboot.overlay`.

> **Zephyr uses your `mcuboot.overlay` instead of the one that MCUboot has, not in addition to it.** Without the lines below, the bootloader is linked to the place of the application: the build is green, and the device does not start. Our simulator test found this.
>
> ```dts
> / {
>     chosen {
>         zephyr,code-partition = &boot_partition;
>     };
> };
> ```

### How the Key Stays Out of the Build

Zephyr wants the private key while it builds. The template does it in another way:

1. The build signs with a key that it makes there and throws away. The simulator gets this image.
2. It builds the bootloader a second time with only your public key, and stops unless both bootloaders are the same apart from the key.
3. The job 🔐 Sign gets the finished files, checks that your private key belongs to the public one, and signs. It loads no code of your repository.

Without `signing-public-key`, the bootloader accepts the development key of MCUboot. Everybody can read its private half, so the run warns, and [`firmware-release.yml`](firmware-release.md) refuses such a build.

### Replacing the Key

A new key needs a new bootloader, and an update does not replace the bootloader. So a new key is for devices that you flash after the change; for the others, keep the old key and build with it until the last one is gone.

### What Is Proven

| | |
| --- | --- |
| The signature is valid for `signing-public-key`, another key is refused | Checked in every run of the demo |
| MCUboot starts the signed image for a new device | Checked in Renode in every run of the demo |
| MCUboot does not start an application with another signature | Checked in Renode in every run of the demo |
| An update that arrives over the air | **Not proven by us.** It depends on your application |
| A key from the secret of an environment that allows only certain tags or branches | Tried on 2026-12-27 in a private repository: a tag is signed, a pull request does not get the key, a wrong or empty key stops the run. Our CI does not repeat it: the demo makes a new key in each run. **Not proven by us:** an environment with a reviewer |

What else nobody has tried: [What Is Not Proven](embedded-overview.md#what-is-not-proven).

## Files and Flashing

The artifact `firmware-<project>@<board>-<configuration>` contains, with the name `<project>-<version>-<build>` in front:

| File | For |
| --- | --- |
| `-factory.hex` | A new device: bootloader and application. Only with `mcuboot` |
| `.hex` | The application with its addresses |
| `.bin` | An update. A few boards, such as `qemu_cortex_m3`, have none |
| `-mcuboot-bootloader.hex` | Only the bootloader |
| `.elf`, `-mcuboot.elf` | Decoding a crash. Keep them for every version you ship |
| `.map`, `.config`, `-sbom.spdx.zip` | Memory layout, complete configuration, components with versions. **Keep passwords out of the configuration:** they are readable here and in the binary |
| `firmware.json`, `SHA256SUMS` | Description and checksums. Check with `sha256sum -c SHA256SUMS` |

```bash
# New device, with probe-rs (https://probe.rs)
probe-rs download --chip STM32F767ZITx --binary-format hex gateway-1.4.0-nucleo_f767zi-default-factory.hex

# Without MCUboot: the application
probe-rs download --chip STM32F767ZITx --binary-format hex gateway-1.4.0-nucleo_f767zi-default.hex
```

The factory image starts in the simulator in every run of the demo. **Not proven without hardware:** we have not tried these commands on a board.

The artifact `reports-…@build@…` contains `hardening.txt`: Zephyr's own list of options that a product should set differently, for example a console that shows internal addresses after a crash. It never fails the build.

## Error Messages

| Message | Cause and remedy |
| --- | --- |
| `… has no west.yml` | Add it, see [above](#what-the-project-needs), or set `project-path` or `west-manifest` |
| `… uses the revision "main", which is neither a tag nor a commit` | Warning. Name a tag, otherwise the same source gives another firmware tomorrow |
| `application-path app has no CMakeLists.txt` | Name the directory of the application itself |
| `configs contains "release", but app/release.conf does not exist` | Add the file, or correct `configs` |
| `Zephyr does not know the board …` | Often an old name. Since Zephyr 3.7 it can contain the chip: `nrf5340dk/nrf5340/cpuapp`. `west boards` lists all |
| `The board … needs the toolchain …` | Add the named compiler to `toolchains` |
| `toolchains: the Zephyr SDK … has no …` | A typing error. The message lists the names |
| `This version of Zephyr needs the SDK 0.…` | Zephyr 4.3 and older are not supported |
| `Zephyr SDK … is not in tools.json` | Warning: newer than this template. It works, but is loaded in every run |
| `The build has the version …, expected …` | The project sets its own version. Remove `APP_VERSION_…` from `CMakeLists.txt` and `build-args` |
| `The build contains MCUboot, but the input mcuboot is false` | Set `mcuboot: true` and remove `SB_CONFIG_BOOTLOADER_MCUBOOT` from `sysbuild.conf` or `build-args` |
| `mcuboot is true, but the build contains no MCUboot` | `sysbuild.conf` or `build-args` choose another bootloader. Remove that |
| `signing-public-key is set, but mcuboot is false` | Set `mcuboot: true` |
| `signing-public-key is the development key …` | It is a file of MCUboot, whose private half is public. [Create your own](#1-create-the-keys) |
| `The flash image does not contain the version …` | The application does not use [`APP_VERSION_STRING`](#what-the-project-needs), or it has a version of its own. The message names a longer one |
| `The bootloader must trust only the key of signing-public-key` | Remove `CONFIG_BOOT_SIGNATURE_KEY_FILE` from `sysbuild/mcuboot.conf`. The template sets it |
| `The bootloader takes its key from the device` | Remove the named option from `sysbuild/mcuboot.conf`. The template can only check a key that is compiled into the bootloader |
| `The bootloader does not check a signature with the key …` | `sysbuild/mcuboot.conf` chooses another type of signature, or none. Remove that, or set the named option |
| `The bootloader does not check the signature of the application at each start` | Set `CONFIG_BOOT_VALIDATE_SLOT0=y` in `sysbuild/mcuboot.conf`. The MCUboot of Zephyr 4.4 turns it off for the chips of Espressif |
| `The bootloader with your public key has another configuration` | Move options of MCUboot to `sysbuild/mcuboot.conf` |
| `The bootloader with your public key has another devicetree` | Move changes of its devicetree to [`sysbuild/mcuboot.overlay`](#3-call-the-template) |
| `The build signs with the option …` | The signing job does not know an option of `imgtool` that your configuration sets. The message names what to remove |
| `This board starts through Trusted Firmware-M` | Leave `signing-public-key` empty. Such a build cannot be released with this template |
| `FLASH uses … over budget` | The firmware is larger than your limit. The summary lists the largest symbols |
| `… has no region "FLSH"` | A typing error in `size-budget`. The message lists the names |
| `The coverage report contains no lines` | The tested files lie in a directory named `tests` or `samples`, or no test runs on `native_sim` |
| `cppcheck failed, or it needed more than 10 minutes` | A macro becomes too long for it. Leave the file out with `static-analysis-exclude` |
| `The secret FIRMWARE_SIGNING_KEY_PEM does not belong to signing-public-key` | The secret holds another key than the one in the repository |
| `The secret FIRMWARE_SIGNING_KEY_PEM is empty` | Pass it under `secrets:` of the calling job, even if it is stored in the environment. If you do, check the name of the secret and `signing-environment` |

## Duration

Measured on 2026-12-26 on `ubuntu-24.04` runners of GitHub, with the small demo (130 files to compile, 400 with MCUboot):

| Job | Time |
| --- | --- |
| Build | 2:00 to 2:40 minutes for each combination, all at the same time. Setting up Zephyr takes 1:10 to 1:30 of it, `west build` 0:15 to 0:35 |
| Build with MCUboot and public key | 2:35 to 3:40 minutes |
| Host tests | 1:50 to 2:25 minutes, 0:15 of it for the tests |
| Simulation | 0:16 to 0:27 minutes for each build |
| Signing | 0:16 to 0:21 minutes for each build |

From push to result the demo needs a bit more than 5 minutes and 21 minutes of runner time, for five builds and its own tests. The application has 17.6 KB, the artifact of a build 0.3 MB, with MCUboot and signature 0.8 MB. The SDK for Arm takes 165 MB in the cache of your repository, the compiler cache 7 MB for a build with MCUboot.

Zephyr itself is not cached: loading it takes 39 seconds, and a cache of 437 MB would have saved about 23 of them. A shorter `name-allowlist` helps more.

## Updating Zephyr

1. Read the migration guide of the new version.
2. Change `revision` in `west.yml` on a branch and open a pull request. The run shows whether the project still builds, whether the tests pass, and in the summary how the size changed.

The SDK follows by itself, because Zephyr names the version that it needs. To try both versions for a while, add a second manifest such as `west-4.4.yml` and call the template twice.

The version is only in your repository. A change of this template never changes your Zephyr.
