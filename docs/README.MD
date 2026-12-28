# Documentation Center

**Guides, references and the templates behind the generated root files of this repository**

## 📚 Overview

This directory contains the documentation of the automation templates repository: one guide per reusable workflow, cross-cutting guides and references, and the templates from which the repository's `README.MD` and `SECURITY.MD` are generated.

## 📄 Available Documentation

| Path | Contents |
|------|----------|
| [`workflows/`](workflows/) | One guide per reusable workflow: inputs, secrets, outputs, examples |
| [`guides/`](guides/) | Integration guides, e.g. [SonarQube](guides/sonarqube-integration.md) |
| [`security/`](security/) | Security topics, e.g. [native secret scanning and Gitleaks](security/native-secret-scanning.md) |
| [`secrets-reference.md`](secrets-reference.md) | The secrets the workflows of this repository read |
| [`self-hosted-runners.md`](self-hosted-runners.md) | Running the workflows on self-hosted runners |
| [`ghcr-internal-visibility.md`](ghcr-internal-visibility.md) | Pulling `internal` GHCR images from workflows |
| [`workflow-icon-conventions.md`](workflow-icon-conventions.md) | Icons in workflow, job and step names |
| [`../demos/`](../demos/README.md) | Projects that test the firmware templates, one per template, workflows that test the [workflow security scan](workflows/modules-zizmor-scan.md), and lockfiles that test the [vulnerability scan](workflows/modules-vulnerability-scan.md) |
| [`README.template.MD`](README.template.MD) | Source of the repository's `README.MD` |
| [`SECURITY.template.MD`](SECURITY.template.MD) | Source of the repository's `SECURITY.MD` |

### Core Templates

#### `README.template.MD`

Master template for the repository README. `README.MD` is generated from it - edit the template, never the generated file.

**Features:**

- Placeholder substitution (`{{NAME}}`, see below)
- Version from the latest git tag, or a given `custom-version`
- Check for the recommended placeholders before generation
- Report of placeholders left unresolved after generation

**Usage:**

```yaml
# Call the documentation workflow from a job
jobs:
  docs:
    uses: bauer-group/automation-templates/.github/workflows/documentation.yml@main
    # documentation.yml requests this; a called workflow can never hold more than its caller grants
    permissions:
      contents: write
    with:
      force-update: true
      custom-version: "1.0.0"
      project-name: "My Project"
      company-name: "My Company"
      contact-email: "dev@example.com"
```

**Inputs of `documentation.yml`** (when called with `uses:`):

| Input | Default | Purpose |
|-------|---------|---------|
| `tag-name` | `''` | Version for `{{VERSION}}` when neither `custom-version` nor a tag ref gives one |
| `force-update` | `false` | Write `README.MD` even when it did not change (always on for a tag ref) |
| `custom-version` | `''` | Version for `{{VERSION}}` instead of the latest tag |
| `runs-on` | `ubuntu-latest` | Runner label, or a JSON array of labels for self-hosted runners |
| `project-name` | `Automation Templates` | Replaces `{{PROJECT_NAME}}` |
| `company-name` | `BAUER GROUP` | Replaces `{{COMPANY_NAME}}` |
| `project-description` | `Professional automation templates and workflows with modular, reusable components for GitHub repositories` | Replaces `{{PROJECT_DESCRIPTION}}` |
| `contact-email` | `support@bauer-group.com` | Replaces `{{CONTACT_EMAIL}}` |
| `documentation-url` | `https://github.com/bauer-group/automation-templates/wiki` | Replaces `{{DOCUMENTATION_URL}}` |
| `support-url` | `https://github.com/bauer-group/automation-templates/issues` | Replaces `{{SUPPORT_URL}}` |

The six project values default to this repository's own: a caller that leaves one out, or passes an empty string, gets the default, so pass your own wherever your template uses the placeholder. `python-semantic-release.yml` (`update-documentation`) calls the workflow without them. Every value is inserted as it is, whatever characters it contains (`Smith & Co` included): the generator reads the values from its environment, never from its script text.

