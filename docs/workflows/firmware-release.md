# 🚀 Firmware Release

`firmware-release.yml` attaches the firmware of the same run to a GitHub release. It takes the artifacts of
[`esp32-build.yml`](esp32-build.md), [`stm32-build.yml`](stm32-build.md), [`platformio-build.yml`](platformio-build.md) and
[`zephyr-build.yml`](zephyr-build.md), of one or of several projects.

Nothing is published before every package has passed these checks:

* the checksums are right
* the version is the version of the release
* the firmware was built from the commit of this run
* a firmware that has to be signed is signed, and not with a key that is public

It is separate from the builds, because it needs write access. A build of a pull request should never have that.

## Quick Start

Push a tag such as `v1.4.0`:

```yaml
name: 🚀 Release

on:
  push:
    tags: ['v*']

jobs:
  firmware:
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/platformio-build.yml@main

  release:
    needs: firmware
    permissions:
      contents: write
      id-token: write
      attestations: write
    uses: bauer-group/automation-templates/.github/workflows/firmware-release.yml@main
    with:
      tag: ${{ github.ref_name }}
```

GitHub needs all three permissions even with `attest: false`, because the workflow declares them. If one is missing, the run
ends at once with *Startup failure*: no job, no log, no check. Only the page of the run in the browser names the reason.

## Which Way Fits?

| | [semantic-release](../../github/workflows/examples/firmware-release/semantic-release.yml) | [Tag](../../github/workflows/examples/firmware-release/tag-release.yml) |
| --- | --- | --- |
| Who chooses the version | The commit messages | You, with the tag |
| Order | find the version, build, publish, attach | build, then make the release with its files |
| Who makes the release | `modules-semantic-release.yml` | `firmware-release.yml` |
| The build fails | No release, and the number is not used up | No release |
| Immutable releases | Not possible: the files come after the publication | Possible: the files come before it |

