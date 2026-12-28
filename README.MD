<!-- AUTO-GENERATED FILE. DO NOT EDIT. Edit docs/README.template.MD instead. -->
<!-- Generated on 2026-12-28 03:14:58 UTC -->

# BAUER GROUP - Automation Templates

## Overview

Enterprise-grade GitHub Actions automation repository providing comprehensive CI/CD workflows, security scanning, and deployment automation for modern software development. This repository serves as a central template system for standardizing automation across multiple projects and teams.

**Repository Information:**

- **Version:** 12.2.1 (2026-12-28)
- **Repository:** [bauer-group/automation-templates](https://github.com/bauer-group/automation-templates)
- **Branch:** main
- **Architecture:** Modular, Reusable, Enterprise-Ready

[![🔄 CI/CD](https://github.com/bauer-group/automation-templates/actions/workflows/automatic-release.yml/badge.svg)](https://github.com/bauer-group/automation-templates/actions/workflows/automatic-release.yml)
[![📄 Documentation](https://github.com/bauer-group/automation-templates/actions/workflows/documentation.yml/badge.svg)](https://github.com/bauer-group/automation-templates/actions/workflows/documentation.yml)
[![🛡️ Security Policy](https://github.com/bauer-group/automation-templates/actions/workflows/security-management.yml/badge.svg)](https://github.com/bauer-group/automation-templates/actions/workflows/security-management.yml)

## 📋 Project Resources

| Resource | Description | Link |
|----------|-------------|------|
| **🔒 Security Policy** | Vulnerability reporting and security guidelines | [SECURITY.MD](SECURITY.MD) |
| **🤝 Code of Conduct** | Community standards and behavior guidelines | [CODE_OF_CONDUCT.MD](CODE_OF_CONDUCT.md) |
| **🛠️ Contributing Guide** | Development workflow and contribution standards | [CONTRIBUTING.MD](CONTRIBUTING.MD) |
| **📄 License** | Project licensing information | [LICENSE](LICENSE) |
| **📊 Issue Templates** | Structured issue reporting templates | [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/) |

## 🛡️ Security Scanning

### Comprehensive Security Action

```yaml
- name: 🛡️ Security Scan
  uses: bauer-group/automation-templates/.github/actions/security-scan@main
  with:
    scan-engine: 'gitleaks'   # opt-in; the default 'none' runs Trivy only
    scan-type: 'all'
    fail-on-findings: 'true'
    gitleaks-license: ${{ secrets.GITLEAKS_LICENSE }}
    token: ${{ secrets.GITHUB_TOKEN }}
```

> **Gitleaks is opt-in.** Every template defaults to `'none'`: Trivy scans the
> dependencies and the summaries report Gitleaks as *disabled*. Enable it in repositories
> without GitHub secret scanning and push protection; organization repositories then need
> `GITLEAKS_LICENSE`, for Dependabot runs as a Dependabot secret. Pull requests whose token
> cannot list their commits (private repositories without `pull-requests: read`) are scanned
> with the gitleaks CLI and need no licence. See
> [Gitleaks is opt-in](docs/security/native-secret-scanning.md#gitleaks-is-opt-in) and the
> [Security Scan Module](docs/workflows/modules-security-scan.md).

### Individual Engines

#### Gitleaks (Open Source)

```yaml
- name: ⚡ Fast Secrets Scan
  uses: gitleaks/gitleaks-action@v3
  env:
    GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

## 📦 Release Management

### Automatic Release Workflow

```yaml
name: 🚀 Automatic Release

on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      security-scan-engines:
        type: choice
        default: 'none'
        options: ['none', 'gitleaks']

jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
          
      - name: 🚀 Semantic Release
        uses: bauer-group/automation-templates/.github/actions/semantic-release@main
        with:
          dry-run: false
          branches: main
          token: ${{ secrets.GITHUB_TOKEN }}
```

## 🏗️ Repository Structure

```text
├── .github/
│   ├── actions/               # 🔧 Reusable Composite Actions
│   │   ├── action-resolver/      # Dynamic action resolution
│   │   ├── artifact-generator/   # Multi-format artifact generation
│   │   ├── auto-merge/           # Automated PR merging
│   │   ├── claude-code/          # AI-powered code assistant
│   │   ├── docker-build/         # Docker build with security scanning
│   │   ├── generate-changelog/   # Changelog generation
│   │   ├── gitleaks-scan/        # Gitleaks secret detection
│   │   ├── labeler-triage/       # Issue/PR labeling and triage
│   │   ├── license-compliance/   # SPDX license compliance
│   │   ├── makefile-build/       # Makefile build automation
│   │   ├── readme-generate/      # Professional README generation
│   │   ├── repository-cleanup/   # Repository maintenance automation
│   │   ├── security-generate/    # Security policy generation
│   │   ├── security-scan/        # Multi-engine security scanning
│   │   ├── security-scan-meta/   # Security scan metadata
│   │   ├── semantic-release/     # Automated semantic releases
│   │   ├── teams-notification/   # Microsoft Teams integration
│   │   ├── dotnet-nuget/         # .NET NuGet build and pack
│   │   ├── dotnet-nuget-auth/    # Authenticated restore from private NuGet feeds
│   │   └── dotnet-msi/           # WiX MSI packaging for Windows deployment
│   ├── config/                # 📋 Configuration Templates
│   │   ├── claude-code/          # Claude Code Assistant configurations
│   │   ├── docker-base-image-monitor/ # Base image monitor config schema + example
│   │   ├── docker-maintenance-dependabot/ # dependabot.yml template for base image updates
│   │   ├── dotnet-build/         # .NET build configurations
│   │   ├── dotnet-desktop-build/ # .NET desktop build configurations
│   │   ├── issues/               # Issue template configurations
│   │   ├── maintenance/          # Auto maintenance config schema
│   │   ├── makefile-build/       # Makefile build configurations
│   │   ├── meta-repository/      # Meta repository sync configurations
│   │   ├── nodejs-build/         # Node.js build configurations
│   │   ├── php-build/            # PHP build configurations
│   │   ├── pr-labeler/           # PR labeler configurations
│   │   ├── python-build/         # Python build configurations
│   │   ├── release/              # Release configurations
│   │   ├── repository-cleanup/   # Repository cleanup configurations
│   │   ├── security-policy/      # Security policy configurations
│   │   ├── shopware5-build/      # Shopware 5 plugin configurations
│   │   ├── teams-notification/   # Teams notification configurations
│   │   └── commitlint.config.mjs  # Commit linting rules
│   ├── firmware/              # 📟 Shared tool of the firmware templates
│   ├── zizmor/                # 🔒 Rules, version and tool of the workflow security scan
│   └── workflows/             # 🚀 Reusable Workflows
│       ├── automatic-release.yml      # Automated release management
│       ├── claude-code.yml            # Claude Code AI assistant
│       ├── coolify-deploy.yml         # Coolify deployment automation
│       ├── docker-build.yml           # Docker build & deploy
│       ├── docker-maintenance-dependabot.yml # Merge Dependabot PRs after their PR CI passed
│       ├── documentation.yml          # Documentation automation
│       ├── dotnet-build.yml           # .NET build & test
│       ├── dotnet-desktop-build.yml   # .NET desktop builds
│       ├── dotnet-package-msi.yml    # .NET MSI packaging (WiX)
│       ├── dotnet-publish-library.yml # .NET library NuGet publishing
│       ├── esp32-build.yml            # ESP32 firmware (ESP-IDF)
│       ├── firmware-release.yml       # Attach firmware to a GitHub release
│       ├── fork-docker-build.yml      # Multi-image build for forks
│       ├── issue-automation.yml       # Automated issue management
│       ├── makefile-build.yml         # Makefile-based builds
│       ├── manual-release.yml         # Manual release workflow
│       ├── meta-repository-sync.yml   # Meta repository synchronization
│       ├── nodejs-build.yml           # Node.js build & test
│       ├── php-build.yml              # PHP build & test
│       ├── pr-labeler.yml             # Pull request labeling
│       ├── platformio-build.yml       # PlatformIO firmware
│       ├── python-build.yml           # Python builds & testing
│       ├── python-semantic-release.yml # Python semantic releases
│       ├── repository-cleanup.yml     # Repository maintenance
│       ├── security-management.yml    # Security policy management
│       ├── shopware5-build.yml        # Shopware 5 plugin builds
│       ├── stm32-build.yml            # STM32 firmware (CMake presets)
│       ├── teams-notifications.yml    # Microsoft Teams notifications
│       ├── zephyr-build.yml           # Zephyr firmware (west)
│       ├── modules-validate-dockerfile.yml # Dockerfile validation (Hadolint)
│       ├── modules-validate-compose.yml    # Docker Compose validation
│       ├── modules-validate-shellscript.yml # Shell script validation (ShellCheck)
│       ├── modules-auto-maintenance.yml # Base images + dependency updates with rollback
│       ├── modules-backup-roundtrip-test.yml # Backup round trip of a compose stack
│       ├── modules-docker-base-image-monitor.yml # Rebuild when a floating base image tag moves
│       ├── modules-zizmor-scan.yml    # Security scan of workflows and actions (zizmor)
│       └── modules-*.yml              # Additional module workflows
├── github/                    # 🛠️ Repository Management Tools
│   ├── branch-protect/           # Branch protection automation
│   ├── claude-code/              # Claude Code documentation & tools
│   ├── cleanup/                  # Repository cleanup utilities
│   ├── runner/                   # Self-hosted runner management
│   └── workflows/                # Workflow examples & documentation
│       └── examples/             # 📋 Usage Examples
│           ├── auto-maintenance/     # Auto maintenance caller + config
│           ├── backup-roundtrip/     # Backup round-trip test examples
│           ├── ci-cd/                # General CI/CD examples
│           ├── claude-code/          # Claude Code assistant examples
│           ├── coolify-deploy/       # Coolify deployment examples
│           ├── docker/               # Docker build examples
│           ├── docker-base-image-monitor/ # Base image monitor callers
│           ├── docker-compose/       # Docker Compose examples
│           ├── docker-maintenance-dependabot/ # Dependabot merge callers
│           ├── dockerfile-validation/ # Dockerfile linting examples
│           ├── documentation/        # Documentation examples
│           ├── dotnet-build/         # .NET project examples
│           ├── dotnet-desktop-build/ # .NET desktop examples
│           ├── dotnet-nuget/         # .NET NuGet publishing examples
│           ├── dotnet-package-msi/  # .NET MSI packaging examples
│           ├── esp32-build/          # ESP32 firmware examples
│           ├── firmware-release/     # Firmware release examples
│           ├── fork-docker-build/    # Fork image build caller
│           ├── makefile-build/       # Makefile project examples
│           ├── meta-repository/      # Meta repository examples
│           ├── nodejs-build/         # Node.js project examples
│           ├── php-build/            # PHP project examples
│           ├── platformio-build/     # PlatformIO firmware examples
│           ├── project-templates/    # Project template examples
│           ├── python-build/         # Python project examples
│           ├── python-release/       # Python release examples
│           ├── release/              # Release workflow examples
│           ├── repository-cleanup/   # Repository cleanup examples
│           ├── security/             # Security workflow examples
│           ├── shopware5-build/      # Shopware 5 plugin examples
│           ├── stm32-build/          # STM32 firmware examples
│           ├── teams-notification/   # Teams notification examples
│           ├── zephyr-build/         # Zephyr firmware examples
│           └── zizmor-scan/          # Workflow security scan callers
├── demos/                     # 📟 Projects that test the firmware templates and the workflow security scan
├── docs/                      # 📚 Comprehensive Documentation
│   ├── workflows/                # Workflow documentation
│   │   ├── claude-code.md            # Claude Code AI assistant
│   │   ├── coolify-deploy.md         # Coolify deployment
│   │   ├── docker-build.md           # Docker build system
│   │   ├── docker-maintenance.md     # Docker image maintenance (Dependabot / Renovate)
│   │   ├── dotnet-build.md           # .NET build system
│   │   ├── dotnet-desktop-build.md   # .NET desktop builds
│   │   ├── fork-docker-build.md      # Fork Docker build
│   │   ├── makefile-build.md         # Makefile build system
│   │   ├── meta-repository-sync.md   # Meta repository sync
│   │   ├── modules-auto-maintenance.md # Auto maintenance
│   │   ├── modules-backup-roundtrip-test.md # Backup round-trip test
│   │   ├── modules-docker-base-image-monitor.md # Base image monitor
│   │   ├── modules-validate-compose.md # Compose validation
│   │   ├── modules-validate-dockerfile.md # Dockerfile validation (Hadolint)
│   │   ├── modules-validate-shellscript.md # Shell validation
│   │   ├── modules-vulnerability-scan.md # Vulnerability scan (Trivy, OSV-Scanner, Grype)
│   │   ├── modules-zizmor-scan.md    # Workflow security scan (zizmor)
│   │   ├── nodejs-build.md           # Node.js build system
│   │   ├── php-build.md              # PHP build system
│   │   ├── python-build.md           # Python build system
│   │   ├── python-semantic-release.md # Python releases
│   │   ├── shopware5-build.md        # Shopware 5 plugin builds
│   │   └── teams-notifications.md    # Teams notifications
│   ├── README.template.MD        # This template file
│   └── secrets-reference.md      # Every secret, its workflows and scopes
└── scripts/                   # 🔨 Utility Scripts
```

## 🧩 Automation Systems Overview

This repository provides **comprehensive automation systems** for modern software development, featuring modular and reusable components for different technology stacks.

### 🐳 Docker Build System

Complete Docker automation with multi-platform builds, security scanning, and enterprise features.

| Component | Purpose | Usage |
|-----------|---------|-------|
| **🔧 docker-build action** | Multi-platform Docker builds | Composite action with security scanning |
| **🚀 docker-build workflow** | Complete Docker CI/CD | `uses: bauer-group/automation-templates/.github/workflows/docker-build.yml@main` |
| **🐳 Docker maintenance (Dependabot)** | Merge Dependabot PRs of any ecosystem (base images, npm, pip, Composer, Cargo, NuGet, ...) only after the named PR CI passed on the current base; opt-in (`release-workflow`): dispatch the release after the merge and wait for it | `uses: bauer-group/automation-templates/.github/workflows/docker-maintenance-dependabot.yml@main` |
| **🔍 Base image monitor** | Release a rebuild when a floating tag (`stable`, `latest`) moves; stored once the release succeeded | `uses: bauer-group/automation-templates/.github/workflows/modules-docker-base-image-monitor.yml@main` |

**Quick Start - Docker:**
```yaml
name: 🐳 Docker Build

on: [push]

# What the called workflows request; a called workflow can never hold more than its caller grants
permissions:
  contents: write
  packages: write
  security-events: write
  attestations: write
  id-token: write
  actions: read

jobs:
  docker:
    uses: bauer-group/automation-templates/.github/workflows/docker-build.yml@main
    with:
      ghcr-image-name: 'my-org/my-app'   # defaults to the repository name
      security-scan: true
    secrets: inherit   # DOCKER_USERNAME / DOCKER_PASSWORD for Docker Hub pulls, when they exist
```

### 🐍 Python Semantic Release System

Modern Python automation with semantic versioning, automated releases, and comprehensive CI/CD pipeline.

| Component | Purpose | Usage |
|-----------|---------|-------|
| **🚀 python-semantic-release workflow** | Complete Python Semantic Release CI/CD | `uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main` |

**Features:**
- ✅ **Semantic Versioning** - Automatic version bumps based on conventional commits
- ✅ **Trusted Publishing** - Secure PyPI publishing without API tokens
- ✅ **Local Wheel Testing** - Pre-release package validation
- ✅ **Documentation Updates** - Automatic documentation refresh
- ✅ **Security Policy Updates** - Automated security policy maintenance

**Quick Start - Python:**
```yaml
name: 🐍 Python Semantic Release

on: [push, pull_request]

# What the called workflows request; a called workflow can never hold more than its caller grants
permissions:
  contents: write
  issues: write
  pull-requests: write
  id-token: write
  checks: write
  security-events: write
  actions: read

jobs:
  python-release:
    uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main
    with:
      python-version: '3.12'
      run-tests: true
      update-documentation: true
    secrets: inherit   # PYPI_API_TOKEN only without Trusted Publishing
```

### 🛡️ Security & Compliance System

Enterprise-grade security scanning and compliance automation.

| Component | Purpose | Usage |
|-----------|---------|-------|
| **🛡️ security-scan action** | Dependency vulnerability scanning, secret scanning (opt-in) | Trivy, Gitleaks (opt-in) |
| **📋 license-compliance action** | License compliance checks | SPDX, FOSSA integration |
| **🔍 Release Management** | Automated releases | Semantic versioning, changelog generation |

### 🛒 Shopware 5 Plugin Build System

Complete automation for Shopware 5 plugin development with support for both legacy and modern plugin systems.

| Component | Purpose | Usage |
|-----------|---------|-------|
| **🔧 shopware5-build workflow** | Complete Shopware 5 plugin CI/CD | `uses: bauer-group/automation-templates/.github/workflows/shopware5-build.yml@main` |
| **📋 Configuration Templates** | Pre-configured setups | `default`, `legacy-plugin`, `modern-plugin`, `store-plugin` |

**Features:**
- ✅ **Dual Plugin System Support** - Automatic detection of legacy (v5.0-5.1) and modern (v5.2+) plugins
- ✅ **Shopware Store Integration** - Automatic upload, validation, and store page updates
- ✅ **GitHub Release Management** - Automated releases with changelog generation
- ✅ **Frontend Build Support** - Node.js/npm integration for asset compilation
- ✅ **Quality Assurance** - PHPUnit, PHPStan, PHP CodeSniffer integration

**Quick Start - Shopware 5:**
```yaml
name: 🛒 Shopware 5 Plugin Build

on: [push]

jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/shopware5-build.yml@main
    with:
      plugin-system: 'auto'  # Auto-detect legacy or modern
      php-version: '7.4'

      # Testing & Quality
      run-tests: true
      run-phpstan: true

      # Store Integration
      validate-plugin: true
      upload-to-store: true

      # Release Management
      create-github-release: true
      auto-tag-version: true
    secrets:
      SHOPWARE_ACCOUNT_EMAIL: ${{ secrets.SHOPWARE_ACCOUNT_EMAIL }}
      SHOPWARE_ACCOUNT_PASSWORD: ${{ secrets.SHOPWARE_ACCOUNT_PASSWORD }}
```

**Plugin System Detection:**
- **Legacy (v5.0-5.1)**: `plugin.xml`, `Bootstrap.php` in `src/Backend/PluginName` or `src/Frontend/PluginName`
- **Modern (v5.2+)**: `composer.json`, PSR-4 autoloading in `src/PluginName`

### 🔄 Meta Repository Sync System

Automated repository collection and organization using GitHub topics and git submodules.

| Component | Purpose | Usage |
|-----------|---------|-------|
| **🔧 meta-repository-sync workflow** | Automated submodule sync by topics | `uses: bauer-group/automation-templates/.github/workflows/meta-repository-sync.yml@main` |
| **📋 Configuration Templates** | Topic-based organization | `.github/config/meta-repository/default.json` |

**Features:**

- ✅ **Topic-Based Organization** - Automatically discover and organize repositories by GitHub topics
- ✅ **Public & Private Repos** - Support for both public and private repositories
- ✅ **Submodule Automation** - Add, update, and remove submodules based on topic configuration
- ✅ **README Generation** - Auto-generate repository overview with grouped project listings
- ✅ **Multi-Format Output** - Generate JSON and TXT files for each topic group
- ✅ **Prefix Removal** - Clean repository names with configurable prefix patterns
- ✅ **Scheduled Sync** - Automatic periodic synchronization with organization repositories

**Quick Start - Meta Repository:**
```yaml
name: 🔄 Meta Repository Sync

on:
  schedule:
    - cron: '0 2 * * *'  # Daily at 2 AM
  workflow_dispatch:

jobs:
  sync:
    uses: bauer-group/automation-templates/.github/workflows/meta-repository-sync.yml@main
    with:
      config-file: '.github/config/meta-repository/topics.json'
      include-private: false  # Set to true to include private repos
      generate-readme: true
      generate-json: true
      generate-txt: true
      auto-commit: true
```

**Configuration Example (.github/config/meta-repository/topics.json):**

```json
{
  "title": "Project Portfolio",
  "description": "Organized collection of repositories by technology",
  "groups": [
    {
      "topic": "python-library",
      "folder": "Python-Libraries",
      "name": "Python Libraries",
      "description": "Reusable Python packages and libraries",
      "remove_prefix": "python-"
    },
    {
      "topic": "docker-app",
      "folder": "Docker-Applications",
      "name": "Docker Applications",
      "description": "Containerized applications and services",
      "remove_prefix": "docker-"
    }
  ]
}
```

### 📟 Embedded Firmware

Four templates build firmware, and one attaches it to a GitHub release. All builds check the version in the finished
image, compare the size with a budget and describe the files in `firmware.json` with checksums. They need no more than
`contents: read`.

| Your project has | Template |
|------------------|----------|
| `sdkconfig` and `idf_component_register` | [`esp32-build.yml`](docs/workflows/esp32-build.md) |
| A `.ioc` file, or CMake with `arm-none-eabi-gcc` for STM32 | [`stm32-build.yml`](docs/workflows/stm32-build.md) |
| `platformio.ini` | [`platformio-build.yml`](docs/workflows/platformio-build.md), also for ESP32 and STM32 |
| `prj.conf` and `west.yml` | [`zephyr-build.yml`](docs/workflows/zephyr-build.md) |
| Its own build container, the Pico SDK, or driver plus firmware | [`containerized-embedded-build.yml`](github/workflows/examples/containerized-embedded-build/) |
| Only a `Makefile` for a PC program | [`makefile-build.yml`](docs/workflows/makefile-build.md) |

**Quick start for an ESP32:**

```yaml
name: 📟 Firmware

on:
  push:
    branches: [main]
  pull_request:

jobs:
  firmware:
    permissions:
      contents: read
    uses: bauer-group/automation-templates/.github/workflows/esp32-build.yml@main
    with:
      idf-version: v6.1.1
      targets: '["esp32c3"]'
```

What the templates have in common - inputs, file names, size budget, release builds, required check - is in
[Which Firmware Template Do I Choose?](docs/workflows/embedded-overview.md).
[`firmware-release.yml`](docs/workflows/firmware-release.md) attaches the files to a release. [`demos/`](demos/README.md)
contains one project per template. They run on each change of a template, so their workflows are examples that work.

### 🏗️ Additional Build Systems

| System | Status | Description | Usage |
|--------|--------|-------------|-------|
| **🟢 .NET Build** | Available | Complete .NET Core/Framework automation | `uses: bauer-group/automation-templates/.github/workflows/dotnet-build.yml@main` |
| **🟢 .NET Desktop** | Available | Desktop application builds (WPF, WinForms) | `uses: bauer-group/automation-templates/.github/workflows/dotnet-desktop-build.yml@main` |
| **🟢 .NET Library Publish** | Available | NuGet package build, sign, and publish | `uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main` |
| **🟢 .NET MSI Package** | Available | Per-machine Windows Installer packaging with WiX | `uses: bauer-group/automation-templates/.github/workflows/dotnet-package-msi.yml@main` |
| **🟢 Node.js Build** | Available | Node.js and npm/yarn automation | `uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main` |
| **🟢 PHP Build** | Available | PHP and Composer automation | `uses: bauer-group/automation-templates/.github/workflows/php-build.yml@main` |
| **🟢 Makefile Build** | Available | Makefile-based build automation | `uses: bauer-group/automation-templates/.github/workflows/makefile-build.yml@main` |
| **🟢 Shopware 5** | Available | Shopware 5 plugin build and store automation | `uses: bauer-group/automation-templates/.github/workflows/shopware5-build.yml@main` |
| **🟡 Go Build** | Planned | Go module and build automation | - |
| **🟡 Rust Build** | Planned | Cargo and Rust build automation | - |

### 🤖 Claude Code AI Assistant

AI-powered code assistant that responds to @claude mentions in issues, PRs, and comments with intelligent code analysis and suggestions.

| Component | Purpose | Usage |
|-----------|---------|-------|
| **🔧 claude-code action** | AI code analysis composite action | Integrates Claude AI with configurable models |
| **🚀 claude-code workflow** | Complete AI assistant CI/CD | `uses: bauer-group/automation-templates/.github/workflows/claude-code.yml@main` |
| **📋 Configuration Templates** | Pre-configured AI profiles | `default`, `code-review`, `security-review`, `minimal` |

**Features:**
- ✅ **Intelligent Code Reviews** - Thorough analysis of pull requests
- ✅ **Issue Assistance** - Help with bug reports and feature requests
- ✅ **Security Analysis** - Security-focused code scanning
- ✅ **General Q&A** - Answer questions about your codebase

**Quick Start - Claude Code:**

```yaml
name: 🤖 Claude Code Assistant

on:
  issue_comment:
    types: [created]
  pull_request_review_comment:
    types: [created]

# What the called workflows request; a called workflow can never hold more than its caller grants
permissions:
  contents: read
  issues: write
  pull-requests: write
  id-token: write

jobs:
  claude:
    if: contains(github.event.comment.body, '@claude')
    uses: bauer-group/automation-templates/.github/workflows/claude-code.yml@main
    with:
      model: 'opus'
      config-file: 'default'
    secrets:
      CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
```

### 🔧 Utility & Management Systems

| System | Status | Description | Usage |
|--------|--------|-------------|-------|
| **🟢 Claude Code** | Available | AI-powered code assistant | `uses: bauer-group/automation-templates/.github/workflows/claude-code.yml@main` |
| **🟢 Meta Repository Sync** | Available | Automated submodule sync by topics | `uses: bauer-group/automation-templates/.github/workflows/meta-repository-sync.yml@main` |
| **🟢 Teams Notifications** | Available | Microsoft Teams integration (the caller declares the events; not in use at the moment) | `uses: bauer-group/automation-templates/.github/workflows/teams-notifications.yml@main` |
| **🟢 Repository Cleanup** | Available | Automated repository maintenance | `uses: bauer-group/automation-templates/.github/workflows/repository-cleanup.yml@main` |
| **🟢 Coolify Deploy** | Available | Coolify deployment automation | `uses: bauer-group/automation-templates/.github/workflows/coolify-deploy.yml@main` |
| **🟡 AI Issue Summary** | Paused - being reworked, see [#105](https://github.com/bauer-group/automation-templates/issues/105) | AI-powered issue summarization | - |
| **🟢 Issue Automation** | Available | Automated issue management | `uses: bauer-group/automation-templates/.github/workflows/modules-issue-automation.yml@main` |
| **🟢 PR Labeler** | Available | Automated pull request labeling | `uses: bauer-group/automation-templates/.github/workflows/pr-labeler.yml@main` |

### 📋 Repository Management Workflows

| Workflow | Purpose | Auto-Generated Files |
|----------|---------|---------------------|
| **📄 Documentation Management** | Auto-generates README.MD from template | [README.MD](README.MD) |
| **🛡️ Security Policy Management** | Auto-generates SECURITY.MD from template | [SECURITY.MD](SECURITY.MD) |
| **🔔 Teams Notifications** | Sends workflow notifications to Microsoft Teams | - |
| **🚀 Automatic Release** | Automated semantic versioning and releases | [CHANGELOG.MD](CHANGELOG.MD) |

These workflows ensure that documentation stays current with version changes and repository updates.

## 🔧 Configuration

### Security Engine Configuration

#### Gitleaks Configuration (.gitleaks.toml)

```toml
[extend]
useDefault = true

[allowlist]
paths = [
  ".git/**",
  "node_modules/**",
  "vendor/**"
]

regexes = [
  '''password\s*=\s*["']?(test|demo|example)["']?''',
  '''key\s*=\s*["']?(your[_-]?key[_-]?here)["']?'''
]
```

### Commit Lint Configuration

**.github/config/commitlint.config.mjs**

```javascript
export default {
  extends: ['@commitlint/config-conventional'],
  rules: {
    'type-enum': [2, 'always', [
      'feat', 'fix', 'docs', 'style', 'refactor',
      'test', 'chore', 'ci', 'build', 'revert', 'perf'
    ]],
    'subject-max-length': [2, 'always', 72],
    'header-max-length': [2, 'always', 100]
  }
};
```

## 🚀 Getting Started

### Quick Setup

1. **Use as template repository:**

   ```bash
   gh repo create my-project --template bauer-group/automation-templates
   cd my-project
   ```

2. **Choose your automation system:**

   ```bash
   # For Docker projects
   cp github/workflows/examples/docker/web-application-build.yml .github/workflows/
   
   # For Python projects
   cp github/workflows/examples/python-build/python-semantic-release.yml .github/workflows/python-release.yml
   
   # For Shopware 5 plugins
   cp github/workflows/examples/shopware5-build/simple-modern-plugin.yml .github/workflows/shopware.yml

   # For general CI/CD
   cp github/workflows/examples/ci-cd/comprehensive-ci-cd.yml .github/workflows/
   ```

3. **Configure required secrets:**

   ```bash
   # GITHUB_TOKEN is provided by GitHub - there is nothing to set

   # Docker builds (Docker Hub: required to push there, optional for GHCR pulls)
   gh secret set DOCKER_USERNAME --body "your-dockerhub-user"
   gh secret set DOCKER_PASSWORD --body "your-dockerhub-token"
   gh secret set COSIGN_PRIVATE_KEY --body "$(cat cosign.key)"
   gh secret set COSIGN_PASSWORD --body "your-cosign-password"
   
   # Python publishing
   gh secret set PYPI_API_TOKEN --body "your-pypi-token"
   gh secret set CODECOV_TOKEN --body "your-codecov-token"

   # Shopware 5 plugins
   gh secret set SHOPWARE_ACCOUNT_EMAIL --body "your-shopware-email"
   gh secret set SHOPWARE_ACCOUNT_PASSWORD --body "your-shopware-password"
   ```

4. **Customize configuration:**

   ```bash
   # Edit Python configuration  
   vim pyproject.toml  # Configure semantic release
   
   # Update commit linting rules
   vim .github/config/commitlint.config.mjs
   ```

### Quick Examples by Technology

#### 🐳 Docker Project Setup

```yaml
# .github/workflows/docker.yml
name: Docker Build & Deploy

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

# What the called workflows request; a called workflow can never hold more than its caller grants
permissions:
  contents: write
  packages: write
  security-events: write
  attestations: write
  id-token: write
  actions: read

jobs:
  docker:
    uses: bauer-group/automation-templates/.github/workflows/docker-build.yml@main
    with:
      ghcr-image-name: 'my-org/my-webapp'   # tags come from the git ref (auto-tags)
      platforms: 'linux/amd64,linux/arm64'
      security-scan: true
      generate-sbom: true
      sign-image: true
      deploy-enabled: ${{ github.ref == 'refs/heads/main' }}
    secrets:
      COSIGN_PRIVATE_KEY: ${{ secrets.COSIGN_PRIVATE_KEY }}
      COSIGN_PASSWORD: ${{ secrets.COSIGN_PASSWORD }}
```

#### 🐍 Python Project Setup

```yaml
# .github/workflows/python.yml
name: Python Build & Test

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

# Each job grants what its called workflow requests; a called workflow can
# never hold more than its caller grants
permissions:
  contents: read

jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/python-build.yml@main
    permissions:
      contents: read
      pull-requests: write
    with:
      python-version: '3.12'
      package-manager: 'poetry'
      run-tests: true
      collect-coverage: true
      run-security-scan: true
      run-lint: true
    secrets:
      CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}

  publish:
    if: github.ref == 'refs/heads/main'
    needs: build
    uses: bauer-group/automation-templates/.github/workflows/python-semantic-release.yml@main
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
    secrets:
      PYPI_API_TOKEN: ${{ secrets.PYPI_API_TOKEN }}   # omit with Trusted Publishing
```

### Using Individual Actions

#### 🐳 Docker Build Action

```yaml
# The job needs packages: write to push to ghcr.io (the default registry)
# and id-token: write for keyless signing (sign-image without cosign-key).
- name: Build Docker Image
  uses: bauer-group/automation-templates/.github/actions/docker-build@main
  with:
    registry-username: ${{ github.actor }}
    registry-password: ${{ secrets.GITHUB_TOKEN }}
    image-name: 'my-app'
    image-tags: ${{ github.sha }}
    platforms: 'linux/amd64,linux/arm64'
    security-scan: true
    security-fail-on: 'HIGH'
    generate-sbom: true
    sign-image: true
```

#### 🐍 Python Setup

This repository has no Python setup action of its own: use `actions/setup-python`
directly, or the [`python-build.yml`](#-python-project-setup) workflow for the full
pipeline. For a Poetry project, Poetry has to be installed before `setup-python` can
cache for it:

```yaml
- name: Install Poetry
  run: pipx install poetry

- name: Setup Python Environment
  uses: actions/setup-python@v7
  with:
    python-version: '3.12'
    cache: 'poetry'

- name: Install Dependencies
  run: poetry install --no-interaction
```

#### 🛡️ Security Scanning Action

```yaml
- name: Security Scan
  uses: bauer-group/automation-templates/.github/actions/security-scan@main
  with:
    scan-engine: 'gitleaks'   # opt-in, default 'none'
    fail-on-findings: 'true'
    gitleaks-license: ${{ secrets.GITLEAKS_LICENSE }}
    token: ${{ secrets.GITHUB_TOKEN }}
```

## 🔄 Best Practices

### Security

- **Layered approach**: Use multiple scanning engines for comprehensive coverage
- **Pre-commit hooks**: Implement client-side scanning with Gitleaks
- **Secret management**: Store all sensitive data in GitHub Secrets

### Release Management

- **Conventional commits**: Use structured commit messages for automatic versioning
- **Branch protection**: Enable required status checks and reviews
- **Automated testing**: Implement comprehensive test suites
- **Semantic versioning**: Follow semver principles for version numbering

### Documentation

- **Template-based**: Use consistent documentation templates
- **Auto-generation**: Automate README updates with workflows
- **Comprehensive coverage**: Document all features and configurations
- **Regular updates**: Keep documentation current with changes

## 🏃 Self-Hosted Runner Support

All reusable workflows support self-hosted GitHub Actions runners, allowing organizations to run workflows on their own infrastructure.

### Configuration

Every workflow accepts a `runs-on` parameter:

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-build.yml@main
    # dotnet-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      project-path: 'src/MyApp.csproj'
      # GitHub-hosted (default)
      runs-on: 'ubuntu-latest'
      # OR Self-hosted with labels
      # runs-on: '["self-hosted", "linux", "docker"]'
```

### Input Formats

| Format | Example | Use Case |
|--------|---------|----------|
| String | `'ubuntu-latest'` | GitHub-hosted runners |
| JSON Array | `'["self-hosted", "linux"]'` | Self-hosted with labels |
| JSON Array | `'["self-hosted", "Windows", "vs2022"]'` | Windows self-hosted |

### Benefits

- **Cost Control**: No GitHub Actions minutes consumption
- **Custom Hardware**: Use specialized hardware (GPU, high memory)
- **Network Access**: Access to internal networks and resources
- **Compliance**: Keep builds within your infrastructure

For detailed setup instructions, see [Self-Hosted Runner Documentation](docs/self-hosted-runners.md).

## 🏛️ Enterprise Features

### Multi-Repository Management

```yaml
# Organization-wide security scanning
name: Organization Security Audit

on:
  schedule:
    - cron: '0 2 * * 1'  # Weekly Monday 2 AM

jobs:
  audit:
    strategy:
      matrix:
        repository: [repo1, repo2, repo3]
    runs-on: ubuntu-latest
    steps:
      - name: Security scan
        uses: bauer-group/automation-templates/.github/actions/security-scan@main
        with:
          scan-engine: 'gitleaks'   # opt-in, default 'none'
          gitleaks-license: ${{ secrets.GITLEAKS_LICENSE }}
          token: ${{ secrets.GITHUB_TOKEN }}
```

### Policy Enforcement

- **Branch protection**: Automated branch protection rules
- **Required checks**: Enforce security and quality gates
- **Compliance reporting**: Generate audit-ready reports
- **Custom policies**: Implement organization-specific rules

## 📊 Repository Management Tools

### Branch Protection

```bash
# Configure branch protection for multiple repositories
cd github/branch-protect
python protect_main.py \
  --repositories "org/repo1,org/repo2" \
  --require-reviews 2 \
  --require-status-checks
```

### Repository Cleanup

```bash
# Clean up stale branches and releases
cd github/cleanup
python github_cleanup.py \
  --organization "your-org" \
  --cleanup-branches \
  --cleanup-releases \
  --dry-run
```

### Self-Hosted Runner Management

```bash
# Deploy self-hosted runners
cd github/runner
docker-compose up -d

# Scale runners based on load
./scripts/manage.sh scale --instances 5
```

## 🔧 Troubleshooting

### Common Issues

1. **Security scan failures**: Check scan configuration and token permissions
2. **Release automation issues**: Validate commit format and semantic-release configuration
3. **Workflow permissions**: Ensure proper GITHUB_TOKEN permissions
4. **Template rendering**: Verify all required variables are provided

### Debug Commands

```bash
# Test security scan configuration
cat .gitleaks.toml

# Validate commit format
git log --oneline -10

# Check workflow permissions
gh auth status --show-token
```

## 📚 Comprehensive Documentation

### 🚀 Workflow Systems Documentation

- [🐳 **Docker Build System**](docs/workflows/docker-build.md) - Complete Docker automation guide
- [🐳 **Fork Docker Build**](docs/workflows/fork-docker-build.md) - Multi-image build, Trivy gate and GHCR push for forked repositories
- [🔧 **Auto Maintenance**](docs/workflows/modules-auto-maintenance.md) - Base image digests and dependency updates (npm, pip, .NET, Go) in one scheduled run, validated and rolled back on failure; commits only dependency manifests and lock files ([what gets committed](docs/workflows/modules-auto-maintenance.md#was-committet-wird))
- [🐳 **Docker Image Maintenance**](docs/workflows/docker-maintenance.md) - Dependabot PRs of every ecosystem merged after their PR CI passed (trigger scope, files per ecosystem, decision table, tested base, release dispatch), or Renovate
- [🐍 **Python Build System**](docs/workflows/python-build.md) - Python application builds and testing
- [🐍 **Python Semantic Release System**](docs/workflows/python-semantic-release.md) - Modern Python CI/CD with semantic versioning
- [📦 **Semantic Release Config Contract**](docs/workflows/semantic-release-config.md) - What a repository's `semantic-release.json` actually controls, and what is silently ignored
- [🔨 **.NET Build System**](docs/workflows/dotnet-build.md) - .NET Core/Framework automation
- [🖥️ **.NET Desktop Build System**](docs/workflows/dotnet-desktop-build.md) - Desktop application automation
- [📦 **.NET Library Publishing**](docs/workflows/dotnet-publish-library.md) - NuGet package build, sign, and publish
- [🪟 **.NET MSI Packaging**](docs/workflows/dotnet-package-msi.md) - Per-machine Windows Installer packaging with WiX
- [📦 **Node.js Build System**](docs/workflows/nodejs-build.md) - Node.js and npm/yarn automation
- [🐘 **PHP Build System**](docs/workflows/php-build.md) - PHP and Composer automation
- [🛒 **Shopware 5 Plugin Build System**](docs/workflows/shopware5-build.md) - Shopware 5 plugin automation with store integration
- [🔧 **Makefile Build System**](docs/workflows/makefile-build.md) - Makefile-based build automation
- [📟 **Which Firmware Template Do I Choose?**](docs/workflows/embedded-overview.md) - ESP32, STM32, PlatformIO, Zephyr: inputs, files, size budget and release builds they have in common
- [📟 **ESP32 Build**](docs/workflows/esp32-build.md) - ESP-IDF projects: build matrix, host tests, simulator, size limits, signed releases
- [🔌 **STM32 Build**](docs/workflows/stm32-build.md) - CMake presets as CubeMX writes them, unit tests, boot test in Renode
- [🧩 **PlatformIO Build**](docs/workflows/platformio-build.md) - One job per environment, tests on the PC, factory image for ESP32
- [⚡ **Zephyr Build**](docs/workflows/zephyr-build.md) - Zephyr applications: build matrix, Twister, simulator, MCUboot, signed releases
- [🚀 **Firmware Release**](docs/workflows/firmware-release.md) - Attaches checked firmware to a GitHub release, with proof of origin
- [🧠 **AI Issue Summary**](docs/workflows/ai-issue-summary.md) - Copilot-powered issue and PR summaries (**paused**, being reworked in [#105](https://github.com/bauer-group/automation-templates/issues/105))
- [🤖 **Claude Code AI Assistant**](docs/workflows/claude-code.md) - AI-powered code assistant
- [🚀 **Coolify Deploy**](docs/workflows/coolify-deploy.md) - Coolify deployment automation
- [🔄 **Meta Repository Sync**](docs/workflows/meta-repository-sync.md) - Automated submodule synchronization
- [🔔 **Teams Notifications**](docs/workflows/teams-notifications.md) - Microsoft Teams integration
- [🏃 **Self-Hosted Runners**](docs/self-hosted-runners.md) - Self-hosted runner configuration guide
- [🔐 **GHCR Internal Visibility**](docs/ghcr-internal-visibility.md) - Registry authentication for internal/private container packages

#### 🔍 Validation Modules

- [🛡️ **Vulnerability Scan**](docs/workflows/modules-vulnerability-scan.md) - Known vulnerabilities in dependencies and container images with Trivy, OSV-Scanner and Grype
- [🔒 **Workflow Security Scan**](docs/workflows/modules-zizmor-scan.md) - Security check of workflows, actions and `dependabot.yml` with zizmor: one file per repository, rules and version maintained here for all
- [🧪 **Backup Round-Trip Test**](docs/workflows/modules-backup-roundtrip-test.md) - Backup, delete, restore and verify real data of a compose stack before release, per compose variant (local, Traefik, Coolify), after an upgrade from the previous release, from an off-site S3 copy on a new host and for every job of a multi-job configuration
- [🔍 **Docker Base Image Monitor**](docs/workflows/modules-docker-base-image-monitor.md) - Base image digest drift detection; digests stored once the release succeeded, failed releases retried, [operator recovery](docs/workflows/modules-docker-base-image-monitor.md#operator-recovery)
- [🐳 **Dockerfile Validation**](docs/workflows/modules-validate-dockerfile.md) - Dockerfile linting with Hadolint
- [📋 **Docker Compose Validation**](docs/workflows/modules-validate-compose.md) - Docker Compose validation
- [🐚 **Shell Script Validation**](docs/workflows/modules-validate-shellscript.md) - Shell script linting with ShellCheck

### 🔧 Actions Documentation

#### Build Actions

- [🐳 **docker-build**](docs/workflows/docker-build.md#2-composite-action) - Multi-platform Docker builds with security ([action.yml](.github/actions/docker-build/action.yml))
- [📦 **dotnet-nuget**](.github/actions/dotnet-nuget/action.yml) - .NET NuGet build, sign, and pack
- [🔐 **dotnet-nuget-auth**](.github/actions/dotnet-nuget-auth/action.yml) - Authenticated restore from private NuGet feeds
- [🪟 **dotnet-msi**](.github/actions/dotnet-msi/action.yml) - WiX MSI packaging for Windows deployment
- [🔧 **makefile-build**](.github/actions/makefile-build/README.MD) - Makefile-based build automation

#### Security & Compliance Actions

- [🛡️ **security-scan**](.github/actions/security-scan/action.yml) - Multi-engine security scanning
- [🔒 **gitleaks-scan**](.github/actions/gitleaks-scan/action.yml) - Gitleaks secret detection
- [📋 **license-compliance**](.github/actions/license-compliance/action.yml) - SPDX license compliance

#### AI & Automation Actions

- [🤖 **claude-code**](.github/actions/claude-code/action.yml) - AI-powered code assistant
- [🔨 **artifact-generator**](.github/actions/artifact-generator/action.yml) - Multi-format artifact generation
- [🏷️ **labeler-triage**](.github/actions/labeler-triage/action.yml) - Issue/PR labeling and triage
- [🔀 **auto-merge**](.github/actions/auto-merge/action.yml) - Automated PR merging

#### Utility Actions

- [📝 **readme-generate**](.github/actions/readme-generate/action.yml) - Professional README generation
- [🛡️ **security-generate**](.github/actions/security-generate/README.MD) - Security policy generation
- [🚀 **semantic-release**](.github/actions/semantic-release/README.md) - Automated release management
- [📋 **generate-changelog**](.github/actions/generate-changelog/action.yml) - Changelog generation
- [🔔 **teams-notification**](.github/actions/teams-notification/README.md) - Microsoft Teams integration
- [🧹 **repository-cleanup**](.github/actions/repository-cleanup/README.md) - Repository maintenance automation

### 📋 Configuration References

- [🔍 **Docker Base Image Monitor Configuration**](.github/config/docker-base-image-monitor/README.md) - Config schema, example and setup guide
- [🐳 **Dependabot Configuration**](.github/config/docker-maintenance-dependabot/dependabot.yml) - `dependabot.yml` template for base image updates
- [🤖 **Claude Code Configurations**](.github/config/claude-code/) - Claude Code AI assistant configurations
- [🛒 **Shopware 5 Configurations**](.github/config/shopware5-build/) - Shopware 5 plugin build configuration templates
- [🔄 **Meta Repository Configurations**](.github/config/meta-repository/) - Meta repository sync configurations
- [⚙️ **Workflow Configuration**](.github/config/README.md) - General workflow configuration guide
- [🔒 **Secrets Naming Convention**](github/workflows/SECRETS-NAMING-CONVENTION.MD) - Standardized secret naming
- [🔑 **Secrets Reference**](docs/secrets-reference.md) - Every secret, the workflows that use it and the scopes it needs

### 🛠️ Repository Management Tools

- [🔐 **Branch Protection Tools**](github/branch-protect/README.MD) - Automated branch protection
- [🤖 **Claude Code Documentation**](github/claude-code/README.md) - AI-powered code assistant documentation
- [🧹 **Repository Cleanup Tools**](github/cleanup/README.md) - Repository maintenance utilities
- [🏃 **Self-Hosted Runner Setup**](github/runner/README.md) - Runner deployment and management

### 📖 Examples and Templates

- [🐳 **Docker Examples**](github/workflows/examples/docker/) - Complete Docker workflow examples
- [🐳 **Docker Compose Examples**](github/workflows/examples/docker-compose/) - Docker Compose workflow examples
- [🔧 **Auto Maintenance Examples**](github/workflows/examples/auto-maintenance/) - Weekly caller and a base image config
- [🧪 **Backup Round-Trip Examples**](github/workflows/examples/backup-roundtrip/) - Minimal, gated release pipeline, plugin sources, upgrade from the previous release, off-site S3, compose variants, several backup jobs
- [🐳 **Fork Docker Build Examples**](github/workflows/examples/fork-docker-build/) - Drop-in caller for a fork's `workspace` branch
- [🐳 **Docker Maintenance (Dependabot) Examples**](github/workflows/examples/docker-maintenance-dependabot/) - Merge after the PR CI: backup round-trip gate, own CI, several workflows, all ecosystems, .NET library, no PR CI
- [🔍 **Docker Base Image Monitor Examples**](github/workflows/examples/docker-base-image-monitor/) - Daily check with release dispatch, several images, dry run
- [🐳 **Dockerfile Validation Examples**](github/workflows/examples/dockerfile-validation/) - Dockerfile linting examples
- [🐍 **Python Examples**](github/workflows/examples/python-build/) - Python build and test examples
- [🐍 **Python Release Examples**](github/workflows/examples/python-release/) - Python semantic release examples
- [🔨 **.NET Examples**](github/workflows/examples/dotnet-build/) - .NET project examples
- [🖥️ **.NET Desktop Examples**](github/workflows/examples/dotnet-desktop-build/) - .NET desktop application examples
- [📦 **.NET NuGet Examples**](github/workflows/examples/dotnet-nuget/) - .NET NuGet publishing examples
- [🪟 **.NET MSI Examples**](github/workflows/examples/dotnet-package-msi/) - .NET MSI packaging examples
- [📦 **Node.js Examples**](github/workflows/examples/nodejs-build/) - Node.js project examples
- [🐘 **PHP Examples**](github/workflows/examples/php-build/) - PHP project examples
- [🛒 **Shopware 5 Examples**](github/workflows/examples/shopware5-build/) - Shopware 5 plugin workflow examples
- [🔧 **Makefile Examples**](github/workflows/examples/makefile-build/) - Makefile project examples
- [📟 **ESP32 Examples**](github/workflows/examples/esp32-build/) - One chip, and a complete setup with tests and signed releases
- [🔌 **STM32 Examples**](github/workflows/examples/stm32-build/) - One preset, or every check of the template
- [🧩 **PlatformIO Examples**](github/workflows/examples/platformio-build/) - One project, or several in one repository
- [⚡ **Zephyr Examples**](github/workflows/examples/zephyr-build/) - One board, and MCUboot with tests and signed releases
- [🚀 **Firmware Release Examples**](github/workflows/examples/firmware-release/) - Release by tag or by commit messages, test on a real board
- [🤖 **Claude Code Examples**](github/workflows/examples/claude-code/) - Claude Code AI assistant examples
- [🚀 **Coolify Deploy Examples**](github/workflows/examples/coolify-deploy/) - Coolify deployment examples
- [🔄 **Meta Repository Examples**](github/workflows/examples/meta-repository/) - Meta repository sync examples
- [🔄 **CI/CD Examples**](github/workflows/examples/ci-cd/) - General CI/CD pipeline examples
- [📝 **Documentation Examples**](github/workflows/examples/documentation/) - Documentation automation examples
- [🔔 **Teams Examples**](github/workflows/examples/teams-notification/) - Teams notification examples
- [🧹 **Cleanup Examples**](github/workflows/examples/repository-cleanup/) - Repository maintenance examples
- [🔒 **Security Examples**](github/workflows/examples/security/) - Security workflow examples
- [🔒 **Workflow Security Scan Examples**](github/workflows/examples/zizmor-scan/) - One file to copy, report only, Security tab, exceptions
- [🚀 **Release Examples**](github/workflows/examples/release/) - Release workflow examples

## 📞 Support & Community

### 🆘 Getting Help

| Need Help With | Resource | Link |
|----------------|----------|------|
| **🐛 Bug Reports** | GitHub Issues with Bug Report template | [Report Bug](https://github.com/bauer-group/automation-templates/issues/new?template=BUG_REPORT.MD) |
| **✨ Feature Requests** | GitHub Issues with Feature Request template | [Request Feature](https://github.com/bauer-group/automation-templates/issues/new?template=FEATURE_REQUEST.MD) |
| **🛠️ Workflow Support** | GitHub Issues with Workflow Support template | [Get Support](https://github.com/bauer-group/automation-templates/issues/new?template=WORKFLOW_SUPPORT.MD) |
| **📚 Documentation Issues** | GitHub Issues with Documentation template | [Report Doc Issue](https://github.com/bauer-group/automation-templates/issues/new?template=DOCUMENTATION.MD) |
| **🔒 Security Vulnerabilities** | Security Advisories (preferred) or Email | [Security Policy](SECURITY.MD) |

### 🤝 Community

- **💬 Discussions:** [GitHub Discussions](https://github.com/bauer-group/automation-templates/discussions) - Ask questions and share ideas
- **🛠️ Contributing:** [Contributing Guide](CONTRIBUTING.MD) - Learn how to contribute
- **📋 Code of Conduct:** [Code of Conduct](CODE_OF_CONDUCT.md) - Community standards
- **📧 Enterprise Support:** [support@bauer-group.com](mailto:support@bauer-group.com)
- **🌐 Support Portal:** [https://support.bauer-group.com](https://support.bauer-group.com)

### 📖 Documentation

- **📖 Project Wiki:** [https://github.com/bauer-group/automation-templates/wiki](https://github.com/bauer-group/automation-templates/wiki)
- **📝 Examples:** [github/workflows/examples/](github/workflows/examples/)
- **🔧 Configuration Templates:** [.github/config/](.github/config/)
- **⚙️ Action Documentation:** [.github/actions/](.github/actions/)

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

*Generated on 2026-12-28 03:14:58 UTC from [docs/README.template.MD](docs/README.template.MD)*

