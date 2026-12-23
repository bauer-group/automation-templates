# .NET Library Publishing Workflow

This document describes the .NET library publishing system provided by the automation-templates repository. The system provides comprehensive support for building, testing, signing, and publishing .NET libraries to NuGet.org and GitHub Packages.

## Overview

The .NET library publishing system provides:

- **Reusable Workflows**: Pre-configured workflows for library publishing
- **Composite Actions**: Modular .NET build and pack components
- **Multi-Target Support**: Build for multiple .NET versions (net8.0, net9.0, net10.0)
- **Assembly Signing**: Strong name key (SNK) signing support
- **NuGet Publishing**: Publish to NuGet.org with Trusted Publishing (OIDC) or API key
- **GitHub Packages**: Publish to GitHub Packages with automatic authentication
- **Semantic Versioning**: Integration with semantic-release for automatic versioning
- **Graceful Test Handling**: Tests are optional - skip if none exist, don't fail

## Quick Start

### Basic Usage (Build Only)

```yaml
name: .NET Build
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

# What the called workflows request; a called workflow can never hold more than its caller grants
permissions:
  contents: write
  packages: write
  id-token: write
  security-events: write

jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    with:
      project-path: 'src/MyLibrary/MyLibrary.csproj'
      run-tests: true
    secrets: inherit
```

### Publish to NuGet.org

```yaml
name: .NET Publish
on:
  push:
    tags: ['v*.*.*']

permissions:
  contents: write
  packages: write
  security-events: write

jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    with:
      project-path: 'src/MyLibrary/MyLibrary.csproj'
      push-to-nuget: false   # nuget.org push happens in the job below
      push-to-github: true
    secrets: inherit

  publish-nuget-org:
    needs: publish
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      id-token: write   # OIDC token for the nuget.org exchange
      contents: read
    steps:
      - uses: bauer-group/automation-templates/.github/actions/nuget-trusted-publish@main
        with:
          artifact-name: ${{ needs.publish.outputs.artifact-name }}
          nuget-user: ${{ secrets.NUGET_USER }}
```

