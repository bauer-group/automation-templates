# 🔐 Secrets Naming Convention

## Overview

This document defines the naming convention for GitHub Secrets used in our workflows. Clear, descriptive secret names help developers understand their purpose and scope immediately.

## Naming Pattern

```
<SCOPE>_<SERVICE>_<PURPOSE>_<FORMAT>
```

### Components:

- **SCOPE**: Technology or platform (e.g., `DOTNET`, `NODEJS`, `DOCKER`)
- **SERVICE**: External service or tool (e.g., `NUGET`, `NPM`, `GITHUB`)
- **PURPOSE**: What the secret does (e.g., `PUBLISH`, `SIGNING`, `ANALYSIS`)
- **FORMAT** (optional): Format indicator (e.g., `BASE64`, `TOKEN`, `KEY`)

## Secret Categories

### 🔷 .NET Secrets

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `DOTNET_SIGNING_CERTIFICATE_BASE64` | Base64 encoded PFX certificate for .NET desktop app code signing | Project | dotnet-desktop-build.yml |
| `DOTNET_SIGNING_CERTIFICATE_PASSWORD` | Password for .NET desktop app signing certificate | Project | dotnet-desktop-build.yml |
| `DOTNET_NUGET_RESTORE_CREDENTIALS` | PAT (`read:packages`) for **restoring** from a private feed | Global | dotnet-build.yml, dotnet-desktop-build.yml, dotnet-publish-binaries.yml, dotnet-publish-library.yml |
| `DOTNET_NUGET_PUBLISH_API_KEY` | NuGet API key for **publishing** packages | Global | dotnet-build.yml |
| `DOTNET_NUGET_API_KEY` | **Deprecated, unused.** Never authenticated anything — it only triggered a step that overwrote the repository `nuget.config`. Use `DOTNET_NUGET_RESTORE_CREDENTIALS`. | — | — |

### 📦 Node.js Secrets

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `NPM_REGISTRY_PUBLISH_TOKEN` | NPM token for publishing packages to npm registry | Global | nodejs-build.yml |
| `GITHUB_PACKAGES_TOKEN` | GitHub token for publishing to GitHub Packages | Global | nodejs-build.yml |

### 🐳 Docker Secrets

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `DOCKER_REGISTRY_USERNAME` | Username for Docker registry authentication | Global | All build workflows |
| `DOCKER_REGISTRY_PASSWORD` | Password for Docker registry authentication | Global | All build workflows |

### 📟 Firmware

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `FIRMWARE_SIGNING_KEY_PEM` | Private key (PEM) that signs release builds. Needed only with the input `signing-public-key`. One key per product line, best in a protected environment (`signing-environment`) | Project | esp32-build.yml, zephyr-build.yml |

### 🔧 Maintenance & Base Images

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `PAT_READWRITE_ORGANISATION` | PAT whose pushes start follow-up workflows; writes the base image digest variables (`<VAR>`, `<VAR>_PENDING`), dispatches the release and reads its result. Required by the base image monitor | Global | sync-upstream.yml, modules-docker-base-image-monitor.yml, modules-auto-maintenance.yml |
| `MAINTENANCE_TOKEN` | Preferred name of the auto-maintenance PAT; takes precedence over `PAT_READWRITE_ORGANISATION` | Project | modules-auto-maintenance.yml |
| `REGISTRY_READ_TOKEN` | **Optional.** GHCR login for registries outside this enterprise; without it the monitor reads manifests with `github.token` (`packages: read` in the caller) | Global | modules-docker-base-image-monitor.yml |
| `DEPENDABOT_GHCR_USER` / `DEPENDABOT_GHCR_TOKEN` | Registry credentials for Dependabot itself (Dependabot secret store, not Actions) for internal or private base images | Project | `.github/dependabot.yml` |
| `DEPENDABOT_REBASE_TOKEN` | **Optional.** Fine-grained PAT (*Pull requests: write*) of a user with push access - preferably a machine user, selected repositories only, short expiry. Posts `@dependabot rebase` when the base branch moved since a Dependabot PR's CI ran; Dependabot refuses the command from `GITHUB_TOKEN`. Stored as a **Dependabot** secret | Project / Organization | docker-maintenance-dependabot.yml |

