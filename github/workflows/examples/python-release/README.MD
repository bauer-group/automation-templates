# Python Release Workflow Examples

This directory contains an example for releasing a Python package with
[`python-semantic-release.yml`](../../../../.github/workflows/python-semantic-release.yml).
The full reference, including the `pyproject.toml` setup, is
[docs/workflows/python-semantic-release.md](../../../../docs/workflows/python-semantic-release.md).

## Overview

`python-semantic-release.yml` runs the whole pipeline of a Python package in one call:

- 🧪 Tests with pytest and coverage, linting with ruff
- 🛡️ Security scanning: bandit and pip-audit for the code, Trivy for the dependencies; Gitleaks is opt-in
- 📄 License compliance with an SBOM
- 🚀 [python-semantic-release](https://python-semantic-release.readthedocs.io/): version from the conventional commits, tag, changelog and GitHub release
- 📦 PyPI publishing with Trusted Publishing (or an API token)
- 📚 README and security policy updated after a release

## Quick Start

Copy [python-example.yml](./python-example.yml) to `.github/workflows/` in your repository, or start from this minimal caller:

```yaml
# .github/workflows/python-release.yml
name: 🚀 Python Release

on:
  push:
    branches: [ main ]
  pull_request:
    branches: [ main ]

# What python-semantic-release.yml requests; a called workflow can never hold more than its caller grants
permissions:
  contents: write
  issues: write
  pull-requests: write
  id-token: write
  checks: write
  security-events: write
  actions: read

jobs:
  release:
    name: 📦 Python Package Pipeline
    uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main
    with:
      python-version: '3.12'
    secrets: inherit
```

On a pull request only the PR quality gate runs. On a push to `main` the tests, security
scan and license check run first; the release follows when all of them passed or were skipped.

### Secrets

| Secret | Needed |
|--------|--------|
| `PYPI_API_TOKEN` | Only without [Trusted Publishing](https://docs.pypi.org/trusted-publishers/). The publish job runs in the `production` environment, so register the trusted publisher with that environment name |
| `GITLEAKS_LICENSE` | Only with `security-engine: 'gitleaks'` in an organization repository; for Dependabot runs also as a Dependabot secret |

`GITHUB_TOKEN` is provided by GitHub; it is not a secret you create.

### Project Structure

```text
your-python-project/
├── src/
│   └── your_package/
│       └── __init__.py          # __version__ = "1.0.0", kept in sync by semantic-release
├── tests/                       # or test/ - discovered automatically
├── pyproject.toml               # [tool.semantic_release] configuration
└── README.md
```

## Configuration Options

### Workflow Inputs

| Input | Description | Default |
|-------|-------------|---------|
| `python-version` | Python version to use | `'3.12'` |
| `security-engine` | Secret scan engine: `none` (Gitleaks off, Trivy still scans the dependencies) or `gitleaks` (opt-in, for repositories without GitHub secret scanning and push protection); `both` still works and runs gitleaks | `'none'` |
| `run-tests` | Run the tests before a release | `true` |
| `run-security-scan` | Run the security scans | `true` |
| `build-local-wheel` | Deprecated, without effect - do not pass it; removed in the next major version. The wheel is built by the `build_command` of `[tool.semantic_release]` and install-tested in the release step either way | `true` |
| `skip-pypi` | Skip PyPI publishing (GitHub release only) | `false` |
| `update-documentation` | Update the README after a release | `true` |
| `update-security-policy` | Update the security policy after a release | `true` |
| `runs-on` | Runner: a label, or a JSON array for self-hosted runners | `'ubuntu-latest'` |

### Outputs

| Output | Description |
|--------|-------------|
| `released` | `'true'` when a release was created |
| `version` | The released version |
| `tag` | The git tag of the release |

### Example with All Options

```yaml
jobs:
  release:
    uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main
    # python-semantic-release.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      issues: write
      pull-requests: write
      id-token: write
      checks: write
      security-events: write
      actions: read
    with:
      python-version: '3.12'
      security-engine: 'none'          # 'gitleaks' turns on the secret scan (opt-in)
      run-tests: true
      run-security-scan: true
      skip-pypi: false
      update-documentation: true
      update-security-policy: true
    secrets: inherit
```

The caller needs the `permissions:` block from the Quick Start.

## Direct GitHub Installation

Every release is a git tag, so a package can also be installed straight from the repository.
The pipeline summary prints the command for the release it made:

```bash
# Latest state of the default branch
pip install git+https://github.com/<owner>/<repository>

# A specific release
pip install git+https://github.com/<owner>/<repository>@v1.2.3

# With extras defined in pyproject.toml
pip install "your-package[dev] @ git+https://github.com/<owner>/<repository>@v1.2.3"
```

For a private repository authenticate with SSH (`git+ssh://git@github.com/<owner>/<repository>.git`)
or a token with read access.

## Troubleshooting

1. **No release created**: python-semantic-release only releases for `feat`, `fix` or `perf` commits (or a breaking change) since the last tag
2. **Version not updated in the code**: list the file under `version_variables` in `[tool.semantic_release]`
3. **Test failures**: tests are discovered in `tests/` or `test/`
4. **PyPI upload rejected**: check the trusted publisher (repository, workflow file name and the `production` environment) or `PYPI_API_TOKEN`

## Support

- [Repository Issues](https://github.com/bauer-group/automation-templates/issues)
- [Contributing Guidelines](../../../../CONTRIBUTING.MD)
- [Security Policy](../../../../SECURITY.MD)

---

*Powered by **BAUER GROUP** automation templates* 🐍
