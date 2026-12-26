# 📟 Firmware Demos

One small project per firmware template. They do two jobs:

- **Tests:** each change of a template builds, tests and simulates its demo, and proves that every check really fails
  when it should. Every Sunday they run again, to notice changes in downloads and runner images.
- **Examples:** the layout, the build files and the workflow of a project that works.

| Project | Hardware | Template | Workflow |
| --- | --- | --- | --- |
| `esp32/` | ESP32-C3, ESP32-S3, ESP32-C6 | `esp32-build.yml` | `demo-esp32.yml` |
| [`stm32/`](stm32) | STM32F407 Discovery | [`stm32-build.yml`](../docs/workflows/stm32-build.md) | [`demo-stm32.yml`](../.github/workflows/demo-stm32.yml) |
| `platformio/` | Arduino Uno, ESP32-C3 | `platformio-build.yml` | `demo-platformio.yml` |
| `zephyr/` | Nucleo-F767ZI, Cortex-M3 in QEMU | `zephyr-build.yml` | `demo-zephyr.yml` |

No board is connected to the runners. That the firmware runs is shown in a simulator, not on hardware.

## What All of Them Do

The four programs are the same, so you can compare the templates. Each fills a ring buffer with five bytes and prints:

```text
demo 1.4.0
DEMO_READY count=5
```

The first line proves that the version of the workflow arrives in the chip. The boot tests wait for both.

| File | Purpose |
| --- | --- |
| `ringbuf.c`, `ringbuf.h` | The code under test, the same in all projects. A test compares the copies |
| Unit tests | Run on the PC. They do not pop from an empty buffer, so that the coverage is below 100 % and the limit can be tested |
| `break.sh` | Plants an error in `ringbuf.c`. The demo workflow uses it to show that a failing test turns the run red |

## Run the STM32 Demo on Your Computer

You need CMake 3.22 or newer, Ninja, a C compiler, and for the firmware the
[Arm GNU Toolchain](https://gitlab.arm.com/tooling/gnu-toolchains-for-arm/-/releases) in `PATH`.

```bash
cd demos/stm32

cmake --preset Release && cmake --build --preset Release                # build/Release/demo.elf

cmake --preset host-tests && cmake --build --preset host-tests && ctest --preset host-tests
```

The boot test needs [Renode](https://github.com/renode/renode/releases) and the Python packages of its
`tests/requirements.txt`:

```bash
renode-test --variable ELF:$PWD/build/Release/demo.elf --variable VERSION:0.0.0-dev simulation/boot.robot
```

## See a Check Fail

*Actions*, *Demo: STM32*, *Run workflow*, input `break`: the run must turn red, and so must the job *Firmware Gate*. The
job *Expected Failures* does the same in small in every run, and is green when each step fails for the right reason.