`docker-maintenance-dependabot.yml` needs no required secret and `modules-backup-roundtrip-test.yml` none at all: they run on the job's `GITHUB_TOKEN` with the permissions the caller grants (`actions: write` for the release dispatch of `docker-maintenance-dependabot.yml`). See [Secrets Reference](../../docs/secrets-reference.md).

### 📊 Code Quality & Analysis

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `CODECOV_TOKEN` | Token for uploading coverage reports to Codecov | Project | All build workflows |
| `SONARQUBE_TOKEN` | Self-hosted SonarQube Server API token for code quality analysis | Organization | dotnet/nodejs/python/php-build, modules-code-quality |
| `SONARQUBE_HOST_URL` | Self-hosted SonarQube Server URL | Organization | dotnet/nodejs/python/php-build, modules-code-quality |

### 🔒 Security Scanning

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `GITLEAKS_LICENSE_KEY` | Gitleaks license; the templates read it as `GITLEAKS_LICENSE`, and only when Gitleaks is enabled (opt-in) | Global | modules-security-scan.yml |
| `FOSSA_LICENSE_API_KEY` | FOSSA API key for license compliance | Global | modules-license-compliance.yml |

### 🤖 AI & Automation

| Secret Name | Description | Scope | Used In |
|------------|-------------|-------|---------|
| `OPENAI_API_KEY` | **Optional.** Routes AI summaries through the OpenAI API instead of Copilot. The default path needs no secret - it uses `github.token` with `copilot-requests: write`. | Global | modules-ai-issue-summary.yml |
| `CLAUDE_CODE_OAUTH_TOKEN` | Claude Code OAuth token for AI code assistant | Global | claude-code.yml |
| `ANTHROPIC_API_KEY` | Anthropic API key (alternative to OAuth token) | Global | claude-code.yml |

## Scope Definitions

### Global Secrets (Organization/Repository level)
- Used across multiple projects
- Service credentials
- API keys for external services
- Example: `NPM_REGISTRY_PUBLISH_TOKEN`

### Project Secrets (Environment level)
- Specific to a single project or application
- Signing certificates
- Project-specific API keys
- Example: `DOTNET_SIGNING_CERTIFICATE_BASE64`

## Migration Guide

### Old Secret Names → New Names

```yaml
# ❌ Old (unclear)
SIGNING_CERTIFICATE: ${{ secrets.SIGNING_CERTIFICATE }}
CERTIFICATE_PASSWORD: ${{ secrets.CERTIFICATE_PASSWORD }}
NPM_TOKEN: ${{ secrets.NPM_TOKEN }}
DOCKER_USERNAME: ${{ secrets.DOCKER_USERNAME }}

# ✅ New (descriptive)
DOTNET_SIGNING_CERTIFICATE_BASE64: ${{ secrets.DOTNET_SIGNING_CERTIFICATE_BASE64 }}
DOTNET_SIGNING_CERTIFICATE_PASSWORD: ${{ secrets.DOTNET_SIGNING_CERTIFICATE_PASSWORD }}
NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}
DOCKER_REGISTRY_USERNAME: ${{ secrets.DOCKER_REGISTRY_USERNAME }}
```

## Best Practices

### 1. Be Specific
- ❌ `API_KEY` - Too generic
- ✅ `DOTNET_NUGET_PUBLISH_API_KEY` - Clear purpose

### 2. Include Technology Scope
- ❌ `SIGNING_CERTIFICATE` - Which technology?
- ✅ `DOTNET_SIGNING_CERTIFICATE_BASE64` - Clearly for .NET

