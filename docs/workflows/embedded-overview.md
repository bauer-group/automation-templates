# Which Firmware Template Do I Choose?

Look at the files in your project:

| Your project has | Template |
| --- | --- |
| `sdkconfig` and `idf_component_register` | `esp32-build.yml` (ESP-IDF) |
| A `.ioc` file, or CMake with `arm-none-eabi-gcc` for STM32 | `stm32-build.yml` |
| `platformio.ini` | [`platformio-build.yml`](platformio-build.md), also for ESP32 and STM32 |
| `prj.conf` and `west.yml` | `zephyr-build.yml` |
| Its own build container, the Pico SDK, or driver plus firmware | `containerized-embedded-build.yml` |
| Only a `Makefile` for a PC program | [`makefile-build.yml`](makefile-build.md) |

[`firmware-release.yml`](firmware-release.md) attaches the result of the first four to a GitHub release.

The rest of this page is what these four have in common. Each template page has only what differs. In
[`demos/`](../../demos/README.md) there is one small project per template that uses it for real.

## What Happens in a Run

| Job | What it does |
| --- | --- |
| 🔧 Prepare | Checks the inputs, finds the version, makes the list of builds |
| 🏗️ Build | One job per build: compile, check the version in the finished file, measure, package, cppcheck |
| 🧪 Host Tests | Runs your unit tests on the PC. Only with `host-tests` |
| 🧪 Simulation | Starts the firmware in a simulator. Only with `simulation-tests`; not in PlatformIO |
| 🔐 Sign | Signs release builds. Only with `signing-public-key`; ESP32 and Zephyr |
| ✅ Firmware Gate | Red if anything above did not end as expected |

A normal run needs `permissions: contents: read` and no secret.

## Common Inputs

