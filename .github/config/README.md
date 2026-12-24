# 📁 Workflow Configuration Directory

Organized configuration files for GitHub Actions workflows and modules.

## 📂 Directory Structure

```
.github/config/
├── 📁 release/          # Release & versioning configurations
│   └── semantic-release.json
├── 📁 pr-labeler/       # Pull request labeling configurations  
│   ├── path-labels.yml
│   └── triage-rules.yml
├── 📁 issues/           # Issue automation configurations
│   ├── label-actions.yml
│   └── ai-prompts.yml
├── 📁 security/         # Security scanning configurations (future)
│   └── gitleaks.toml
├── 📁 license/          # License compliance configurations (future)
│   └── allowed-licenses.yml
├── 📁 claude-code/      # Claude Code Assistant configurations
│   ├── default.yml
│   ├── code-review.yml
│   ├── issue-helper.yml
│   ├── security-review.yml
│   └── minimal.yml
├── 📁 docker-base-image-monitor/  # Docker base image monitoring
│   ├── README.md
│   ├── docker-base-images.schema.json
│   └── example.json
├── 📁 docker-maintenance-dependabot/  # dependabot.yml template for base image updates
│   └── dependabot.yml
├── 📁 maintenance/      # Auto maintenance (base images + dependency updates)
│   └── auto-maintenance.schema.json
└── commitlint.config.mjs # Commit message linting configuration
```

## 🔧 Configuration Files by Module

### 📦 Release Management (`release/`)
**Modules:** `modules-semantic-release.yml`, `documentation.yml`

- **`semantic-release.json`** - Semantic versioning and release configuration
  - Defines version bump rules (major/minor/patch)
  - Configures changelog generation
  - Sets up release notes formatting
  - Triggers automatic README updates on releases

### 🏷️ PR Labeler (`pr-labeler/`)
**Module:** `modules-pr-labeler.yml`

- **`path-labels.yml`** - File path-based labeling rules
  - Maps file patterns to labels
  - Supports glob patterns
  
- **`triage-rules.yml`** - Advanced triage and automation rules
  - Auto-assignment based on labels/paths
  - Priority classification
  - Custom automation rules

### 🤖 Issue Automation (`issues/`)
**Modules:** `modules-issue-automation.yml`, `modules-ai-issue-summary.yml`

> **Trigger:** call `modules-issue-automation.yml` on `issues: [labeled]` and
> `pull_request: [labeled]`. Do not use `pull_request_target`: GitHub blocks it by default in
> public repositories since 2026-12-02 (`startup_failure`). Pull requests from forks are
> skipped, their token is read-only; on pull requests the module reads `label-actions.yml`
> from the base commit, so a pull request cannot change the actions applied to itself.
>
> **Permissions:** the calling workflow grants `contents: read` (the module checks out
> `label-actions.yml`), `issues: write` and `pull-requests: write`. A called workflow
> cannot get more than its caller grants, so a missing scope ends in `startup_failure`.

- **`label-actions.yml`** - Automated actions based on issue/PR labels
  - Close issues with specific messages (support, feature, duplicate)
  - Add comments and additional labels
  - Remove labels based on conditions
  - Handle stale issues and security reports

- **`ai-prompts.yml`** - AI prompt templates for issue analysis
  - Brief, detailed, technical, and user-friendly summaries
  - Bug analysis and feature evaluation templates
  - Security issue handling (sanitized)
  - Multi-language support templates

### 🔒 Security (future) (`security/`)
**Modules:** `modules-security-scan.yml`

- **`gitleaks.toml`** - Gitleaks secret detection patterns

### 📋 License (future) (`license/`)
**Module:** `modules-license-compliance.yml`

- **`allowed-licenses.yml`** - License whitelist/blacklist configuration

### 🤖 Claude Code Assistant (`claude-code/`)

**Module:** `claude-code.yml`

- **`default.yml`** - Standard configuration for general assistance
  - Claude Opus model with balanced settings
  - All users allowed, standard rate limits

- **`code-review.yml`** - Optimized for thorough code reviews
  - Extended tokens and timeout for detailed analysis
  - Structured review format with severity levels

- **`issue-helper.yml`** - Helping with issues and feature requests
  - Quick responses for issue triage
  - Bug analysis and feature evaluation

- **`security-review.yml`** - Security-focused code analysis
  - OWASP-based vulnerability scanning
  - Restricted to security team (configurable)

- **`minimal.yml`** - Quick, concise responses
  - Uses Sonnet for faster responses
  - Minimal context for brief answers

### 🐳 Docker Base Image Monitor (`docker-base-image-monitor/`)
**Module:** `modules-docker-base-image-monitor.yml`

Monitors Docker base images for digest changes and triggers rebuilds. Solves the problem that Dependabot cannot track floating tags like `stable` or `latest`.

