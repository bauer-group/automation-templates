# 📟 Which Firmware Template Do I Choose?

| Your project has | Template |
| --- | --- |
| `sdkconfig` and `idf_component_register` | [`esp32-build.yml`](esp32-build.md), for ESP-IDF |
| A `.ioc` file, or CMake with `arm-none-eabi-gcc` for STM32 | [`stm32-build.yml`](stm32-build.md) |
| `platformio.ini` | [`platformio-build.yml`](platformio-build.md), also for ESP32 and STM32 |
| `prj.conf` and `west.yml` | [`zephyr-build.yml`](zephyr-build.md) |
| Its own build container, the Pico SDK, or driver plus firmware | [`containerized-embedded-build.yml`](../../github/workflows/examples/containerized-embedded-build) |
| Only a `Makefile` for a PC program | [`makefile-build.yml`](makefile-build.md) |

For a signed ESP-IDF project choose `esp32-build.yml`, also if PlatformIO could build it: the PlatformIO template does not
sign. [`firmware-release.yml`](firmware-release.md) attaches the results of the first four to a GitHub release.

The rest of this page is the same for ESP32, STM32, PlatformIO and Zephyr. What is special for one of them is on its own
page. In the tables, **E** is ESP32, **S** STM32, **P** PlatformIO, **Z** Zephyr. For each of them,
[`demos/`](../../demos/README.md) has a small project that uses the template.

## What Happens in a Run

| Job | What it does |
| --- | --- |
| 🔧 Prepare | Checks all inputs, finds the version, makes the list of builds |
| 🏗️ Build | One job per build: compile, look for the version **in the finished file**, measure, pack, run cppcheck |
| 🧪 Host Tests | Runs your unit tests on the runner. Only with `host-tests` |
| 🧪 Simulation | Starts the finished firmware in a simulator. Only with `simulation-tests`; not in PlatformIO |
| 🔐 Sign | Signs release builds, if the build and all tests you asked for are green. Only with `signing-public-key`; ESP32 and Zephyr |
| ✅ Firmware Gate | Green only if everything you asked for was done and is fine |

A job that is not needed is skipped. GitHub then shows its name as `🔐 Sign (${{ matrix.id }})`, which is no error.

A run needs `permissions: contents: read` and, without signing, no secret.

The version of the compiler or framework is always in **your** repository, never in the template. An update of the template
does not change your compiler. Update it like code: change the number, look at the size and the tests, merge.

## Common Inputs

Name, type and default are the same in every template that has the input.

