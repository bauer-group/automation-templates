# 📟 Which Firmware Template Do I Choose?

| Your project has | Template |
| --- | --- |
| `sdkconfig` and `idf_component_register` | `esp32-build.yml` |
| A `.ioc` file, or CMake with `arm-none-eabi-gcc` for STM32 | [`stm32-build.yml`](stm32-build.md) |
| `platformio.ini` | `platformio-build.yml`, also for ESP32 and STM32 |
| `prj.conf` and `west.yml` | `zephyr-build.yml` |
| Its own build container, the Pico SDK, or driver plus firmware | [`containerized-embedded-build.yml`](../../github/workflows/examples/containerized-embedded-build) |
| Only a `Makefile` for a PC program | [`makefile-build.yml`](makefile-build.md) |

For a signed ESP-IDF project choose `esp32-build.yml`, also if it could be built with PlatformIO: the PlatformIO template
does not sign. `firmware-release.yml` attaches the results of all four to a GitHub release.

The rest of this page is the same for ESP32, STM32, PlatformIO and Zephyr. What is special for one of them is on its own
page. In the tables, **E** is ESP32, **S** STM32, **P** PlatformIO, **Z** Zephyr.

## What Every Template Does

1. Checks all inputs before a build starts.
2. Builds each combination in its own job, with the compiler version that **your** repository names.
3. Looks for the version **in the finished file**, not in the parameter it passed.
4. Compares the size with your budget and with the default branch.
5. Packs the files with `firmware.json` and `SHA256SUMS`.
6. Runs the unit tests on the runner, and the finished firmware in a simulator (not PlatformIO), if you name tests.
7. Ends with one job, *Firmware Gate*, that is green only if everything you asked for was done.

A job needs `permissions: contents: read` and nothing else.

## Common Inputs