Name, type and default are the same in every template that has the input.
**Every path is relative to `project-path`**, except `project-path` itself. `..` is allowed as long as the path stays in
the repository. A list of names is a JSON list; budgets and patterns are one per line.

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `project-path` | string | `.` | Directory of the firmware project in the repository |
| `project-name` | string | empty | Name in file and artifact names: letters, digits, `.`, `_`, `-`, at most 64. Empty: last part of `project-path`, or the repository name |
| `version` | string | empty | See [Version](#version) |
| `build-args` | string | empty | Extra CMake arguments. Quotes group words, nothing is executed. Not in PlatformIO: use `platformio.ini` |
| `pre-build-command` | string | empty | Runs in `project-path` before each build and test, for example a code generator |
| `host-tests` | string | empty | See [Host tests](#host-tests) |
| `coverage-minimum` | number | `0` | Minimum line coverage of the host tests in percent. `0`: report only. STM32 and Zephyr |
| `simulation-tests` | string | empty | Test file or directory for the simulator. Not in PlatformIO |
| `simulation-builds` | string | `[]` | Build names to simulate. Empty list: all. Not in PlatformIO |
| `size-budget` | string | empty | See [Size budget](#size-budget) |
| `static-analysis` | boolean | `true` | Run cppcheck on your own files. Errors and warnings fail the build |
| `static-analysis-exclude` | string | empty | Files that cppcheck leaves out, one pattern per line |
| `sbom` | boolean | `true` | Software bill of materials for each build. ESP32 and Zephyr |
| `signing-public-key` | string | empty | Path of the public key, or the PEM text. Not empty: release builds are signed. ESP32 and Zephyr |
| `signing-environment` | string | empty | GitHub environment of the signing job, for approvals and environment secrets. ESP32 and Zephyr |
| `submodules` | string | `recursive` | `recursive`, `true` or `false` |
| `artifact-retention-days` | number | `30` | Days to keep the artifacts |
| `runs-on` | string | `ubuntu-24.04` | Runner label, or a JSON array of labels |
| `timeout-minutes` | number | `45` | Time limit for each build, test and simulation job |

### Host Tests

`host-tests` is the only common input whose value depends on the template:

| Template | Value | Example |
| --- | --- | --- |
| ESP32 | Directory of an ESP-IDF project for the target `linux` | `host_test` |
| STM32 | Name of a CMake configure preset with CTest tests | `host-tests` |
| PlatformIO | JSON list of environments | `'["native"]'` |
| Zephyr | Test directory for Twister | `tests` |

A test that did not run is never green: an empty test run is an error, and the table of the gate says `⚪ Not configured`
if you set no tests at all.

## Outputs

| Output | Content |
| --- | --- |
| `version` | Version built into the firmware |
| `project` | Name of the project in file and artifact names |
| `builds` | JSON list of the build names, for example `["esp32c3-release"]` |
| `release-build` | `true` for a [release build](#release-builds-and-signing) |
| `artifact-pattern` | `firmware-<project>@*`, for `firmware-release.yml` |

## Version

1. The input `version`, without a leading `v`.
2. Otherwise, on a tag, the name of the tag without `v`. A tag that is not a version stops the run.
3. Otherwise `0.0.0-dev.g<commit>`.

A version has the form `1.4.0` or `1.4.0-rc.1`. `+` is not possible, because Zephyr cannot store it. After the build the
template looks for the version **in the finished firmware**. A release build without it stops, so a device never
reports a wrong number. A normal build only gets a warning if the program does not use the version at all.

## Builds and Files

Each build has a name, for example `esp32c3-release`:

| Template | Build name | Example |
| --- | --- | --- |
| ESP32 | chip and configuration | `esp32c3-release` |
| STM32 | CMake preset | `Release` |
| PlatformIO | environment | `uno` |
| Zephyr | board and configuration | `nucleo_f767zi-release` |

| Artifact of the run | Content |
| --- | --- |
| `firmware-<project>@<build>` | The files below |
| `unsigned-firmware-<project>@<build>` | The same before signing. The release workflow does not take it |
| `reports-<project>@build@<build>` | Build log, cppcheck report, list of dependencies |
| `reports-<project>@host-tests` | Test results as JUnit XML, coverage |
| `reports-<project>@simulation@<build>` | Results and logs of the simulator |

Every file starts with `<project>-<version>-<build>`:

| Ending | Content |
| --- | --- |
| `.bin`, `.hex` | The application, for an update |
| `-factory.bin`, `-factory.hex` | Everything a new device needs in one file. **On an ESP32 it erases the stored settings (NVS)** |
| `-bootloader.bin`, `-partition-table.bin`, `-ota-data.bin` | The parts of the factory image |
| `.elf`, `.map` | Debug information. Keep it: a crash report cannot be read without it |
| `.config` | The final configuration (ESP32, Zephyr) |
| `-sbom.cdx.json`, `-sbom.spdx.zip` | Software bill of materials (ESP32, Zephyr) |

`SHA256SUMS` has the checksum of every file, and `firmware.json` describes the build for scripts. Shortened:

```json
{
  "schema": 1,
  "project": "gateway", "version": "1.4.0", "build": "esp32c3-release",
  "platform": "esp-idf", "target": "esp32c3", "config": "release",
  "framework": {"name": "esp-idf", "version": "v6.1.1"},
  "source": {"repository": "owner/gateway", "commit": "…", "ref": "refs/tags/v1.4.0", "submodules": []},
  "signing": {"state": "signed", "scheme": "esp-v2-rsa3072"},
  "size": {"schema": 1, "regions": [{"name": "APP", "used": 201344, "total": 1572864}]},
  "files": [{"role": "app", "name": "gateway-1.4.0-esp32c3-release.bin", "offset": "0x20000", "sha256": "…"}]
}
```

`signing.state` is `none` (the device checks no signature), `unsigned` (waits for the signing job), `dev` (the device
accepts a key that is not secret) or `signed`. The release workflow refuses `unsigned` and `dev`.

## Size Budget

One limit per line. Without a budget the sizes are only shown.

```yaml
size-budget: |
  FLASH=90%
  RAM=48K
  Debug/FLASH=98%          # only builds that match "Debug"
```

* The limit is a percentage, bytes, `K` or `M`. Upper and lower case of the region do not matter.
* The region names come from the vendor's tool and are in the summary of the build: `APP` and the names of `idf.py size`
  (ESP32), the regions of the linker script (STM32, Zephyr), `Flash` and `RAM` (PlatformIO).
* A region that does not exist, or a pattern that matches no build, is an error. A typing mistake cannot switch the
  budget off.
* The files are uploaded before the check, so you can examine a build that is too large.

The summary also shows the change against the last build of the default branch. It is for information and never fails a
build. `no baseline yet` means that there is no such build, or none within the last 7 days.

## Release Builds and Signing

A run is a release build if you pass a `version` or it runs on a tag, and the event is not `pull_request` or
`merge_group`.

| | Normal build | Release build |
| --- | --- | --- |
| With `signing-public-key` | unsigned, `unsigned-firmware-…` | signed, `firmware-…` |
| Without | `firmware-…` | `firmware-…` |

Signing works only for the events `push`, `workflow_dispatch`, `schedule`, `release` and `repository_dispatch`. Every
other event stops with an error, because it could run the code of a stranger beside your key.

The private key is the secret `FIRMWARE_SIGNING_KEY_PEM`. Only the job 🔐 Sign gets it, and that job runs no code of your
repository. How to make a key is on the page of the template.

## Require the Gate Before a Merge

Mark only the gate as a required check. The names of the build jobs change with the list of builds, the name of the gate
does not: `<name of your job> / ✅ Firmware Gate`. If you call the template in a matrix, add a job of your own behind
it, as in [`monorepo.yml`](../../github/workflows/examples/platformio-build/monorepo.yml).

Do not combine a required check with `paths:` under `pull_request:`. If no file matches, the workflow does not start and
the check stays pending for ever.

## Pull Requests From Forks

They need nothing special: the templates use no secret and write to no cache there, and a pull request is never signed.
Do not use `pull_request_target`.

## Several Projects in One Repository

Call the template once per project, with a matrix over `project-path`:
[`monorepo.yml`](../../github/workflows/examples/platformio-build/monorepo.yml). Give each project its own name, the
artifacts are kept apart by it. If a tag has the form `gateway-v1.4.0`, pass the `version` yourself.

## Self-Hosted Runners

Set `runs-on`, for example `'["self-hosted", "linux", "x64"]'`. The runner needs Linux x86_64, and:

| Template | Also needs |
| --- | --- |
| ESP32 | Docker |
| STM32, Zephyr | `sudo`, to install missing Ubuntu packages |
| PlatformIO | `gcc` for the tests on the PC |

Each job deletes the folders `firmware-*` of the last run before it starts.

* Never let pull requests from forks run on your own runner: they execute their code there.
* **Not tested:** our CI uses only the runners of GitHub.
* GitHub Enterprise Server is not supported.

## Tests on a Real Board

The templates stop at the simulator. For a board on your desk, download the artifact in a job of your own:
[`hardware-test.yml`](../../github/workflows/examples/firmware-release/hardware-test.yml).
**Not proven without hardware:** this example, and every command for flashing on these pages.

## Keep the Firmware Reproducible

The version of the compiler or framework is always in your own repository, never in the template. An update of the
template therefore does not change your compiler. Update it like code: change the number, look at the size and the
tests, merge.
