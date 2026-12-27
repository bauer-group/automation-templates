# 🔒 Workflow Security Examples

Examples for [`modules-zizmor-scan.yml`](../../../../.github/workflows/modules-zizmor-scan.yml), which checks the workflows,
the actions and `dependabot.yml` of a repository with [zizmor](https://docs.zizmor.sh).

| File | Shows |
| --- | --- |
| [`basic.yml`](basic.yml) | The whole integration. A finding with severity high fails the run |
| [`report-only.yml`](report-only.yml) | The same, but it only reports. To start with |
| [`security-tab.yml`](security-tab.yml) | Shows the findings under *Security > Code scanning* as well |
| [`config/zizmor.yml`](config/zizmor.yml) | Exceptions of a repository, for `.github/zizmor.yml` |

## Add It to a Repository

In the root of the repository, in Git Bash, Linux or macOS (in Windows PowerShell write `curl.exe`):

```bash
curl -fsSL --create-dirs -o .github/workflows/workflow-security.yml https://raw.githubusercontent.com/bauer-group/automation-templates/main/github/workflows/examples/zizmor-scan/basic.yml
```

Commit the file, that is all. If the first run has more findings than you want to fix now, take `report-only.yml` in the same
way.

* All inputs, how to deal with a finding, and error messages:
  [Workflow Security Scan](../../../../docs/workflows/modules-zizmor-scan.md)
* Small workflows with and without findings, scanned with this template on every change of it:
  [`demos/zizmor`](../../../../demos/zizmor/), called by
  [`demo-zizmor.yml`](../../../../.github/workflows/demo-zizmor.yml)