See [NuGet Authentication Methods](#nuget-authentication-methods) for the nuget.org policy.

### With Semantic Release Integration

```yaml
name: Release & Publish

on:
  push:
    branches: [main]
  workflow_dispatch:
    inputs:
      force-release:
        description: 'Force create release'
        type: boolean
        default: false

permissions:
  contents: write
  packages: write
  id-token: write
  pull-requests: write
  issues: write
  security-events: write

jobs:
  # Validation
  validate:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-build.yml@main
    with:
      project-path: 'src/MyLibrary.sln'
      run-tests: true

  # Semantic Release
  release:
    needs: validate
    if: github.event_name == 'push' || github.event_name == 'workflow_dispatch'
    uses: bauer-group/automation-templates/.github/workflows/modules-semantic-release.yml@main
    with:
      target-branch: 'main'
      force-release: ${{ inputs.force-release || false }}
    secrets: inherit

  # NuGet Publish
  publish:
    needs: release
    if: needs.release.outputs.release-created == 'true'
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    with:
      project-path: 'src/MyLibrary/MyLibrary.csproj'
      release-version: ${{ needs.release.outputs.version }}
      sign-assembly: true
      push-to-nuget: true
      push-to-github: true
    secrets: inherit
```

## Publishing Configuration

### Publishing Options

| Option | Description | When to Use |
|--------|-------------|-------------|
| Build Only | `push-to-nuget: false`, `push-to-github: false` | PR validation, local testing |
| GitHub Packages Only | `push-to-github: true` | Internal libraries, pre-release testing |
| NuGet.org Only | `push-to-nuget: true` | Public open-source libraries |
| Both | `push-to-nuget: true`, `push-to-github: true` | Enterprise libraries with public distribution |

### NuGet Authentication Methods

The workflow supports two authentication methods for NuGet.org:

#### 1. Trusted Publishing (OIDC) - Recommended

Trusted Publishing exchanges the job's GitHub OIDC token for an API key that is valid
for one hour - no long-lived `NUGET_API_KEY` to store or rotate.

**It cannot run inside this reusable workflow.** nuget.org matches a policy against the
token claims `repository` and `job_workflow_ref`, and `job_workflow_ref` must start with
`<owner>/<repo>/.github/workflows/` of the package repository (NuGetGallery,
`GitHubTokenPolicyValidator`). A job of this workflow carries
`bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml`, so every
exchange from here is refused. The push therefore runs in a job of your own release
workflow, through the composite action
[`.github/actions/nuget-trusted-publish`](../../.github/actions/nuget-trusted-publish/action.yml),
which keeps `job_workflow_ref` on your workflow file:

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyLibrary.csproj'
      push-to-nuget: false          # this workflow only builds, signs and packs
      push-to-github: true
    secrets: inherit

  publish-nuget-org:
    needs: publish
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      id-token: write               # required for the OIDC token
      contents: read
    steps:
      - uses: bauer-group/automation-templates/.github/actions/nuget-trusted-publish@main
        with:
          artifact-name: ${{ needs.publish.outputs.artifact-name }}
          nuget-user: ${{ secrets.NUGET_USER }}
```

**Setup on nuget.org** (once per repository):

1. Sign in as a user who administers the owning organization, open your user menu and
   choose **Trusted Publishing**.
2. Add a policy for GitHub Actions, owned by the organization that owns the packages:
   - **Repository Owner:** `bauer-group`
   - **Repository:** the library repository, e.g. `LIB-Shared-NET`
   - **Workflow File:** the file name of the release workflow that contains the
     `publish-nuget-org` job, e.g. `dotnet-release.yml` - file name only, and **not**
     `dotnet-publish-library.yml`
   - **Environment:** leave empty unless the job uses `environment:`
   - **Scopes:** *Push new packages and package versions*, with a glob that covers every
     package ID the repository ships (e.g. `BAUERGROUP.Shared.*`). *Push only new
     versions* fails with 403 the first time a new project is added, and a too narrow
     glob fails for the packages outside it.
3. Store the nuget.org **profile name of the user who created the policy** as the
   organization secret `NUGET_USER`, visible to the library repositories (visibility
   *All repositories* or *Selected repositories* - *Private repositories* does not reach
   a public library). nuget.org refuses an organization name here, and the profile name
   is not the e-mail address.

A policy can start out *temporarily active* for 7 days (usually for private
repositories) until the first successful publish locks it to the repository and owner
IDs; check its status on the Trusted Publishing page.

#### 2. API Key (Fallback)

For repositories without a Trusted Publishing policy. Since 2026-08-17 nuget.org issues
API keys for at most 30 days, and keys created with a longer lifetime stopped working on
2026-11-01 - a `NUGET_API_KEY` secret has to be rotated at least monthly. A push with an
expired key fails with `403 The specified API key has expired`:

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyLibrary.csproj'
      push-to-nuget: true
      nuget-auth-method: 'api-key'
    secrets:
      NUGET_API_KEY: ${{ secrets.NUGET_API_KEY }}
```

## Components

### 1. Reusable Workflow

**File**: `.github/workflows/dotnet-publish-library.yml`

The main workflow orchestrates the entire publishing process:

- **Build Job**: .NET SDK setup, restore, build, and test
- **Pack Job**: NuGet package creation with versioning
- **Publish NuGet Job**: Push to NuGet.org (conditional)
- **Publish GitHub Job**: Push to GitHub Packages (conditional)
- **Version Commit Job**: Commit version updates (conditional)
- **Summary Job**: Pipeline summary generation

### 2. Composite Action

**File**: `.github/actions/dotnet-nuget/action.yml`

The .NET NuGet action provides:

- Multi-SDK version support
- NuGet package caching
- Automatic test discovery
- Code coverage collection
- Assembly signing with SNK
- Symbol package generation
- Deterministic builds

## Input Parameters

### Build Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `project-path` | Path to .csproj or .sln file | **Required** |
| `working-directory` | Working directory for commands | `.` |
| `configuration` | Build configuration | `'Release'` |
| `dotnet-version` | .NET SDK version(s) | `'10.0.x'` |

### Testing

| Parameter | Description | Default |
|-----------|-------------|---------|
| `run-tests` | Run tests if projects exist | `true` |
| `test-project-path` | Path to test project (auto-detected) | `''` |
| `test-filter` | Test filter expression | `''` |
| `collect-coverage` | Enable code coverage | `true` |
| `coverage-threshold` | Minimum coverage % (0 to disable) | `0` |

### Versioning

| Parameter | Description | Default |
|-----------|-------------|---------|
| `package-version` | Explicit version (overrides all) | `''` |
| `release-version` | Version from release workflow | `''` |
| `version-suffix` | Pre-release suffix (e.g., preview) | `''` |
| `update-project-version` | Update version in project files | `false` |

### Assembly Signing

| Parameter | Description | Default |
|-----------|-------------|---------|
| `sign-assembly` | Enable SNK signing | `false` |
| `delay-sign` | Use delay signing | `false` |

### Packaging

| Parameter | Description | Default |
|-----------|-------------|---------|
| `create-package` | Create NuGet package | `true` |
| `include-symbols` | Include .snupkg | `true` |
| `include-source` | Include source in symbols | `true` |
| `deterministic-build` | Enable deterministic builds | `true` |

### Publishing

| Parameter | Description | Default |
|-----------|-------------|---------|
| `push-to-nuget` | Publish to NuGet.org | `false` |
| `push-to-github` | Publish to GitHub Packages | `false` |
| `skip-duplicate` | Skip if version exists | `true` |
| `nuget-auth-method` | `'trusted-publishing'` or `'api-key'` | `'trusted-publishing'` |

### Runner Configuration

| Parameter | Description | Default |
|-----------|-------------|---------|
| `runs-on` | Runner for Linux/cross-platform builds | `'ubuntu-latest'` |
| `runs-on-windows` | Runner for Windows-specific builds | `'windows-latest'` |
| `enable-platform-matrix` | Enable parallel Linux + Windows builds | `false` |
| `timeout-minutes` | Job timeout | `30` |
| `cache-enabled` | Enable NuGet caching | `true` |

### Pre-Build Artifact (Optional)

For projects that use build-time codegen (Kiota / OpenAPI / T4 / source generators with external inputs), an upstream job can produce the generated sources once and feed this workflow via a shared artifact. The workflow downloads the artifact between `checkout` and `dotnet restore` — critical because MSBuild evaluates `<Compile Include="**/*.cs">` once at project load.

| Parameter | Description | Default |
|-----------|-------------|---------|
| `download-artifact-name` | Name of an artifact from an upstream job to download before restore/build/pack. Empty to skip. | `''` |
| `download-artifact-path` | Filesystem path the artifact is extracted into (relative to working-directory). Required if `download-artifact-name` is set. | `''` |

### MSBuild Escape Hatch

| Parameter | Description | Default |
|-----------|-------------|---------|
| `extra-msbuild-properties` | Additional MSBuild properties appended to `dotnet restore/build/pack` (e.g., `-p:KiotaSkip=true -p:PackAsTool=false`). Use when the project needs flags the standard inputs do not expose. | `''` |

### Package Validation Baselines

`EnablePackageValidation` together with `PackageValidationBaselineVersion` is the .NET
SDK's API-compatibility gate: `dotnet pack` fails with `CP0002` when a public member
disappeared since the baseline release. Enable it through `extra-msbuild-properties` -
**not** through `Directory.Build.props`:

```yaml
with:
  extra-msbuild-properties: '-p:PackageValidationBaselineVersion=3.0.0'
```

`Directory.Build.props` applies the property to *every* restore of the repository,
including jobs that only consume the projects and never pack them. The SDK acquires the
baseline through a `PackageDownload` item (`Microsoft.NET.ApiCompat.targets`):

```xml
<ItemGroup Condition="'$(EnablePackageValidation)' == 'true' and
                      '$(IsPackable)' == 'true' and
                      '$(PackageValidationBaselineVersion)' != ''">
  <PackageDownload Include="..." Version="[$(PackageValidationBaselineVersion)]" />
</ItemGroup>
```

so each of those restores tries to download the baseline package. When the baseline lives
on an authenticated feed, every job without that credential fails with `NU1301` /
`401 Unauthorized`, once per referenced project - a consumer application's
`dotnet publish`, an organisation-level dependency-submission workflow. Some of them are
not the repository's to fix.

`extra-msbuild-properties` scopes the property to this workflow's job, which configures
the private feed before it restores - see [Private NuGet Feeds](#private-nuget-feeds).

Keep `EnablePackageValidation` itself in `Directory.Build.props` if the compatible-runtime
and compatible-framework validators should also run locally: without a baseline version no
`PackageDownload` item is generated, so no feed is contacted.

> **Do not try to route this property to `dotnet pack` alone.** `PackageDownload` is a
> restore-only feature and the pack step runs `--no-build`, which implicitly sets
> `--no-restore`. The baseline package would never be downloaded and
> `PackageValidationBaselinePath` would resolve to a file that does not exist in the
> global packages folder.

## Secrets

| Secret | Required When | Description |
|--------|---------------|-------------|
| `NUGET_API_KEY` | `nuget-auth-method: 'api-key'` | NuGet.org API key |
| `DOTNET_SIGNKEY_BASE64` | `sign-assembly: true` | Base64-encoded .snk file |
| `CODECOV_TOKEN` | Coverage upload | Codecov token (optional) |
| `DOTNET_NUGET_RESTORE_CREDENTIALS` | `nuget-source-name` is set | PAT (`read:packages`) for restoring from a private feed. Distinct from `NUGET_API_KEY`, which publishes - see [Private NuGet Feeds](#private-nuget-feeds). |

## Private NuGet Feeds

Restore from an authenticated feed - GitHub Packages, Azure Artifacts, an internal
mirror - without the credential ever reaching a file, and without the repository's
`nuget.config` being modified.

### How it works

The workflow composes `Username=<user>;Password=<token>` and exports it as
`NuGetPackageSourceCredentials_<sourceName>`. NuGet reads that variable **before** it
reads any `nuget.config`, so:

- no credential is written to disk at any point;
- the repository's committed `nuget.config` survives the run untouched, including
  `packageSourceMapping` - which is what stops a public package of the same name being
  resolved instead of yours;
- `nuget.exe`, the `dotnet` CLI and MSBuild all honour it, because the lookup lives in
  the `NuGet.Configuration` assembly they share.

### Setup

**1. Declare the source in the repository's `nuget.config`:**

```xml
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <packageSources>
    <add key="nuget.org" value="https://api.nuget.org/v3/index.json" />
    <add key="GITHUB" value="https://nuget.pkg.github.com/bauer-group/index.json" />
  </packageSources>
  <packageSourceMapping>
    <packageSource key="nuget.org">
      <package pattern="*" />
    </packageSource>
    <packageSource key="GITHUB">
      <package pattern="BAUERGROUP.Shared.Industrial.*" />
    </packageSource>
  </packageSourceMapping>
</configuration>
```

A source NuGet does not know about cannot have a credential attached to it. If the
repository ships no `nuget.config`, set `nuget-source-url` instead and the workflow
registers the source in the runner's **user-level** config - never in the repository's.

**2. Store the token** as `DOTNET_NUGET_RESTORE_CREDENTIALS` - the PAT alone, with the
`read:packages` scope. The workflow composes the rest.

**3. Name the source:**

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyLib/MyLib.csproj'
      nuget-source-name: 'GITHUB'
    secrets: inherit
```

### Inputs

| Input | Description |
|-------|-------------|
| `nuget-source-name` | Package source key in `nuget.config`, spelled exactly. Empty disables authenticated restore entirely. |

Leaving `nuget-source-name` empty is the normal case, and it stays a no-op even when
`DOTNET_NUGET_RESTORE_CREDENTIALS` exists as an organisation secret and arrives via
`secrets: inherit`. NuGet only ever reads `NuGetPackageSourceCredentials_<name>`, so a
credential with no source is never composed into a variable and never leaves the runner.
The run logs a notice saying the credential was inherited but unused, in case the input
was meant to be set.

| Input | Description |
|-------|-------------|
| `nuget-source-url` | Feed URL. Only used when the key is not configured anywhere; registered at user level. |
| `nuget-username` | HTTP Basic username. Defaults to the workflow actor. GitHub Packages ignores it; Azure Artifacts does not. |

### Two traps this closes

**The source key is case-sensitive - on Linux only.** NuGet resolves the variable with
`Environment.GetEnvironmentVariable`, which is case-insensitive on Windows and
case-**sensitive** on Linux. `github` instead of `GITHUB` therefore builds green on
`windows-latest` and fails the day the job moves to `ubuntu-latest`. The workflow
compares the spelling up front and fails with both spellings named.

**A malformed credential is discarded in silence.** If the composed value is not
exactly `Username=...;Password=...`, NuGet drops it with no log line at all and the
symptom is a bare HTTP 401 that appears to blame the token. A trailing newline on a
pasted secret and a semicolon inside it both do this. Both are detected and rejected
before restore runs.

### Restore is not publish

`DOTNET_NUGET_RESTORE_CREDENTIALS` is deliberately separate from the publish key. A
NuGet.org **API key** is a publish credential and GitHub Packages does not accept one
for restore at all - restore authenticates with HTTP Basic and needs a PAT carrying
`read:packages`. They are not interchangeable.

## Outputs

| Output | Description |
|--------|-------------|
| `version` | Package version |
| `package-path` | Path to .nupkg file (first package) |
| `symbols-path` | Path to .snupkg file (first package) |
| `package-name` | Full package name with version (first package) |
| `package-count` | Number of packages created |
| `package-names` | JSON array of all package names |
| `build-succeeded` | Build success status |
| `test-passed` | Test success status |
| `test-skipped` | Tests skipped (no projects) |
| `coverage-percentage` | Code coverage % |
| `artifact-name` | Name of this call's package artifact (`nuget-packages<suffix>`) - input of `nuget-trusted-publish` |
| `pushed-to-nuget` | NuGet.org publish status (API-key push from this workflow) |
| `pushed-to-github` | GitHub Packages publish status |
| `has-windows-tfms` | Windows TFMs detected (platform matrix) |
| `has-crossplatform-tfms` | Cross-platform TFMs detected (platform matrix) |

### Multi-Package Solutions

When building a solution with multiple projects, all packages are built and published:

```yaml
# Access outputs
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyLibrary.sln'  # Solution with multiple projects
      push-to-github: true

  post-publish:
    needs: publish
    runs-on: ubuntu-latest
    steps:
      - name: Show package info
        run: |
          echo "Published ${{ needs.publish.outputs.package-count }} packages"
          echo "Packages: ${{ needs.publish.outputs.package-names }}"
```

## Assembly Signing (SNK)

### Why Sign Assemblies?

Strong name signing provides:
- **Assembly Identity**: Unique identity based on name, version, culture, and public key
- **Tamper Detection**: Verification that assemblies haven't been modified
- **GAC Compatibility**: Required for Global Assembly Cache installation
- **InternalsVisibleTo**: Secure internal visibility between signed assemblies

### Setting Up SNK Signing

#### 1. Generate SNK File

Use the provided scripts (see SNK Generation Scripts section) or:

```bash
# Using .NET SDK (cross-platform)
sn -k MyProject.snk

# Or using OpenSSL
openssl genrsa -out key.pem 2048
```

#### 2. Convert to Base64

```bash
# Linux/macOS
base64 -w 0 MyProject.snk > MyProject.snk.base64

# Windows PowerShell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("MyProject.snk"))
```

#### 3. Add to GitHub Secrets

Add the base64 content as `DOTNET_SIGNKEY_BASE64` secret in your repository.

#### 4. Enable in Workflow

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyLibrary.csproj'
      sign-assembly: true
    secrets:
      DOTNET_SIGNKEY_BASE64: ${{ secrets.DOTNET_SIGNKEY_BASE64 }}
```

### Project Configuration

Your .csproj or Directory.Build.props should include:

```xml
<PropertyGroup>
  <SignAssembly>true</SignAssembly>
  <AssemblyOriginatorKeyFile>$(MSBuildThisFileDirectory)build\MyProject.snk</AssemblyOriginatorKeyFile>
</PropertyGroup>
```

The workflow will override these settings with the decoded SNK file during build.

> **PR Builds:** When `sign-assembly: true` is configured but the `DOTNET_SIGNKEY_BASE64` secret is not available (e.g. pull requests from forks), signing is automatically disabled via MSBuild overrides (`-p:SignAssembly=false`). A warning annotation is emitted in the GitHub Actions UI so reviewers can see that signing was skipped. The build will succeed but assemblies will not be strong-name signed.
>
> To suppress the warning entirely, only enable signing on non-PR events:
>
> ```yaml
> sign-assembly: ${{ github.event_name != 'pull_request' }}
> ```

## Version Detection

The workflow determines package version in this priority order:

1. **`package-version` input**: Explicit version override
2. **`release-version` input**: Version from semantic-release workflow
3. **Git tag**: `refs/tags/v1.2.3` -> `1.2.3`
4. **Directory.Build.props**: `<VersionPrefix>` or `<Version>`
5. **Project file**: `<VersionPrefix>` or `<Version>` in .csproj
6. **Default**: `1.0.0-preview.{run_number}`

### Version Suffix

Add pre-release suffixes:

```yaml
with:
  version-suffix: 'preview'  # Results in: 1.0.0-preview.123
```

## Project Structure Support

The workflow supports various project structures:

### Single Project

```
MyLibrary/
├── src/
│   └── MyLibrary.csproj
└── tests/
    └── MyLibrary.Tests.csproj
```

### Multi-Project Solution

```
MyLibrary/
├── src/
│   ├── MyLibrary.Core/
│   │   └── MyLibrary.Core.csproj
│   └── MyLibrary.Data/
│       └── MyLibrary.Data.csproj
├── tests/
│   └── MyLibrary.Tests/
├── Directory.Build.props
├── Directory.Packages.props
└── MyLibrary.sln
```

### With Signing Key

```
MyLibrary/
├── build/
│   └── MyLibrary.snk
├── src/
│   └── MyLibrary/
│       └── MyLibrary.csproj
├── Directory.Build.props
└── MyLibrary.sln
```

## Windows Desktop / Platform Matrix

For libraries that target Windows-specific TFMs (like `net8.0-windows` for WPF/WinForms), use the platform matrix feature to build on appropriate runners.

### Why Platform Matrix?

- **Windows TFMs require Windows**: `net8.0-windows`, `net9.0-windows` cannot be built on Linux
- **Cross-platform TFMs are flexible**: `net8.0`, `net9.0` can build on any runner
- **Parallel builds**: Build both in parallel for faster CI/CD
- **Auto-detection**: Workflow automatically detects which TFMs require which runner

### Enable Platform Matrix

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyDesktopLib/MyDesktopLib.csproj'
      dotnet-version: '8.0.x,9.0.x'

      # Enable parallel platform builds
      enable-platform-matrix: true

      # Configure runners (optional - these are defaults)
      runs-on: 'ubuntu-latest'
      runs-on-windows: 'windows-latest'

      push-to-nuget: true
    secrets: inherit
```

### How It Works

When `enable-platform-matrix: true`:

1. **Detect Platforms**: Workflow scans `.csproj` and `Directory.Build.props` for TFMs
2. **Split Build**: Creates separate jobs for:
   - Cross-platform TFMs (net8.0, net9.0) → Linux runner
   - Windows TFMs (net8.0-windows, net9.0-windows) → Windows runner
3. **Merge Artifacts**: Combines packages from both builds
4. **Single Release**: Publishes a unified package to NuGet

### Detected Framework Categories

| Category                 | Examples                                 | Runner                       |
|--------------------------|------------------------------------------|------------------------------|
| Cross-Platform           | net6.0, net7.0, net8.0, net9.0, net10.0  | Linux (`runs-on`)            |
| Windows-Specific         | net8.0-windows, net9.0-windows10.0.17763 | Windows (`runs-on-windows`)  |
| Other Platform-Specific  | net8.0-android, net8.0-ios               | Skipped (not supported)      |

### Self-Hosted Windows Runners

For self-hosted runners with Windows:

```yaml
with:
  enable-platform-matrix: true
  runs-on: '["self-hosted", "linux"]'
  runs-on-windows: '["self-hosted", "windows"]'
  cache-enabled: false  # GitHub Actions cache not available on self-hosted
```

### Example .csproj

```xml
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <!-- Multi-target: cross-platform + Windows-specific -->
    <TargetFrameworks>net8.0;net8.0-windows;net9.0;net9.0-windows</TargetFrameworks>

    <!-- Windows-specific settings -->
    <UseWPF Condition="$(TargetFramework.Contains('windows'))">true</UseWPF>
  </PropertyGroup>
</Project>
```

## Self-Hosted Runners

Use self-hosted runners with the `runs-on` parameter:

```yaml
jobs:
  publish:
    uses: bauer-group/automation-templates/.github/workflows/dotnet-publish-library.yml@main
    # dotnet-publish-library.yml requests these; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
      packages: write
      security-events: write
    with:
      project-path: 'src/MyLibrary.csproj'
      runs-on: '["self-hosted", "linux", "docker"]'
      cache-enabled: false  # GitHub Actions cache not available
```

## Best Practices

### 1. Use Trusted Publishing

Prefer OIDC-based Trusted Publishing over API keys for NuGet.org:
- No long-lived secrets to manage
- Automatic token exchange
- Better audit trail

### 2. Enable Deterministic Builds

Keep `deterministic-build: true` (default) for:
- Reproducible builds
- Better debugging experience
- SourceLink support

### 3. Include Symbols

Keep `include-symbols: true` (default) for:
- Better debugging in consuming applications
- Source-stepped debugging
- NuGet.org symbol server integration

### 4. Use Directory.Build.props

Centralize version and build settings:

```xml
<Project>
  <PropertyGroup>
    <VersionPrefix>1.0.0</VersionPrefix>
    <Authors>Your Team</Authors>
    <Company>Your Company</Company>
    <PackageLicenseExpression>MIT</PackageLicenseExpression>
  </PropertyGroup>
</Project>
```

### 5. Semantic Versioning

Integrate with semantic-release for automatic versioning based on conventional commits.

## Troubleshooting

### Package Already Exists

If you see "package already exists" errors:

1. Ensure `skip-duplicate: true` (default) to skip silently
2. Check if version was correctly incremented
3. Verify no manual packages were pushed with the same version

### Trusted Publishing Fails

If `NuGet/login` returns no key or the push is refused:

1. The `publish-nuget-org` job has `permissions: id-token: write`
2. The policy names your repository and the file name of **your** release workflow -
   a policy on `dotnet-publish-library.yml` never matches
3. `NUGET_USER` is the nuget.org profile name of the policy's creator, not the
   organization and not an e-mail address
4. A policy of a private repository that saw no publish within 7 days is inactive -
   renew it on the Trusted Publishing page
5. `Trusted Publishing cannot push from this workflow` from this reusable workflow means
   `push-to-nuget: true` without any `NUGET_API_KEY`: switch to the `nuget-trusted-publish`
   job above. With `nuget-auth-method: api-key` the error reads `NUGET_API_KEY is empty`
   instead.
6. `nuget-user is empty` from the action: the `NUGET_USER` secret is missing or not
   visible to the repository (see step 3 of the setup)

### Tests Not Found

If tests are skipped unexpectedly:

1. Check test project naming (should contain `Tests` or `Test`)
2. Verify test project path if specified
3. Check if tests directory exists (`tests/` or `test/`)

### SNK Signing Fails

If assembly signing fails:

1. Verify `DOTNET_SIGNKEY_BASE64` secret is correctly encoded
2. Check that the base64 content doesn't have line breaks
3. Ensure project files don't have conflicting signing settings

### GitHub Packages Authentication

If GitHub Packages push fails:

1. Verify `packages: write` permission
2. Check if package namespace matches repository owner
3. Ensure GITHUB_TOKEN is passed (automatic with `secrets: inherit`)

## SNK Generation Scripts

Helper scripts for generating strong name keys are available:

- **Bash**: `github/dotnet/scripts/create-snk.sh`
- **PowerShell**: `github/dotnet/scripts/create-snk.ps1`

See the scripts documentation for usage details.

## Related Workflows

- **dotnet-build.yml**: Basic .NET build and test workflow
- **modules-semantic-release.yml**: Semantic versioning and release automation
- **docker-build.yml**: For containerized .NET applications

## Support

- **Issues**: [GitHub Issues](https://github.com/bauer-group/automation-templates/issues)
- **Discussions**: [GitHub Discussions](https://github.com/bauer-group/automation-templates/discussions)
