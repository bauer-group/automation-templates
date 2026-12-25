# 📦 Node.js Build & Publish Workflow

## Overview

The **`Node.js Build & Publish`** workflow is a comprehensive, reusable GitHub Actions workflow for building, testing, and publishing Node.js applications and packages. It supports multiple package managers, various project types, and includes extensive configuration options for modern JavaScript/TypeScript development.

## Features

### Core Capabilities
- ✅ **Node.js 22 LTS**: Optimized for Node.js 22 with support for 20.x, 22.x, 24.x
- ✅ **Multiple Package Managers**: npm, yarn, pnpm, bun (auto-detection)
- ✅ **Project Types**: Libraries, React, Next.js, Express, Monorepos
- ✅ **Matrix Builds**: Parallel builds across OS and Node.js versions
- ✅ **Publishing**: NPM, GitHub Packages, Docker registries
- ✅ **Testing**: Unit, integration, E2E, coverage reporting
- ✅ **Code Quality**: Linting, formatting, type checking, security audits

### Advanced Features
- 🚀 **Monorepo Support**: Lerna, Nx, Rush, Turborepo, pnpm workspaces
- 📊 **Bundle Analysis**: Size limits, performance budgets
- 🔒 **Security Scanning**: Dependency audits, vulnerability checks
- 🐳 **Docker Support**: Multi-stage builds, registry publishing
- 📈 **Coverage Reports**: Multiple formats, threshold enforcement
- ⚡ **Caching**: Dependencies, build outputs, custom paths

## Quick Start

### Basic Usage

```yaml
name: Build Node.js Project

on:
  push:
    branches: [ main ]
  pull_request:
    branches: [ main ]

jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      node-version: '22.x'
      package-manager: 'npm'
      run-tests: true
      run-lint: true
      upload-artifacts: true
```

### Required Caller Permissions

This workflow calls `modules-code-quality.yml`, which declares `pull-requests: write`. A called workflow can only **restrict** the caller's permissions, never extend them, so the scope has to come from your calling job:

```yaml
jobs:
  build:
    permissions:
      contents: read
      pull-requests: write    # required by modules-code-quality.yml
      # packages: write / id-token: write — add when publishing
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    with:
      node-version: '22.x'
    secrets: inherit
```

This applies **even with `enable-sonar` left at its default `false`**. GitHub validates the permissions of every called workflow when the run is created, before any job `if:` is evaluated — the opt-in gate does not spare you the scope.

Without it the run never starts. There is no job and no log, only `startup_failure`:

```text
The workflow is requesting 'pull-requests: write', but is only allowed 'pull-requests: none'.
```

Declare the scope explicitly instead of relying on the default. A **partial** `permissions:` block sets every scope it does not name to `none`, and the `Read repository contents and package permissions` repository default is already `pull-requests: none`. Only the `Read and write permissions` default covers it implicitly.

See [GHCR internal visibility](../ghcr-internal-visibility.md) for the full ceiling rule and the same trap applied to `packages: read`.

### Advanced Configuration

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      # Node.js Configuration
      node-version: '22.x'
      package-manager: 'pnpm'
      
      # Build Settings
      build-command: 'npm run build'
      build-env: 'production'
      
      # Testing
      run-tests: true
      test-coverage: true
      coverage-threshold: 80
      
      # Code Quality
      run-lint: true
      run-typecheck: true
      run-format-check: true
      
      # Security
      run-audit: true
      audit-level: 'moderate'
      
      # Bundle Analysis
      analyze-bundle: true
      max-bundle-size: 500
      
      # Publishing
      publish-package: true
      publish-registry: 'npm'
      
      # Docker
      build-docker: true
      
    secrets:
      NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}
      DOCKER_REGISTRY_USERNAME: ${{ secrets.DOCKER_REGISTRY_USERNAME }}
      DOCKER_REGISTRY_PASSWORD: ${{ secrets.DOCKER_REGISTRY_PASSWORD }}
