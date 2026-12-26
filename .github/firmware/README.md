# Shared Tool of the Firmware Templates

The templates `esp32-build.yml`, `stm32-build.yml`, `platformio-build.yml`, `zephyr-build.yml` and
`firmware-release.yml` do the same things with different compilers: check the inputs, name the files, compare the
sizes, sign, describe the result. What they share is here, so that it exists once and can be tested without GitHub.

Each job loads this directory from the commit that its workflow comes from. A caller never has to install anything.

| File | Content |
| --- | --- |
| `firmware.py` | Commands of all templates. `python3 -I firmware.py --help` lists them |
| `firmware_<name>.py` | Commands of one vendor, or of the release |
| `tools.json` | Compilers and simulators that the jobs download, each with its SHA-256 |
| `zephyr-analysis.h` | Lets cppcheck read files that the compiler has expanded for Zephyr |
| `apt-install.sh` | Installs the Ubuntu packages that are missing |
| `requirements/*.in`, `*.txt` | Python packages, and the locked list with hashes made from them |

Python 3.10 or later, standard library only.

## Tests

```bash
for t in tools/tests/test_firmware*.py; do python3 -I -X utf8 "$t" || break; done
python3 -I -X utf8 tools/tests/test_run_workflow_step.py
```

They need no compiler: the files in `tools/tests/firmware-fixtures/` were written by the real tools. A new rule
needs a test that shows the rule refusing something.

## Calling a Command

* Exit code 0 is fine, 1 is a failed check, 2 is a wrong call.
* A value goes to stdout, messages go to stderr. `APP="$(python3 -I "$FIRMWARE_TOOLS/firmware.py" file …)"` is safe.
* The inputs of the workflow are read from `INPUT_<NAME>`, for example `INPUT_SIZE_BUDGET`. The values of the job
  come from `FIRMWARE_VERSION`, `FIRMWARE_PROJECT`, `FIRMWARE_BUILD`, `FIRMWARE_COMMIT` and `FIRMWARE_PROJECT_DIR`.

## Adding a Command for a Vendor

Create `firmware_<name>.py` here. `firmware.py` finds it by its name:

```python
"""Commands for <vendor>."""
import argparse
from pathlib import Path

import firmware


def answer(args: argparse.Namespace) -> None:
    text = firmware.read_text(args.file, "Report")
    if "ok" not in text:
        raise firmware.Failure("The report has no ok. Say here what to do about it.", "Report")   # exit code 1
    firmware.write_output("answer", "ok")


def register(commands) -> None:
    command = firmware.add_command(commands, "answer", answer, "one line for --help")
    command.add_argument("--file", required=True, type=Path)
```

Use the helpers of `firmware.py` for files, messages, outputs and tables: they escape values of the project, so that a
file name cannot become a workflow command or Markdown. The test goes to `tools/tests/test_firmware_<name>.py`.

## Updating a Tool

**`tools.json`:** add the new version beside the old ones, because callers name the version they use. Remove a version
only when it has a security problem.

| Tool | Where the checksum comes from |
| --- | --- |
| `arm-gnu-toolchain` | the address of the archive plus `.sha256asc` |
| `renode`, `esp-qemu-*`, `esp-emu` | the release on GitHub shows it for each file |
| `zephyr-sdk`, `zephyr-toolchain-*` | `sha256.sum` of the release. Zephyr names the SDK it needs in its file `SDK_VERSION` |

`url` beside `versions` is the address for versions that are not in the table; `{version}` is replaced. A caller then
has to give the checksum.

**Python packages:** Dependabot updates `requirements/`. By hand, change the `.in` file, then in `requirements/`:

```bash
uv pip compile --generate-hashes --python-version 3.12 --python-platform x86_64-manylinux_2_28 signing.in -o signing.txt
uv pip compile --no-deps --generate-hashes --python-version 3.12 zephyr-mcuboot.in -o zephyr-mcuboot.txt
```

`zephyr-mcuboot.txt` goes into the environment that Zephyr's own list fills. It must name `imgtool` and `cbor2` only,
otherwise it would replace packages of Zephyr with other versions; a test checks this.
