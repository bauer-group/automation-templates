# GitHub Actions - Reusable Components

**Professional automation components for enterprise-grade CI/CD workflows**

[![Release Management](https://github.com/bauer-group/automation-templates/actions/workflows/automatic-release.yml/badge.svg)](https://github.com/bauer-group/automation-templates/actions/workflows/automatic-release.yml)

## 🏗️ Architecture Overview

This directory contains modular, reusable GitHub Actions designed for enterprise environments. Each action follows industry best practices for security, reliability, and maintainability.

> **💡 Empfehlung:** Nutze die neuen **[modularen Workflows](../workflows/MODULES-README.MD)** für noch bessere Komposition und Wiederverwendbarkeit! Diese Actions werden als Bausteine in den modularen Workflows verwendet.

## 📦 Available Actions

### 🛡️ Security & Compliance

| Action | Purpose | Engine | Performance | Modularer Workflow |
|--------|---------|---------|-------------|---------------------|
| [`security-scan`](./security-scan/) | Dependency vulnerabilities + secrets (opt-in) | Trivy + Gitleaks (opt-in) | ⚡⚡⚡ | [modules-security-scan.yml](../workflows/modules-security-scan.yml) |
| [`security-scan-meta`](./security-scan-meta/) | Vulnerabilities + secrets (opt-in, gitleaks-scan based) | Trivy + Gitleaks (opt-in) | ⚡⚡⚡ | Erweiterte Sicherheitsanalyse |
| [`gitleaks-scan`](./gitleaks-scan/) | Fast secrets detection | Gitleaks | ⚡⚡⚡ | Gitleaks-spezifisch |
| [`trufflehog-scan`](./trufflehog-scan/) | Verified-first secrets detection | TruffleHog | ⚡⚡ | [modules-trufflehog-scan.yml](../workflows/modules-trufflehog-scan.yml) |
| [`license-compliance`](./license-compliance/) | SPDX license validation | FOSSA + SPDX | ⚡⚡⚡ | [modules-license-compliance.yml](../workflows/modules-license-compliance.yml) |
| [`labeler-triage`](./labeler-triage/) | PR labeling & triage | GitHub API | ⚡⚡⚡ | [modules-pr-labeler.yml](../workflows/modules-pr-labeler.yml) |

### 🚀 Release Management

| Action | Purpose | Integration | Modularer Workflow |
|--------|---------|-------------|---------------------|
| [`semantic-release`](./semantic-release/) | Semantic release automation | Semantic Release | [modules-semantic-release.yml](../workflows/modules-semantic-release.yml) |
| [`generate-changelog`](./generate-changelog/) | Changelog generation | Git History | Manual releases & documentation |
| [`auto-merge`](./auto-merge/) | Intelligent PR merging | GitHub API | PR-Automatisierung |
| [`artifact-generator`](./artifact-generator/) | Multi-format artifact creation | GitHub Releases | [modules-artifact-generation.yml](../workflows/modules-artifact-generation.yml) |

### 🐳 Container

| Action | Purpose | Engine | Modularer Workflow |
|--------|---------|--------|---------------------|
| [`docker-build`](./docker-build/) | Multi-platform build, security scan gate, SBOM, signing, push, Dockerfile version write-back | BuildKit + Trivy/Grype + Cosign | [docker-build.yml](../workflows/docker-build.yml) · Doku: [docker-build.md](../../docs/workflows/docker-build.md#2-composite-action) |
| [`docker-base-image-resolve`](./docker-base-image-resolve/) | Monitored base image tag from the Dockerfile's FROM line (ARG defaults, stages, digest pins) | Python 3 (stdlib) | [modules-docker-base-image-monitor.yml](../workflows/modules-docker-base-image-monitor.yml) · Doku: [Tag from the Dockerfile](../../docs/workflows/modules-docker-base-image-monitor.md#tag-from-the-dockerfile) |

### 🤖 AI & Automation

| Action                          | Purpose                   | Engine           | Modularer Workflow                               |
|---------------------------------|---------------------------|------------------|--------------------------------------------------|
| [`claude-code`](./claude-code/) | AI-powered code assistant | Claude AI (Opus) | [claude-code.yml](../workflows/claude-code.yml)  |

### 🔧 Development Tools

| Action | Purpose | Scope | Modularer Workflow |
|--------|---------|-------|---------------------|
| [`readme-generate`](./readme-generate/) | Dynamic documentation | Repository-wide | [readme.yml](../../github/workflows/examples/documentation/readme.yml) |

### 🐍 Python Development

> **Neu:** Python-Funktionalität wurde in die Workflows integriert:
> - **Anwendungen**: [python-build.yml](../workflows/python-build.yml) - Inline-Implementation aller Python-Actions
> - **Packages**: [python-semantic-release.yml](../workflows/python-semantic-release.yml) - Moderne semantic versioning

## 🚀 Quick Start

> **💪 Empfehlung:** Verwende die [modularen Workflows](../workflows/MODULES-README.MD) für optimale Komposition!

### 🧩 Modulare Workflows (Empfohlen)

**Einfacher Security Scan:**
```yaml
jobs:
  security:
    uses: bauer-group/automation-templates/.github/workflows/modules-security-scan.yml@main
    # modules-security-scan.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      security-events: write
      actions: read
    with:
      scan-engine: gitleaks   # opt-in, Default 'none' - nur für Repos ohne GitHub Secret Scanning
    secrets: inherit
```

> **Gitleaks ist opt-in.** `scan-engine` steht standardmäßig auf `'none'`: Dann läuft nur
> Trivy, und die Zusammenfassung meldet Gitleaks als *disabled*. `'gitleaks'` schaltet es
> ein - sinnvoll in Repositories ohne GitHub Secret Scanning und Push Protection. Siehe
> [Gitleaks ist opt-in](../../docs/security/native-secret-scanning.md#gitleaks-is-opt-in).

**Release Management:**
```yaml
jobs:
  release:
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
    # modules-semantic-release.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      issues: write
      pull-requests: write
    with:
      target-branch: 'main'
    secrets: inherit
```

**Release Management mit Extra-Plugins (z.B. npm):**
```yaml
jobs:
  release:
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
    # modules-semantic-release.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      issues: write
      pull-requests: write
    with:
      target-branch: 'main'
      extra-plugins: '@semantic-release/npm'
    secrets: inherit
```

**Python Development (Modern):**
```yaml
# Für Anwendungen (Django, FastAPI, ML, etc.)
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

```yaml
# Für Packages (PyPI Publishing mit Semantic Versioning)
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
      skip-pypi: false
    secrets: inherit
```

### 🔧 Direkte Action-Verwendung

**Security Scanning:**
```yaml
- name: 🛡️ Security Scan
  uses: bauer-group/automation-templates/.github/actions/security-scan@main
  with:
    scan-engine: gitleaks   # opt-in, Default 'none'
    scan-type: all
    fail-on-findings: true
    token: ${{ secrets.GITHUB_TOKEN }}
    gitleaks-license: ${{ secrets.GITLEAKS_LICENSE }}
```

**Release Management:**
```yaml
- name: 📦 Semantic Release
  uses: bauer-group/automation-templates/.github/actions/semantic-release@main
  with:
    dry-run: false
    branches: main
    token: ${{ secrets.GITHUB_TOKEN }}
```

**Auto-Merge:**
```yaml
- name: 🔄 Auto-Merge PR
  uses: bauer-group/automation-templates/.github/actions/auto-merge@main
  with:
    pr-number: ${{ github.event.number }}
    merge-method: squash
    required-checks: ''
    token: ${{ secrets.GITHUB_TOKEN }}
```

**Python Development:**
```yaml
# Für Anwendungen (Django, FastAPI, ML, etc.)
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
```

```yaml
# Für Packages (PyPI Publishing mit Semantic Versioning)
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
      skip-pypi: false
    secrets: inherit
```

## 🎆 Migration zu modularen Workflows

**Von direkten Actions zu modularen Workflows:**

```diff
# Alt: Direkte Action-Verwendung
- - name: Security Scan
-   uses: ./.github/actions/security-scan

# Neu: Modularer Workflow
+ jobs:
+   security:
+     uses: bauer-group/automation-templates/.github/workflows/modules-security-scan.yml@main
+     # modules-security-scan.yml requests these; a called workflow can never hold more than its caller grants
+     permissions:
+       contents: read
+       security-events: write
+       actions: read
```

**Vorteile der modularen Workflows:**
- ✅ Bessere Komposition und Wiederverwendbarkeit
- ✅ Integrierte Error-Handling und Reporting
- ✅ Vordefinierte Best-Practice-Konfigurationen
- ✅ Einfachere Wartung und Updates

## 🔧 Configuration

### Required Secrets
```yaml
secrets:
  GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}           # Always available
  GITLEAKS_LICENSE: ${{ secrets.GITLEAKS_LICENSE }}   # Only with Gitleaks enabled, in organization repositories
  FOSSA_API_KEY: ${{ secrets.FOSSA_API_KEY }}         # For license compliance
```

### Permissions
```yaml
permissions:
  contents: write
  pull-requests: write
  security-events: write
  packages: write
  actions: read
```

## 🏛️ Enterprise Features

### Multi-Engine Security Scanning
- **Layered secret scanning**: TruffleHog (live verification) + Gitleaks (full history, opt-in for repositories without GitHub secret scanning)
- **Custom rule sets**: Organization-specific security policies
- **SARIF integration**: Native GitHub Security tab integration
- **False positive management**: Intelligent filtering and allowlists

### Professional Release Management
- **Semantic versioning**: Automated version calculation
- **Conventional commits**: Enforced commit message standards
- **Branch protection**: Automated security and quality gates
- **Artifact management**: Multi-format release assets

### Compliance & Governance
- **License scanning**: SPDX-compliant license detection
- **SBOM generation**: Software Bill of Materials
- **Audit trails**: Comprehensive action logging
- **Policy enforcement**: Configurable compliance rules

## 🔄 Integration Patterns

### Modulare Workflow Composition
```yaml
jobs:
  security:
    uses: bauer-group/automation-templates/.github/workflows/modules-security-scan.yml@main
    permissions:
      contents: read
      security-events: write
      actions: read
    with:
      scan-engine: gitleaks   # opt-in
    secrets: inherit
  
  compliance:
    needs: security
    uses: bauer-group/automation-templates/.github/workflows/modules-license-compliance.yml@main
    permissions:
      contents: read
      actions: read
  
  release:
    needs: [security, compliance]
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
    permissions:
      contents: write
      issues: write
      pull-requests: write
    with:
      target-branch: main
```

### Conditional Execution
```yaml
jobs:
  pr-security:
    if: github.event_name == 'pull_request'
    uses: bauer-group/automation-templates/.github/workflows/modules-pr-validation.yml@main
    permissions:
      contents: read
      pull-requests: write
      security-events: write
      checks: write
  
  release:
    if: github.ref == 'refs/heads/main'
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
    permissions:
      contents: write
      issues: write
      pull-requests: write
```

## 📊 Performance Metrics

| Action | Average Runtime | Resource Usage | Success Rate |
|--------|----------------|----------------|--------------|
| security-scan | ~45s | Low | 99.8% |
| semantic-release | ~1m | Low | 99.9% |
| auto-merge | ~15s | Low | 99.7% |
| license-compliance | ~30s | Low | 99.5% |

## 🔧 Development

### Testing Actions Locally
```bash
# Install act for local testing
npm install -g @nektos/act

# Test specific action
act -j test-security-scan --secret-file .env
```

### Action Development Guidelines
1. **Idempotency**: Actions must be safe to run multiple times
2. **Error handling**: Comprehensive error messages and recovery
3. **Logging**: Structured logging with appropriate log levels
4. **Security**: No secret leakage, minimal permissions
5. **Performance**: Optimize for speed and resource usage

## 📚 Documentation

### Individual Actions
- [Security Scanning Action](./security-scan/action.yml)
- [Semantic Release Action](./semantic-release/README.md)
- [Changelog Generator Action](./generate-changelog/action.yml)
- [Auto-Merge Action](./auto-merge/action.yml)
- [License Compliance Action](./license-compliance/action.yml)
- [Artifact Generator Action](./artifact-generator/action.yml)
- [README Generator Action](./readme-generate/action.yml)

### Modulare Workflows (Empfohlen)
- [Modulare Workflow-Komponenten](../workflows/MODULES-README.MD)
- [Workflow-Beispiele](../../github/workflows/examples/README.md)
- [Security-Scan Workflow](../workflows/modules-security-scan.yml)
- [Release-Management Workflow](../workflows/modules-semantic-release.yml)
- [License-Compliance Workflow](../workflows/modules-license-compliance.yml)

## 🛠️ Support

- **Issues**: [GitHub Issues](https://github.com/bauer-group/automation-templates/issues)
- **Discussions**: [GitHub Discussions](https://github.com/bauer-group/automation-templates/discussions)
- **Enterprise Support**: Contact your GitHub Enterprise administrator

---

*This documentation is automatically maintained and reflects the current state of all available actions.*