### 3. Indicate Format When Relevant
- ❌ `CERTIFICATE` - What format?
- ✅ `CERTIFICATE_BASE64` - Base64 encoded

### 4. Separate Read/Write Permissions
- `DOTNET_NUGET_RESTORE_CREDENTIALS` - For package restoration (read)
- `DOTNET_NUGET_PUBLISH_API_KEY` - For publishing (write)

These are not interchangeable, and not merely as a matter of least privilege: a
NuGet.org **API key** is a publish credential, and GitHub Packages does not accept
one for restore at all. Restore authenticates with HTTP Basic, so it needs a PAT
carrying `read:packages`. Conflating the two is what produced issue #77.

### 5. Use Consistent Prefixes
- All Docker secrets start with `DOCKER_`
- All .NET secrets start with `DOTNET_`
- All Node.js/NPM secrets start with `NPM_` or `NODEJS_`

## Security Guidelines

1. **Never commit secrets** to the repository
2. **Use least privilege** - separate read and write tokens
3. **Rotate regularly** - especially after team changes
4. **Document expiration** - track when secrets need renewal
5. **Use environments** - separate secrets for dev/staging/prod

## Setting Up Secrets

### GitHub UI
1. Go to Settings → Secrets and variables → Actions
2. Click "New repository secret"
3. Use the naming convention
4. Add clear description in the UI

### GitHub CLI
```bash
# Repository secret
gh secret set DOTNET_NUGET_PUBLISH_API_KEY

# Organization secret
gh secret set DOCKER_REGISTRY_USERNAME --org your-org

# Environment secret
gh secret set DOTNET_SIGNING_CERTIFICATE_BASE64 --env production
```

## Workflow Usage Examples

### .NET Desktop Build
```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-desktop-build.yml@main
    with:
      # The package source key in the repository's nuget.config, spelled EXACTLY.
      # NuGet's lookup is case-sensitive on Linux and case-insensitive on Windows.
      nuget-source-name: 'GITHUB'
    secrets:
      DOTNET_SIGNING_CERTIFICATE_BASE64: ${{ secrets.DOTNET_SIGNING_CERTIFICATE_BASE64 }}
      DOTNET_SIGNING_CERTIFICATE_PASSWORD: ${{ secrets.DOTNET_SIGNING_CERTIFICATE_PASSWORD }}
      DOTNET_NUGET_RESTORE_CREDENTIALS: ${{ secrets.DOTNET_NUGET_RESTORE_CREDENTIALS }}
```

`secrets: inherit` does the same thing with less to keep in sync.

### Node.js Package Publish
```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    secrets:
      NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}
      GITHUB_PACKAGES_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

### Docker Build & Push
```yaml
jobs:
  docker:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-build.yml@main
    # dotnet-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    secrets:
      DOCKER_REGISTRY_USERNAME: ${{ secrets.DOCKER_REGISTRY_USERNAME }}
      DOCKER_REGISTRY_PASSWORD: ${{ secrets.DOCKER_REGISTRY_PASSWORD }}
```

## Troubleshooting

### Secret Not Found
- Check the exact name (case-sensitive)
- Verify scope (repository/organization/environment)
- Ensure proper permissions

### Authentication Failed
- Verify secret value is correct
- Check if token/key has expired
- Confirm correct permissions/scopes

### Wrong Secret Used
- Review the naming convention
- Check for typos in workflow files
- Verify you're using the right secret for the purpose

## Maintenance

### Regular Reviews
- Quarterly: Review all secrets for usage
- Annually: Rotate all long-lived secrets
- On-demand: Update after security incidents

### Documentation
- Keep this document updated with new secrets
- Document expiration dates
- Note any special configuration requirements

## Contact

For questions about secrets management:
- Security Team: security@your-org.com
- DevOps Team: devops@your-org.com
- Create an issue with the `secrets-management` label