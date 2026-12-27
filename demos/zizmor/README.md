# Workflow Security Demo

Small workflows for [`modules-zizmor-scan.yml`](../../.github/workflows/modules-zizmor-scan.yml). They lie here and not in
`.github/workflows`, so they never run, and the check of this repository leaves them out.
[`demo-zizmor.yml`](../../.github/workflows/demo-zizmor.yml) scans them and compares the result with what is expected.

| Path | Content | Expected |
| --- | --- | --- |
| [`clean/build.yml`](clean/build.yml) | A workflow without a finding, also with the strictest limits | `passed` |
| [`findings/broad-permissions.yml`](findings/broad-permissions.yml) | Write access for every job instead of for one | high |
| [`findings/image-without-tag.yml`](findings/image-without-tag.yml) | An image that can be another one tomorrow | high |
| [`findings/pasted-value.yml`](findings/pasted-value.yml) | A title pasted into a script; a token that stays on the disk | high, low |
| [`exceptions.yml`](exceptions.yml) | Exceptions for the three high ones, one of each kind | only the low one is left |

The files are scanned three times: `clean` with `fail-on: informational`, `findings` with `fail-on: never`, so that it only
reports, and `findings` with the default limits and the exceptions. The job `❌ Expected Failures` shows that the scan turns
red for findings, for a file it cannot read, and for paths or exceptions that do not exist.

To try it on your computer, with [uv](https://docs.astral.sh/uv/):

```bash
uvx zizmor --offline --config .github/zizmor/policy.yml demos/zizmor/findings/*.yml
```

[`.github/zizmor/policy.yml`](../../.github/zizmor/policy.yml) has the rules of the organisation. Without it zizmor uses its own
rules, which also ask for a commit SHA instead of a version tag.
