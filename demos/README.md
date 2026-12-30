# 📟 Firmware Demos

> [`zizmor/`](zizmor/README.md) is not about firmware: it holds small workflows that test the
> [workflow security scan](../docs/workflows/modules-zizmor-scan.md). [`vulnerability-scan/`](vulnerability-scan/README.md)
> holds lockfiles for the [vulnerability scan](../docs/workflows/modules-vulnerability-scan.md), and
> [`docker-build/`](docker-build/README.md) a small image for the [Docker build](../docs/workflows/docker-build.md).

One small project per firmware template. They do two jobs:

- **Tests:** each change of a template builds and tests its demo, and proves that every check really fails when it
  should. Every Sunday they run again, to notice changes in downloads and runner images.
- **Examples:** the layout, the build files and the workflow of a project that works.

| Project | Hardware | Template | Workflow |
| --- | --- | --- | --- |
| [`esp32/`](esp32) | ESP32-C3, ESP32-S3, ESP32-C6 | [`esp32-build.yml`](../docs/workflows/esp32-build.md) | [`demo-esp32.yml`](../.github/workflows/demo-esp32.yml) |
| [`stm32/`](stm32) | STM32F407 Discovery | [`stm32-build.yml`](../docs/workflows/stm32-build.md) | [`demo-stm32.yml`](../.github/workflows/demo-stm32.yml) |
| [`platformio/`](platformio) | Arduino Uno, ESP32-C3 | [`platformio-build.yml`](../docs/workflows/platformio-build.md) | [`demo-platformio.yml`](../.github/workflows/demo-platformio.yml) |
| [`zephyr/`](zephyr) | Nucleo-F767ZI, Cortex-M3 in QEMU | [`zephyr-build.yml`](../docs/workflows/zephyr-build.md) | [`demo-zephyr.yml`](../.github/workflows/demo-zephyr.yml) |

[`platformio/espidf/`](platformio/espidf) is a second PlatformIO project, with ESP-IDF as framework.
[`demo-firmware-release.yml`](../.github/workflows/demo-firmware-release.yml) attaches the STM32 and the PlatformIO demo to a
draft release with [`firmware-release.yml`](../docs/workflows/firmware-release.md) and deletes it again.

No board is connected to the runners. That the firmware runs is shown in a simulator, not on hardware.

## What All of Them Do

The programs are the same, so you can compare the templates. Each fills a ring buffer with five bytes and prints:

```text
demo 1.4.0
DEMO_READY count=5
```

The first line proves that the version of the workflow arrives in the chip. The boot tests wait for both.

| File | Purpose |
| --- | --- |
| `ringbuf.c`, `ringbuf.h` | The code under test. `tools/tests/test_firmware_contract.py` keeps the copies equal |
| Unit tests | Run on the PC. Those of STM32 leave out reading from an empty buffer, so that the coverage is below 100 % and its limit can be tested |
| `break.sh` | Plants an error in `ringbuf.c`. The demo workflow uses it to show that a failing test turns the run red |

## Run a Demo on Your Computer

**PlatformIO** is the quickest start. It needs Python, and `gcc` for the tests:

```bash
python3 -m venv ~/platformio && source ~/platformio/bin/activate
pip install platformio==6.2.0
cd demos/platformio
pio test -e native       # the tests, on your PC
pio run -e uno           # a firmware
```

**STM32** needs CMake 3.22 or newer, Ninja, a C compiler, and for the firmware the
[Arm GNU Toolchain](https://gitlab.arm.com/tooling/gnu-toolchains-for-arm/-/releases) in `PATH`:

```bash
cd demos/stm32
cmake --preset host-tests && cmake --build --preset host-tests && ctest --preset host-tests
cmake --preset Release && cmake --build --preset Release                # build/Release/demo.elf
```

Its boot test needs [Renode](https://github.com/renode/renode/releases) and the Python packages of Renode's
`tests/requirements.txt`:

```bash
renode-test --variable "ELF:$PWD/build/Release/demo.elf" --variable VERSION:0.0.0-dev simulation/boot.robot
```

**Zephyr** needs the packages of the operating system from the section *Install dependencies* of
[Zephyr's guide](https://docs.zephyrproject.org/latest/develop/getting_started/index.html), and about 7 GB of disk space.
Zephyr lies beside this repository, not in it, so start in a new directory:

```bash
mkdir demo-workspace && cd demo-workspace
python3 -m venv .venv && source .venv/bin/activate
pip install west
git clone https://github.com/bauer-group/automation-templates repo
west init -l --mf demos/zephyr/west.yml repo               # the manifest is not in the root here
west update
west packages pip --install
west sdk install -t arm-zephyr-eabi
west twister -T repo/demos/zephyr/tests -p native_sim      # the tests, on your PC
west build -b nucleo_f767zi repo/demos/zephyr/app          # a firmware: build/zephyr/zephyr.hex
```

**ESP32** needs [ESP-IDF](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c3/get-started/).

## See a Check Fail

A check that has never been red proves nothing. The job `❌ Expected Failures` of each demo therefore gives the real steps of
the template a wrong version, a budget that is too small, or a defect in the code. It is green only if each step stops with
the right message.

To see a run and its gate turn really red: *Actions*, the workflow of the demo, *Run workflow*, and choose `size-budget` or
`host-tests` for `break`.
