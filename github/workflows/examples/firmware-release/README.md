# 🚀 Firmware Release Examples

| File | Use it for |
| --- | --- |
| [`tag-release.yml`](tag-release.yml) | You choose the version and push a tag |
| [`semantic-release.yml`](semantic-release.yml) | The commit messages choose the version |
| [`hardware-test.yml`](hardware-test.yml) | Test the finished firmware on a board at your own runner. **Not covered by our CI: needs a board** |

Copy a file to `.github/workflows/` of your repository. The examples build an ESP-IDF or a PlatformIO project; for another
one, call [its template](../../../../docs/workflows/embedded-overview.md) instead. The release job stays the same.

We tried `tag-release.yml` and `semantic-release.yml` once in a private repository, on 2026-12-27. What nobody has tried:
[What Is Not Proven](../../../../docs/workflows/embedded-overview.md#what-is-not-proven).

These files do not sign. For signed firmware, take [`full.yml`](../esp32-build/full.yml) for ESP32 or
[`mcuboot-signed.yml`](../zephyr-build/mcuboot-signed.yml) for Zephyr: they test, sign and make the release for a tag. With
semantic-release, see [Signed Firmware in a Release](../../../../docs/workflows/firmware-release.md#signed-firmware-in-a-release).

Inputs, attached files and error messages: [Firmware Release](../../../../docs/workflows/firmware-release.md)

## Hardware Test: Other Boards

`hardware-test.yml` builds with PlatformIO and writes to an ESP32. These are the changes for other projects.
**Not proven, no run of ours has a board.**

### ESP32 with ESP-IDF

Your file for `simulation-tests` also runs on a board. Replace the job `firmware`:

```yaml
  firmware:
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/esp32-build.yml@main
    with:
      idf-version: v6.1.1
      targets: '["esp32c3"]'
      project-name: gateway
      simulation-tests: test_boot.py       # without it, there is no artifact simulation-…
```

Keep the beginning of the job `board`, with `concurrency` and `env`, and replace all its steps:

```yaml
    steps:
      - name: "📥 Checkout Repository"      # for test_boot.py. It also removes the files of the last run
        uses: actions/checkout@v7
        with:
          persist-credentials: false

      - name: "📥 Download Build"           # simulation-<project>@<build>
        uses: actions/download-artifact@v8
        with:
          name: simulation-gateway@esp32c3-default
          path: firmware-simulation

      - name: "🧪 Flash and Test"
        run: |
          set -euo pipefail
          export FIRMWARE_VERSION="$VERSION_BUILT"      # test_boot.py waits for it
          python3 -m venv --clear "$RUNNER_TEMP/venv"
          "$RUNNER_TEMP/venv/bin/pip" install --quiet 'pytest-embedded-idf[serial]==2.12.0' esptool==5.7.0
          "$RUNNER_TEMP/venv/bin/pytest" test_boot.py --embedded-services esp,idf --target esp32c3 --port "$PORT" \
            --app-path . --build-dir "$PWD/firmware-simulation"
```

- We ran the last step with the files of the ESP32 demo, without a board: it finds the files and the test, and stops because the
  port does not exist.
- If the project is in a subdirectory, put it in front of `test_boot.py`.
- **Only for a configuration without signed apps.** The files in `simulation-…` have no signature, and with signed apps such a
  firmware does not start. For signed apps, build with the input `version` and with your key, keep the steps of
  `hardware-test.yml`, and use the artifact `firmware-gateway@esp32c3-release` and its file `…-esp32c3-release-factory.bin`.

### STM32

Call [`stm32-build.yml`](../stm32-build/basic.yml) in the job `firmware`, with `project-name: gateway`, and download the artifact
`firmware-gateway@Release`. The runner needs [probe-rs](https://probe.rs/) and a debug probe. Replace the last two steps with:

```bash
probe-rs download --chip STM32F407VGTx --verify "firmware/gateway-$VERSION_BUILT-Release.elf"
probe-rs reset --chip STM32F407VGTx
```

This only writes the firmware. To check that it runs, read the serial port as in the last step of `hardware-test.yml`.

### Zephyr

Twister builds the tests itself and runs them on the boards in a list. So this needs no artifact, but a
[workspace](../../../../docs/workflows/zephyr-build.md#what-the-project-needs) on the runner. Make the list there once with
`west twister --generate-hardware-map map.yml` and enter the name of each board in it. Then, in the workspace:

```bash
west twister --testsuite-root repo/tests --device-testing --hardware-map map.yml
```
