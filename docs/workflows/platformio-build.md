# 🧩 PlatformIO Build

`platformio-build.yml` builds, tests and checks a PlatformIO project: one job per environment of `platformio.ini`.
Shared topics such as versions, artifacts, budgets and self-hosted runners are in the
[overview](embedded-overview.md).

**It does:** build each board, run unit tests on the PC, check the version in the firmware, measure the size, run
cppcheck, make one image for a new ESP32, name the files and describe them with checksums.

**It does not:** simulate, sign, or create an SBOM. If you need these for an ESP32, use ESP-IDF directly with
[`esp32-build.yml`](esp32-build.md).

**Tested** in our CI with PlatformIO Core 6.2.0 on `ubuntu-24.04`:

| Platform | Board | Framework |
| --- | --- | --- |
| `atmelavr@5.1.0` | Arduino Uno | Arduino |
| `espressif32@9.0.0` | ESP32-C3 | Arduino |
| `espressif32@9.0.0` | ESP32-C3 | ESP-IDF |
| `native@1.2.1` | PC, for the tests | Unity |

Both ESP32 images also start in a simulator in every run of the demo. Other platforms, for example STM32, use the same
commands, but no run proves them. What else nobody has tried: [What Is Not Proven](embedded-overview.md#what-is-not-proven).

## Quick Start

```yaml
name: 🧩 Firmware

on:
  push:
    branches: [main]
  pull_request:

jobs:
  firmware:
    name: "🧩 Firmware"
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/platformio-build.yml@main
    with:
      host-tests: '["native"]'
```

Leave out `host-tests` if you have none. More: [examples](../../github/workflows/examples/platformio-build/README.md),
[demo project](../../demos/platformio/), [workflow of the demo](../../.github/workflows/demo-platformio.yml).

## What the Project Needs

**1. An exact version of each platform.** The platform brings the compiler. Without a version, the same commit can
give another firmware next month, and the template warns about it:

```ini
[env:esp32c3]
platform = espressif32@9.0.0
board = esp32-c3-devkitm-1
framework = arduino
```

**2. The version in the program.** The template sets the macro `FIRMWARE_VERSION` for all files, also in libraries:

```cpp
#ifndef FIRMWARE_VERSION
#define FIRMWARE_VERSION "0.0.0-local"      // for a build on your own computer
#endif

Serial.println("gateway " FIRMWARE_VERSION);
```

Use it somewhere, a start message is enough. The template searches the finished firmware for it.

**With `framework = espidf` you need no macro.** The template writes the version to `version.txt` beside
`platformio.ini`, and ESP-IDF stores it in the image. Read it with `esp_app_get_description()->version`. It can have at
most 31 characters. Add `version.txt` to `.gitignore`.

An Arduino firmware for the ESP32 has this field, too, but its content comes from a prebuilt library (for example
`1088015`) and says nothing about your program. An update server that reads the field needs ESP-IDF as framework.

## Inputs

The common inputs are in the [overview](embedded-overview.md#common-inputs). These are only here:

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `environments` | string | `[]` | JSON list of the environments to build, for example `["uno", "esp32c3"]`. Empty list: `default_envs` of `platformio.ini`, otherwise all except those with `platform = native` |
| `platformio-version` | string | `6.2.0` | Version of PlatformIO Core, the program `pio`. It does not change the compiler or the framework |

There is no `build-args`: flags belong into `platformio.ini`, where they also work on your own computer.

## Host Tests

`host-tests` is a JSON list of environments with `platform = native`. `pio test` runs all tests of these environments
on the runner:

```ini
[env:native]
platform = native@1.2.1
test_framework = unity
```

Put the logic you want to test into `lib/`, without `#include <Arduino.h>`. Then the same files are in the firmware and
in the test. The demo does this with its ring buffer.

If a test fails, PlatformIO reports a second error, `Program received signal SIGHUP`. Ignore it: the test program ends
with the number of failed tests, and PlatformIO reads the 1 as a signal. The first message is the right one.

## Static Analysis

`pio check` runs cppcheck. Without a setting it looks only at `src/` and `include/`. Name the folder of your
libraries as well:

```ini
[env]
check_src_filters = +<src/> +<lib/>
check_flags = --suppress=unusedFunction
```

* An error or a warning (`high`, `medium`) stops the build. Hints about style are only shown.
* For one wrong finding, write `// cppcheck-suppress <rule>` above the line. For a file of somebody else use
  `static-analysis-exclude`, for example `lib/vendor/*`.
* cppcheck runs without the headers of the framework. It finds errors in your code, not wrong calls of the framework.

## Files and Flashing

The artifact `firmware-<project>@<environment>` has these files. `B` is `<project>-<version>-<environment>`:

| File | ESP32 | Other boards | Content |
| --- | --- | --- | --- |
| `B-factory.bin` | yes | | Everything for a new device, address `0x0` |
| `B.bin` or `B.hex` | `.bin` | what the platform makes | The application |
| `B-bootloader.bin`, `B-partition-table.bin` | yes | | Parts of the factory image |
| `B-ota-data.bin` | Arduino | | Marks the first application slot as active |
| `B.elf` | yes | yes | Debug information |
| `B.map` | yes | if the platform makes one | Map of the linker |

```bash
# ESP32, new device. Erases the stored settings (NVS)
esptool --chip esp32c3 --port /dev/ttyUSB0 write-flash 0x0 gateway-1.4.0-esp32c3-factory.bin

# ESP32, only the application, settings stay. The address is in firmware.json
esptool --chip esp32c3 --port /dev/ttyUSB0 write-flash 0x10000 gateway-1.4.0-esp32c3.bin

# Arduino Uno
avrdude -p m328p -c arduino -P /dev/ttyACM0 -b 115200 -U flash:w:gateway-1.4.0-uno.hex:i
```

**Not proven without hardware:** these three commands. The factory images are started in a simulator, but not on a chip.

If an ESP32 with two application slots has already taken an update, the second command writes a slot that may not be
the active one. Use the factory image there, or the update function of your firmware.

## Time and Size

Measured on `ubuntu-24.04` with the demo, December 2026:

| Build | Whole job | Of this: load the packages | Compile | Artifact |
| --- | --- | --- | --- | --- |
| Arduino Uno | 33 to 42 s | 16 s | 2 s | 8 KB |
| ESP32-C3, Arduino | 115 to 126 s | 82 to 96 s | 9 to 11 s | 3.2 MB |
| ESP32-C3, ESP-IDF | 159 to 199 s | 82 to 96 s | 65 to 89 s | 1.7 MB |
| Host tests | 22 to 28 s | | | |

**Why there is no cache:** the packages of one ESP32 environment have 5 GB on the disk and 1.3 GB as archives. The
repository has 10 GB for all its caches, so a few environments would push out everything else. Object files help little,
because every run has another version and the version is on each command line: with a cache of object files, 3 of about 70
files were reused.

An ESP32 environment needs about 6.5 GB of disk space. Keep that in mind on your own runner.

## Error Messages

| Message | Cause | What to do |
| --- | --- | --- |
| `No platformio.ini in …` | Wrong directory | Set `project-path` to the directory of `platformio.ini` |
| `environments contains "x", but platformio.ini has no such environment` | Typing mistake, or a renamed environment | The message lists the names that exist |
| `"native" has platform = native, so it gives no firmware` | A test environment in `environments` | Move it to `host-tests` |
| `Nothing to build` | All environments are native | Add one for a board |
| `env:x has platform = … without an exact version` (warning) | The build is not reproducible | `platform = espressif32@9.0.0` |
| `The flash image does not contain the version` | The program does not use the macro. The linker then leaves it out | Print `FIRMWARE_VERSION` in the start message |
| `The image reports version x, expected y` | The project sets its own version (ESP-IDF) | Remove `PROJECT_VER` from `CMakeLists.txt`, turn off `CONFIG_APP_PROJECT_VER_FROM_CONFIG` |
| `The configuration turns on signed apps` | The device then refuses an app without a signature, and this template does not sign | Build with [`esp32-build.yml`](esp32-build.md) |
| `uses ESP-IDF, which stores at most 31 characters` | The version is too long | Use a shorter suffix |
| `Flash uses … over budget` | The firmware has grown | The largest symbols are in the summary of the build |
| `has no region "FLSH"` | Typing mistake in `size-budget` | PlatformIO has the regions `Flash` and `RAM` |

`Flash` and `RAM` are the numbers that `pio run` prints. On an ESP32, `Flash` is measured against the size of the
application slot.

## Update the Compiler

1. Change the number after `@` in `platformio.ini`. New versions are in the
   [PlatformIO Registry](https://registry.platformio.org/).
2. Open a pull request. The summary shows how the size has changed, and the tests run with the new version.
3. Merge.

`platformio-version` rarely needs a change. If you do not set it, it follows the template.