```

## Configuration Options

### Node.js Configuration

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `node-version` | Node.js version(s) | `20.x` | `18.x`, `20.x`, `22.x` |
| `node-version-file` | Path to .nvmrc/.node-version | `''` | File path |

### Package Manager

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `package-manager` | Package manager | Auto-detect | `npm`, `yarn`, `pnpm`, `bun` |
| `package-manager-version` | PM version | Latest | Version string |
| `frozen-lockfile` | Use frozen lockfile | `true` | `true`, `false` |

### Build Configuration

| Input | Description | Default |
|-------|-------------|---------|
| `working-directory` | Working directory | `.` |
| `build-command` | Build command | `''` |
| `build-env` | Build environment | `production` |
| `install-command` | Custom install command | Auto-detect |

### Testing

| Input | Description | Default |
|-------|-------------|---------|
| `run-tests` | Run tests | `true` |
| `test-command` | Test command | Auto-detect |
| `test-coverage` | Collect coverage | `false` |
| `coverage-command` | Coverage command | Auto-detect |
| `coverage-threshold` | Min coverage % | `0` |

### Code Quality

| Input | Description | Default |
|-------|-------------|---------|
| `run-lint` | Run linting | `false` |
| `lint-command` | Lint command | Auto-detect |
| `run-format-check` | Check formatting | `false` |
| `format-command` | Format command | Auto-detect |
| `run-typecheck` | TypeScript check | `false` |
| `typecheck-command` | Type check command | Auto-detect |

### Security

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `run-audit` | Security audit | `true` | `true`, `false` |
| `audit-level` | Audit level | `moderate` | `low`, `moderate`, `high`, `critical` |
| `audit-production-only` | Audit production dependencies only (npm `--omit=dev`, pnpm `--prod`) | `false` | `true`, `false` |
| `audit-dependabot-report-only` | On pull requests opened by Dependabot, report findings below critical instead of failing the job; critical findings still fail it - see [Dependabot pull requests](#dependabot-pull-requests-report-only-audit) | `true` | `true`, `false` |

#### Dependabot pull requests: report-only audit

The audit checks the whole lockfile, not the change. A Dependabot pull request that bumps one package therefore failed on every **other** open advisory, and because the audit runs before build and tests, it never got further. Every such PR stayed red - including the ones that fix an advisory - and the [auto-merge module](docker-maintenance.md) never saw a passed CI.

On a pull request **opened by Dependabot** the audit is now report-only for findings **below critical**. Critical findings keep blocking there - npm reports malware as critical:

| Event | Findings at or above `audit-level`, none critical | Critical findings, or a failed audit whose critical count cannot be determined |
|-------|---------------------------------------------------|-------------------------------------------------------------------------------|
| Pull request opened by Dependabot (`pull_request`, `pull_request_target`) | ⚠️ Warning annotation, audit output in the step summary, `⚠️ Report-only` in the job summary - the job goes on, build and tests decide | ❌ Job fails, an error annotation says why |
| Any other `pull_request` | ❌ Job fails (unchanged) | ❌ Job fails (unchanged) |
| `push` (default branch and others), release / tag | ❌ Job fails (unchanged) | ❌ Job fails (unchanged) |
| `merge_group` (merge queue) | ❌ Job fails (unchanged) | ❌ Job fails (unchanged) |
| `workflow_dispatch`, `workflow_run`, `schedule` | ❌ Job fails (unchanged) | ❌ Job fails (unchanged) |

- **Detection:** `github.event.pull_request.user.login == 'dependabot[bot]'` - the author of the pull request. Not `github.actor`: that is whoever caused the run (a maintainer pushing to the branch, merging `main` into it, reopening it), while the author stays `dependabot[bot]`. Commits a person adds to a Dependabot PR are therefore audited report-only too; the auto-merge module never merges such a PR. `merge_group`, `push` and the other events carry no pull request, so the audit blocks there.
- **How "none critical" is decided:** only when it is known. npm, pnpm and bun exit non-zero only for findings at or above the level they are given, so the same audit runs a second time at level `critical` and must pass. yarn classic exits with a bit mask of every severity it found (16 = critical) whatever `--level` says, so its exit code decides. An audit that failed without countable findings - registry unreachable, no lockfile, Yarn Berry (it has no `yarn audit`) - cannot tell and fails the job.
- **Nothing is hidden:** the step still runs, still prints the full audit output to the log, and an audit that could not run is reported as `audit exited with N - see step log`, never as "no issues".
- **Still blocking after the merge:** the push to the default branch audits again and fails while an advisory at or above `audit-level` is open. A repository that runs this workflow **only** on `pull_request` gets its next blocking audit on the next pull request not opened by Dependabot.
- **New vulnerable dependencies:** a version bump that pulls in a new vulnerable package below critical is no longer stopped by the audit on its PR. That is the job of [dependency review](modules-dependency-review.md), which checks only what the PR changes.
- **Rollout:** a Dependabot PR that is already red stays red on a plain re-run - a re-run uses the reusable-workflow version of its first run. Comment `@dependabot recreate`, or rebase it, to get a run with the current version.
- **Opt out** (blocking on Dependabot PRs at `audit-level`, as before):

```yaml
with:
  audit-dependabot-report-only: false
