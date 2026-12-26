# Firmware Demos

One small project per firmware template. They run on every change of a template, so they show that it works, and their
workflows are examples that work.

| Project | Workflow | Shows |
| --- | --- | --- |
| [`platformio/`](platformio/) | [`demo-platformio.yml`](../.github/workflows/demo-platformio.yml) | Arduino for an Uno and an ESP32-C3, tests on the PC, size budget |
| [`platformio/espidf/`](platformio/espidf/) | the same | ESP-IDF as framework of PlatformIO, a release version |

[`demo-firmware-release.yml`](../.github/workflows/demo-firmware-release.yml) attaches the PlatformIO demo to a draft
release and deletes it again.

All of them are the same program: it puts five bytes into a ring buffer and prints two lines. You can compare the
templates directly.

```text
demo <version>
DEMO_READY count=5
```

The two files of the ring buffer are copies. `tools/tests/test_firmware_contract.py` keeps them equal.

## Try It

```bash
cd demos/platformio
pip install platformio==6.2.0
pio test -e native       # the tests, on your PC. Needs gcc
pio run -e uno           # a firmware
```

## Every Check Can Fail

A check that has never been red proves nothing. The job `❌ Expected Failures` of each demo therefore gives the real steps
of the template a wrong version, a budget that is too small, or a defect in the code. It is green only if the step
stops with the right message. `break.sh` plants the error for the unit tests.

To see a job and the gate turn really red, start a demo by hand and choose `size-budget` or `host-tests` for `break`.
