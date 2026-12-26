# Firmware Release Examples

| File | Use it for |
| --- | --- |
| [`tag-release.yml`](tag-release.yml) | You choose the version and push a tag |
| [`semantic-release.yml`](semantic-release.yml) | The commit messages choose the version |
| [`hardware-test.yml`](hardware-test.yml) | Test the finished firmware on a board at your own runner. **Not covered by our CI: needs a board** |

Copy a file to `.github/workflows/` of your repository. The examples build a PlatformIO project; for another one, call
`esp32-build.yml`, `stm32-build.yml` or `zephyr-build.yml` instead. The release job stays the same.

Inputs, attached files and error messages: [Firmware Release](../../../../docs/workflows/firmware-release.md)

## Hardware Test: Other Boards

Replace the last two steps of `hardware-test.yml`. **Not proven, we have no board in the CI.**

**STM32** with [probe-rs](https://probe.rs/) and a debug probe:

```bash
probe-rs download --chip STM32F407VGTx --verify "firmware/gateway-$VERSION_BUILT-Release.elf"
probe-rs reset --chip STM32F407VGTx
```

**ESP32 with ESP-IDF:** the file for `simulation-tests` also runs on a board. The build has to be made with
`simulation-tests`, and the artifact is `simulation-<project>@<build>`:

```bash
pytest --embedded-services esp,idf --target esp32c3 --port "$PORT" --app-path . --build-dir firmware test_boot.py
```

**Zephyr:** Twister builds the tests itself and runs them on the boards in a list. Make the list once with
`west twister --generate-hardware-map map.yml`, then:

```bash
west twister --testsuite-root tests --device-testing --hardware-map map.yml
```