| Input | Type | Default | In | Meaning |
| --- | --- | --- | --- | --- |
| `project-path` | string | `.` | all | Directory of the firmware project in the repository |
| `project-name` | string | empty | all | Name in file and artifact names: letters, digits, `.`, `_`, `-`, at most 64. Empty: last part of `project-path`, or the repository name |
| `version` | string | empty | all | Firmware version, for example `1.4.0`. Empty: see [Version](#version-and-release-build) |
| `build-args` | string | empty | E S Z | Extra CMake arguments. Quotes group words, nothing is executed. For PlatformIO use `platformio.ini` |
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

**Paths:** every path is relative to `project-path`, except `project-path` itself. `../keys/gateway.pub.pem` is allowed, as
long as it stays in the repository. A path that does not exist stops the run before the first build.

**Lists:** every list of names is JSON, for example `'["Debug", "Release"]'`. Limits and exclude patterns are one per line.

### Host Tests

`host-tests` is the only common input whose value depends on the template:

| Template | Value | Example |
| --- | --- | --- |
| ESP32 | Directory of an ESP-IDF project for the target `linux` | `host_test` |
| STM32 | Name of a CMake configure preset with CTest tests | `host-tests` |
| PlatformIO | JSON list of environments | `'["native"]'` |
| Zephyr | Test directory for Twister | `tests` |

A run in which no test was executed is a failure.

## Outputs

| Output | Content |
| --- | --- |
| `version` | Version built into the firmware |
| `project` | Name of the project in file and artifact names |
| `builds` | JSON list of the build names, for example `["esp32c3-release"]` |
| `release-build` | `true` for a [release build](#version-and-release-build) |
| `artifact-pattern` | `firmware-<project>@*`, for `firmware-release.yml` |

## Version and Release Build

| Situation | Version in the firmware | Release build |
| --- | --- | --- |
| The input `version` is given (`v1.4.0` or `1.4.0`) | `1.4.0` | yes |
| Run on the tag `v1.4.0` | `1.4.0` | yes |
| Anything else | `0.0.0-dev.g` and 7 characters of the commit | no |
| Any pull request or merge queue | as above | never |

Allowed are `1.4.0` and `1.4.0-rc.1`. A `+` is refused, because Zephyr cannot store it. A tag that is not a version stops
the run, so limit your trigger, for example to `tags: ['v*']`.

In a release build, a firmware that does not contain its version is an error. In other builds it is a warning. A longer
version is another version: `1.4.0-dev` does not count as `1.4.0`, and neither does `1.4.0-F407`, so print the version on
its own, followed by a space.

**Signing (ESP32, Zephyr)** happens only in release builds, and only for the events `push`, `workflow_dispatch`, `schedule`,
`release` and `repository_dispatch`. Another event could run foreign code beside your key, so it stops with an error. The
private key is the secret `FIRMWARE_SIGNING_KEY_PEM`. Only the job 🔐 Sign gets it, and that job runs no code of your
repository. If you ask for signing, an unsigned build has another artifact name (`unsigned-firmware-…`), so it cannot get
into a release by mistake. How to make a key: [ESP32](esp32-build.md#signing), [Zephyr](zephyr-build.md#signing).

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
| `reports-<project>@build@<build>`, `reports-<project>@host-tests`, `reports-<project>@simulation@<build>` | cppcheck and other reports of the build; test results and coverage; simulator logs |
| `simulation-<project>@<build>` | What the simulator boots. Kept for 3 days |
| `project-<project>@<number>` | Path of the project, for the check that no other project in the run has its name. Kept for 30 days |

**Files** are called `<project>-<version>-<build>` and then:

| Ending | Content | In |
| --- | --- | --- |
| `.bin` | The application, for the flash or for an update | all; not for AVR |
| `.hex` | The application with addresses | S P Z |
| `-factory.bin`, `-factory.hex` | Everything a new device needs, in one file. **On an ESP32 it erases the stored settings (NVS)** | E, P for ESP32, Z with MCUboot |
| `-bootloader.…`, `-partition-table.bin`, `-ota-data.bin` | The single parts | E P Z |
| `.elf`, `.map` | For the debugger and for crash addresses. Keep them for every version you deliver | all |
| `.config` | Configuration of the build. It stays in the artifact of the run and is not attached to a release | E Z |
| `-sbom.…` | Software bill of materials | E Z |

> **Keep passwords and keys out of the build configuration.** They are readable in `.config`, and also in the binary that
> every device carries.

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
or is not flashed. `signing.state` is `none` (the device checks no signature), `unsigned` (the job Sign signs
it in a release build), `dev` (the device accepts a key that is not secret) or `signed`. The release workflow refuses `unsigned` and `dev`.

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

Give each firmware workflow in the repository its own job id, for example `stm32` and `zephyr`. Otherwise their checks have the
same name. A file with two calls has two gates; require both.

The names of the build jobs change with your chips and presets, the name of the gate does not. The gate also fails if a job
you asked for did not run.

Do not combine a required check with `paths:` under `pull_request:`. If no file matches, the workflow does not start, and
the check stays pending for ever.

## Pull Requests and Forks

Pull requests run completely: they need no secret, never sign, and read the caches without writing to them. That holds for
forks, too, but [we have not tried one](#what-is-not-proven). In a private repository, GitHub starts no workflow for a fork
until you allow it in the settings. Use `pull_request`, **never** `pull_request_target`: that would run foreign code with the
rights of your repository.

With a merge queue, add `merge_group:` under `on:`. Without it, the required check never reports and the queue waits.

`pre-build-command`, CMake files and tests are code of the pull request. On GitHub's runners this is harmless.

## Several Firmware Projects in One Repository

Call the template once per project, with a matrix over `project-path`:
[`monorepo.yml`](../../github/workflows/examples/platformio-build/monorepo.yml) shows it for PlatformIO, with one required
check for all. The other templates are called the same way.

- The names come from the last part of the path. Two directories with the same last part, such as `a/app` and `b/app`,
  need a `project-name`. Without one the run stops, because the files of one would replace those of the other.
- Several calls for the **same** project need different builds, for example other chips. Two calls with the same build stop
  the run, but only if both start in the same attempt: after *Re-run failed jobs*, a second call looks like the first one,
  run again.
- Only one of several calls for the same project may have `host-tests`, because the reports have one name,
  `reports-<project>@host-tests`. Otherwise give each call its own `project-name`.
- The outputs of a call with a matrix come from only one of its runs; use the artifacts instead.
- For tags such as `gateway-v1.4.0`, pass the `version` yourself.

## Self-Hosted Runners

Set `runs-on`, for example `'["self-hosted", "linux", "x64"]'`. [Not tried yet.](#what-is-not-proven) The runner needs Linux
x86_64, best Ubuntu 24.04, and:

| Template | Also needs |
| --- | --- |
| ESP32 | Docker; `sudo` for missing packages of the simulator |
| STM32, Zephyr | `sudo` without a password, if packages are missing |
| PlatformIO | `gcc` for the tests on the runner, about 6.5 GB of disk space for an ESP32 environment |

- **Never for pull requests from forks**: their code would run on your machine.
- The templates create folders named `firmware-…` in the workspace and remove them at the start of each job.
- The templates do not work on GitHub Enterprise Server.

More in [Self-Hosted Runners](../self-hosted-runners.md).

## Tests on a Real Board

The templates stop at the simulator: GitHub's runners have no board. For a real one, add a job of your own behind the
template, on a runner with the board connected: [`hardware-test.yml`](../../github/workflows/examples/firmware-release/hardware-test.yml).
[Not tried yet.](#what-is-not-proven)

## What Is Not Proven

*Tested* and *proven* on these pages mean: a [demo](../../demos/README.md) showed it on a runner of GitHub, in this
repository, after a push. On 2026-12-27 we also called the templates once from a private repository: with the files of
`github/workflows/examples/`, adapted to its folders and environments and with the release jobs from
[Signed Firmware in a Release](firmware-release.md#signed-firmware-in-a-release), on `main`, for pull requests and on tags, up
to published releases. Our CI does not repeat that. Everything in this list has **not** been tried, as of 2026-12-27.
What the pages say about it comes from the code, from unit tests, or from the documentation of the makers.

| Topic | Not tried |
| --- | --- |
| Events | A pull request from a fork, and a merge queue |
| Callers | A call from another public repository |
| Weekly runs | Those of the four build demos. The one of the release rehearsal ran |
| Release | An upload that GitHub interrupted, and a tag that moved after the release. Both only ran against a stand-in for `gh` |
| Proof of origin | One for the firmware of another public repository |
| Signing | An environment with a reviewer or a waiting time |
| Runners | A self-hosted runner |
| Boards | Every command that flashes, the example `hardware-test.yml` and its variants, a device that refuses a wrong signature, an update over the air. For ESP32 also the [test on your desk](esp32-build.md#simulation) |
| ESP32 | Other chips than ESP32-C3, S3 and C6 (C5: once), ESP-IDF v5.4 and v6.0, the start of a factory image with a P-384 key |
| STM32 | A project that CubeMX itself generated, chips with two cores, other chips than the STM32F407 |
| PlatformIO | Other platforms and boards than those in [its table](platformio-build.md), the stop for Secure Boot and flash encryption |
| Zephyr | Boards that start through Trusted Firmware-M (`/ns`), a version of the SDK that is not in `tools.json`, the stop for options of MCUboot that the template does not sign or that turn the signature off, other boards than those on [its page](zephyr-build.md#what-it-does) |