| Input | Type | Default | In | Meaning |
| --- | --- | --- | --- | --- |
| `project-path` | string | `.` | all | Directory of the firmware project in the repository |
| `project-name` | string | empty | all | Name in file and artifact names: letters, digits, `.`, `_`, `-`, at most 64. Empty: last part of `project-path`, or the repository name |
| `version` | string | empty | all | Firmware version, for example `1.4.0`. Empty: see [Version](#version-and-release-build) |
| `build-args` | string | empty | E S Z | Extra CMake arguments. Quotes group words, nothing is executed |
| `pre-build-command` | string | empty | all | Command to run in `project-path` before each build and test, for example a code generator |
| `host-tests` | string | empty | all | Unit tests to run on the runner, see [Host Tests](#host-tests). Empty: none |
| `coverage-minimum` | number | `0` | S Z | Minimum line coverage of the host tests in percent. `0`: report only |
| `simulation-tests` | string | empty | E S Z | Test file or directory for the simulator. Empty: none |
| `simulation-builds` | string | `[]` | E S Z | JSON list of the [build names](#names-and-files) to simulate. Empty list: all |
| `size-budget` | string | empty | all | One limit per line, see [Size Budget](#size-budget) |
| `static-analysis` | boolean | `true` | all | Run cppcheck on your own files. Errors and warnings fail the build |
| `static-analysis-exclude` | string | empty | all | Files that cppcheck leaves out, one pattern per line |
| `sbom` | boolean | `true` | E Z | Create a software bill of materials for each build |
| `signing-public-key` | string | empty | E Z | Public key as a PEM file or as PEM text. Not empty: release builds are signed |
| `signing-environment` | string | empty | E Z | GitHub environment of the signing job, for approvals and environment secrets |
| `submodules` | string | `recursive` | all | `recursive`, `true` or `false` |
| `artifact-retention-days` | number | `30` | all | Days to keep the uploaded artifacts |
| `runs-on` | string | `ubuntu-24.04` | all | Runner label, or a JSON array of labels |
| `timeout-minutes` | number | `45` | all | Time limit for each build, test and simulation job |

**Paths:** every path is relative to `project-path`, without exception. `../keys/gateway.pub.pem` is allowed, as long as it
stays in the repository. A path that does not exist stops the run before the first build.

**Lists:** every list of names is JSON, for example `'["Debug", "Release"]'`. Budget and exclude patterns are one per line.

### Host Tests

`host-tests` is the only common input whose value depends on the template:

| Template | Value | Example |
| --- | --- | --- |
| ESP32 | Directory of an ESP-IDF project for the target `linux` | `host_test` |
| STM32 | Name of a CMake configure preset with CTest tests | `host-tests` |
| PlatformIO | JSON list of environments | `["native"]` |
| Zephyr | Test directory for Twister | `tests` |

A run in which no test was executed is a failure.

## Version and Release Build

| Situation | Version in the firmware | Release build |
| --- | --- | --- |
| The input `version` is given (`v1.4.0` or `1.4.0`) | `1.4.0` | yes |
| Run on the tag `v1.4.0` | `1.4.0` | yes |
| Anything else | `0.0.0-dev.g` and 7 characters of the commit | no |
| Any pull request or merge queue | as above | never |

Allowed are `1.4.0` and `1.4.0-rc.1`. A `+` is refused, because Zephyr cannot store it. A tag that is not a version stops
the run, so limit your trigger, for example to `tags: ['v*']`.

In a release build, a firmware that does not contain its version is an error. In other builds it is a warning.

**Signing (ESP32, Zephyr)** happens only in release builds, in a job of its own that runs no code of your project, and only
for these events: `push`, `workflow_dispatch`, `schedule`, `release`, `repository_dispatch`. If you ask for signing, an
unsigned build has another artifact name (`unsigned-firmware-…`), so it cannot get into a release by mistake.

## Names and Files

**Build name:** target and configuration, joined with `-`. Jobs, files, `simulation-builds` and `size-budget` use it.

| Template | Example |
| --- | --- |
| ESP32: chip and configuration | `esp32c3-release` |
| STM32: preset | `Release` |
| PlatformIO: environment | `uno` |
| Zephyr: board and configuration | `nucleo_f767zi-release` |

**Artifacts**

| Name | Content |
| --- | --- |
| `firmware-<project>@<build>` | The files below |
| `unsigned-firmware-<project>@<build>` | The same, waiting for the signature |
| `reports-<project>@build@<build>`, `reports-<project>@host-tests`, `reports-<project>@simulation@<build>` | cppcheck; test results and coverage; simulator logs |
| `simulation-<project>@<build>` | What the simulator boots. Kept for 3 days |

**Files** are called `<project>-<version>-<build>` and then:

| Ending | Content | In |
| --- | --- | --- |
| `.bin` | Application for the flash | all; not for AVR |
| `.hex` | Application with addresses | S P Z |
| `-factory.bin`, `-factory.hex` | Everything a new device needs, in one file | E, P for ESP32, Z with MCUboot |
| `-bootloader.…`, `-partition-table.bin`, `-ota-data.bin` | The single parts | E P Z |
| `.elf`, `.map` | For the debugger and for crash addresses. Keep them for every version you deliver | all |
| `.config` | Configuration of the build | E Z |
| `-sbom.…` | Software bill of materials | E Z |

`firmware.json` describes the build for programs, `SHA256SUMS` is for `sha256sum -c`. Shortened example of the STM32 demo:

```json
{
  "schema": 1,
  "project": "demo-stm32",
  "version": "1.4.0",
  "platform": "stm32",
  "build": "Release",
  "toolchain": "arm-none-eabi-gcc (Arm GNU Toolchain 16.2.Rel1 (Build arm-16.56)) 16.2.1 20261201",
  "source": {"repository": "…", "commit": "…", "ref": "refs/tags/v1.4.0", "submodules": []},
  "signing": {"state": "none", "scheme": null, "public-key-sha256": null, "parameters": null},
  "size": {"schema": 1, "regions": [{"name": "FLASH", "used": 4972, "total": 1048576}]},
  "files": [
    {"role": "app", "name": "demo-stm32-1.4.0-Release.bin", "offset": "0x8000000", "size": 4972, "sha256": "…"}
  ]
}
```

Search a file by its `role`, not by its name. `offset` is the flash address; it is `null` if the file has its own addresses
or is not flashed.

**Outputs of a call:** `version`, `project`, `builds` (JSON list), `release-build`, `artifact-pattern`.

## Size Budget

One limit per line. Over the limit, the build fails; the files are uploaded before, so you can examine them.

```yaml
      size-budget: |
        FLASH=90%
        RAM=60K
        Debug/FLASH=98%        # only for the build "Debug"
```

- Limits: `90%`, `61440`, `480K` or `1M`.
- The part before `/` is a pattern for the build name. The first matching line with a pattern wins over lines without.
- Region names ignore upper and lower case. An unknown region, or a pattern that fits no build, is an error: a typing
  error cannot switch the budget off.

| Template | Regions |
| --- | --- |
| ESP32 | `APP` (the image compared with its partition), and those of `idf.py size`, which depend on the chip |
| STM32, Zephyr | Those of the linker script, for example `FLASH`, `RAM`. With MCUboot also `mcuboot:FLASH` |
| PlatformIO | `Flash`, `RAM` |

The names of your build are in the summary of the run.

The column *Change to main* compares with the last build of the default branch. It shows `no baseline yet` after the first
run, and after 7 days without a build. It never fails a build.

## Required Check

In the rules of your branch, require only the check of the gate:

```text
<your job id or name> / ✅ Firmware Gate
```

The names of the build jobs change with your chips and presets, the name of the gate does not. The gate also fails if a job
you asked for did not run.

## Pull Requests and Forks

Pull requests, also from forks, run completely: they need no secret, never sign, and read the caches without writing to
them. Use `pull_request`, **never** `pull_request_target`: that would run foreign code with the rights of your repository.

`pre-build-command`, CMake files and tests are code of the pull request. On GitHub's runners this is harmless.

## Self-Hosted Runners

**Not tested.** Known requirements:

- Linux x86_64, best Ubuntu 24.04. ESP32 also needs Docker.
- `sudo` without a password, if packages are missing.
- **Never for pull requests from forks**: their code would run on your machine.
- The templates create folders named `firmware-…` in the workspace and remove them at the start of each job.

```yaml
      runs-on: '["self-hosted", "linux", "x64"]'
```

More in [Self-Hosted Runners](../self-hosted-runners.md). The templates do not work on GitHub Enterprise Server.

## Several Firmware Projects in One Repository

One call per project, with a matrix over `project-path`:

```yaml
jobs:
  firmware:
    strategy:
      fail-fast: false
      matrix:
        project: [gateway, sensor]
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/stm32-build.yml@main
    with:
      toolchain-version: 16.2.rel1
      project-path: firmware/${{ matrix.project }}
```

The names come from the last part of the path, so the artifacts do not collide. Two directories with the same last part,
such as `a/app` and `b/app`, need a `project-name`. The outputs of such a call come from only one of its
runs; use the artifacts instead.

## Tests on a Real Board

The templates cannot flash a board: GitHub's runners have none. What works is a job of your own behind the template, on a
runner with the board connected:

```yaml
  hardware:
    needs: firmware
    if: github.event_name != 'pull_request'
    runs-on: [self-hosted, firmware-lab]
    timeout-minutes: 15
    permissions:
      contents: read
    # One board, one test at a time
    concurrency: board-gateway
    steps:
      - uses: actions/download-artifact@v8
        with:
          name: firmware-${{ needs.firmware.outputs.project }}@Release
      - run: sha256sum -c SHA256SUMS
      # Then flash the file and read the serial port
```

**Not covered by our CI:** nobody has run this example with a board.

## Demos

[`demos/`](../../demos/README.md) has one project per template. They are built, tested and simulated on every change of a
template, and their workflows `demo-*.yml` show each input in use.
