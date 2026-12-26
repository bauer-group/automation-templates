# 🔌 STM32 Build

`stm32-build.yml` builds firmware for STM32 from the CMake presets of your project, the way CubeMX generates them. It
checks the result, measures it, and packs it with checksums.

Everything that is the same in all firmware templates is in [Which Firmware Template Do I Choose?](embedded-overview.md):
the common inputs, artifact names, `firmware.json`, size budget, release builds, required check.

## What It Does

| Job | What happens |
| --- | --- |
| Prepare | Checks every input before a build starts, decides the version |
| Build, one per preset | Compiles with the compiler version you name, looks for the version in the flash content, writes `.bin`, `.hex`, `.elf` and `.map`, compares the size with the budget, runs cppcheck on your own files |
| Host Tests | Runs your unit tests on the runner with CTest, measures coverage |
| Simulation | Boots the finished `.elf` in [Renode](https://renode.io) and reads the serial port |
| Firmware Gate | One result for all of it. Make this one the required check |

**What it does not do**

- No Makefile, CubeIDE or Keil projects. CubeMX can switch a project to CMake: *Project Manager*, *Toolchain / IDE*,
  *CMake*.
- No signing, bootloader or DFU files.
- No chips with two cores in one build. A build with two ELF files stops with a message; one preset per core is the way,
  but no demo proves it.
- Not on GitHub Enterprise Server.

**Tested with** the [demo project](../../demos/stm32) for the STM32F407 Discovery board, on every change:
Arm GNU Toolchain 16.2.rel1 and 15.3.rel1, Ubuntu 24.04, CMake presets, Renode 1.17.1.

**Not tested:** a project that CubeMX itself generated. The demo has the same layout, but was written by hand. Other
Cortex-M chips should work, because nothing in the template is specific to ST. What else nobody has tried:
[What Is Not Proven](embedded-overview.md#what-is-not-proven).

## Quick Start

```yaml
name: 🔌 Firmware

on:
  push:
    branches: [main]
    tags: ['v*']
  pull_request:

jobs:
  firmware:
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/stm32-build.yml@main
    with:
      toolchain-version: 16.2.rel1
```

This builds the preset `Release` of the project in the root of the repository. More examples:
[github/workflows/examples/stm32-build](../../github/workflows/examples/stm32-build). A call with every check is the job
`main` in [demo-stm32.yml](../../.github/workflows/demo-stm32.yml).

## What Your Project Needs

**1. `CMakePresets.json`** in `project-path`, with a configure preset that names the toolchain file. CubeMX writes both.
The toolchain file must find `arm-none-eabi-gcc` in `PATH`.

**2. The version.** The template passes `-DFIRMWARE_VERSION=1.4.0` to CMake. Bring it into the code, in `CMakeLists.txt`:

```cmake
set(FIRMWARE_VERSION "0.0.0-dev" CACHE STRING "Version that the firmware reports")
set_source_files_properties(Core/Src/main.c PROPERTIES COMPILE_DEFINITIONS FIRMWARE_VERSION="${FIRMWARE_VERSION}")
```

Name only the files that use it. With `target_compile_definitions`, each commit changes the version and so recompiles
everything, without help from the compiler cache.

Then use it, for example in a start message: `printf("gateway " FIRMWARE_VERSION "\r\n");`. The template looks for the text
in the flash content of the finished file. A macro that no code uses is only in the debug data and does not count. A
release build without its version fails, any other build shows a warning.

**3. A linker map**, from which the memory regions are read. CubeMX sets it. Otherwise:

```cmake
target_link_options(${CMAKE_PROJECT_NAME} PRIVATE -Wl,-Map=${CMAKE_PROJECT_NAME}.map)
```

**4. Recommended: `-g3` in the release preset, too.** CubeMX writes `-g0` there. Debug data is only in the ELF file; the
`.bin` of the demo is byte for byte the same with and without it. Without it, nobody can turn the address of a crash into a
source line.

## Inputs

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `toolchain-version` | string | **required** | Arm GNU Toolchain, for example `16.2.rel1`. There is no default, because a new compiler changes your firmware |
| `toolchain-sha256` | string | empty | SHA-256 of the toolchain archive. Needed only for a version that the template does not know |
| `presets` | string | `["Release"]` | JSON list of the CMake configure presets to build. The build name is the preset name |

The common inputs are in the [overview](embedded-overview.md#common-inputs). For STM32:

- `host-tests` is the name of a CMake configure preset.
- `size-budget` uses the region names of your linker script, for example `FLASH`, `RAM`, `CCMRAM`.

Known toolchain versions: see [`tools.json`](../../.github/firmware/tools.json).

## Host Tests

Logic without registers can be tested on the PC in milliseconds. It takes three steps.

**1. A preset without a toolchain file.** Add one entry to each of these lists in `CMakePresets.json`. The template needs only
the first; the other two make the commands below work on your computer:

```json
{
  "version": 3,
  "configurePresets": [
    { "name": "host-tests", "generator": "Ninja", "binaryDir": "${sourceDir}/build/${presetName}" }
  ],
  "buildPresets": [
    { "name": "host-tests", "configurePreset": "host-tests" }
  ],
  "testPresets": [
    { "name": "host-tests", "configurePreset": "host-tests", "output": { "outputOnFailure": true } }
  ]
}
```

**2. The tests instead of the firmware.** Put this block into `CMakeLists.txt` **after** `project()`, because CMake knows only
then whether it builds for another processor, and before the first target of the firmware. Register each test with `add_test`
in `tests/CMakeLists.txt`:

```cmake
if(NOT CMAKE_CROSSCOMPILING)
  enable_testing()
  add_subdirectory(tests)
  return()
endif()
```

**3. The inputs of the template:**

```yaml
      host-tests: host-tests
      coverage-minimum: 80
```

- A preset without any test is a failure.
- For coverage, compile and link the tests with `--coverage`, see [tests/CMakeLists.txt](../../demos/stm32/tests/CMakeLists.txt).
- To count only your own code, put a `gcovr.cfg` into `project-path`, see [gcovr.cfg](../../demos/stm32/gcovr.cfg).
- A test may take at most 5 minutes.

On your computer:

```bash
cmake --preset host-tests && cmake --build --preset host-tests && ctest --preset host-tests
```

## Simulation

Renode runs the same ELF file that is delivered, on a simulated chip. The test is a Robot Framework file:

```robotframework
*** Settings ***
Test Setup        Renode Test Setup
Test Teardown     Renode Test Teardown

*** Test Cases ***
Boots And Reports Its Version
    Execute Command             mach create
    Execute Command             machine LoadPlatformDescription @platforms/boards/stm32f4_discovery-kit.repl
    Execute Command             sysbus LoadELF @${ELF}
    Create Terminal Tester      sysbus.usart2
    Start Emulation
    Wait For Line On Uart       demo ${VERSION}       timeout=5
```

```yaml
      simulation-tests: simulation/boot.robot
      simulation-builds: '["Release"]'      # leave it out to simulate every build
```

The template sets `ELF`, `VERSION` and `BUILD`. `simulation-tests` can also be a directory: then all `*.robot` files in it
run. One simulation job may run for 10 minutes.

**Which chips?** Only the STM32F407 is tested here. Renode 1.17.1 also brings descriptions of these; whether your
peripherals are simulated, you have to try:

| | |
| --- | --- |
| Boards | `stm32f072b_discovery`, `stm32f4_discovery-kit`, `stm32f7_discovery-bb`, `nucleo_f767zi`, `nucleo_h753zi`, `nucleo_wba52cg`, `stm32h747-disco` |
| Chips | `stm32f0`, `f042`, `f072`, `f103`, `f4`, `f412`, `f429`, `f746`, `f777`, `g0`, `h7`, `h743`, `h747`, `h753`, `l071`, `l072`, `l151`, `l552`, `w108`, `wba52` |

A simulator does not know timing, analog values or electrical errors. It finds a firmware that no longer starts, not one
that misses its deadline.

## Static Analysis

cppcheck reads your own files with the flags of the real build. Errors and warnings fail the build, everything else is
listed. Files outside of `project-path`, in `Drivers/`, in `Middlewares/`, and everything that CMake loaded with
`FetchContent` are left out.

- Leave out more: `static-analysis-exclude`, one pattern per line.
- Accept one finding: `// cppcheck-suppress arrayIndexOutOfBounds` in the line above.
- Warning *Static analysis is not complete*: cppcheck stopped in a file of a vendor, so your file that includes it is only
  partly checked. The message names the place.

## Files and Flashing

Each build gives one artifact `firmware-<project>@<preset>`. The commands below are **not proven without hardware**: no
board is connected to our runners.

| File | For | Command |
| --- | --- | --- |
| `….bin` | Flash content without addresses. The start address is in `firmware.json` | `st-flash --reset write <file>.bin 0x8000000` |
| `….hex` | Flash content with addresses | `STM32_Programmer_CLI -c port=SWD -w <file>.hex -v -rst` |
| `….elf` | Debugger, crash addresses | `arm-none-eabi-addr2line -e <file>.elf -f 0x08001234` |
| `….map` | What needs how much space | |
| `firmware.json`, `SHA256SUMS` | Origin and checksums | `sha256sum -c SHA256SUMS` |

Keep the ELF file of every version you deliver. Without it, crash addresses of devices in the field are only numbers.

## Time and Size

Measured with the demo on `ubuntu-24.04`, without any cache:

| Job | Seconds |
| --- | --- |
| Prepare | 7 |
| Build, each | 45 to 55, of which 15 for the toolchain and 15 for packages |
| Host Tests | 22 |
| Simulation, each | 23 |
| Whole call: two builds, host tests, two simulations | about 100 |

The package servers of Ubuntu are sometimes slow: in one of our runs, installing cppcheck and Ninja took three minutes.

With caches from the default branch, a build of this small demo takes 40 to 55 seconds: unpacking the compiler and
installing packages stay. After a new commit, the compiler cache delivers 8 of the 9 files; only the one with
the version is compiled again. The summary of each run shows the hits.

The demo needs 4,972 bytes of flash as `Release` and 8,508 as `Debug`. Its artifact has 350 KB, nearly all of it debug data
in the ELF file. A simulation adds 330 KB for 3 days and a report of 160 KB.

## Error Messages

| Message | Cause and remedy |
| --- | --- |
| `No CMakePresets.json in …` | `project-path` is wrong, or the project is not a CMake project. In CubeMX: *Project Manager*, *Toolchain / IDE*, *CMake* |
| `presets: the preset "release" does not exist. Available: Debug, Release.` | Upper and lower case count |
| `… is not in tools.json. Set toolchain-sha256 …` | See [Another Toolchain Version](#another-toolchain-version) |
| `The flash image does not contain the version 1.4.0.` | The macro does not reach the code, or no code uses it. See [What Your Project Needs](#what-your-project-needs) |
| `The build made no ELF file.` | The preset builds only libraries. The default target must contain the program |
| `Found 2 ELF files: cm4.elf, cm7.elf.` | One image per preset. Give each core its own preset |
| `… is not a program for an Arm processor.` | The preset has no `toolchainFile` and builds for the PC |
| `No linker map … Add target_link_options(…)` | Add the line that the message shows |
| `The image reaches from 0x08000000 to 0x20000100, so the .bin file would have 384 MB.` | A section with content has a load address in RAM. In the linker script: `AT > FLASH`, or `(NOLOAD)` for data that is not flashed |
| `size-budget line 1: Release has no region "FLSH". Regions: RAM, FLASH.` | Typing error in the budget |
| `coverage-minimum is set, but host-tests is empty.` | Coverage comes from the host tests |
| `undefined reference to '_init'` | Your linker flags have `-nostartfiles`, but newlib needs the start files. Remove it |
| Linker warning `_write is not implemented and will always fail` | Normal with `nosys.specs`, as long as you do not use `printf` |
| `Line containing >>demo 1.4.0<<` in the simulation | The line did not come in time. Open `report.html` in the artifact `reports-…@simulation@…` |

## Another Toolchain Version

Your workflow names the compiler, so it changes only when you change it.

1. Read the [release notes of Arm](https://gitlab.arm.com/tooling/gnu-toolchains-for-arm/-/releases).
2. Change `toolchain-version` on a branch.
3. Compare the size in the summary with `main`, and test on a board.

For a version that is not in [`tools.json`](../../.github/firmware/tools.json), also give the checksum. Arm publishes it
beside the archive:

```bash
V=15.3.rel1
curl -fsSL "https://gitlab.arm.com/api/v4/projects/tooling%2Fgnu-toolchains-for-arm/packages/generic/gnu-toolchain/$V/arm-gnu-toolchain-$V-x86_64-arm-none-eabi.tar.xz.sha256asc"
```

```yaml
      toolchain-version: 15.3.rel1
      toolchain-sha256: 563bebb2b97d53382b956d6ee1fe61e2cae26699901417234a37df505ef9b5fa
```