Why the build comes before the publication: [Release Ordering](release-ordering.md#firmware).

## Signed Firmware in a Release

**With a tag:** add this job to the workflow that signs, for example
[`full.yml`](../../github/workflows/examples/esp32-build/full.yml) for ESP32 or
[`mcuboot-signed.yml`](../../github/workflows/examples/zephyr-build/mcuboot-signed.yml) for Zephyr. These also run on `main` and
for pull requests, so the job needs its `if:`.

```yaml
  publish:
    needs: release                 # the job that signs: "release" for ESP32, "firmware" for Zephyr
    if: github.ref_type == 'tag'
    permissions:
      contents: write
      id-token: write
      attestations: write
    uses: bauer-group/automation-templates/.github/workflows/firmware-release.yml@main
    with:
      tag: ${{ github.ref_name }}
```

**With semantic-release:** give the job `firmware` of
[`semantic-release.yml`](../../github/workflows/examples/firmware-release/semantic-release.yml) the inputs of the signed build
(`configs`, `signing-public-key`, `signing-environment`), the line under `secrets:`, **and your tests** (`host-tests`,
`simulation-tests`). Allow the branch `main` in the environment, because this run is not on a tag.

> **The tag of semantic-release starts no other workflow.** GitHub does not do that for a tag that a workflow pushed with its
> own token. A signed build in another file that waits for `tags: ['v*']` never runs, and the release has only the files of
> its own run. It does not wait for tests in another workflow either.

## Inputs

| Input | Type | Default | Meaning |
| --- | --- | --- | --- |
| `tag` | string | **required** | Tag of the release. A release that does not exist is created; the tag must exist |
| `version` | string | empty | Expected version of the firmware. Empty: the tag without `v`. Set it for tags such as `gateway-v1.4.0` |
| `artifact-pattern` | string | `firmware-*@*` | Which artifacts to attach. The default takes all projects of the run. For one of them pass the output `artifact-pattern` of its build |
| `attach-symbols` | boolean | `true` | Attach the ELF and map files. `false` for closed firmware in a public repository: they show how the program is built |
| `attest` | boolean | `true` | Create a [proof of origin](#proof-of-origin) |
| `dry-run` | boolean | `false` | Do all checks and list the files, but publish nothing |
| `runs-on` | string | `ubuntu-24.04` | Runner label, or a JSON array of labels |
| `timeout-minutes` | number | `15` | Time limit of the job |

## Outputs

| Output | Content |
| --- | --- |
| `release-url` | Address of the release. Empty in a dry run |
| `assets` | JSON list of the attached files |
| `attested` | `true` if a proof of origin was created |
| `published` | `true` if the release is public, `false` for a draft and in a dry run |

## Attached Files

`B` is `<project>-<version>-<build>`, for example `gateway-1.4.0-esp32c3-release`:

| File | For |
| --- | --- |
| `B.bin`, `B.hex` | An update |
| `B-factory.bin`, `B-factory.hex` | A new device (ESP32, Zephyr with MCUboot) |
| `B-sbom.…` | Software bill of materials (ESP32, Zephyr) |
| `B.zip` | Everything for flashing, and `firmware.json` with the addresses |
| `B-symbols.zip` | ELF and map, for [crash reports](#read-a-crash-report) |
| `SHA256SUMS` | Checksums of all files above |

The configuration of the build (`.config`) is not attached, because it can contain a password, for example of a network. It
stays in the artifact of the run. Such secrets do not belong in a build configuration at all: the binary contains them, too.

Check a download:

```bash
sha256sum --check --ignore-missing SHA256SUMS
```

## What Happens to the Release

| There is … | The workflow … |
| --- | --- |
| no release | creates a draft with generated notes, uploads, and publishes it last. Nobody sees a release without files |
| its own draft of an interrupted run | uploads the files again and publishes it |
| its own draft of another commit | stops. Delete the draft and run the job again |
| a draft that somebody else made | uploads the files and leaves it a draft. Publish it by hand |
| a public release, for example of semantic-release | adds the files that are missing. **A file that is there is never replaced:** with the same content it is skipped, with other content the job stops before it changes anything |
| a public release that it made for another commit | stops. Release a new version |

**Why it never replaces a public file:** devices may run it already, and the proof of origin is for exactly this content.

A version with a suffix such as `1.4.0-rc.1` becomes a pre-release if the workflow creates it.

**If the job fails, run it again** with *Re-run failed jobs*. It then uses the same artifacts, so files that are attached
already fit. *Re-run all jobs* builds the firmware again; if the new files are not the same to the byte, the job stops at a
public release. The artifacts must still be there, see `artifact-retention-days` of the build.

How it knows its own release: the notes start with an invisible mark, and a workflow made the release. A mark further down,
for example from the title of a pull request, does not count.

## Proof of Origin

With `attest: true` GitHub signs a statement: this file was built by this workflow, from this commit. Anybody can check it:

```bash
gh attestation verify gateway-1.4.0-esp32c3-release.bin \
  --repo owner/gateway --signer-repo bauer-group/automation-templates
```

`--signer-repo` is needed because `firmware-release.yml` signs the statement, and that workflow is in the repository of the
templates and not in yours ([GitHub's guide](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/increase-security-rating)).
The summary of the job shows the command with the right names.

* **It is public for ever.** For a public repository, the statement is in the public log of Sigstore, with the name of the
  repository and the commit. Nobody can delete it there.
* A private repository needs GitHub Enterprise Cloud for it.
* It says nothing to the device. That a device takes only your updates is the job of the signature of the firmware.

For a changed file the command ends with `HTTP 404: Not Found`: there is no statement for this content. `SHA256SUMS` has none
either; check the files themselves. Each repetition of the job adds one more statement for the same files, which does no harm.

Our rehearsal creates and checks such a statement once a week. On 2026-12-27 we checked the files of five releases of a private
repository: each passes with `--signer-repo` and fails without it. **Not proven yet:** another public repository.

## Read a Crash Report

An ESP32 prints addresses when it crashes. Unpack `B-symbols.zip` of exactly this version and use `addr2line` of the
compiler that is named in `firmware.json`:

```bash
riscv32-esp-elf-addr2line -pfiaC -e gateway-1.4.0-esp32c3-release.elf 0x42001234
```

For an ESP32, S2 or S3 it is `xtensa-esp32-elf-addr2line` (`esp32s2`, `esp32s3`), for STM32 and most Zephyr boards
`arm-none-eabi-addr2line` or `arm-zephyr-eabi-addr2line`.

## Several Projects in One Release

Build all of them in the same run with the same `version`. Each needs its own `project-name`. The default of
`artifact-pattern` takes all. If signed and unsigned builds of one project are mixed, the workflow stops.

Call `firmware-release.yml` only once per release: a second call would need another `SHA256SUMS`, and the first one is
public already.

## Error Messages

| Message | Cause | What to do |
| --- | --- | --- |
| *Startup failure*, no job at all. The page of the run says `… is requesting …, but is only allowed …` | The calling job does not grant all three permissions | Copy the block `permissions:` from the [Quick Start](#quick-start) |
| `No artifact of this run matches …` | The build is in another run, the job does not wait for it, or the firmware is not signed yet | Build in the same workflow and add `needs:` |
| `… has no firmware.json` | The pattern also matches an artifact of something else | Set `artifact-pattern` to the output of the build |
| `… has the version 1.3.0, the release 1.4.0` | The build got another version | Pass the same version to both |
| `… is not a version like v1.4.0` | A tag with another form, such as `gateway-v1.4.0` | Set `version` |
| `… was built from the commit …` | Artifacts of another commit | Run the whole workflow again |
| `… waits for its signature` | The pattern takes `unsigned-firmware-…` | Use the default pattern |
| `… accepts a key that is not secret` | MCUboot was built with its public example key | Set `signing-public-key` in the build |
| `The draft … belongs to commit …` | An earlier run was interrupted, and the tag has moved | Delete the draft, run the job again |
| `The published release … belongs to commit …` | The tag has moved after the release | Release a new version |
| `The release … is published and has other content in …` | The firmware was built again, or somebody changed the file | Release a new version |
| `The upload of … was interrupted` | GitHub kept a half file | Delete this file from the release, run the job again |

## How It Is Tested

* [`demo-firmware-release.yml`](../../.github/workflows/demo-firmware-release.yml) builds the STM32 and the PlatformIO demo,
  attaches them to a real draft twice, downloads the files, compares names and checksums, and deletes the draft. It takes
  about 4 minutes; the release job itself 9 to 14 seconds.
* [`demo-esp32.yml`](../../.github/workflows/demo-esp32.yml) and
  [`demo-zephyr.yml`](../../.github/workflows/demo-zephyr.yml) do a `dry-run` with their signed builds.
* [`firmware-release.test.sh`](../../.github/workflows/tests/firmware-release.test.sh) runs the steps that check and publish
  the release against a stand-in for `gh`, with all states of the table above and an upload that breaks off.

The rehearsal uses drafts. Tried once by hand, on 2026-12-27 in a private repository: published releases from a tag and with
semantic-release, signed and unsigned, an immutable release from a tag, and the repetition of the job on a published release,
with the same files and with others. **Not proven yet:** an upload that GitHub interrupts, and a tag that moved after the
release; both only ran against the stand-in. The complete list:
[What Is Not Proven](embedded-overview.md#what-is-not-proven).
