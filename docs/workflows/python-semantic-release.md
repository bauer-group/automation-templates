# Python Semantic Release System

Diese Dokumentation beschreibt das moderne Python CI/CD System mit automatischem Semantic Versioning und PyPI Publishing.

## Übersicht

Das Python System bietet zwei spezialisierte Workflows:

- **`python-build.yml`** - Für **Anwendungen** (Django, FastAPI, ML, CLI-Tools)
- **`python-semantic-release.yml`** - Für **Packages** (PyPI Publishing mit Semantic Versioning)

## Python Build Workflow (`python-build.yml`)

Für Python-Anwendungen ohne PyPI Publishing.

### Features:
- ✅ Multi-Python Version Support (3.8-3.13)
- ✅ Intelligente Dependency-Erkennung (pip, poetry, pipenv)
- ✅ Umfassende Tests (pytest, unittest, coverage)
- ✅ Code Quality (ruff, bandit, safety)
- ✅ Security Scanning
- ✅ Docker Integration
- ✅ Artifact Generation

### Verwendung:
```yaml
jobs:
  python-ci:
    uses: bauer-group/automation-templates/.github/workflows/python-build.yml@main
    # python-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      python-version: '3.12'
      run-tests: true
      collect-coverage: true
      run-security-scan: true
    secrets:
      CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}
```

## Python Semantic Release (`python-semantic-release.yml`)

Für Python-Packages mit automatischem Semantic Versioning und PyPI Publishing.

### Features:
- ✅ **Semantic Versioning** - Automatische Versionierung basierend auf Conventional Commits
- ✅ **Trusted Publishing** - Sichere PyPI-Authentifizierung ohne API-Token
- ✅ **Changelog Generation** - Automatische CHANGELOG.md Erstellung
- ✅ **GitHub Releases** - Automatische Release-Erstellung
- ✅ **Multi-File Versioning** - Synchronisation von pyproject.toml und __init__.py
- ✅ **Umfassende Tests** - Quality Gates vor Release
- ✅ **Security Scanning** - Sicherheitsprüfungen
- ✅ **Wheel Testing** - Lokale Package-Installation Tests
- ✅ **Documentation Updates** - Automatische Dokumentation nach Release: `README.MD` aus `docs/README.template.MD`, `SECURITY.MD` aus `docs/SECURITY.template.MD`. Fehlt eine Vorlage, wird ihr Schritt mit einem Hinweis übersprungen und bleibt grün.

### Verwendung:
```yaml
jobs:
  python-release:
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
      run-tests: true
      skip-pypi: false
      update-documentation: true
      update-security-policy: true
      # security-engine: 'gitleaks'   # opt-in, siehe unten
    secrets: inherit
```

