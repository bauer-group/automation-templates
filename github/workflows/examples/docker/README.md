# Docker Build Examples

This directory contains comprehensive examples demonstrating how to use the automation-templates Docker build system in various scenarios.

## Available Examples

### 1. Simple Docker Build (`simple-docker-build.yml`)
Basic Docker build workflow with minimal configuration.

**Features:**
- Simple build process
- Basic security scanning
- GHCR.io registry
- No deployment

**Use Case:** Small applications, proof of concepts, development builds

### 2. Web Application Build (`web-application-build.yml`)
Complete web application Docker build with testing and deployment.

**Features:**
- Web-specific optimizations
- Multi-platform builds (AMD64, ARM64)
- Enhanced security scanning (HIGH severity)
- Health checks
- Conditional deployment to staging
- SBOM generation and image signing

**Use Case:** Production web applications, Node.js apps, React/Vue/Angular frontends

### 3. Microservice Build (`microservice-build.yml`)
Microservice Docker build with service mesh and comprehensive testing.

**Features:**
- Microservice-specific patterns
- Helm deployment to Kubernetes
- Service mesh integration (Istio)
- Contract and integration testing
- Monitoring and observability
- Performance optimization

**Use Case:** Microservice architectures, API services, cloud-native applications

### 4. Enterprise Build (`enterprise-build.yml`)
Enterprise-grade Docker build with maximum security and compliance.

**Features:**
- Compliance validation workflow
- Maximum security (MEDIUM severity threshold)
- Enterprise registry support
- Comprehensive testing suite
- Governance and policy enforcement
- Full observability and monitoring
- Backup and disaster recovery
- Audit logging and compliance reports

**Use Case:** Enterprise applications, regulated industries, critical systems

### 5. Multi-Platform Build (`multi-platform-build.yml`)
Cross-platform Docker build for ARM64, AMD64, and ARM/v7 architectures.

**Features:**
- Multi-architecture support
- Cross-compilation build arguments
- Platform-specific testing
- Manifest creation
- Optimized caching

**Use Case:** IoT applications, edge computing, multi-cloud deployment

### 6. Security-Focused Build (`security-focused-build.yml`)
Security-first Docker build with comprehensive vulnerability scanning.

**Features:**
- Pre-build security analysis
- Dockerfile security scanning
- Source code security scanning (SAST)
- Very strict security thresholds (LOW severity)
- Security-hardened Docker images
- Comprehensive security reporting
- Automated security issue creation

**Use Case:** Security-critical applications, financial services, healthcare

### 7. Large Image Build (`large-image-build.yml`)
Docker build for images too large for a GitHub-hosted runner's default free space.

**Features:**
- `free-disk-space`: reclaims the runner's unused toolchains before the build (GitHub-hosted runners only)
- `cache-mode: 'min'`: keeps the cache export from refilling the disk
- Single-platform build to hold one image in the daemon rather than several
- Documents the failure it prevents, which reports itself as a scanner error

**Use Case:** ML images carrying model weights, CUDA base images, multi-stage
builds with a large toolchain stage - anything much past 1.5 GB

## Running out of disk space

A GitHub-hosted runner has roughly 4 GB free once its preinstalled toolchains are
accounted for, and a large build needs that several times over: BuildKit's layers,
the local copy kept in the daemon so the image can be scanned, the cache export,
and the tarball Trivy has Docker export before it analyses anything.

`free-disk-space` only acts on GitHub-hosted Linux runners. On a self-hosted
runner it is skipped even when set to `true`: the host's disk outlives the job,
and removing toolchains there would break its other jobs. Free space on the host
instead - see `self-hosted-build.yml`.

The symptom does not name disk space. It surfaces as

```
FATAL failed to analyze layer ... unable to export the image:
      write /var/lib/docker/tmp/docker-export-...: no space left on device
```

minutes and one step away from the cause, which reads like a scanner fault -
and disabling the scanner does not help, because the expensive step is the local
build that runs either way. See `large-image-build.yml` for the two settings that
fix it.

## Configuration Files

Each example uses one of the predefined configuration files:

- `default.yml` - Basic configuration for standard applications
- `web-application.yml` - Optimized for web applications
- `microservice.yml` - Microservice-specific configuration
- `enterprise.yml` - Maximum security and compliance

## Getting Started

1. **Choose the appropriate example** based on your use case
2. **Copy the example file** to your repository's `.github/workflows/` directory
3. **Customize the configuration** by modifying:
   - `ghcr-image-name` / `docker-image-name`: Your image name on GHCR / Docker Hub
   - `publish-to`: `ghcr` (default), `dockerhub` or `both`
   - `build-args`: Application-specific build arguments
   - `platforms`: Target platforms for your application
   - Deployment settings and secrets

4. **Configure secrets** in your repository:
   - `GITHUB_TOKEN` (automatically available)
   - `DOCKER_USERNAME` and `DOCKER_PASSWORD` (required to publish to Docker Hub;
     optional for GHCR builds, which then pull base images from Docker Hub logged
     in instead of hitting its anonymous rate limit - see
     [Docker Hub Pull Login](../../../../docs/workflows/docker-build.md#docker-hub-pull-login))
   - `COSIGN_PRIVATE_KEY` and `COSIGN_PASSWORD` (for image signing)
   - `KUBECONFIG` (for Kubernetes deployment)

## Common Patterns

### Image Naming
```yaml
ghcr-image-name: 'my-org/my-app'     # GHCR; defaults to the repository name
docker-image-name: 'myuser/my-app'   # Docker Hub, with publish-to: 'dockerhub' or 'both'
image-tags: 'stable'                 # extra tags; auto-tags derives the rest from the git ref
```

### Conditional Deployment
```yaml
deploy-enabled: ${{ github.ref == 'refs/heads/main' }}
deploy-environment: ${{ github.ref == 'refs/heads/main' && 'production' || 'staging' }}
```

### Multi-Platform Builds
```yaml
# Listing more than one platform produces a multi-arch manifest list.
# QEMU is set up automatically; no second switch is needed.
platforms: 'linux/amd64,linux/arm64'
```

### Security Scanning
```yaml
security-scan: true
security-fail-on: 'HIGH'
generate-sbom: true
sign-image: true
```

## Best Practices

1. **Start Simple**: Begin with `simple-docker-build.yml` and add features as needed
2. **Security First**: Always enable security scanning for production builds
3. **Image Signing**: Use Cosign for production image signing
4. **SBOM Generation**: Generate Software Bill of Materials for compliance
5. **Multi-Platform**: Consider ARM64 support for cloud and edge deployment
6. **Testing**: Include comprehensive testing in your Docker workflows
7. **Monitoring**: Set up proper observability for production deployments

## Customization

You can customize any example by:

1. **Creating custom build arguments** in the `build-args` input
2. **Adjusting security settings** based on your requirements
3. **Adding custom deployment commands** (`deploy-command`) for your infrastructure
4. **Implementing custom testing strategies** (`run-tests`, `test-command`)

## Support

For questions or issues with these examples:

1. Check the main workflow file: `.github/workflows/docker-build.yml`
2. Review the action documentation: `.github/actions/docker-build/action.yml`
3. Examine the configuration files in `.github/config/docker-build/`
4. Create an issue in the automation-templates repository