```

### Bundle Analysis

| Input | Description | Default |
|-------|-------------|---------|
| `analyze-bundle` | Analyze bundle | `false` |
| `bundle-command` | Analysis command | Auto-detect |
| `max-bundle-size` | Max size (KB) | `0` |

### Publishing

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `publish-package` | Publish package | `false` | `true`, `false` |
| `publish-registry` | Registry | `npm` | `npm`, `github`, `custom` |
| `registry-url` | Custom registry URL | `''` | URL |
| `publish-tag` | NPM dist-tag | `latest` | `latest`, `beta`, `next` |
| `publish-access` | Access level | `public` | `public`, `restricted` |
| `publish-provenance` | OIDC Trusted Publishing (kein NPM Token nötig) | `true` | `true`, `false` |
| `dry-run` | Dry run | `false` | `true`, `false` |

### Version Management

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `version-strategy` | Version strategy | `manual` | `manual`, `auto`, `semantic` |
| `version` | Explicit version | `''` | Version string |
| `prerelease` | Prerelease | `false` | `true`, `false` |
| `prerelease-identifier` | Prerelease ID | `beta` | `alpha`, `beta`, `rc` |

### Monorepo Support

| Input | Description | Default |
|-------|-------------|---------|
| `is-monorepo` | Is monorepo | `false` |
| `packages-path` | Packages path | `packages/*` |
| `affected-only` | Build affected only | `false` |

### Docker

| Input | Description | Default |
|-------|-------------|---------|
| `build-docker` | Build Docker image | `false` |
| `dockerfile-path` | Dockerfile path | `./Dockerfile` |
| `docker-image-name` | Image name | `''` |
| `docker-registry` | Registry URL | `''` |

### Artifacts

| Input | Description | Default |
|-------|-------------|---------|
| `upload-artifacts` | Upload artifacts | `true` |
| `artifact-name` | Artifact name | `nodejs-build` |
| `artifact-path` | Paths to include | Auto-detect |
| `artifact-retention-days` | Retention days | `30` |

### Platform

| Input | Description | Default | Options |
|-------|-------------|---------|---------|
| `runs-on` | Runner to use | `ubuntu-latest` | String or JSON array (see below) |
| `timeout-minutes` | Timeout | `30` | Minutes |

#### Self-Hosted Runner Support

The `runs-on` input supports both GitHub-hosted and self-hosted runners. Pass it
under `with:` of the job that calls the workflow:

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      # GitHub-hosted (string)
      runs-on: 'ubuntu-latest'

      # Self-hosted (JSON array) - use one of these instead
      # runs-on: '["self-hosted", "linux"]'
      # runs-on: '["self-hosted", "linux", "docker"]'
```

See [Self-Hosted Runner Documentation](../self-hosted-runners.md) for details.

### Matrix Builds

| Input | Description | Default |
|-------|-------------|---------|
| `enable-matrix` | Enable matrix | `false` |
| `matrix-os` | OS matrix (JSON) | `["ubuntu-latest"]` |
| `matrix-node` | Node matrix (JSON) | `["20.x"]` |

## Secrets

| Secret | Description | Required |
|--------|-------------|----------|
| `NPM_REGISTRY_PUBLISH_TOKEN` | npm auth token (not needed with `publish-provenance: true`, the default) | For npm publishing |
| `GITHUB_PACKAGES_TOKEN` | Token for GitHub Packages (falls back to `GITHUB_TOKEN`) | For GitHub Packages |
| `DOCKER_REGISTRY_USERNAME` | Docker registry username | For Docker push |
| `DOCKER_REGISTRY_PASSWORD` | Docker registry password | For Docker push |
| `CODECOV_TOKEN` | Codecov token | For coverage upload |
| `SONARQUBE_TOKEN` | Self-hosted SonarQube Server token | When `enable-sonar: true` |
| `SONARQUBE_HOST_URL` | Self-hosted SonarQube Server URL | When `enable-sonar: true` |

## Outputs

| Output | Description | Example |
|--------|-------------|---------|
| `version` | Package version | `1.2.3` |
| `published` | Was published | `true` |
| `artifact-path` | Artifact path | `/tmp/artifacts` |
| `docker-image` | Docker image tag | `myapp:1.2.3` |

## Package Manager Support

### NPM
```yaml
package-manager: 'npm'
install-command: 'npm ci'
build-command: 'npm run build'
test-command: 'npm test'
```

### Yarn
```yaml
package-manager: 'yarn'
install-command: 'yarn install --frozen-lockfile'
build-command: 'yarn build'
test-command: 'yarn test'
```

### PNPM
```yaml
package-manager: 'pnpm'
package-manager-version: '8'
install-command: 'pnpm install --frozen-lockfile'
build-command: 'pnpm build'
test-command: 'pnpm test'
```

### Bun
```yaml
package-manager: 'bun'
install-command: 'bun install'
build-command: 'bun run build'
test-command: 'bun test'
```

## Project Type Examples

### NPM Package

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      node-version: '22.x'
      build-command: 'npm run build'
      run-tests: true
      test-coverage: true
      publish-package: true
      publish-registry: 'npm'
    secrets:
      NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}
```

### React Application

```yaml
jobs:
  build-react:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      node-version: '22.x'
      build-command: 'npm run build'
      build-env: 'production'
      test-command: 'npm test -- --coverage --watchAll=false'
      analyze-bundle: true
      max-bundle-size: 500
```

### Next.js Application

```yaml
jobs:
  build-nextjs:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      node-version: '22.x'
      build-command: 'npm run build'
      run-typecheck: true
      build-docker: true
      dockerfile-path: './Dockerfile'
```

### Monorepo (Turborepo)

```yaml
jobs:
  build-monorepo:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      package-manager: 'pnpm'
      is-monorepo: true
      packages-path: 'packages/*'
      build-command: 'pnpm turbo build'
      test-command: 'pnpm turbo test'
      affected-only: true
```

## Matrix Build Example

```yaml
jobs:
  matrix-build:
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest, macos-latest]
        node: ['20.x', '22.x', '24.x']
        pm: [npm, yarn, pnpm]
    
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      node-version: ${{ matrix.node }}
      package-manager: ${{ matrix.pm }}
      runs-on: ${{ matrix.os }}
```

## Configuration Files

### Default Configuration
Location: `.github/config/nodejs-build/default.yml`

```yaml
node:
  version: '22.x'
package_manager:
  type: 'npm'
  frozen_lockfile: true
build:
  command: 'npm run build'
  environment: 'production'
testing:
  enabled: true
  coverage:
    enabled: false
    threshold: 80
```

### Project-Specific Configurations

- **NPM Package**: `.github/config/nodejs-build/npm-package.yml`
- **React App**: `.github/config/nodejs-build/react-app.yml`
- **Next.js App**: `.github/config/nodejs-build/nextjs-app.yml`
- **Monorepo**: `.github/config/nodejs-build/monorepo.yml`

### Example Workflows

All example workflows are located in `github/workflows/examples/nodejs-build/`:
- `simple-npm-package.yml` - Simple NPM package build
- `npm-publish-release.yml` - NPM package publishing on release
- `matrix-multi-version.yml` - Multi-version matrix builds
- `react-app-deploy.yml` - React application deployment
- `nextjs-docker-deploy.yml` - Next.js with Docker deployment
- `monorepo-turborepo.yml` - Monorepo with Turborepo

## Publishing Workflow

### NPM Publishing

```yaml
on:
  release:
    types: [published]

jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    # nodejs-build.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: read
      pull-requests: write
    with:
      publish-package: true
      publish-registry: 'npm'
      version: ${{ github.ref_name }}
    secrets:
      NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}
```

### NPM OIDC Trusted Publishing

Ab Dezember 2025 sind npm Classic Tokens abgeschafft. Granular Tokens sind auf 90 Tage limitiert.
**OIDC Trusted Publishing** eliminiert die Notwendigkeit von npm Tokens vollständig.

**Voraussetzungen:**

1. npm-Account ist Mitglied der Organisation `@bauer-group`
2. Paket existiert bereits auf npmjs.org (erster Publish muss manuell oder per Token erfolgen)
3. GitHub Repository ist öffentlich ODER hat GitHub Actions Pro/Enterprise

**Einrichtung auf npmjs.com:**

1. Auf [npmjs.com](https://www.npmjs.com) einloggen
2. Zum Paket navigieren → **Settings** → **Publishing access**
3. Unter **"Trusted publishing"** auf **"Add trusted publisher"** klicken
4. Repository-Informationen eintragen:
   - **Repository owner:** `bauer-group`
   - **Repository name:** `<euer-repo-name>` (z.B. `n8n-nodes-http-throttled-request`)
   - **Workflow filename:** `nodejs-release.yml` (der exakte Name des Release-Workflows, der `nodejs-build.yml` als Reusable Workflow aufruft)
   - **Environment:** leer lassen (oder ein GitHub Environment angeben, falls verwendet)
5. **Speichern**

**Einrichtung im Caller-Workflow:**

```yaml
permissions:
  contents: write
  id-token: write    # Erforderlich für npm OIDC
  packages: write
  pull-requests: write    # Erforderlich für modules-code-quality.yml, auch ohne Sonar

jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/nodejs-build.yml@main
    with:
      publish-package: true
      publish-registry: 'npm'
      publish-provenance: true   # Default, kann weggelassen werden
      publish-access: 'public'
    secrets: inherit
```

> **Wichtig:** Der aufrufende Workflow muss `id-token: write` in seinen Permissions haben, damit GitHub ein OIDC-Token für npm generieren kann.

**Erster Publish (Bootstrap):**

Beim allerersten Publish eines neuen Pakets muss dieses zuerst auf npm existieren, bevor Trusted Publishing konfiguriert werden kann.

*Option A — Manuell:*

```bash
npm login
npm publish --access public
```

*Option B — Einmaliger Granular Token (90 Tage):*

1. Granular Token auf npmjs.com erstellen (Write, Bypass 2FA aktivieren)
2. Als `NPM_REGISTRY_PUBLISH_TOKEN` Secret hinterlegen
3. `publish-provenance: false` setzen
4. Nach erstem Release: Trusted Publishing einrichten, Token löschen, `publish-provenance: true` setzen

**Fallback: Token-basierte Authentifizierung:**

```yaml
with:
  publish-provenance: false
secrets:
  NPM_REGISTRY_PUBLISH_TOKEN: ${{ secrets.NPM_REGISTRY_PUBLISH_TOKEN }}
```

> **Hinweis:** Granular Tokens mit Write-Berechtigung sind auf **max. 90 Tage** limitiert und müssen regelmäßig rotiert werden.
> `--provenance` wird nur von **npm** und **pnpm** unterstützt. Bei yarn und bun wird das Flag ignoriert.

### GitHub Packages

```yaml
with:
  publish-registry: 'github'
  registry-url: 'https://npm.pkg.github.com'
secrets:
  GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

## Docker Support

### Dockerfile Example

```dockerfile
# Build stage
FROM node:22-alpine AS builder
WORKDIR /app
COPY package*.json ./
RUN npm ci --only=production
COPY . .
RUN npm run build

# Production stage
FROM node:22-alpine
WORKDIR /app
COPY --from=builder /app/dist ./dist
COPY --from=builder /app/node_modules ./node_modules
CMD ["node", "dist/index.js"]
```

### Container Publishing

```yaml
with:
  build-docker: true
  docker-registry: 'ghcr.io'
  docker-image-name: '${{ github.repository }}'
secrets:
  DOCKER_REGISTRY_USERNAME: ${{ github.actor }}
  DOCKER_REGISTRY_PASSWORD: ${{ secrets.GITHUB_TOKEN }}
```

## Best Practices

### 1. Version Management
```yaml
version: ${{ startsWith(github.ref, 'refs/tags/v') && github.ref_name || format('0.0.0-dev.{0}', github.run_number) }}
```

### 2. Conditional Publishing
```yaml
publish-package: ${{ startsWith(github.ref, 'refs/tags/v') }}
```

### 3. Environment-Specific Builds
```yaml
build-env: ${{ github.ref == 'refs/heads/main' && 'production' || 'development' }}
```

### 4. Coverage Enforcement
```yaml
coverage-threshold: ${{ github.event_name == 'pull_request' && 80 || 0 }}
```

### 5. Security Auditing
```yaml
audit-level: ${{ github.ref == 'refs/heads/main' && 'moderate' || 'high' }}
```

## Troubleshooting

### Common Issues

1. **Package manager not detected**
   - Explicitly set `package-manager`
   - Ensure lockfile exists

2. **Build fails**
   - Check Node.js version compatibility
   - Verify build command
   - Review environment variables

3. **Tests not running**
   - Verify test command
   - Check test file patterns
   - Review test configuration

4. **Publishing fails**
   - Verify registry credentials
   - Check package.json configuration
   - Review publish access settings

### Debug Mode

Enable verbose output:
```yaml
with:
  build-command: 'npm run build --verbose'
  test-command: 'npm test -- --verbose'
```

## Performance Optimization

1. **Cache dependencies**: Enabled by default
2. **Cache build outputs**: Set `cache-build: true`
3. **Use frozen lockfile**: Set `frozen-lockfile: true`
4. **Matrix builds**: Parallelize across versions
5. **Monorepo optimization**: Use `affected-only: true`

## Security Considerations

1. **Audit dependencies**: Always enabled by default
2. **Use secrets**: Never hardcode credentials
3. **Pin versions**: Use exact versions in production
4. **Check licenses**: Enable license checking
5. **Scan images**: Use container scanning tools

## Migration Guide

### From Jenkins

1. Convert Jenkinsfile to workflow YAML
2. Map npm scripts to workflow inputs
3. Configure credentials as secrets
4. Set up webhooks

### From CircleCI

1. Convert config.yml to GitHub Actions
2. Map orbs to actions
3. Update environment variables
4. Configure contexts as environments

## Support

- 📚 [Documentation](https://github.com/bauer-group/automation-templates)
- 🐛 [Issues](https://github.com/bauer-group/automation-templates/issues)
- 💬 [Discussions](https://github.com/bauer-group/automation-templates/discussions)
- 📧 [Contact](mailto:devops@your-org.com)

## License

This workflow is part of the Automation Templates repository and follows the same license terms.