> **Secret-Scan (Gitleaks) ist opt-in.** `security-engine` steht standardmäßig auf `'none'`:
> Die PR-Validierung überspringt den Secret-Scan, der Security-Scan prüft nur die
> Abhängigkeiten mit Trivy, und die Pipeline-Zusammenfassung zeigt „Trivy only - Gitleaks
> disabled (opt-in)“. `security-engine: 'gitleaks'` (oder weiterhin `'both'`) schaltet
> Gitleaks ein - für Repositories ohne GitHub Secret Scanning und Push Protection. In
> Organisations-Repositories braucht es dann `GITLEAKS_LICENSE`, für Dependabot-Läufe
> zusätzlich als Dependabot-Secret. Siehe [Gitleaks ist opt-in](../security/native-secret-scanning.md#gitleaks-is-opt-in).

## Konfiguration

### pyproject.toml Setup
```toml
[tool.semantic_release]
# Version management
version_toml = ["pyproject.toml:project.version"]
version_variables = [
    "src/your_package/__init__.py:__version__",
]

# Git & Release configuration
branch = "main"
build_command = "python -m build"
upload_to_vcs_release = true

# Changelog configuration
changelog_file = "CHANGELOG.md"
changelog_sections = [
    {section = "breaking", name = "Breaking Changes"},
    {section = "feat", name = "Features"},
    {section = "fix", name = "Bug Fixes"},
    {section = "perf", name = "Performance Improvements"},
    {section = "refactor", name = "Code Refactoring"},
    {section = "style", name = "Code Style"},
    {section = "build", name = "Build System"},
    {section = "docs", name = "Documentation"},
    {section = "test", name = "Tests"},
    {section = "ci", name = "CI/CD"},
    {section = "chore", name = "Chores"},
    {section = "revert", name = "Reverts"},
]

# Commit parsing
commit_parser = "conventional"

[tool.semantic_release.commit_parser_options]
allowed_tags = ["feat", "fix", "docs", "style", "refactor", "perf", "test", "chore", "ci", "build", "revert"]
minor_tags = ["feat"]
patch_tags = ["fix", "perf"]
```

## Conventional Commits

### Version Bumps:
- **Major** (X.0.0): `feat!:` oder `fix!:` oder `BREAKING CHANGE:`
- **Minor** (0.X.0): `feat:`
- **Patch** (0.0.X): `fix:`, `perf:`

### Keine Version Bumps (nur Changelog):
- `docs:` - Dokumentation
- `style:` - Code-Formatierung
- `refactor:` - Code-Umstrukturierung
- `test:` - Tests
- `ci:` - CI/CD
- `chore:` - Wartung
- `build:` - Build-System
- `revert:` - Rückgängig machen

## Trusted Publishing Setup

### 1. PyPI Konfiguration:
1. Gehe zu https://pypi.org/manage/account/publishing/
2. Füge "pending publisher" hinzu:
   - **PyPI project name**: `your-package-name`
   - **Owner**: `your-github-username`
   - **Repository**: `your-repo-name`
   - **Workflow name**: `release.yml`
   - **Environment**: (leer lassen)

### 2. Workflow Trigger:
```yaml
on:
  push:
    branches: [main]
    paths-ignore:
      - '*.md'
      - 'docs/**'
```

## Projektstruktur

```
your-repo/
├── src/your_package/
│   ├── __init__.py          # __version__ = "1.0.0"
│   └── main.py
├── tests/
│   └── test_*.py
├── pyproject.toml           # Semantic release config
├── README.md
├── CHANGELOG.md             # Auto-generiert
└── .github/workflows/
    └── release.yml          # Dein Workflow
```

## Beispiele

### Vollständiges Beispiel:
Siehe [github/workflows/examples/python-build/python-semantic-release.yml](../../github/workflows/examples/python-build/python-semantic-release.yml)

### pyproject.toml Template:
Siehe [github/workflows/examples/python-build/pyproject.toml](../../github/workflows/examples/python-build/pyproject.toml)

## Migration von alten Workflows

### Von python-automatic-release.yml:
```diff
 jobs:
   release:
-    uses: bauer-group/automation-templates/.github/workflows/python-automatic-release.yml@main
+    uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main
+    # python-semantic-release.yml requests these; a called workflow can never hold more than its caller grants
+    permissions:
+      contents: write
+      issues: write
+      pull-requests: write
+      id-token: write
+      checks: write
+      security-events: write
+      actions: read
     secrets: inherit
```

### Von python-publish.yml:
```diff
 jobs:
   release:
-    uses: bauer-group/automation-templates/.github/workflows/python-publish.yml@main
+    uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main
+    # python-semantic-release.yml requests these; a called workflow can never hold more than its caller grants
+    permissions:
+      contents: write
+      issues: write
+      pull-requests: write
+      id-token: write
+      checks: write
+      security-events: write
+      actions: read
     with:
-      publish-to: 'pypi'
+      skip-pypi: false
     secrets: inherit
```

## Vorteile des neuen Systems

- ✅ **Moderne Architektur** - python-semantic-release (2024 Standard)
- ✅ **Automatisches Versioning** - Basierend auf Commit-Messages
- ✅ **Sicheres Publishing** - Trusted Publishing ohne API-Token
- ✅ **Vollständige Integration** - Tests, Security, Docs, alles in einem
- ✅ **Bessere Performance** - Weniger Workflow-Overhead
- ✅ **Professionelle Changelogs** - Strukturiert und automatisch

## Platform Configuration

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `runs-on` | Runner to use | `ubuntu-latest` | String or JSON array (see below) |

### Self-Hosted Runner Support

The `runs-on` input supports both GitHub-hosted and self-hosted runners. Pass it
under `with:` of the job that calls the workflow:

```yaml
jobs:
  python-release:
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
      # GitHub-hosted (string)
      runs-on: 'ubuntu-latest'

      # Self-hosted (JSON array) - use one of these instead
      # runs-on: '["self-hosted", "linux"]'
      # runs-on: '["self-hosted", "linux", "docker"]'
```

See [Self-Hosted Runner Documentation](../self-hosted-runners.md) for details.

## Support

Für Fragen und Probleme:
- [GitHub Issues](https://github.com/bauer-group/automation-templates/issues)
- [Examples Directory](../../github/workflows/examples/)
- [Workflow Documentation](python-build.md)