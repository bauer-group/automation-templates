# Zephyr RTOS Build Examples

This directory contains comprehensive examples demonstrating how to use the Zephyr RTOS build automation system for different types of projects and use cases.

## Available Examples

### 1. Basic Zephyr Application
**File**: `basic-zephyr-app.yml`

Simple example for getting started with Zephyr builds:
- Single board build (qemu_x86)
- Basic testing enabled
- Minimal configuration
- Perfect for learning and small projects

```yaml
uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
with:
  boards: '["qemu_x86"]'
  build-types: '["debug"]'
  run-tests: true
```

### 2. Multi-Board Matrix Build
**File**: `multi-board-matrix.yml`

Advanced matrix build strategy for multiple boards and configurations:
- Multiple target boards (qemu_x86, nucleo_f429zi, esp32, etc.)
- Multiple build types (debug, release)
- Matrix exclusions for optimization
- Artifact upload for release builds
- Coverage collection for specific boards

```yaml
strategy:
  matrix:
    board: [qemu_x86, nucleo_f429zi, esp32]
    build-type: [debug, release]
```

### 3. IoT Device CI/CD Pipeline
**File**: `iot-device-ci.yml`

Complete CI/CD pipeline for IoT device development:
- **Quick Validation**: Fast PR validation with security scanning
- **IoT Builds**: Multiple IoT boards (ESP32, nRF52840)
- **Connectivity Testing**: Network protocol validation
- **Hardware-in-the-Loop**: Real hardware testing (optional)
- **Performance Testing**: Memory analysis and stress testing
- **Security Analysis**: Comprehensive security validation
- **Release Preparation**: Automated release packaging

Features:
- Conditional execution based on triggers
- Hardware testing with self-hosted runners
- Comprehensive test coverage
- Security and compliance validation
- Automated release management

Six steps of this example are placeholders that print sample results and test nothing: Network Protocol Tests, Power Consumption Analysis, Flash and Test Hardware, Memory Analysis, Stress Testing and Firmware Security Analysis. Replace them with your own commands before you rely on them.

## Usage Patterns

### For Rapid Prototyping
Use `basic-zephyr-app.yml` as a starting point:

```yaml
name: 🚀 My Zephyr Project

on: [push, pull_request]

jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["qemu_x86"]'
      run-tests: true
```

### For Multi-Platform Projects
Adapt `multi-board-matrix.yml` for your boards:

```yaml
jobs:
  matrix-build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["your_board1", "your_board2"]'
      build-types: '["debug", "release"]'
      enable-coverage: true
```

### For Production IoT Devices
Use `iot-device-ci.yml` as a comprehensive template:

```yaml
jobs:
  production-build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["esp32", "nrf52840dk_nrf52840"]'
      build-types: '["release"]'
      run-tests: true
      enable-coverage: true
      static-analysis: true
      upload-artifacts: true
```

## Configuration Options

### Board Selection
Choose appropriate boards for your project:

```yaml
# Emulation (fast, always available)
boards: '["qemu_x86", "qemu_cortex_m3", "native_posix"]'

# ARM Development Boards - instead of the emulation boards
# boards: '["nucleo_f429zi", "nucleo_f767zi", "frdm_k64f"]'

# IoT Platforms
# boards: '["esp32", "esp32s3", "nrf52840dk_nrf52840"]'
```

### Build Types
Select appropriate build configurations:

```yaml
# Development
build-types: '["debug"]'

# Testing - instead of the development value
# build-types: '["debug", "release"]'

# Production
# build-types: '["release"]'

# Optimization Analysis
# build-types: '["debug", "release", "size_optimized"]'
```

### Feature Flags

```yaml
# Basic features
run-tests: true
enable-coverage: false
static-analysis: false

# Quality assurance - instead of the two basic values above
# run-compliance: true
# static-analysis: true
# enable-coverage: true

# Production ready
upload-artifacts: true
timeout-minutes: 120
fail-fast: false
```

## Customization Guide

### 1. Modify for Your Project Structure

If your Zephyr application is not in the repository root:

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      application-path: 'firmware/my-app'
      west-config-path: 'firmware/west.yml'
```

### 2. Add Custom CMake Arguments

For project-specific build configurations:

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      extra-cmake-args: |
        -DCONFIG_MY_FEATURE=y
        -DCONFIG_LOG_DEFAULT_LEVEL=2
        -DOVERLAY_CONFIG=boards/my_board.conf
```

### 3. Hardware Testing

The `hardware-test` job of `zephyr-build.yml` is opt-in: it runs only with `enable-hardware-test: true` (default `false`). A job that calls a reusable workflow cannot set `runs-on`, so the runner of that job is fixed:

- **When it starts:** `enable-hardware-test` is `true`, the build succeeded, and the `boards` input contains `nucleo`, `esp32` or `nrf` (a case-insensitive substring match, so `nrf52840dk_nrf52840` counts, `frdm_k64f` or `my_custom_board` never does). All three must hold.
- **Where it runs:** on a self-hosted runner with the labels `self-hosted` and `zephyr-hardware`. The labels are fixed in the template; its `runs-on` input does not change them. Without such a runner the job waits in the queue, and GitHub fails it after 24 hours.
- **What it runs:** one job per board in `boards`, matching or not. Each downloads the artifact `zephyr-build-ubuntu-latest-<board>-debug`, so `runner-os` must contain `ubuntu-latest`, `build-types` must contain `debug` and `upload-artifacts` must stay `true` (all three are the defaults).
- **What it does not do yet:** flash or test anything. It prints a message for the board family (for example "Flashing ESP32 board..."); the flash commands (`st-flash`, `esptool.py`, `nrfjprog`) are commented out in the template.

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      # opt-in: with 'nucleo' in the board name this starts the hardware-test
      # job on a [self-hosted, zephyr-hardware] runner once the build succeeded
      enable-hardware-test: true
      boards: '["nucleo_f429zi"]'
      # hardware-test downloads each board's ubuntu-latest / debug artifact
      runner-os: '["ubuntu-latest"]'
      build-types: '["debug"]'
```

For real hardware-in-the-loop tests, write your own job with `runs-on` and `steps`, as the `hardware-test` job of [iot-device-ci.yml](iot-device-ci.yml) shows.

### 4. Add Custom Configuration

Use inputs. The `config-file` input only makes the template check that `.github/config/zephyr-build/<name>.yml` exists in your repository; it reads none of the file's settings, so a file of your own there changes nothing (see [Configuration System](../../../../docs/workflows/zephyr-build.md#configuration-system)):

```yaml
jobs:
  build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      zephyr-version: '0.17.4'
      build-types: '["release"]'
      extra-cmake-args: '-DCONFIG_MY_FEATURE=y'
      test-pattern: 'tests/my_tests/*'
```

## Advanced Scenarios

### Conditional Hardware Testing

```yaml
jobs:
  hardware-test:
    if: |
      contains(github.event.pull_request.labels.*.name, 'hardware-test') ||
      github.ref == 'refs/heads/main'
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["nucleo_f429zi"]'
      enable-hardware-test: true
```

### Environment-Specific Builds

```yaml
jobs:
  development:
    if: github.ref != 'refs/heads/main'
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      build-types: '["debug"]'
      extra-cmake-args: '-DCONFIG_LOG_DEFAULT_LEVEL=4'

  production:
    if: github.ref == 'refs/heads/main'
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      build-types: '["release"]'
```

### Multi-Repository Builds

```yaml
jobs:
  build-app1:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      application-path: 'applications/app1'
      
  build-app2:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      application-path: 'applications/app2'
```

## Best Practices

### 1. Start Simple
Begin with `basic-zephyr-app.yml` and gradually add features:

1. Basic build and test
2. Add coverage collection
3. Enable static analysis
4. Add multiple boards
5. Implement hardware testing
6. Add release automation

### 2. Use Matrix Builds Efficiently

```yaml
# Good: Efficient matrix with strategic exclusions
strategy:
  matrix:
    board: [qemu_x86, esp32, nrf52840dk_nrf52840]
    build-type: [debug, release]
  exclude:
    - board: esp32
      build-type: debug  # Skip debug builds for ESP32
```

### 3. Implement Progressive Testing

```yaml
# Quick validation for PRs
quick-test:
  if: github.event_name == 'pull_request'
  with:
    boards: '["qemu_x86"]'
    
# Full testing for main branch
full-test:
  if: github.ref == 'refs/heads/main'
  with:
    boards: '["qemu_x86", "esp32", "nucleo_f429zi"]'
```

### 4. Optimize CI Performance

- Use caching: `cache-enabled: true`
- Parallel jobs: `parallel-jobs: 'auto'`
- Smart artifact uploads
- Conditional hardware testing

## Troubleshooting

### Common Issues

1. **Build Failures**: Check board support and Zephyr version compatibility
2. **Test Timeouts**: Increase timeout for complex tests
3. **Artifact Size**: Use compression and selective inclusion
4. **Hardware Connectivity**: Verify self-hosted runner configuration

### Debug Tips

```yaml
# Enable debug logging
env:
  RUNNER_DEBUG: 1
  ACTIONS_STEP_DEBUG: true

# Use specific Zephyr version for reproducibility
with:
  zephyr-version: '0.17.4'  # Instead of 'latest'
```

## Contributing

To contribute new examples:

1. Create a new `.yml` file in this directory
2. Follow the naming convention: `purpose-description.yml`
3. Add comprehensive comments explaining the configuration
4. Update this README with the new example
5. Test the workflow thoroughly

## Support

- **Issues**: [Report problems](https://github.com/bauer-group/automation-templates/issues)
- **Discussions**: [Ask questions](https://github.com/bauer-group/automation-templates/discussions)
- **Documentation**: [Full documentation](https://github.com/bauer-group/automation-templates/wiki)

---

For more information about the Zephyr build system, see the [complete documentation](../../../../docs/workflows/zephyr-build.md).