A calling repository without `docs/README.template.MD` gets a notice instead of a README: generation and validation are skipped, and the run stays green. In this repository a missing template fails the run, because `README.MD` is generated from it.

```yaml
# Or use the action directly as a step
- name: 📝 Generate README
  uses: bauer-group/automation-templates/.github/actions/readme-generate@main
  with:
    template-path: 'docs/README.template.MD'
    output-path: 'README.MD'
    project-name: 'My Project'
    company-name: 'My Company'
    custom-version: '1.0.0'
```

**Template Variables:**

```yaml
# Repository information (from the GitHub context)
REPO_FULL_NAME: "owner/repository"
REPO_URL: "https://github.com/owner/repository"
REPO_OWNER: "owner"
REPO_NAME: "repository"
CURRENT_BRANCH: "main"

# Version and dates
VERSION: "1.0.0"                       # latest tag without the leading v, or custom-version
DATE: "2024-01-01"
DATETIME: "2024-01-01 12:00:00 UTC"
YEAR: "2024"

# Project information - replaced only when the matching input is set
PROJECT_NAME: "Project Name"           # project-name
PROJECT_DESCRIPTION: "Description"     # project-description
COMPANY_NAME: "Company Name"           # company-name (default: BAUER GROUP)
CONTACT_EMAIL: "contact@company.com"   # contact-email
DOCUMENTATION_URL: "https://..."       # documentation-url
SUPPORT_URL: "https://..."             # support-url
```

#### `SECURITY.template.MD`

Template for the repository's `SECURITY.MD`, generated by the [security-generate](../.github/actions/security-generate/README.MD) action through the `security-management.yml` workflow.

A calling repository without `docs/SECURITY.template.MD` gets a notice instead of a security policy: generation and validation are skipped, and the run stays green. In this repository a missing template fails the run, because `SECURITY.MD` is generated from it.

### Release Documentation

- [Semantic release configuration](workflows/semantic-release-config.md) - how the release modules are configured
- [Release ordering: publish last](workflows/release-ordering.md) - a release chain in which a failed build produces no release
- [Python semantic release](workflows/python-semantic-release.md) - the Python release pipeline

## 🔧 Template System

### Variable Substitution

The generator replaces simple placeholders - no conditionals, loops or includes:

```markdown
# Simple variables
{{VARIABLE_NAME}}
```

A placeholder it does not know stays in the output and is reported as unresolved.

## 🚀 Documentation Generation

### Automated Generation

```yaml
name: Documentation Update

on:
  push:
    branches: [main]
    paths: ['docs/README.template.MD']

jobs:
  generate-docs:
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@v7
        with:
          token: ${{ secrets.GITHUB_TOKEN }}
          fetch-depth: 0   # all tags, for the version

      - name: 📝 Generate Professional README
        uses: bauer-group/automation-templates/.github/actions/readme-generate@main
        with:
          template-path: 'docs/README.template.MD'
          output-path: 'README.MD'
          force-update: true

      - name: Commit documentation
        run: |
          git config --local user.email "action@github.com"
          git config --local user.name "GitHub Action"
          git add README.MD
          git diff --staged --quiet || git commit -m "docs: update generated documentation"
          git push
```

### Manual Generation

```yaml
# Manual trigger workflow
name: Manual README Generation
on: workflow_dispatch

jobs:
  generate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - name: 📝 Generate README
        uses: bauer-group/automation-templates/.github/actions/readme-generate@main
        with:
          template-path: 'docs/README.template.MD'
          output-path: 'README.MD'
          project-name: 'My Project'
          company-name: 'My Company'
          force-update: true
```

## 📊 Documentation Standards

### Content Guidelines

1. **Structure**:
   - Use hierarchical heading structure (H1 → H2 → H3)
   - Include table of contents for long documents
   - Provide quick start sections
   - Include comprehensive examples

2. **Formatting**:
   - Use consistent markdown formatting
   - Include code syntax highlighting
   - Use tables for structured data
   - Include diagrams where helpful

3. **Content Quality**:
   - Write clear, concise explanations
   - Include practical examples
   - Provide troubleshooting sections
   - Keep documentation up-to-date