- **`docker-base-images.schema.json`** - JSON Schema for configuration validation
  - Validates image configuration structure
  - IDE autocompletion support

- **`example.json`** - Example configuration file
  - Shows n8n and runner image monitoring setup
  - Demonstrates all available options

**Key Features:**
- Monitors multiple images via JSON config or inline definition
- Auto-creates GitHub variables for digest storage
- Creates semantic-release compatible commits (`chore(deps):`)
- With a target workflow, stores a digest only once the dispatched release succeeded and dispatches a failed release again
- Supports dry-run mode for testing

**Required Secrets:**
- `PAT_READWRITE_ORGANISATION` - Personal Access Token with:
  - Variables (Read/Write)
  - Contents (Read/Write)
  - Actions (Read/Write) when a target workflow is dispatched

**Docs:** [module page](../../docs/workflows/modules-docker-base-image-monitor.md) (lifecycle of `<VAR>`/`<VAR>_PENDING`, [operator recovery](../../docs/workflows/modules-docker-base-image-monitor.md#operator-recovery)) · [setup guide (German)](docker-base-image-monitor/README.md) · [caller examples](../../github/workflows/examples/docker-base-image-monitor/README.md)

### 🐳 Dependabot for Docker Maintenance (`docker-maintenance-dependabot/`)
**Workflow:** `docker-maintenance-dependabot.yml`

- **`dependabot.yml`** - Template for `.github/dependabot.yml`: weekly Docker base image updates with the `fix(docker)` commit prefix, so a merged update releases a patch
  - Commented `registries:` block for internal or private GHCR base images (Dependabot's own secrets `DEPENDABOT_GHCR_USER` / `DEPENDABOT_GHCR_TOKEN`)

**Docs:** [Docker Maintenance](../../docs/workflows/docker-maintenance.md) · [caller examples](../../github/workflows/examples/docker-maintenance-dependabot/README.md)

### 🔧 Auto Maintenance (`maintenance/`)
**Module:** `modules-auto-maintenance.yml`

- **`auto-maintenance.schema.json`** - JSON Schema for `.github/config/maintenance/config.json` in the consumer: `base-images`, `ecosystems` (node, python, dotnet, go), `validation` and `release`

**Docs:** [module page (German)](../../docs/workflows/modules-auto-maintenance.md) · [caller and config example](../../github/workflows/examples/auto-maintenance/README.md)

## 📝 Naming Convention

Files follow a clear naming pattern:
```
{category}/{function}.{extension}
```

Examples:
- `release/semantic-release.json` - Release configuration
- `pr-labeler/path-labels.yml` - Path-based label mapping
- `pr-labeler/triage-rules.yml` - Triage automation rules

## 🚀 Usage in Workflows

### Internal Repository
```yaml
jobs:
  labeler:
    uses: ./.github/workflows/modules-pr-labeler.yml
    # modules-pr-labeler.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      config-path: '.github/config/pr-labeler/path-labels.yml'
      custom-rules: '.github/config/pr-labeler/triage-rules.yml'
```

### External Repository
```yaml
jobs:
  labeler:
    uses: bauer-group/automation-templates/.github/workflows/modules-pr-labeler.yml@main
    # modules-pr-labeler.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      config-path: '.github/config/pr-labeler/path-labels.yml'
      custom-rules: '.github/config/pr-labeler/triage-rules.yml'
```

## 🎨 Customization Guide

### Creating Your Own Configuration

1. **Create the directory structure:**
```bash
mkdir -p .github/config/{release,pr-labeler,security,license}
```

2. **Copy and customize configurations:**
```bash
# Copy from templates repository
cp -r bauer-group/automation-templates/.github/config/* .github/config/

# Edit as needed
vim .github/config/pr-labeler/path-labels.yml
```

3. **Override default paths in workflow:**
```yaml
with:
  config-path: '.github/config/pr-labeler/my-custom-labels.yml'
```

## 📊 Configuration Matrix

| Module | Config Directory | File | Required | Purpose |
|--------|-----------------|------|----------|---------|
| `modules-semantic-release` | `release/` | `semantic-release.json` | Yes | Version & changelog rules |
| `documentation` | - | - | No | Auto-updates on releases |
| `modules-pr-labeler` | `pr-labeler/` | `path-labels.yml` | Yes | File-based labeling |
| `modules-pr-labeler` | `pr-labeler/` | `triage-rules.yml` | No | Advanced automation |
| `modules-issue-automation` | `issues/` | `label-actions.yml` | No | Issue/PR automation |
| `modules-ai-issue-summary` | `issues/` | `ai-prompts.yml` | No | AI-powered summaries |
| `modules-security-scan` | `security/` | `gitleaks.toml` | No | Secret patterns |
| `modules-license-compliance` | `license/` | `allowed-licenses.yml` | No | License rules |
| `modules-docker-base-image-monitor` | `docker-base-image-monitor/` | `*.json` | No | Base image monitoring |
| `docker-maintenance-dependabot` | `docker-maintenance-dependabot/` | `dependabot.yml` | No (template) | Dependabot base image updates |
| `modules-auto-maintenance` | `maintenance/` | `auto-maintenance.schema.json` | No (schema) | Base images + dependency updates |

## 🔍 Configuration Examples

### PR Labeler Path Configuration
```yaml
# .github/config/pr-labeler/path-labels.yml
documentation:
  - changed-files:
    - any-glob-to-any-file:
      - 'docs/**'
      - '**/*.md'

frontend:
  - changed-files:
    - any-glob-to-any-file:
      - 'src/frontend/**'
```

### Semantic Release Configuration

**Standard-Konfiguration** (`.github/config/release/semantic-release.json`):

```json
{
  "branches": ["main"],
  "plugins": [
    "@semantic-release/commit-analyzer",
    "@semantic-release/release-notes-generator",
    ["@semantic-release/changelog", {
      "changelogFile": "CHANGELOG.MD"
    }],
    ["@semantic-release/git", {
      "assets": ["CHANGELOG.MD"],
      "message": "chore(release): ${nextRelease.version}\n\n${nextRelease.notes}"
    }],
    "@semantic-release/github"
  ]
}
```

**Mit @semantic-release/npm (package.json Version aktualisieren ohne npm publish)** (`.github/config/release/semantic-release.json`):

```json
{
  "branches": ["main"],
  "plugins": [
    "@semantic-release/commit-analyzer",
    "@semantic-release/release-notes-generator",
    ["@semantic-release/changelog", {
      "changelogFile": "CHANGELOG.MD"
    }],
    ["@semantic-release/npm", {
      "npmPublish": false
    }],
    ["@semantic-release/git", {
      "assets": ["CHANGELOG.MD", "package.json", "package-lock.json"],
      "message": "chore(release): ${nextRelease.version}\n\n${nextRelease.notes}"
    }],
    "@semantic-release/github"
  ]
}
```

**Workflow-Aufruf mit extra-plugins:**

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

### Documentation Auto-Update on Release
```yaml
# .github/workflows/documentation.yml
on:
  # Automatic trigger on new releases
  release:
    types: [published, created]
  
  # Manual trigger with version override
  workflow_dispatch:
    inputs:
      custom-version:
        description: 'Custom version for README'
        type: string

jobs:
  generate-documentation:
    uses: ./.github/actions/readme-generate
    with:
      # Auto-extract version from release
      custom-version: ${{ github.event.release.tag_name }}
      # Force update on releases
      force-update: ${{ github.event_name == 'release' }}
```

### Triage Rules Configuration
```yaml
# .github/config/pr-labeler/triage-rules.yml
priority_rules:
  critical:
    conditions:
      - has_any_labels: ['security', 'hotfix']
    actions:
      - add_labels: ['priority/critical']
```

### Issue Automation Configuration
```yaml
# .github/config/issues/label-actions.yml
support:
  action: close
  comment: |
    Thank you for reaching out! This is a support request.
    Please use our forums or discussions instead.
  close_reason: not_planned

bug-confirmed:
  action: comment
  comment: |
    Bug confirmed! We'll prioritize this for fixing.
  add_labels: ["confirmed", "priority-high"]
  remove_labels: ["needs-triage"]
```

## 🔒 Security Notes

- Never commit sensitive data or secrets
- Use repository secrets for API keys
- Review configurations for security implications
- Keep configurations version controlled

## 🎉 Release Integration Features

### Automatic Documentation Updates
The `documentation.yml` workflow automatically updates README when a new release is created:

- **Automatic Version Detection**: Extracts version from release tag
- **Force Update**: README is always updated on releases
- **Special Commit Messages**: `docs: update README.MD for release v1.2.3 [automated]`
- **Release Details in Summary**: Shows release name, version, and timestamp

### Configuration
No additional configuration needed! The workflow automatically:
1. Detects new releases (`release` event)
2. Extracts version from `github.event.release.tag_name`
3. Updates README with new version
4. Commits changes with release-specific message

## 🛠️ Maintenance

### Adding New Modules
1. Create new subdirectory under `.github/config/`
2. Use clear, descriptive names
3. Document in this README
4. Update workflow defaults

### Deprecating Configurations
1. Move to `deprecated/` subdirectory
2. Update workflows to new paths
3. Document migration path

## 📚 Related Documentation

- [Secrets Reference](../../docs/secrets-reference.md) - All required secrets and tokens
- [Workflow Modules](../workflows/MODULES-README.MD)
- [GitHub Actions](../actions/README.md)
- [Examples](../../github/workflows/examples/)

---

*Organized configuration structure for better maintainability and clarity.*