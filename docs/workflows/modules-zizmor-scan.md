# 🔒 Workflow Security Scan

Checks the GitHub workflows of a repository for security problems with [zizmor](https://docs.zizmor.sh). The rules, the version of zizmor and the logic are in this repository, once for everyone. A repository that uses the check needs one file of about 20 lines.

## What It Does

`modules-zizmor-scan.yml` looks at every workflow and action of the calling repository and at its `dependabot.yml`. Typical findings are write access for jobs that only read, a pull request title pasted into a script, an image without a tag, or an action with a known vulnerability. Then it

* fails the run if a finding is severe and certain enough, see [What Blocks and What Does Not](#what-blocks-and-what-does-not)
* marks findings in the code of the pull request, of which GitHub shows at most ten of each kind, and lists them in the summary of the run with a link that explains the rule. The summary has room for 50, the report has all
* lists what the configuration file of the repository changes in the central rules, so that no such exception stays unnoticed
* keeps a report as an artifact for 30 days: `zizmor.json`, `zizmor.sarif` for code scanning, and `config.yml` with the rules that were in effect

It needs only `contents: read` and no secret.

## Quick Start

In the root of your repository, in Git Bash, Linux or macOS (in Windows PowerShell write `curl.exe` instead of `curl`):

```bash
curl -fsSL --create-dirs -o .github/workflows/workflow-security.yml https://raw.githubusercontent.com/bauer-group/automation-templates/main/github/workflows/examples/zizmor-scan/basic.yml
```

Commit the file. There is nothing to change in it if your main branch is called `main`. This is its core:

```yaml
permissions:
  contents: read

jobs:
  workflow-security:
    uses: bauer-group/automation-templates/.github/workflows/modules-zizmor-scan.yml@main
```

**The first run is red?** Expect that in an older repository, most often because of `excessive-permissions` in the release workflow. [This is the fix](#write-access-for-the-whole-workflow). If you cannot fix everything now, start with [`report-only.yml`](../../github/workflows/examples/zizmor-scan/report-only.yml), which shows the findings and stays green. The same command fetches it, with `report-only.yml` at the end of the address.

**To make it mandatory**, require the check **`workflow-security / 🔒 Workflow Security`** in the settings of your repository (`workflow-security` is the name of your job). Do not add a `paths:` filter to the workflow then: GitHub would wait forever for a check that never starts.

* More examples: [`github/workflows/examples/zizmor-scan/`](../../github/workflows/examples/zizmor-scan/README.md)
* Workflows with and without findings, scanned on every change of this template: [`demos/zizmor`](../../demos/zizmor/README.md), called by [`demo-zizmor.yml`](../../.github/workflows/demo-zizmor.yml)

## What Blocks and What Does Not

zizmor gives each finding a severity (how bad) and a confidence (how sure). With the defaults, a finding fails the run if its severity is `high` **and** its confidence is `medium` or `high`. All others are shown and block nothing.

| You want | Set |
| --- | --- |
| Only a report | `fail-on: never` |
| The default | nothing |
| Stricter | `fail-on: medium` |
| Every finding blocks, as in this repository | `fail-on: informational` and `min-confidence: low` |

If only the online checks fail, for example because GitHub does not answer, the run stays green with a warning and the status `incomplete`. With `fail-on-incomplete: true` it fails.

Every other scan that could not do its work fails the run, also with `fail-on: never`: a workflow with invalid YAML, a pattern in `paths` without a match, a mistake in your own exceptions. Otherwise it would look like a clean result.

A repository without anything to check is no error. The run is green and says that nothing was audited.

## Inputs

All of them are optional.

| Input | Description | Default |
| --- | --- | --- |
| `fail-on` | Lowest severity that fails the run: `never`, `informational`, `low`, `medium` or `high` | `high` |
| `min-confidence` | Lowest confidence that fails the run: `low`, `medium` or `high`. Findings below it are shown, but never block | `medium` |
| `paths` | Files, directories or globs to check, one per line. See [Other Files](#other-files) | `.` |
| `config` | File with your [exceptions](#exceptions-of-a-repository). Empty: the first one that exists of `.github/zizmor.yml`, `.github/zizmor.yaml`, `zizmor.yml` and `zizmor.yaml` | `''` |
| `online-audits` | Also run the checks that ask the GitHub API, such as `known-vulnerable-actions` | `true` |
| `fail-on-incomplete` | Fail the run if the online checks are missing for a file. Otherwise that is a warning and the status `incomplete`. See [Limits](#limits) | `false` |
| `persona` | How much zizmor reports: `regular`, `pedantic` or `auditor` ([meaning](https://docs.zizmor.sh/usage/#using-personas)) | `regular` |
| `artifact-name` | Name of the artifact. Two calls in one run need two names | `zizmor-report` |
| `runs-on` | Runner: a string, or a JSON array for your own runners | `ubuntu-latest` |

There is no input for the version of zizmor. It is the same for everyone, see [Central Maintenance](#central-maintenance).

A runner of your own needs Linux on x86_64 or aarch64, `python3`, and access to github.com. If Python has no PyYAML, the job installs it with pip, for this job only.

## Outputs

| Output | Description |
| --- | --- |
| `status` | `passed` (no findings), `findings` (none of them blocks), `incomplete` (none of them blocks, but online checks are missing) or `blocked`. Empty if the scan could not do its work |
| `findings` | Number of findings |
| `blocking` | Number of findings that fail the run |
| `high`, `medium`, `low`, `informational` | Number of findings with this severity |

## Dealing with a Finding

The link of the rule in the summary explains the problem and the solution. There are three ways, in this order:

1. **Fix it.**
2. **Say why this one place is right.** A comment at the end of the line that the finding names:

   ```yaml
   permissions:
     contents: write  # zizmor: ignore[excessive-permissions] every job here pushes a commit
   ```

   The comment has to be on that line, not above it. In a script that begins with `run: |`, put it behind the `|`, because inside of the script it would be a part of it. Two rules: `ignore[rule-one,rule-two]`.
3. **Make an [exception](#exceptions-of-a-repository)** for a whole file or rule.

### Write Access for the Whole Workflow

`excessive-permissions` reports write access at the top of a workflow with more than one job, because every job gets it. Give it only to the job that writes:

```yaml
# Before: the tests may write as well
permissions:
  contents: write
  issues: write
  pull-requests: write

jobs:
  test:
    runs-on: ubuntu-latest
    steps: [...]
  release:
    needs: test
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
```

```yaml
# After
permissions:
  contents: read

jobs:
  test:
    runs-on: ubuntu-latest
    steps: [...]
  release:
    needs: test
    permissions:
      contents: write
      issues: write
      pull-requests: write
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
```

A job with a block of its own gets **only** what is in it, nothing from the top. So move everything the job needs. A job that calls a template must grant what the template requests, or GitHub does not start the run at all.

### Check and Fix on Your Computer

With [uv](https://docs.astral.sh/uv/), in the root of your repository:

```bash
curl -fsSL -o ~/zizmor-policy.yml https://raw.githubusercontent.com/bauer-group/automation-templates/main/.github/zizmor/policy.yml
uvx zizmor --offline --config ~/zizmor-policy.yml .
```

With `--fix`, zizmor corrects some findings itself, for example a missing `cooldown` in `dependabot.yml`. `--fix=all` also makes the changes that zizmor does not call safe, for example a value pasted into a script. Look at the changes with `git diff` before you commit them.

The command is close to the scan, but not the same: it uses the central rules without your own exceptions, the newest zizmor instead of the one from [`release.json`](../../.github/zizmor/release.json), and no online checks.

## Exceptions of a Repository

Exceptions are in `.github/zizmor.yml` of your repository. The scan finds the file without any input. A commented sample to copy is [`config/zizmor.yml`](../../github/workflows/examples/zizmor-scan/config/zizmor.yml); zizmor describes the [format](https://docs.zizmor.sh/configuration/).

```yaml
rules:
  # Line 24 of the workflow build.yml
  template-injection:
    ignore:
      - build.yml:24
  # A rule for the whole repository. The last resort: it also hides what comes later
  dependabot-cooldown:
    disable: true
```

Your file does not replace the central rules, it is put over them:

| In your file | Effect |
| --- | --- |
| `ignore` | Added to the central list |
| Another setting that the central rules have as well | Yours wins |
| Everything you do not name | Stays as it is centrally, also when it changes there |
| `disable: false` | Switches a rule on that is off centrally |

The summary of each run lists all of this under *Exceptions and other changes of this repository*.

Three things to know about `ignore`:

* An entry is the name of the file without its directory, then the line if you want. An entry with a directory has no effect.
* A line number does not move along when the file changes. A comment in the file does.
* All actions have the same file name, so `action.yml` means every action of the repository. Use a comment there.

A misspelled rule or file name is not reported, because zizmor accepts any. If an exception has no effect, check the spelling first.

## Other Files

`.` means what GitHub would use: `.github/workflows`, `.github/dependabot.yml`, and each `action.yml` of the repository. zizmor also reads the configuration of pre-commit. `.gitignore` makes no difference: GitHub runs a committed workflow even if it is named there.

Workflows in other places have to be named, for example templates that others copy:

```yaml
    with:
      paths: |
        .
        templates/*/*.yml
```

`**` means any number of directories, also those that begin with a dot (with Python 3.11 or newer, as on the runners of GitHub). A pattern without a match is an error, so that a renamed directory is noticed. Name files, not a directory: in a directory like `templates` zizmor only looks for the places that GitHub would use. If there are none, the scan fails and says so.

## Security Tab

[`security-tab.yml`](../../github/workflows/examples/zizmor-scan/security-tab.yml) sends the report to *Security > Code scanning*. The upload needs write access, so it is a job of its own, and the scan keeps `contents: read`. Code scanning is free for public repositories; others need GitHub Code Security.

GitHub then adds a check of its own to pull requests, which fails for new findings with severity high. The settings of the repository control it, not `fail-on`.

## Central Maintenance

Everything is in [`.github/zizmor/`](../../.github/zizmor/) of this repository. Callers use `@main`, so **a merge to `main` changes the next run of every repository that uses the scan**. Nothing has to be done there.

| File | Content |
| --- | --- |
| [`policy.yml`](../../.github/zizmor/policy.yml) | The rules, in zizmor's own format, with the reason for each entry |
| [`release.json`](../../.github/zizmor/release.json) | The version of zizmor and the checksum for each processor type |
| [`zizmor_gate.py`](../../.github/zizmor/zizmor_gate.py) | Installs zizmor, puts the exceptions over the rules, decides and reports |

Today the central rules differ from zizmor's own in two points: an action needs a version tag, not a commit SHA (`unpinned-uses`), and `secrets: inherit` is allowed (`secrets-inherit`).

### Change a Rule for Everyone

1. Change `policy.yml` and write the reason next to it.
2. A stricter rule can turn other repositories red. Look at some of them first. zizmor reads them directly from GitHub:

   ```bash
   GH_TOKEN=$(gh auth token) uvx zizmor --config .github/zizmor/policy.yml owner/repository
   ```

   This is without the exceptions of that repository.
3. Open a pull request. It is checked by [`workflow-security.yml`](../../.github/workflows/workflow-security.yml), which scans this repository, and by [`demo-zizmor.yml`](../../.github/workflows/demo-zizmor.yml), which compares the demos with the expected numbers. A branch `embedded/**` runs both without a pull request.
4. To try it in a real repository, put the name of your branch in place of `main` behind the `@` in its workflow. The rules and the version of zizmor always come from the same commit as the template.

### Raise the Version of zizmor

[`linter-update.yml`](../../.github/workflows/linter-update.yml) looks for a new release every Monday. If there is one, it opens an issue with both checksums and with the number of findings that this release has in this repository. Closing the issue skips the release. Nothing is updated automatically.

1. On a branch, put the version and both checksums from the issue into `release.json`. Without the issue:

   ```bash
   gh release view v1.33.1 -R zizmorcore/zizmor --json assets \
     --jq '.assets[] | select(.name | endswith("linux-gnu.tar.gz")) | "\(.name) \(.digest | ltrimstr("sha256:"))"'
   ```

2. Open a pull request. The summary of its run *Workflow Security* lists what the new release finds here. Fix that on the same branch.
3. Look at some other repositories, as above, with `uvx zizmor@1.33.1 …`.
4. Merge, and close the issue. While it is open, the next release changes this issue and opens no new one.

A new release usually has new rules, so it is a change for all callers, not only an update. The job refuses a download with another checksum.

## Limits

* **zizmor reads files, it runs nothing.** It does not see what a script does, what an action does inside, or the settings of the repository and organization, such as the default permissions of the token or branch protection.
* **An action on a branch is not reported.** `some-owner/action@main` passes like a version tag, because zizmor has no setting that tells them apart.
* **A pull request can change its own exceptions**, and also the workflow that calls the scan. The scan makes that visible, it does not prevent it: the summary lists the entries of the configuration file. Look at changes below `.github` in the review.
* **Comments in a workflow** (`# zizmor: ignore[…]`) are not in the summary. You see them only in the code.
* **An action or a template in a private repository that the token cannot read** stops the online checks for the workflow that uses it. The other files keep them. A warning and the summary name the workflow, on every run. `online-audits: false` turns the warning off, and with it all online checks.
* **A new feature of GitHub Actions** can be unknown to zizmor. Then the scan fails for a workflow that is valid, until the version is raised here. An exception does not help, because the file cannot be read.

## Troubleshooting

| Message | Reason | Solution |
| --- | --- | --- |
| *zizmor could not finish the audit … invalid YAML syntax* or *does not match expected validation schema* | The named file is not a valid workflow, or uses something that zizmor does not know yet | Correct the file. If GitHub runs it, it is the [last limit](#limits). If it is an `action.yml` that is no GitHub action, set `paths: .github` and add your real actions |
| *failed to load … as pre-commit config* | The configuration of pre-commit is not valid | Correct or remove the file |
| *configuration error in the central rules merged with the own configuration* | A setting in your exceptions that does not exist, for example `ignroe:` | Correct `.github/zizmor.yml` |
| *must have the key rules: and no other* | The exceptions are not below `rules:` | Indent them below `rules:` |
| *The input paths contains …, but nothing matches it* | A typing error or a moved file | Correct `paths`. It is relative to the root of the repository |
| *there is no workflow or action to audit in it* or *zizmor found no workflow …* | A directory in `paths` holds workflows, but not in a `.github` directory | Name the files: `templates/*.yml` instead of `templates` |
| Warning *The checks that need the GitHub API failed and are missing in this result* | GitHub did not answer, or an action is in a private repository. The reason is in the last lines | Run it again, or see [Limits](#limits). All other checks ran |
| *Checksum mismatch* | The download is not the file that was reviewed | Run it again. If it stays, report it here and do not change the checksum |
| *This check needs a Linux runner* | `runs-on` names another system or processor | Use Linux on x86_64 or aarch64 |
| The run does not start: *requesting … but is only allowed …* | The calling job grants less than `contents: read` | Give the job `contents: read`, see [Quick Start](#quick-start) |
| *This scan needs the name zizmor-gate-checkout* | Something in the root of the repository has the name of the directory that the scan uses | Rename it |
| A comment `# zizmor: ignore[…]` has no effect | It is on another line than the finding, or the rule is misspelled | See [Dealing with a Finding](#dealing-with-a-finding) |

## Related

* [`modules-validate-workflows.yml`](../../.github/workflows/modules-validate-workflows.yml) checks workflows for errors with actionlint, not for security
* [TruffleHog Secret Scan](modules-trufflehog-scan.md) and [Security Scan](modules-security-scan.md) for secrets and dependencies