### Style Guide

#### Code Blocks

```yaml
# Always specify language
name: Example Workflow
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
```

#### Configuration Examples

```json
{
  "example": "Always provide complete, working examples",
  "comments": "Include explanatory comments",
  "formatting": "Use proper JSON formatting"
}
```

#### Command Examples

```bash
# Provide context and explanation
export GITHUB_TOKEN=your_token_here

# Show expected output where helpful
python script.py --help
# Output: Usage: script.py [OPTIONS]
```

### Documentation Types

#### API Documentation

- **Endpoint descriptions**: Clear API endpoint documentation
- **Parameter tables**: Structured parameter documentation
- **Example requests**: Complete request/response examples
- **Error handling**: Common error scenarios and solutions

#### User Guides

- **Step-by-step instructions**: Clear procedural documentation
- **Screenshots**: Visual guides where helpful
- **Prerequisites**: Required setup and dependencies
- **Troubleshooting**: Common issues and solutions

#### Reference Documentation

- **Configuration options**: Complete configuration reference
- **Command-line interfaces**: CLI documentation
- **Environment variables**: Environment configuration
- **File formats**: Supported file format documentation

## 🔄 Documentation Workflow

### Content Lifecycle

1. **Planning**: Document requirements and structure
2. **Creation**: Write initial content using templates
3. **Review**: Peer review for accuracy and clarity
4. **Publication**: Generate and deploy documentation
5. **Maintenance**: Regular updates and improvements

### Review Process

```yaml
name: Documentation Review

on:
  pull_request:
    paths: ['docs/**', '*.md']

jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7

      - name: Lint documentation
        uses: DavidAnson/markdownlint-cli2-action@v25
        with:
          globs: '**/*.md'

      - name: Check links
        uses: tcort/github-action-markdown-link-check@v1
        with:
          use-quiet-mode: 'yes'
```

In this repository, `documentation.yml` also runs on pull requests that change `docs/README.template.MD`: the template is checked and the README generated, without committing anything.

### Quality Assurance

#### Automated Checks

- **Markdown linting**: Consistent formatting and style
- **Link validation**: Ensure all links are functional
- **Template validation**: Verify template syntax
- **Content validation**: Check for required sections

#### Manual Review

- **Technical accuracy**: Verify technical content
- **Clarity and readability**: Ensure clear communication
- **Completeness**: Check for missing information
- **Consistency**: Maintain consistent style and tone

## 🔧 Troubleshooting

### Common Issues

1. **Template rendering errors**: the *🔍 Validate Template* step of the `readme-generate` action fails when the template file is missing and lists the recommended placeholders (`{{VERSION}}`, `{{DATE}}`, `{{REPO_FULL_NAME}}`, `{{REPO_URL}}`, `{{CURRENT_BRANCH}}`) the template lacks. Its log shows the version, repository and dates it resolved.

2. **Unresolved placeholders**: after generation the action lists up to five placeholders it could not replace and sets the `unresolved_found` output. To list all of them locally:
   ```bash
   grep -o "{{[^}]*}}" README.MD | sort -u
   ```

3. **Formatting issues**:
   ```bash
   # Lint markdown
   markdownlint docs/**/*.md

   # Fix common issues
   markdownlint --fix docs/**/*.md
   ```

### Regenerating the README

```bash
# Run the documentation workflow by hand, even without template changes
gh workflow run documentation.yml -f force-update=true
```

## 📚 Resources

### Tools and Utilities

- [readme-generate](../.github/actions/readme-generate/action.yml) - generates a README from a template
- [documentation.yml](../.github/workflows/documentation.yml) - workflow around `readme-generate`
- [security-generate](../.github/actions/security-generate/README.MD) - generates `SECURITY.MD` from its template

## 📞 Support

- **Issues**: [GitHub Issues](https://github.com/bauer-group/automation-templates/issues)
- **Documentation**: [Workflow guides](workflows/)

---

*Professional documentation system for enterprise automation workflows. Maintained by the Bauer Group Development Team.*
