# Zephyr RTOS Build System

Comprehensive automation system for Zephyr Real-Time Operating System projects with support for multi-platform builds, Twister tests, coverage and compliance checks.

## Overview

The Zephyr Build System provides enterprise-grade CI/CD automation for Zephyr RTOS applications, supporting embedded systems, IoT devices, and real-time applications with Twister tests, coverage, compliance checks and static analysis.

### Key Features

- **Multi-Platform Support**: Linux, macOS, and Windows runners
- **Hardware Testing**: an opt-in `hardware-test` job (`enable-hardware-test`, default `false`) on a self-hosted runner for `nucleo`, `esp32` and `nrf` boards; it does not flash or test yet (see [Hardware Testing](#hardware-testing))
- **Compliance Checks**: Zephyr's compliance script (code style, commit format) on pull requests
- **Security Scanning**: License compliance, plus secret detection with Gitleaks (opt-in)
- **Coverage Analysis**: Code coverage with multiple output formats
- **Static Analysis**: sparse and checkpatch (opt-in)
- **Artifact Management**: Binary generation and automated uploads

## Quick Start

### Basic Zephyr Application

```yaml
name: ⚡ Zephyr Build

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

jobs:
  zephyr:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["qemu_x86", "nucleo_f429zi"]'
      build-types: '["debug", "release"]'
      run-tests: true
      enable-coverage: true
```

### IoT Device Project

```yaml
name: ⚡ IoT Device Build

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  iot-build:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["esp32", "esp32s3", "nrf52840dk_nrf52840"]'
      build-types: '["release"]'
      run-tests: true
      enable-coverage: true
      static-analysis: true
      upload-artifacts: true
```

### Embedded System (Production)

```yaml
name: ⚡ Embedded System Build

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  embedded:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["nucleo_f429zi", "frdm_k64f", "mimxrt1064_evk"]'
      build-types: '["release"]'
      run-tests: true
      enable-coverage: true
      run-compliance: true
      static-analysis: true
      timeout-minutes: 120
```

## Configuration System

Everything the template does is set through its inputs (see [Workflow Inputs](#workflow-inputs)). The `config-file` input configures nothing:

- **What is checked:** whether `.github/config/zephyr-build/<config-file>.yml` (default `default.yml`) exists, relative to the root of the checked-out repository - the repository that calls the template. `application-path` does not change where it looks.
- **If it exists:** the action logs its path. **If it is missing:** the action logs "Using default Zephyr configuration". Neither case fails the build or changes it.
- **What is read:** nothing. No step reads the file's content, so SDK versions, CMake arguments, test, coverage, compliance or hardware settings in it have no effect.

### Available Configurations

This repository keeps four files in `.github/config/zephyr-build/`: `default.yml`, `iot-device.yml`, `embedded-system.yml` and `sample-application.yml`. They are not presets. The template reads none of their settings, and a calling repository does not get them: the check above looks in the caller's own checkout, and `tools/deploy_automations.py` does not copy them.

### Custom Configuration

A file of your own in `.github/config/zephyr-build/` changes nothing either. Set the inputs instead:

| To set | Input |
|--------|-------|
| Zephyr SDK version (`latest` installs 0.17.4) | `zephyr-version` |
| Boards and build types (`debug`, `release`, `size_optimized`) | `boards`, `build-types` |
| Kconfig options and other CMake arguments | `extra-cmake-args` |
| West manifest | `west-config-path` |
| Twister tests | `run-tests`, `test-pattern` |
| Coverage | `enable-coverage` |
| Compliance check, license check and secret scan | `run-compliance`, `security-scan-engine` |
| Static analysis | `static-analysis` |
| Hardware test job | `enable-hardware-test` |

```yaml
jobs:
  zephyr:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      zephyr-version: '0.17.4'
      boards: '["my_custom_board", "qemu_x86"]'
      build-types: '["release"]'
      extra-cmake-args: '-DCONFIG_MY_FEATURE=y -DCONFIG_CUSTOM_DRIVER=y'
      test-pattern: 'tests/my_tests/*'
      enable-coverage: true
      static-analysis: true
```

## Component Architecture

### Zephyr Build Action

Core composite action for building Zephyr applications:

```yaml
- name: ⚡ Zephyr Build
  uses: bauer-group/automation-templates/.github/actions/zephyr-build@main
  with:
    zephyr-version: '0.17.4'
    board: 'esp32'
    build-type: 'release'
    run-tests: true
    enable-coverage: true
    static-analysis: true
```

#### Key Features

- **Automated SDK Setup**: Downloads and configures Zephyr SDK
- **West Integration**: Manages Zephyr workspace and dependencies
- **Multi-OS Support**: Linux, macOS, and Windows compatibility
- **Caching**: Intelligent caching of SDK and build artifacts
- **Testing**: Twister test runner integration
- **Coverage**: Code coverage with multiple formats

### Workflow Inputs

| Input | Description | Default | Required |
|-------|-------------|---------|----------|
| `config-file` | Name of a file in `.github/config/zephyr-build/` that is only checked for existence; none of its settings are read (see [Configuration System](#configuration-system)) | `default` | No |
| `zephyr-version` | Zephyr SDK version | `latest` | No |
| `boards` | Target boards JSON array | `["qemu_x86"]` | No |
| `build-types` | Build types JSON array | `["debug"]` | No |
| `run-tests` | Enable Twister testing | `true` | No |
| `enable-coverage` | Enable code coverage | `false` | No |
| `static-analysis` | Enable static analysis | `false` | No |
| `enable-hardware-test` | Run the `hardware-test` job (see [Hardware Testing](#hardware-testing)) | `false` | No |
| `upload-artifacts` | Upload build artifacts | `true` | No |
| `runs-on` | Runner to use | `ubuntu-latest` | No |
| `run-compliance` | Run the Security & Compliance job | `true` | No |
| `security-scan-engine` | Secret scan in that job: `none` (Gitleaks off) or `gitleaks` (opt-in) | `none` | No |

> **Secret scan (Gitleaks) is opt-in.** With the default `security-scan-engine: 'none'` the
> Security & Compliance job runs the license check only and notes that Gitleaks is
> disabled. Set `security-scan-engine: 'gitleaks'` in repositories without GitHub secret
> scanning and push protection; organization repositories then also need the
> `GITLEAKS_LICENSE` secret (`secrets: inherit`), for Dependabot runs as a Dependabot
> secret. See [Gitleaks is opt-in](../security/native-secret-scanning.md#gitleaks-is-opt-in).

#### Self-Hosted Runner Support

The `runs-on` input supports both GitHub-hosted and self-hosted runners. Pass it
under `with:` of the job that calls the workflow:

```yaml
jobs:
  zephyr:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      # GitHub-hosted (string)
      runs-on: 'ubuntu-latest'

      # Self-hosted (JSON array) - use one of these instead
      # runs-on: '["self-hosted", "linux"]'
      # runs-on: '["self-hosted", "linux", "docker"]'
```

`runs-on` sets the runner of the Security & Compliance and summary jobs. The build matrix runs on `runner-os` (a JSON array, default `["ubuntu-latest"]`), and `hardware-test` (only with `enable-hardware-test: true`) on `[self-hosted, zephyr-hardware]` (see [Hardware Testing](#hardware-testing)).

See [Self-Hosted Runner Documentation](../self-hosted-runners.md) for details.

### Workflow Outputs

| Output | Description |
|--------|-------------|
| `build-status` | Overall build status |
| `test-results` | Test results summary |
| `artifact-url` | URL to build artifacts |

## Board Support

### Officially Tested Boards

| Board | Architecture | Use Case | Hardware Testing |
|-------|--------------|----------|------------------|
| `qemu_x86` | x86 | Emulation, CI testing | ❌ |
| `qemu_cortex_m3` | ARM Cortex-M3 | Emulation, testing | ❌ |
| `native_posix` | POSIX | Native testing | ❌ |
| `nucleo_f429zi` | ARM Cortex-M4 | STM32 development | ✅ |
| `nucleo_f767zi` | ARM Cortex-M7 | STM32 high-performance | ✅ |
| `esp32` | Xtensa LX6 | WiFi/Bluetooth IoT | ✅ |
| `esp32s3` | Xtensa LX7 | Advanced IoT | ✅ |
| `nrf52840dk_nrf52840` | ARM Cortex-M4 | Bluetooth/Thread | ✅ |
| `frdm_k64f` | ARM Cortex-M4 | NXP development | ❌ |

✅ means the board name contains `nucleo`, `esp32` or `nrf`, which starts the template's `hardware-test` job when `enable-hardware-test` is `true` and the build succeeded; that job does not flash or test the board yet (see [Hardware Testing](#hardware-testing)).

### Adding Custom Boards

1. **Board Definition**: Ensure board is supported by Zephyr
2. **Configuration**: Keep board-specific Kconfig and devicetree settings in the application; the template has no per-board settings
3. **Testing**: the template's opt-in `hardware-test` job starts only for board names containing `nucleo`, `esp32` or `nrf`; test other boards in a job of your own
4. **Documentation**: Update board support documentation

## Testing Strategy

### Test Categories

The template runs the checks below and nothing else; which tests exist (unit, integration, ...) depends on the test suites in your repository.

#### Twister Tests

With `run-tests` (default `true`) each build job runs Twister after the build: `twister --platform <board> --testsuite-root .` in `application-path`, limited to `--test <test-pattern>` when `test-pattern` is set (default `tests/*`). With `enable-coverage` Twister runs with `--coverage`.

#### Compliance Tests

With `run-compliance` (default `true`) each build job runs Zephyr's `scripts/ci/check_compliance.py` over the commits of the pull request; on other events it skips the check with a note. The same input runs the Security & Compliance job (see [Security and Compliance](#security-and-compliance)).

#### Static Analysis

With `static-analysis` (default `false`, Linux runners only) each build job runs `west build -t sparse` when sparse is installed and, on pull requests, `checkpatch.pl` over the changed `.c` and `.h` files; checkpatch findings do not fail the job.

#### Hardware Tests

The template runs no hardware tests. Its opt-in `hardware-test` job downloads the build artifact and prints which board family it would flash; it neither flashes a board nor tests on it (see [Hardware Testing](#hardware-testing)). GPIO, communication, power or other on-target tests need a job of your own on a runner with the boards attached.

## Coverage Analysis

### Coverage Configuration

`enable-coverage: true` is the only switch. The build then adds `-DCONFIG_COVERAGE=y -DCONFIG_COVERAGE_GCOV=y`, Twister runs with `--coverage`, and gcovr writes the reports from `build/` to `coverage-report/` in `application-path`. No coverage threshold is enforced and no paths are excluded.

### Coverage Reports

The coverage step writes these reports, and the template uploads them:

- **HTML Report**: Interactive web-based coverage visualization
- **XML Report**: Machine-readable format for CI integration
- **JSON Report**: Programmatic access to coverage data
- **Artifact**: `coverage-report-<board>-<build-type>`, kept for 30 days
- **Codecov Integration**: Upload of `coverage.xml` to Codecov; an upload error does not fail the job

## Hardware Testing

The template's `hardware-test` job is opt-in: it runs only with `enable-hardware-test: true` (default `false`). The `hardware:` section of the files in `.github/config/zephyr-build/` is not read: neither the template nor the action reads a configuration file beyond checking that it exists.

- **When it starts:** `enable-hardware-test` is `true`, the build succeeded, and the `boards` input contains `nucleo`, `esp32` or `nrf` (a case-insensitive substring match, so `nrf52840dk_nrf52840` counts, `frdm_k64f` or `my_custom_board` never does). All three must hold.
- **Where it runs:** on a self-hosted runner with the labels `self-hosted` and `zephyr-hardware`, fixed in the template; the `runs-on` input does not change them. Without such a runner the job waits in the queue, and GitHub fails it after 24 hours. Its `timeout-minutes: 30` counts from the start of the job, not the wait.
- **What it runs:** one job per board in `boards`, matching or not. Each downloads the artifact `zephyr-build-ubuntu-latest-<board>-debug`, so `runner-os` must contain `ubuntu-latest`, `build-types` must contain `debug` and `upload-artifacts` must stay `true` (all three are the defaults).
- **What it does not do yet:** flash or test anything. It prints a message for the board family (for example "Flashing ESP32 board..."); the flash commands (`st-flash`, `esptool.py`, `nrfjprog`) are commented out in the template.

Earlier versions started the job from the board names alone, and for `esp32` and `nrf` even after a failed build. A caller that wants the job now sets `enable-hardware-test: true`.

A job that calls the template cannot set `runs-on`. For real hardware-in-the-loop tests, write a job of your own with `runs-on` and `steps`, like the `hardware-test` job of the [IoT device example](../../github/workflows/examples/zephyr-build/iot-device-ci.yml).

### Setting Up Hardware Runners

1. **Runner Registration**: Register a self-hosted runner with the labels `self-hosted` and `zephyr-hardware` (further labels are allowed)
2. **Hardware Connection**: Connect boards via USB/JTAG
3. **Tool Installation**: Install flashing and debugging tools
4. **Permission Setup**: Configure device access permissions
5. **Test Validation**: Verify hardware connectivity

## Security and Compliance

### Security Features

The Security & Compliance job runs with `run-compliance` (default `true`):

- **License Compliance**: the `license-compliance` action with the allowed licenses Apache-2.0, MIT, BSD-3-Clause and BSD-2-Clause
- **Secret Scanning**: Gitleaks over the git history, opt-in with `security-scan-engine: 'gitleaks'` (see the note under [Workflow Inputs](#workflow-inputs))

### Compliance Standards

The template does not check MISRA C, ISO 26262 or IEC 61508, does not scan dependencies for vulnerabilities and does not sign firmware. No input or configuration file turns such checks on; run them in a job of your own.

## Performance Analysis

The template measures only the build time: the action logs it as `build-time`, and with `run-tests` the template's `test-results` output includes it. It does not analyse memory use, boot time or interrupt latency. The build artifact contains `zephyr.map`, from which flash and RAM use can be read in a job of your own.

## Artifacts and Reports

### Generated Artifacts

| Artifact Type | Description | Location |
|---------------|-------------|----------|
| **Binaries** | Compiled firmware files (.bin, .hex, .elf) | `build/zephyr/` |
| **Maps** | Memory layout and symbol information | `build/zephyr/zephyr.map` |
| **Device Tree** | Hardware configuration | `build/zephyr/zephyr.dts` |
| **Test Reports** | XML test results | `twister-out/` |
| **Coverage** | Code coverage reports | `coverage-report/` |
| **Logs** | Build and test logs | `**/*.log` |

### Artifact Configuration

`upload-artifacts` (default `true`) is the only switch. The action collects the binaries, map, device tree, test reports and build logs above (logs from `build/` only) with a `build-summary.txt` into `zephyr-artifacts/` in `application-path`, and the template uploads that folder as `zephyr-build-<os>-<board>-<build-type>`, kept for 30 days; coverage reports are a separate artifact (see [Coverage Reports](#coverage-reports)). Contents and retention are fixed in the template.

## Advanced Features

### Multi-Board Matrix Builds

```yaml
jobs:
  matrix-build:
    strategy:
      matrix:
        board: ["esp32", "nucleo_f429zi", "nrf52840dk_nrf52840"]
        build_type: ["debug", "release"]
        
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["${{ matrix.board }}"]'
      build-types: '["${{ matrix.build_type }}"]'
```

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
      # opt-in: with a 'nucleo' board this starts the template's hardware-test
      # job once the build succeeded (see Hardware Testing)
      enable-hardware-test: true
```

### Custom West Manifests

```yaml
jobs:
  custom-manifest:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      west-config-path: 'manifest/west.yml'
      boards: '["my_custom_board"]'
```

## Troubleshooting

### Common Issues

#### SDK Download Failures
```bash
# Check network connectivity
curl -I https://github.com/zephyrproject-rtos/sdk-ng/releases/

# Verify SDK version exists
west sdk list
```

#### Build Failures
```bash
# Clean build directory
rm -rf build/
west build -b <board> -p

# Check board support
west boards | grep <board>
```

#### Test Failures
```bash
# Run tests locally
python3 scripts/twister --platform <board> --testsuite-root .

# Check test configuration
cat testcase.yaml
```

#### Hardware Testing Issues
```bash
# Check device connectivity
lsusb
dmesg | tail

# Verify permissions
ls -l /dev/ttyUSB* /dev/ttyACM*
```

### Debug Configuration

```yaml
# Enable verbose logging
jobs:
  debug:
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      extra-cmake-args: '-DCONFIG_LOG_DEFAULT_LEVEL=4'
```

## Integration Examples

### Complete IoT Project

```yaml
name: 🌐 IoT Device CI/CD

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]
  schedule:
    - cron: '0 2 * * 1'  # Weekly full test

jobs:
  # Quick validation on PR
  quick-check:
    if: github.event_name == 'pull_request'
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["qemu_x86"]'
      build-types: '["debug"]'
      run-tests: true
      
  # Full testing on main branch
  full-test:
    if: github.ref == 'refs/heads/main'
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["esp32", "esp32s3", "nrf52840dk_nrf52840"]'
      build-types: '["debug", "release"]'
      run-tests: true
      enable-coverage: true
      static-analysis: true
      upload-artifacts: true
      runner-os: '["ubuntu-latest", "macos-latest"]'
      
  # Weekly comprehensive test
  weekly-full:
    if: github.event_name == 'schedule'
    uses: bauer-group/automation-templates/.github/workflows/zephyr-build.yml@main
    with:
      boards: '["esp32", "nucleo_f429zi", "nrf52840dk_nrf52840", "frdm_k64f"]'
      build-types: '["debug", "release", "size_optimized"]'
      run-tests: true
      enable-coverage: true
      run-compliance: true
      static-analysis: true
      timeout-minutes: 180
```

## Best Practices

### Repository Structure

```
my-zephyr-project/
├── .github/
│   └── workflows/
│       └── zephyr-ci.yml
├── src/                    # Application source
├── include/               # Header files
├── tests/                 # Test files
├── boards/               # Custom board definitions
├── dts/                  # Device tree overlays
├── west.yml              # West manifest
├── CMakeLists.txt        # Build configuration
├── prj.conf             # Project configuration
└── README.md            # Documentation
```

### Configuration Management

1. **Environment-Specific Builds**: Call the template from separate jobs with different inputs (for example `build-types`, `extra-cmake-args`) for development, testing and production
2. **Board-Specific Settings**: Keep them in the application (per-board Kconfig fragments and devicetree overlays); the template applies the same inputs to every board
3. **Feature Flags**: Use CMake options for conditional features
4. **Version Pinning**: Pin Zephyr SDK versions for reproducible builds

### Testing Strategy

1. **Pyramid Testing**: More unit tests, fewer integration tests, minimal hardware tests
2. **Continuous Testing**: Run basic tests on every commit
3. **Comprehensive Testing**: Full test suite on main branch
4. **Hardware Validation**: Critical path testing on real hardware, in a job of your own (the template does not test on hardware)

### Security Practices

1. **Secret Management**: Use GitHub Secrets for sensitive data
2. **Dependency Scanning**: Regular vulnerability scanning
3. **Code Signing**: Sign firmware for production deployment
4. **Access Control**: Limit hardware runner access

## Migration Guide

### From Manual Builds

1. **Assessment**: Analyze current build process
2. **Configuration**: Map your build settings to the template's inputs
3. **Testing**: Start with basic workflow
4. **Enhancement**: Add advanced features gradually
5. **Hardware**: Integrate hardware testing last

### From Other CI Systems

1. **Workflow Translation**: Convert existing workflows
2. **Secret Migration**: Move secrets to GitHub
3. **Hardware Setup**: Configure new hardware runners
4. **Testing**: Validate equivalent functionality
5. **Optimization**: Leverage new features

## Support and Resources

### Getting Help

- **GitHub Issues**: [Report bugs and request features](https://github.com/bauer-group/automation-templates/issues)
- **Discussions**: [Ask questions and share ideas](https://github.com/bauer-group/automation-templates/discussions)
- **Documentation**: [Complete documentation](https://github.com/bauer-group/automation-templates/wiki)

### External Resources

- **Zephyr Project**: [Official Zephyr RTOS documentation](https://docs.zephyrproject.org/)
- **West Tool**: [West meta-tool documentation](https://docs.zephyrproject.org/latest/develop/west/index.html)
- **Twister**: [Zephyr testing framework](https://docs.zephyrproject.org/latest/develop/test/twister.html)

### Community

- **Zephyr Discord**: [Join the community](https://chat.zephyrproject.org/)
- **Mailing Lists**: [Development discussions](https://lists.zephyrproject.org/)
- **GitHub**: [Contribute to Zephyr](https://github.com/zephyrproject-rtos/zephyr)

---

*This documentation is part of the BAUER GROUP Automation Templates. For the latest version, visit the [GitHub repository](https://github.com/bauer-group/automation-templates).*